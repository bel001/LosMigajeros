"""Segmenta el top de riesgo y sugiere una GESTIÓN de cobranza, siempre con revisión humana.

Nunca hay acciones automáticas sobre el vehículo ni sanciones.
"""
from __future__ import annotations

import math

import pandas as pd

from pipeline.explain import explicar
from pipeline.modeling import OPERADORES


def _condicion(c: dict, fila: pd.Series) -> bool:
    valor = fila.get(c["feature"])
    return bool(pd.notna(valor) and OPERADORES[c["op"]](valor, c["valor"]))


def segmentar(fila: pd.Series, cfg: dict) -> dict:
    """Primer segmento (en el orden de config.yaml) cuyas condiciones se cumplan."""
    for segmento in cfg["acciones"]["segmentos"]:
        cuando = segmento.get("cuando") or {}
        if "cualquiera" in cuando and not any(_condicion(c, fila) for c in cuando["cualquiera"]):
            continue
        if "todas" in cuando and not all(_condicion(c, fila) for c in cuando["todas"]):
            continue
        return segmento
    raise ValueError("Falta un segmento final sin condiciones en acciones.segmentos")


def construir_alertas(actuales: pd.DataFrame, contribuciones: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Ranking completo del corte actual; solo el top recibe segmento y acción de cobranza."""
    reglas, acc = cfg["reglas_negocio"], cfg["acciones"]
    ordenados = actuales.sort_values(["score", "contrato_id"], ascending=[False, True])
    n = len(ordenados)
    n_top = math.ceil(reglas["pct_top"] * n - 1e-9)
    n_medio = math.ceil(reglas["pct_medio"] * n - 1e-9)

    filas = []
    for posicion, (indice, fila) in enumerate(ordenados.iterrows(), start=1):
        en_top = posicion <= n_top
        nivel = "alto" if en_top else "medio" if posicion <= n_top + n_medio else "bajo"
        if en_top:
            segmento = segmentar(fila, cfg)
            segmento_id, nombre, accion = segmento["id"], segmento["nombre"], segmento["accion"]
            prioritarios = segmento.get("factores_clave", [])
            prioridad = "P1" if posicion <= math.ceil(n_top / 2) else "P2"
        else:
            segmento_id, nombre = "sin_alerta", "Fuera del top"
            accion = acc["fuera_del_top"][nivel]
            prioritarios, prioridad = [], "P3" if nivel == "medio" else "P4"
        factores = explicar(fila, contribuciones.loc[indice], cfg, prioritarios)
        filas.append(
            {
                "contrato_id": fila["contrato_id"], "fecha_corte": fila["fecha_corte"],
                "posicion": posicion, "puntaje": float(fila["score"]), "nivel_riesgo": nivel,
                "en_top": en_top, "segmento": segmento_id, "segmento_nombre": nombre,
                "motivo": ". ".join(f["texto"] for f in factores[:2]) + ".",
                "factores": factores, "accion": accion, "prioridad": prioridad,
                "requiere_revision": True, "producto": fila["producto"],
                "pct_cobertura": fila["pct_cobertura"], "dias_sin_senal": fila["dias_sin_senal"],
            }
        )
    return pd.DataFrame(filas)
