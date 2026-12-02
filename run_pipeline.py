"""Ejecuta TODO el pipeline con un comando:  python run_pipeline.py"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
import time
from pathlib import Path

from pipeline import cargar_config, features_activas, ruta
from pipeline import actions, cleaning, evaluation, load_db, load_kaggle, modeling, synthetic_data

NOMBRES = {"pagos": "Solo pagos", "gps": "Solo GPS", "pagos_gps": "Pagos + GPS", "reglas": "Reglas simples"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config_reto.yaml")
    parser.add_argument("--regenerar", action="store_true", help="vuelve a crear los datos sintéticos")
    parser.add_argument("--desde", type=Path, help="carpeta con resultados ya entrenados de Kaggle")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    inicio = time.time()

    def paso(mensaje: str) -> None:
        print(f"[{time.time() - inicio:6.1f}s] {mensaje}", flush=True)

    cfg = cargar_config(args.config)
    origen = cfg["datos"]["origen"]
    if origen == "real":
        paso("Importando resultados de Kaggle sin reentrenar...")
        tablas, documentos = load_kaggle.cargar_data_kaggle(args.desde, cfg)
        base = load_db.guardar(cfg, tablas, documentos)
        alertas = tablas["alertas"]
        resumen = tablas["metricas_modelos"]
        por_corte = tablas["metricas_cortes"]
        comparaciones = documentos["comparaciones"]
        principal = documentos["meta"]["algoritmo_principal"]
        reglas = cfg["reglas_negocio"]
        corte_actual = documentos["meta"]["fecha_corte"]

        print("\nRESULTADOS (backtest histórico importado de Kaggle)")
        print(f"Recall@{100 * reglas['pct_top']:.0f}% en {int(resumen['n_cortes'].max())} cortes, "
              f"{int(resumen['n_positivos'].max())} positivos evaluados (azar ≈ {100 * reglas['pct_top']:.0f}%)\n")
        print(f"{'Modelo':<16}{'Algoritmo':<12}{'Recall media':>13}{'± desv':>8}{'Global':>8}{'PR-AUC':>8}")
        for r in resumen.sort_values(["algoritmo", "recall_media"], ascending=[True, False]).itertuples():
            print(f"{NOMBRES.get(r.modelo, r.modelo):<16}{r.algoritmo:<12}{100 * r.recall_media:>12.1f}%{100 * r.recall_std:>7.1f}"
                  f"{100 * r.recall_global:>7.1f}%{r.pr_auc_media:>8.3f}")
        for algoritmo, c in comparaciones.items():
            marca = " (principal)" if algoritmo == principal else ""
            print(f"\nPagos+GPS vs solo pagos [{algoritmo}{marca}]: {c['texto']}")
        print(f"\nCorte actual {corte_actual}: {documentos['universo_actual']['evaluados']} contratos evaluados, "
              f"{int(alertas['en_top'].sum())} alertas oficiales para revisión humana "
              f"y {int((alertas['segmento'] == 'preventiva').sum())} preventivas fuera del top.")
        paso("Métricas históricas por contrato; no equivalen a Recall@20% de las 702 cuotas.")
        paso(f"Origen GPS declarado: {documentos['meta']['gps_origen']}")
        paso(f"Listo. Base de datos: {base}")
        return
    if origen == "sintetico":
        paso("Preparando datos SINTÉTICOS...")
        _, nuevos = synthetic_data.generar_y_guardar(cfg, forzar=args.regenerar)
        paso("  generados" if nuevos else "  sin cambios en su configuración: se reutilizan")

    paso(f"Leyendo y limpiando datos (origen: {origen})...")
    datos = cleaning.limpiar(cleaning.leer_crudos(cfg), cfg)
    paso(f"  {datos.informe['contratos']} contratos, {datos.informe['filas_contrato_semana']} filas contrato-semana, "
         f"{datos.informe['duplicados_eliminados']} duplicados eliminados, "
         f"{100 * datos.informe['pct_dias_sin_senal']:.1f} % de días sin señal")

    paso("Construyendo features con corte temporal y etiquetas...")
    dataset, universo = modeling.construir_dataset(datos, cfg)
    etiquetadas = dataset["etiqueta"].notna()
    paso(f"  {int(etiquetadas.sum())} filas evaluables, {int(dataset['etiqueta'].sum())} positivas "
         f"({100 * dataset.loc[etiquetadas, 'etiqueta'].mean():.1f} %)")

    paso("Validación temporal (rolling origin, contratos separados)...")
    predicciones = modeling.validar(dataset, cfg)
    por_corte = evaluation.metricas_por_corte(predicciones, cfg)
    resumen = evaluation.resumen_modelos(predicciones, por_corte, cfg)

    paso("Bootstrap por contrato y evidencia de la hipótesis...")
    comparaciones = {
        algoritmo: evaluation.bootstrap_diferencia(predicciones, cfg, algoritmo)
        for algoritmo in cfg["modelo"]["algoritmos_comparar"]
    }
    principal = cfg["modelo"]["algoritmo_principal"]
    evidencia = evaluation.evidencia_hipotesis(dataset, cfg)

    paso("Puntuando el corte actual y armando alertas...")
    actuales, contribuciones = modeling.puntuar_actual(dataset, cfg)
    alertas = actions.construir_alertas(actuales, contribuciones, cfg)
    corte_actual = actuales["fecha_corte"].max()
    historial = load_db.historial_semanal(datos, alertas["contrato_id"], corte_actual)

    del_corte = universo[universo["fecha_corte"] == corte_actual]
    reglas = cfg["reglas_negocio"]
    documentos = {
        "meta": {
            "origen_datos": origen,
            "generado": dt.datetime.now().isoformat(timespec="seconds"),
            "fecha_corte": corte_actual.date().isoformat(),
            "umbral_dias_atraso": reglas["umbral_dias_atraso"],
            "horizonte_semanas": reglas["horizonte_semanas"],
            "pct_top": reglas["pct_top"],
            "min_dias_validos": cfg["features"]["min_dias_validos_reciente"],
            "algoritmo_principal": principal,
            "features_pagos": features_activas(cfg, "pagos"),
            "features_gps": features_activas(cfg, "gps"),
            "leyenda_revision": cfg["acciones"]["leyenda_revision"],
            "segmentos": [{"id": s["id"], "nombre": s["nombre"]} for s in cfg["acciones"]["segmentos"]],
        },
        "universo_actual": {
            "evaluados": int(len(alertas)),
            "excluidos": {str(k): int(v) for k, v in del_corte.loc[~del_corte["elegible"], "exclusion"].value_counts().items()},
        },
        "calidad_datos": datos.informe,
        "comparacion": comparaciones[principal],
        "comparaciones": comparaciones,
        "evidencia": evidencia,
    }
    base = load_db.guardar(
        cfg,
        {"alertas": alertas, "historial": historial, "metricas_modelos": resumen, "metricas_cortes": por_corte},
        documentos,
    )
    if cfg["salidas"]["guardar_intermedios"]:
        carpeta = ruta(cfg["salidas"]["carpeta"])
        dataset.to_csv(carpeta / "features.csv", index=False)
        predicciones.to_csv(carpeta / "predicciones_validacion.csv", index=False)

    print(f"\nRESULTADOS ({'DATOS SINTÉTICOS: no son evidencia real' if origen == 'sintetico' else 'datos reales'})")
    print(f"Recall@{100 * reglas['pct_top']:.0f}% en {int(resumen['n_cortes'].max())} cortes, "
          f"{int(resumen['n_positivos'].max())} positivos evaluados (azar ≈ {100 * reglas['pct_top']:.0f}%)\n")
    print(f"{'Modelo':<16}{'Algoritmo':<12}{'Recall media':>13}{'± desv':>8}{'Global':>8}{'PR-AUC':>8}")
    for r in resumen.sort_values(["algoritmo", "recall_media"], ascending=[True, False]).itertuples():
        print(f"{NOMBRES[r.modelo]:<16}{r.algoritmo:<12}{100 * r.recall_media:>12.1f}%{100 * r.recall_std:>7.1f}"
              f"{100 * r.recall_global:>7.1f}%{r.pr_auc_global:>8.3f}")
    for algoritmo, c in comparaciones.items():
        marca = " (principal)" if algoritmo == principal else ""
        print(f"\nPagos+GPS vs solo pagos [{algoritmo}{marca}]: {c['diferencia_pp']:+.1f} pp, "
              f"IC {100 * c['nivel_confianza']:.0f}% [{c['ic_bajo_pp']:+.1f}, {c['ic_alto_pp']:+.1f}]\n  {c['texto']}")
    print(f"\nCorte actual {corte_actual.date()}: {len(alertas)} contratos evaluados, "
          f"{int(alertas['en_top'].sum())} alertas para revisión humana.")
    paso(f"Listo. Base de datos: {base}")


if __name__ == "__main__":
    main()
