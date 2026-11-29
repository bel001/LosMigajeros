"""Universo evaluable y etiqueta, solo desde `estados_semanales` (fuente de verdad).

Etiqueta por (contrato, corte T):
  1  -> no estaba en atraso grave al corte y lo está en alguna medición de [T, T + horizonte)
  0  -> no estaba en atraso grave al corte y no lo está en ninguna (horizonte completo)
  NaN-> el horizonte todavía no transcurre o faltan mediciones (no se usa para entrenar ni evaluar)
Los contratos ya atrasados al corte quedan FUERA del universo (elegible = False).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def construir_universo(estados: pd.DataFrame, cortes: list[pd.Timestamp], cfg: dict) -> pd.DataFrame:
    reglas = cfg["reglas_negocio"]
    umbral = reglas["umbral_dias_atraso"]
    horizonte = reglas["horizonte_semanas"]
    semanas_limpias = reglas["atraso_nuevo"]["semanas_sin_atraso_previo"]
    estados = estados.sort_values(["contrato_id", "fecha_medicion"])
    ultima_medicion = estados["fecha_medicion"].max()

    partes = []
    for corte in cortes:
        pasado = estados[estados["fecha_medicion"] < corte]
        if pasado.empty:
            continue
        ultimo = pasado.drop_duplicates("contrato_id", keep="last").set_index("contrato_id")
        ids = ultimo.index
        historia = pasado.groupby("contrato_id").size().reindex(ids)
        vigente = (corte - ultimo["fecha_medicion"]).dt.days <= reglas["max_dias_desde_ultimo_estado"]
        ya_atrasado = ultimo["dias_atraso"] >= umbral
        if semanas_limpias:
            recientes = pasado[pasado["fecha_medicion"] >= corte - pd.Timedelta(weeks=semanas_limpias)]
            atraso_reciente = (recientes["dias_atraso"] >= umbral).groupby(recientes["contrato_id"]).any()
            atraso_reciente = atraso_reciente.reindex(ids, fill_value=False).astype(bool)
        else:
            atraso_reciente = pd.Series(False, index=ids)

        fin = corte + pd.Timedelta(weeks=horizonte)
        futuro = estados[(estados["fecha_medicion"] >= corte) & (estados["fecha_medicion"] < fin)]
        graves = (futuro["dias_atraso"] >= umbral).groupby(futuro["contrato_id"]).any()
        graves = graves.reindex(ids, fill_value=False).astype(bool)
        observadas = futuro.groupby("contrato_id").size().reindex(ids, fill_value=0)
        transcurrido = fin - pd.Timedelta(days=1) <= ultima_medicion

        etiqueta = pd.Series(np.nan, index=ids)
        if transcurrido:
            etiqueta[observadas >= horizonte] = 0.0
            etiqueta[graves] = 1.0

        exclusion = np.select(
            [~vigente, ya_atrasado, atraso_reciente, historia < reglas["semanas_historia_minima"]],
            ["no_vigente", "ya_atrasado", "atraso_reciente", "poca_historia"],
            default="",
        )
        partes.append(
            pd.DataFrame(
                {"contrato_id": ids, "fecha_corte": corte, "exclusion": exclusion,
                 "elegible": exclusion == "", "etiqueta": etiqueta.to_numpy()}
            )
        )
    universo = pd.concat(partes, ignore_index=True)
    universo.loc[~universo["elegible"], "etiqueta"] = np.nan
    return universo
