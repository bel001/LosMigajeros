"""Features de uso del VEHÍCULO a partir del GPS. Solo reciben datos ya cortados.

Convenciones:
  * "reciente" = los últimos `ventana_reciente_dias`; "base" = las `linea_base_semanas` anteriores.
  * Km y horas se promedian solo sobre días VÁLIDOS (con cobertura suficiente): un día sin señal
    no cuenta como 0 km. Si faltan días válidos, la feature queda NaN y la falta de señal se
    informa aparte con `pct_cobertura` y `dias_sin_senal`.
  * La zona solo se usa para medir CAMBIO o diversidad del patrón; ningún código de zona sale de aquí.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from pipeline.cutoff import DatosCortados, exigir_corte

COLUMNAS = [
    "var_km_pct", "var_horas_mov_pct", "var_dias_activos", "cambio_zonas", "pct_cobertura",
    "dias_sin_senal", "km_dia_reciente", "horas_mov_dia_reciente", "pct_dias_activos",
    "diversidad_zonas", "pct_uso_nocturno", "var_uso_nocturno", "pct_uso_finde",
]


def _etiquetar_ventana(tabla: pd.DataFrame, limites: pd.Series, rec: int, base: int) -> pd.DataFrame:
    atras = (tabla["contrato_id"].map(limites) - tabla["fecha"]).dt.days  # 1 = el día anterior al límite
    ventana = np.select([atras <= rec, atras <= rec + base], ["rec", "base"], default="fuera")
    return tabla.assign(ventana=ventana).query("ventana != 'fuera'")


def _variacion_pct(reciente: pd.Series, base: pd.Series, minimo_base: float) -> pd.Series:
    variacion = (reciente - base) / base.where(base >= minimo_base) * 100.0
    return variacion.clip(-100, 200)


def calcular(vista: DatosCortados, cfg: dict) -> pd.DataFrame:
    """Devuelve una fila por contrato (índice contrato_id) con todas las features GPS."""
    exigir_corte(vista)
    f = cfg["features"]
    rec, base = f["ventana_reciente_dias"], f["linea_base_semanas"] * 7
    ids = pd.Index(vista.contratos["contrato_id"], name="contrato_id")
    salida = pd.DataFrame(index=ids, columns=COLUMNAS, dtype=float)
    if not len(ids):
        return salida

    diario = _etiquetar_ventana(vista.diario, vista.limites, rec, base)
    diario = diario.assign(
        km_finde=diario["km"].where(diario["fecha"].dt.day_of_week.isin(cfg["limpieza"]["dias_fin_de_semana"]), 0.0),
        activo_num=diario["activo"].astype(float),
    )

    # ---- Cobertura y silencios (sobre los días ESPERADOS, haya o no filas) ----
    inicio = vista.contratos.set_index("contrato_id")["fecha_inicio"].clip(lower=vista.inicio_gps)
    esperados = (vista.limites.reindex(ids) - inicio.reindex(ids)).dt.days.clip(0, rec).astype(float)
    esperados = esperados.where(esperados > 0)
    reciente = diario[diario["ventana"] == "rec"]
    cobertura = reciente.groupby("contrato_id")["cobertura"].sum().reindex(ids, fill_value=0.0)
    con_senal = reciente[~reciente["sin_senal"]].groupby("contrato_id").size().reindex(ids, fill_value=0)
    salida["pct_cobertura"] = (cobertura / esperados).clip(0, 1)
    salida["dias_sin_senal"] = (esperados - con_senal).clip(lower=0)

    # ---- Uso en días válidos ----
    validos = diario[diario["dia_valido"]]
    agregados = validos.groupby(["contrato_id", "ventana"]).agg(
        dias=("fecha", "size"), km=("km", "mean"), horas=("horas_mov", "mean"),
        activos=("activo_num", "mean"), horas_total=("horas_mov", "sum"),
        noche_total=("horas_noche", "sum"), km_total=("km", "sum"), km_finde=("km_finde", "sum"),
    )
    minimos = {"rec": f["min_dias_validos_reciente"], "base": f["min_dias_validos_base"]}
    por_ventana = {}
    for nombre, minimo in minimos.items():
        if nombre in agregados.index.get_level_values("ventana"):
            tabla = agregados.xs(nombre, level="ventana").reindex(ids)
        else:
            tabla = pd.DataFrame(index=ids, columns=agregados.columns, dtype=float)
        tabla = tabla.astype(float)
        por_ventana[nombre] = tabla.where(tabla["dias"] >= minimo)
    r, b = por_ventana["rec"], por_ventana["base"]

    salida["km_dia_reciente"] = r["km"]
    salida["horas_mov_dia_reciente"] = r["horas"]
    salida["pct_dias_activos"] = r["activos"] * 100
    salida["var_km_pct"] = _variacion_pct(r["km"], b["km"], f["min_km_dia_base"])
    salida["var_horas_mov_pct"] = _variacion_pct(r["horas"], b["horas"], 0.25)
    salida["var_dias_activos"] = (r["activos"] - b["activos"]) * 7  # días por semana
    noche_r = r["noche_total"] / r["horas_total"].where(r["horas_total"] > 0) * 100
    noche_b = b["noche_total"] / b["horas_total"].where(b["horas_total"] > 0) * 100
    salida["pct_uso_nocturno"] = noche_r
    salida["var_uso_nocturno"] = noche_r - noche_b
    salida["pct_uso_finde"] = r["km_finde"] / r["km_total"].where(r["km_total"] > 0) * 100

    # ---- Cambio y diversidad de zonas ----
    zonas = _etiquetar_ventana(vista.zonas, vista.limites, rec, base)
    if not zonas.empty:
        tabla = zonas.pivot_table(
            index=["contrato_id", "zona"], columns="ventana", values="reportes", aggfunc="sum", fill_value=0
        ).reindex(columns=["rec", "base"], fill_value=0)
        totales = tabla.groupby(level="contrato_id").sum()
        proporciones = tabla / totales.reindex(tabla.index.get_level_values("contrato_id")).values
        # Distancia de variación total: fracción de la actividad que cambió de distribución (0 a 1).
        cambio = 0.5 * (proporciones["rec"] - proporciones["base"]).abs().groupby(level="contrato_id").sum(min_count=1)
        suficiente = (totales >= f["min_reportes_zona"]).all(axis=1)
        salida["cambio_zonas"] = cambio.where(suficiente).reindex(ids)
        p = proporciones["rec"].where(proporciones["rec"] > 0)
        entropia = -(p * np.log(p)).groupby(level="contrato_id").sum()
        diversidad = np.exp(entropia).where(totales["rec"] >= f["min_reportes_zona"])
        salida["diversidad_zonas"] = diversidad.reindex(ids)
    return salida
