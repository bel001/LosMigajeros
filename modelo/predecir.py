"""Proceso por lotes del modelo:

    python -m modelo.predecir --excel <ruta> --gps <tabla_semanal.csv | carpeta gps_raw>
                              --plantilla <plantilla_predicciones.csv> --salida datos_locales/salidas/<id_regla>/

Sin argumentos usa los archivos de datos_locales/. La carpeta de salida queda lista para
`python -m app.importar --desde <carpeta>`. No imprime códigos ni datos de clientes y no descarga nada salvo que se
pida con --descargar (ver docs/API_MODELO.md).
"""
from __future__ import annotations

import argparse
import sys
import time
import traceback
import warnings
from pathlib import Path

import pandas as pd
from sklearn.inspection import permutation_importance

from app import cargar_config, carpeta_local, entrega, excel as libro, reglas
from app.esquema import ErrorDeDatos
from modelo.pulse import datos as modulo_datos
from modelo.pulse import entrenar as ml
from modelo.pulse import gps as modulo_gps
from modelo.pulse import pruebas_fuga, rescate, salidas, validacion
from modelo.pulse.etiqueta import etiqueta, etiqueta_en
from modelo.pulse.reglas import leer as leer_regla
from modelo.pulse.variables import Fuentes, features_deriva, filas

RAPIDO = {"algoritmos": ["logistica"], "repeticiones_bootstrap": 50}
AVISO_REGLA_SIMPLE = ("⚠️ ATENCIÓN: la regla simple iguala o supera al modelo en la validación. Revisa la regla antes "
                      "de enviar la entrega.")


def _preparar(cfg: dict, rapido: bool) -> tuple[dict, list[str], list[str]]:
    cfg = {**cfg, "modelo": {**cfg["modelo"], **(RAPIDO if rapido else {})}}
    algoritmos, faltan = ml.disponibles(cfg["modelo"]["algoritmos"])
    elegido = cfg["modelo"]["elegido"].split("·")[1]
    if elegido not in algoritmos:
        algoritmos.insert(0, elegido)
    avisos = [f"{a} no está instalado: se omite de la comparación (no decide la entrega)." for a in faltan]
    regla = leer_regla(cfg)
    if regla.limite_recorta:
        avisos.append("Algunas cuotas de la ventana llegan a la fecha límite antes de cumplir el umbral: si siguen "
                      "impagas ese día cuentan como evento.")
    if regla.ponderacion:
        avisos.append(f"El recall se pondera por {regla.ponderacion}; las probabilidades siguen siendo del evento.")
    return cfg, algoritmos, avisos


def ejecutar(cfg: dict, *, excel: Path, gps: Path | None = None, plantilla: Path | None = None, salida: Path,
             rapido: bool = False, descargar: bool = False, avisar=lambda texto: None) -> dict:
    """Entrena, valida y escribe las salidas. Si una verificación crítica falla no se escribe nada."""
    inicio = time.perf_counter()
    cfg, algoritmos, avisos = _preparar(cfg, rapido)
    regla = leer_regla(cfg)
    ficticio = (Path(excel).parent / salidas.DEMO).exists()
    salida = Path(salida)

    avisar("Leyendo el Excel de cuotas y pagos…")
    df = modulo_datos.leer_excel(excel)
    if descargar:
        if gps is None:
            raise ErrorDeDatos("GPS: indica con --gps la carpeta donde guardar la descarga.")
        modulo_gps.descargar(df, cfg, gps, avisar)
    avisar("Preparando el GPS semanal…")
    tabla_gps, origen = modulo_gps.cargar(gps, cfg, destino=salida)
    if origen == "sin_gps":
        avisos.append("Sin GPS: el modelo usa solo pagos.")
    elif origen == "cache_legacy_no_certificada":
        avisos.append("GPS desde una tabla ya procesada (no certificada): se excluyen las horas históricas.")
    fuentes = Fuentes(df, tabla_gps, origen, regla)
    df["y"] = etiqueta(df, regla)

    avisar("Validación temporal…")
    datos, cortes = validacion.tabla_de_entrenamiento(fuentes)
    entrenamiento = validacion.Entrenamiento(fuentes, datos)
    cortes_val = validacion.cortes_de_validacion(entrenamiento, cortes)
    if len(cortes_val) < regla.cortes_validacion:
        avisos.append(f"Solo {len(cortes_val)} de los {regla.cortes_validacion} cortes de validación tienen datos "
                      "suficientes con esta regla: el recall de validación es menos fiable.")
    v = validacion.validar(entrenamiento, cortes_val, algoritmos)
    oof = validacion.predicciones_fuera_de_muestra(v, fuentes)
    incertidumbre = validacion.incertidumbre_gps(oof, regla) if fuentes.feats_gps else None

    algoritmo = cfg["modelo"]["elegido"].split("·")[1]
    conjunto = cfg["modelo"]["elegido"].split("·")[0] if fuentes.feats_gps else "M1_pagos"
    elegido = f"{conjunto}·{algoritmo}"
    media = v.resumen.recall_top20
    simple_gana = bool(media["regla_simple"] >= media[elegido])     # se avisa, pero no se bloquea
    ajustes, juntos = validacion.ajuste_de_probabilidades(v, regla, conjunto, algoritmo)

    avisar("Modelo final y entrega…")
    feats = validacion.conjuntos(fuentes)[conjunto]
    final = entrenamiento.en(regla.limite_informacion)
    modelo = ml.entrenar(algoritmo, final, feats, regla)
    test = filas(fuentes, df, regla.limite_informacion, con_y=False)
    test = test[test.elegible].copy()
    if test.empty:
        raise ErrorDeDatos("Ningún contrato tiene cuotas elegibles en la ventana de la regla.")
    test["p"] = ml.predecir(modelo, test)
    contratos = ml.a_contrato(test, regla)
    contratos["p"] = regla.ajustar(contratos.p)
    prediccion = contratos.set_index("cli").p
    elegibles = set(test.cli)
    contenido, riesgo = salidas.entrega(prediccion, regla, plantilla)
    k = regla.k(len(riesgo))

    avisar("Alertas, evidencia y revisiones…")
    ultimo = entrenamiento.en(cortes_val[-1])
    evaluado = datos[(datos.corte == cortes_val[-1]) & datos.elegible]
    para_importancia = ml.entrenar(algoritmo, ultimo, feats, regla)
    importancia = pd.Series(permutation_importance(
        para_importancia, evaluado[para_importancia.feats_], evaluado.y.astype(int), scoring="average_precision",
        n_repeats=10, random_state=0).importances_mean, index=para_importancia.feats_).sort_values(ascending=False)
    calibracion = validacion.calibracion(v, regla, conjunto, algoritmo)
    escenario, proxima, pasos = rescate.escenarios(fuentes, final, modelo, test)
    alertas = rescate.bandeja(fuentes, riesgo, escenario, proxima, pasos)
    historicos = validacion.preventivos_historicos(v, fuentes, datos, conjunto, algoritmo, cortes)
    preventivos = rescate.preventivos(fuentes, test, features_deriva(df, regla.limite_informacion), riesgo, alertas)
    alertas = rescate.primero_la_caida(alertas, validacion.caida_sostenida(fuentes), regla)
    por_antiguedad, por_noche = validacion.equidad(v, fuentes, datos, conjunto, algoritmo)
    fuga = pruebas_fuga.ejecutar(entrenamiento, cortes_val) if cfg["modelo"]["pruebas_fuga"] else {}

    esperadas = cfg["reglas"]["contratos_esperados"]
    verificaciones = {
        "entrega.csv = un contrato por fila, todos con cuotas en la ventana":
            riesgo.index.is_unique and set(riesgo.index) == elegibles and (esperadas is None or len(riesgo) == esperadas),
        "probabilidades entre 0 y 1": riesgo.between(0, 1).all() and riesgo.notna().all(),
        "etiqueta final coincide con diccionario":
            etiqueta_en(df, regla.limite_informacion, regla).equals(etiqueta(df, regla)),
        "pruebas de inyección ejecutadas": bool(fuga) and all(all(x) for x in fuga.values()),
        "entrenamiento solo con etiquetas observables": datos.y.notna().all(),
        "entrega con el formato exacto de la plantilla oficial": plantilla is not None,
        f"alertas oficiales (top {regla.porcentaje_alertas} %) y preventivas separadas":
            alertas.tipo_alerta.str.startswith("Oficial").all()
            and preventivos.tipo_alerta.str.startswith("Preventiva").all(),
        f"bandeja = top {regla.porcentaje_alertas} %": len(alertas) == k,
        "sorpresas.csv sin repetir contratos de la bandeja": not set(preventivos.id_contrato) & set(alertas.id_contrato),
        "bandeja coincide con ranking": set(alertas.id_contrato) == set(riesgo.nlargest(k).index),
    }
    falladas = [n for n, ok in verificaciones.items() if not ok and "plantilla" not in n]
    if falladas:
        detalle = "; ".join(falladas)
        if esperadas is not None and len(riesgo) != esperadas:
            detalle += f" (hay {len(riesgo)} contratos elegibles y la regla espera {esperadas})"
        raise ErrorDeDatos(f"Falló una verificación; no se escribió ninguna salida: {detalle}.")

    salida.mkdir(parents=True, exist_ok=True)
    escribir = salidas.escribir_csv
    escribir(v.tabla, salida / "backtest.csv")
    escribir(oof, salida / "oof_validacion.csv")
    if incertidumbre:
        escribir(pd.Series({k_: str(x) for k_, x in incertidumbre.items()}).to_frame("valor"),
                 salida / "incertidumbre_gps.csv", indice=True)
    escribir(ajustes, salida / "ajuste_probabilidades.csv", indice=True)
    escribir(test[["cli", "n_cuota", "vence", "p"]], salida / "prediccion_por_cuota.csv")
    escribir(importancia.to_frame(0), salida / "importancia.csv", indice=True)
    escribir(calibracion, salida / "calibracion.csv", indice=True)
    escribir(alertas, salida / "bandeja_cobranzas.csv")
    escribir(historicos, salida / "backtest_sorpresas.csv")
    escribir(preventivos, salida / "sorpresas.csv")
    escribir(por_antiguedad, salida / "equidad.csv", indice=True)
    if por_noche is not None:
        escribir(por_noche, salida / "equidad_noche.csv", indice=True)
    if fuga:
        escribir(pruebas_fuga.tabla(fuga), salida / "pruebas_fuga.csv")
    if ficticio:
        salidas.copiar_datos_ficticios(salida, excel, tabla_gps)
    (salida / "entrega.csv").write_bytes(contenido)
    releida = {f["codigo_cliente"]: float(f["probabilidad"]) for f in entrega.leer_entrega(salida / "entrega.csv")}
    if releida != {c: float(p) for c, p in riesgo.items()}:
        (salida / "entrega.csv").unlink()
        raise ErrorDeDatos("Al releer entrega.csv no coincide con lo calculado; no se conservó.")
    recall = ml.recall_top(juntos, regla)
    salidas.escribir_auditoria(salida, regla, origen, plantilla is not None, verificaciones, elegido, recall)

    r = cfg["reglas"]
    return {
        "regla": {c: r[c] for c in ("id", "descripcion", "fecha_corte", "umbral_evento_dias", "horizonte_dias",
                                    "fraccion_alertas")},
        "textos_regla": reglas.textos(cfg),
        "ficticio": ficticio, "modelo": elegido, "gps_origen": origen, "rapido": rapido,
        "cortes_validacion": [t.date().isoformat() for t in cortes_val],
        "recall_validacion": float(recall), "recall_medio_modelo": float(media[elegido]),
        "recall_medio_regla_simple": float(media["regla_simple"]),
        "tasa_eventos": float(juntos.y.mean()), "regla_simple_gana": simple_gana,
        "filas": int(len(riesgo)), "alertas": int(len(alertas)), "preventivos": int(len(preventivos)),
        "pruebas_fuga": {"todas_pasan": all(all(x) for x in fuga.values()) if fuga else False,
                         "aprobadas": sum(all(x) for x in fuga.values()), "total": len(fuga)},
        "plantilla_usada": plantilla is not None, "avisos": avisos,
        "archivos": {c: Path(r_).name if r_ else None
                     for c, r_ in (("excel", excel), ("gps", gps), ("plantilla", plantilla))},
        "salida": str(salida), "entrega": str(salida / "entrega.csv"),
        "segundos": round(time.perf_counter() - inicio, 1),
    }


def texto_resumen(r: dict) -> str:
    regla, fuga = r["regla"], r["pruebas_fuga"]
    lineas = [
        *(["DATOS FICTICIOS."] if r["ficticio"] else []),
        f"Regla activa: {regla['id']} · corte {regla['fecha_corte']} · horizonte {regla['horizonte_dias']} días · "
        f"alertas {r['textos_regla']['porcentaje_alertas']}",
        f"Evento: {r['textos_regla']['evento']} · elegibles: {r['textos_regla']['filtro']}",
        f"Modelo: {r['modelo']} · GPS: {r['gps_origen']}",
        f"Recall de validación ({len(r['cortes_validacion'])} cortes): {r['recall_validacion']:.3f} · "
        f"promedio por corte {r['recall_medio_modelo']:.3f} frente a {r['recall_medio_regla_simple']:.3f} "
        "de la regla simple",
        *([AVISO_REGLA_SIMPLE] if r["regla_simple_gana"] else []),
        f"Archivos: Excel {r['archivos']['excel']} · GPS {r['archivos']['gps'] or 'ninguno'} · "
        f"plantilla: {r['archivos']['plantilla'] or 'ninguna'}",
        f"Filas en la entrega: {r['filas']} · plantilla: {'respetada' if r['plantilla_usada'] else 'no usada'}",
        f"Alertas: {r['alertas']} oficiales · {r['preventivos']} preventivas",
        f"Pruebas de fuga: {fuga['aprobadas']}/{fuga['total']} aprobadas",
        *[f"Aviso: {a}" for a in r["avisos"]],
        f"Salida: {r['salida']}",
        f"Siguiente: python -m app.importar --desde \"{r['salida']}\" --sin-valores",
        f"Tiempo total: {r['segundos']} s",
        *(["", AVISO_REGLA_SIMPLE] if r["regla_simple_gana"] else []),
    ]
    return "\n".join(lineas)


def entradas_locales(cfg: dict, necesarias: set | None = None) -> dict:
    """Los archivos que se usan si no se indica otro: los de datos_locales/.

    Si hay más de un candidato (p. ej. el Excel viejo y el nuevo) se detiene y los nombra: no adivina.
    """
    necesarias = {"excel", "gps", "plantilla"} if necesarias is None else necesarias
    local = carpeta_local(cfg)
    rutas = dict.fromkeys(("excel", "gps", "plantilla"))
    if not local.is_dir():
        return rutas
    if "excel" in necesarias:
        rutas["excel"] = libro.buscar_excel(local)
    gps = local / "gps" / "gps_semanal_cache.csv"
    if "gps" in necesarias and gps.is_file():
        rutas["gps"] = gps
    if "plantilla" in necesarias:
        candidatas = entrega.plantillas(local)
        if len(candidatas) > 1:
            nombres = ", ".join(p.name for p in candidatas)
            raise ErrorDeDatos(f"Hay varias plantillas en {local.name}/: {nombres}. Indica cuál con --plantilla, usa "
                               "--sin-plantilla o deja solo una.")
        rutas["plantilla"] = candidatas[0] if candidatas else None
    return rutas


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--excel", type=Path, help="Excel de cuotas y pagos (por defecto, el de datos_locales/)")
    parser.add_argument("--gps", type=Path, help="tabla semanal .csv o carpeta con los JSON del GPS")
    parser.add_argument("--plantilla", type=Path, help="plantilla oficial de predicciones")
    parser.add_argument("--sin-plantilla", action="store_true", help="no usar plantilla (p. ej. si cambia la regla)")
    parser.add_argument("--config", type=Path, help="otro config.yaml")
    parser.add_argument("--regla", type=Path, help="preset de reglas/ que se aplica sobre config.yaml")
    parser.add_argument("--salida", type=Path, help="carpeta de salida (por defecto datos_locales/salidas/<regla>/)")
    parser.add_argument("--descargar", action="store_true", help="descargar antes el GPS que falte (--gps: carpeta)")
    parser.add_argument("--rapido", action="store_true",
                        help="compara solo la logística y usa menos remuestreos (la entrega no cambia)")
    args = parser.parse_args(argumentos)
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    warnings.filterwarnings("ignore")
    try:
        cfg = cargar_config(args.config)
        if args.regla:
            cfg = reglas.con_preset(cfg, args.regla)
        reglas.validar(cfg)
        # Los valores por defecto solo se usan sin --excel: así nunca se mezclan datos reales con otros.
        propias = {}
        if args.excel is None:      # solo se buscan los que no se indicaron
            indicadas = {"gps": args.gps, "plantilla": args.plantilla or args.sin_plantilla}
            propias = entradas_locales(cfg, {"excel", *(c for c, v in indicadas.items() if not v)})
        excel = args.excel or propias.get("excel")
        if excel is None:
            raise ErrorDeDatos("No encontré el Excel en datos_locales/. Indícalo con --excel.")
        gps = args.gps or propias.get("gps")
        if args.descargar and args.gps is None:
            gps = carpeta_local(cfg) / "gps_raw"
        plantilla = None if args.sin_plantilla else args.plantilla or propias.get("plantilla")
        salida = args.salida or carpeta_local(cfg) / "salidas" / cfg["reglas"]["id"]
        resumen = ejecutar(cfg, excel=excel, gps=gps, plantilla=plantilla, salida=salida, rapido=args.rapido,
                           descargar=args.descargar, avisar=lambda t: print(t, flush=True))
    except (ErrorDeDatos, reglas.ReglasInvalidas, OSError) as error:
        print(f"\nNo se generó la entrega.\n{error}", file=sys.stderr)
        return 1
    except Exception as error:  # sin el mensaje: podría citar datos
        donde = traceback.extract_tb(error.__traceback__)[-1]
        print(f"\nNo se generó la entrega. Error inesperado {type(error).__name__} en "
              f"{Path(donde.filename).name}:{donde.lineno}", file=sys.stderr)
        return 1
    print("\n" + texto_resumen(resumen))
    return 0


if __name__ == "__main__":
    sys.exit(main())
