"""Traduce el puntaje a 2-3 factores en lenguaje llano.

Un factor solo se muestra si (a) su VALOR es adverso según config.yaml y (b) idealmente empuja
el puntaje hacia arriba. Son asociaciones del modelo, no causas, y describen el uso del
vehículo y el historial del contrato, no la conducta personal de nadie.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

def _n(valor: float, singular: str, plural: str) -> str:
    return f"{valor:.0f} {singular if round(valor) == 1 else plural}"


# feature: (grupo, operador de "adverso", plantilla). Se muestra como máximo un factor por grupo.
PLANTILLAS = {
    "var_km_pct": ("km", "<=", lambda v, c: f"Los km semanales cayeron {abs(v):.0f} % frente a sus {c['base']} semanas anteriores"),
    "var_horas_mov_pct": ("km", "<=", lambda v, c: f"Las horas en movimiento cayeron {abs(v):.0f} % frente a sus {c['base']} semanas anteriores"),
    "var_dias_activos": ("dias", "<=", lambda v, c: f"El vehículo tuvo {abs(v):.1f} días activos menos por semana que su patrón habitual"),
    "cambio_zonas": ("zonas", ">=", lambda v, c: f"Cambio brusco de patrón: {100 * v:.0f} % de la actividad se redistribuyó entre zonas"),
    "pct_cobertura": ("senal", "<", lambda v, c: f"La cobertura de señal GPS fue de solo {100 * v:.0f} % en los últimos {c['rec']} días"),
    "dias_sin_senal": ("senal", ">=", lambda v, c: f"{v:.0f} de los últimos {c['rec']} días sin señal (no implica que el vehículo estuviera detenido)"),
    "dias_atraso_actual": ("atraso", ">=", lambda v, c: f"Tiene {_n(v, 'día', 'días')} de atraso al corte (todavía bajo el umbral de {c['umbral']})"),
    "max_atraso_ventana": ("atraso", ">=", lambda v, c: f"Llegó a {_n(v, 'día', 'días')} de atraso en las últimas {c['pagos']} semanas"),
    "semanas_con_atraso": ("historial", ">=", lambda v, c: f"Registró atraso en {v:.0f} de las últimas {c['pagos']} semanas"),
    "episodios_graves_previos": ("historial", ">=", lambda v, c: f"Tuvo {_n(v, 'episodio previo', 'episodios previos')} de {c['umbral']} o más días de atraso"),
    "racha_puntual": ("racha", "<=", lambda v, c: "No estaba al día en la última medición" if v == 0 else f"Lleva solo {_n(v, 'semana seguida', 'semanas seguidas')} al día"),
    "tendencia_atraso": ("tendencia", ">=", lambda v, c: f"El atraso promedio subió {v:.1f} días en las últimas {c['tendencia']} semanas"),
    "antiguedad_semanas": ("antiguedad", "<=", lambda v, c: f"Contrato reciente ({v:.0f} semanas)"),
}


def es_adverso(feature: str, valor, cfg: dict) -> bool:
    if feature not in PLANTILLAS or pd.isna(valor):
        return False
    umbral = cfg["explicacion"]["adverso"].get(feature)
    if umbral is None:
        return False
    op = PLANTILLAS[feature][1]
    return bool({"<=": valor <= umbral, ">=": valor >= umbral, "<": valor < umbral}[op])


def explicar(fila: pd.Series, contribuciones: pd.Series, cfg: dict, prioritarios=()) -> list[dict]:
    """Lista ordenada de factores [{feature, texto, sube_riesgo}] para un contrato."""
    contexto = {
        "base": cfg["features"]["linea_base_semanas"], "rec": cfg["features"]["ventana_reciente_dias"],
        "pagos": cfg["features"]["ventana_pagos_semanas"], "tendencia": cfg["features"]["semanas_tendencia"],
        "umbral": cfg["reglas_negocio"]["umbral_dias_atraso"],
    }
    maximo = cfg["explicacion"]["max_factores"]
    candidatas = set(contribuciones.index) | set(prioritarios)
    adversas = [f for f in candidatas if es_adverso(f, fila.get(f, np.nan), cfg)]
    peso = lambda f: float(contribuciones.get(f, 0.0))
    # Primero los factores que definen el segmento; luego los que más suben el puntaje.
    orden = sorted(adversas, key=lambda f: (f not in prioritarios, peso(f) <= 0, -peso(f), f))

    factores, grupos = [], set()
    for f in orden:
        grupo, _, plantilla = PLANTILLAS[f]
        if grupo in grupos:
            continue
        factores.append({"feature": f, "texto": plantilla(float(fila[f]), contexto), "sube_riesgo": peso(f) > 0})
        grupos.add(grupo)
        if len(factores) == maximo:
            break

    if len(factores) < 2 and peso("producto") > 0:
        factores.append(
            {"feature": "producto", "sube_riesgo": True,
             "texto": f"Contexto: contrato del producto {fila['producto']}, con puntaje base algo mayor"}
        )
    if not factores:
        factores.append(
            {"feature": "combinacion", "sube_riesgo": True,
             "texto": "Sin una señal individual marcada: el puntaje surge de la combinación de varios valores"}
        )
    return factores
