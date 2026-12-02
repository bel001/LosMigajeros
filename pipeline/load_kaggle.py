"""Importa salidas de Kaggle sin reentrenar ni inventar observaciones o métricas.

Los datos permanecen en SQLite local; nunca se exportan al directorio público.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import cargar_config, ruta
from pipeline import load_db
from pipeline.reto import leer_csv, probabilidades, ranking_contratos, validar_unicos, verificar_huellas

MODELOS = {"M1_pagos": "pagos", "M2_solo_gps": "gps", "M3_pagos_gps": "pagos_gps"}


def parse_model(nombre: str) -> tuple[str, str]:
    if nombre == "regla_simple":
        return "reglas", "reglas"
    partes = nombre.split("·")
    if len(partes) != 2 or partes[0] not in MODELOS:
        raise ValueError("Modelo desconocido en los resultados de Kaggle")
    # hgb es HistGradientBoosting, no LightGBM.
    return MODELOS[partes[0]], partes[1]


def _numero(valor):
    return float(valor) if pd.notna(valor) and np.isfinite(valor) else None


def cargar_data_kaggle(
    dir_kaggle: Path | None = None, cfg: dict | None = None
) -> tuple[dict[str, pd.DataFrame], dict]:
    cfg = cfg if cfg is not None else cargar_config()
    carpeta = Path(dir_kaggle) if dir_kaggle is not None else ruta(cfg["datos"]["carpeta_resultados"])
    requeridos = ["auditoria_final.json", "entrega.csv", "backtest.csv"]
    if any(not (carpeta / n).is_file() for n in requeridos):
        raise ValueError("Faltan auditoria_final.json, entrega.csv o backtest.csv en la carpeta de resultados")
    auditoria = json.loads((carpeta / "auditoria_final.json").read_text(encoding="utf-8-sig"))
    verificar_huellas(carpeta, auditoria, ["entrega.csv", "backtest.csv", "bandeja_cobranzas.csv", "sorpresas.csv"])
    entrega = leer_csv(carpeta / "entrega.csv")
    validar_unicos(entrega, ["codigo_cliente"])
    if len(entrega) != cfg["reto"]["entregable_1"]["filas"]:
        raise ValueError("El número de contratos no coincide con el Entregable 1")
    entrega["probabilidad"] = probabilidades(entrega)
    corte = cfg["reto"]["entregable_1"]["fecha_corte"]
    if "fecha_corte" not in entrega or not entrega["fecha_corte"].eq(corte).all():
        raise ValueError("Los resultados no corresponden al corte del Entregable 1")
    regla_exportada = auditoria.get("regla_activa", {})
    if regla_exportada.get("corte_final", corte) != corte:
        raise ValueError("El corte de la auditoría difiere del de las predicciones")
    principal_modelo, principal_algo = parse_model(auditoria["modelo"])
    k = min(len(entrega), cfg["reto"]["entregable_1"]["top_k"])
    ordenada = ranking_contratos(entrega, len(entrega)).reset_index(drop=True)
    explicaciones = {}
    for nombre in ["bandeja_cobranzas.csv", "sorpresas.csv"]:
        if (carpeta / nombre).is_file():
            tabla = leer_csv(carpeta / nombre)
            validar_unicos(tabla, ["id_contrato"])
            for fila in tabla.to_dict("records"):
                if fila["id_contrato"] in explicaciones:
                    raise ValueError("Un contrato está repetido en bandeja y sorpresas")
                explicaciones[fila["id_contrato"]] = fila
    alertas = []
    for i, row in ordenada.iterrows():
        fuente = explicaciones.get(row["codigo_cliente"], {})
        textos = [fuente.get(c, "") for c in ["motivo_principal", "otros_motivos", "senal_principal", "otras_senales"]]
        textos = [v for v in textos if v]
        es_top = i < k
        segmento = "oficial" if es_top else ("preventiva" if fuente else "seguimiento")
        alertas.append({
            "contrato_id": row["codigo_cliente"], "fecha_corte": corte, "posicion": i + 1,
            "puntaje": row["probabilidad"],
            "nivel_riesgo": "alto" if es_top else ("medio" if i < 2 * k else "bajo"),
            "en_top": int(es_top), "segmento": segmento,
            "segmento_nombre": {"oficial": "Top oficial por contrato", "preventiva": "Preventiva fuera del top", "seguimiento": "Seguimiento"}[segmento],
            "motivo": " · ".join(textos) or "Sin explicación exportada por el modelo",
            "factores": json.dumps([{"feature": "explicacion_exportada", "texto": t} for t in textos], ensure_ascii=False),
            "accion": fuente.get("accion") or "Revisar el historial disponible antes de decidir una gestión.",
            "prioridad": "P1" if es_top else "P2", "requiere_revision": 1,
            "producto": "No informado", "pct_cobertura": None, "dias_sin_senal": None,
            "lat": None, "lon": None,
        })
    backtest = pd.read_csv(carpeta / "backtest.csv")
    necesarios = {"modelo", "corte", "recall_top20", "pr_auc", "moras"}
    if not necesarios.issubset(backtest):
        raise ValueError("El backtest no tiene las columnas requeridas")
    cortes, modelos = [], []
    for nombre, grupo in backtest.groupby("modelo", sort=False):
        modelo, algoritmo = parse_model(nombre)
        positivos = int(grupo["moras"].sum())
        aciertos = float(grupo["aciertos"].sum()) if "aciertos" in grupo else float((grupo["recall_top20"] * grupo["moras"]).sum())
        total = int(grupo["contratos"].sum()) if "contratos" in grupo else None
        modelos.append({
            "modelo": modelo, "algoritmo": algoritmo,
            "recall_media": _numero(grupo["recall_top20"].mean()),
            "recall_std": _numero(grupo["recall_top20"].std()),
            "recall_global": aciertos / positivos if positivos else None,
            "pr_auc_media": _numero(grupo["pr_auc"].mean()),
            "pr_auc_global": None,
            "n_cortes": int(grupo["corte"].nunique()), "n_positivos": positivos,
            "tasa_base": positivos / total if total else None,
            "principal": int((modelo, algoritmo) == (principal_modelo, principal_algo)),
        })
        for r in grupo.to_dict("records"):
            cortes.append({"modelo": modelo, "algoritmo": algoritmo, "fecha_corte": r["corte"],
                           "n": r.get("contratos"), "positivos": r["moras"],
                           "recall": _numero(r["recall_top20"]), "pr_auc": _numero(r["pr_auc"])})
    comparacion = {"algoritmo": principal_algo, "modelo_a": "pagos_gps", "modelo_b": "pagos",
                   "cortes": int(backtest["corte"].nunique()), "texto": "No se exportó un intervalo de comparación verificable.",
                   "diferencia_pp": None, "ic_bajo_pp": None, "ic_alto_pp": None,
                   "veredicto": "no_disponible"}
    delta = auditoria.get("signal_delta", {})
    intervalo = delta.get("IC95_bootstrap_contratos")
    if intervalo is not None and len(intervalo) == 2 and "delta_recall" in delta:
        bajo, alto = (100 * float(v) for v in intervalo)
        veredicto = "a_favor" if bajo > 0 else ("en_contra" if alto < 0 else "insuficiente")
        textos = {"a_favor": "El intervalo exportado favorece agregar GPS en el backtest histórico.",
                  "en_contra": "El intervalo exportado favorece usar solo pagos en el backtest histórico.",
                  "insuficiente": "El intervalo exportado incluye cero: no demuestra una mejora del GPS frente a solo pagos."}
        comparacion.update(diferencia_pp=100 * float(delta["delta_recall"]), ic_bajo_pp=bajo,
                           ic_alto_pp=alto, veredicto=veredicto, texto=textos[veredicto])
    gps_origen = auditoria.get("gps_origen", "no informado")
    documentos = {
        "meta": {"origen_datos": "real", "generado": dt.datetime.now(dt.timezone.utc).isoformat(),
                 "fecha_corte": corte, "unidad_evaluacion": "contrato", "entregable": 1,
                 "definicion": "Entregable 1: un contrato es evento si alguna de sus dos cuotas del 2 al 15/11 se paga con 7+ días de atraso o sigue impaga al 30/11. Incluye los contratos de la plantilla con mora previa. Datos hasta el 1/11.",
                 "umbral_dias_atraso": cfg["reto"]["umbral_dias_atraso"], "horizonte_semanas": 2,
                 "pct_top": cfg["reto"]["fraccion_top"], "top_k": k, "min_dias_validos": 3,
                 "algoritmo_principal": principal_algo, "features_pagos": [], "features_gps": [],
                 "leyenda_revision": cfg["acciones"]["leyenda_revision"],
                 "segmentos": [{"id": s, "nombre": n} for s, n in [("oficial", "Top oficial"), ("preventiva", "Preventivas"), ("seguimiento", "Seguimiento")]],
                 "gps_origen": gps_origen, "historial_observado": False,
                 "alcance_metricas": "backtest histórico por contrato; no es la evaluación oficial de las 702 cuotas"},
        "universo_actual": {"evaluados": len(entrega), "excluidos": {}, "alertas_oficiales": k},
        "comparacion": comparacion, "comparaciones": {principal_algo: comparacion},
        "evidencia": [],
        "calidad_datos": {"contratos": len(entrega), "cortes_backtest": int(backtest["corte"].nunique()),
                          "auditoria_version": auditoria.get("version"), "gps_origen": gps_origen,
                          "historial": "No importado: no se reconstruye a partir de probabilidades o textos",
                          "advertencias": ["Verificar trazabilidad temporal del GPS: " + gps_origen,
                                            "Las pruebas declaradas en la auditoría no sustituyen la certificación de los datos"]},
        "fuentes_resultados": {n: hashlib.sha256((carpeta / n).read_bytes()).hexdigest() for n in requeridos},
    }
    informe = ruta(cfg["salidas"]["carpeta"]) / "entregas" / "validacion.json"
    if informe.is_file():
        documentos["entregas"] = json.loads(informe.read_text(encoding="utf-8"))
    return {"alertas": pd.DataFrame(alertas),
            "historial": pd.DataFrame(columns=["contrato_id", "semana", "dias_atraso", "km_dia", "dias_con_datos", "dias_sin_senal"]),
            "metricas_modelos": pd.DataFrame(modelos), "metricas_cortes": pd.DataFrame(cortes)}, documentos


def guardar_datos_kaggle(cfg: dict, dir_kaggle: Path | None = None) -> str:
    tablas, documentos = cargar_data_kaggle(dir_kaggle, cfg)
    return load_db.guardar(cfg, tablas, documentos)
