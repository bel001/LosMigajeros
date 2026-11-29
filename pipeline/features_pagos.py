"""Features del historial de pagos del CONTRATO, desde `estados_semanales` ya cortados."""
from __future__ import annotations

import numpy as np
import pandas as pd

from pipeline.cutoff import DatosCortados, exigir_corte

COLUMNAS = [
    "dias_atraso_actual", "semanas_con_atraso", "racha_puntual", "tendencia_atraso",
    "antiguedad_semanas", "producto", "max_atraso_ventana", "episodios_graves_previos",
]


def _racha_final(al_dia: np.ndarray) -> int:
    """Semanas consecutivas al día, contando desde la más reciente hacia atrás."""
    incumple = np.flatnonzero(~al_dia[::-1])
    return int(incumple[0]) if incumple.size else int(al_dia.size)


def calcular(vista: DatosCortados, cfg: dict) -> pd.DataFrame:
    """Devuelve una fila por contrato (índice contrato_id) con todas las features de pagos."""
    exigir_corte(vista)
    f, reglas = cfg["features"], cfg["reglas_negocio"]
    ventana = pd.Timedelta(weeks=f["ventana_pagos_semanas"])
    k = f["semanas_tendencia"]
    umbral, tolerancia = reglas["umbral_dias_atraso"], reglas["tolerancia_dias_puntual"]

    historiales = {c: g for c, g in vista.estados.sort_values("fecha_medicion").groupby("contrato_id")}
    filas = []
    for contrato in vista.contratos.itertuples():
        limite = vista.limites[contrato.contrato_id]
        fila = {
            "contrato_id": contrato.contrato_id,
            "producto": str(contrato.producto),
            "antiguedad_semanas": (limite - contrato.fecha_inicio).days // 7,
        }
        historial = historiales.get(contrato.contrato_id)
        if historial is not None:
            dias = historial["dias_atraso"].to_numpy(dtype=float)
            recientes = dias[(historial["fecha_medicion"] >= limite - ventana).to_numpy()]
            grave = dias >= umbral
            fila.update(
                dias_atraso_actual=dias[-1],
                semanas_con_atraso=float((recientes > tolerancia).sum()),
                max_atraso_ventana=float(recientes.max()) if recientes.size else np.nan,
                racha_puntual=float(min(_racha_final(dias <= tolerancia), f["tope_racha_puntual"])),
                tendencia_atraso=float(dias[-k:].mean() - dias[-2 * k:-k].mean()) if dias.size >= 2 * k else np.nan,
                episodios_graves_previos=float((grave & ~np.r_[False, grave[:-1]]).sum()),
            )
        filas.append(fila)
    return pd.DataFrame(filas, columns=["contrato_id", *COLUMNAS]).set_index("contrato_id")
