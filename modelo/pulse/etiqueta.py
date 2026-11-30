"""Etiqueta: la cuota terminó con `umbral` o más días de atraso, o seguía sin completar `umbral` días después (o al
llegar la fecha límite de observación). Los parámetros salen de `config.yaml → reglas.evento`.

Solo se usan las cuotas plenamente observables, para no sesgar con cuotas recién vencidas.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.esquema import ErrorDeDatos
from modelo.pulse.reglas import Regla


def cumplimiento(d: pd.DataFrame, regla: Regla) -> pd.Series:
    """Fecha en que la cuota se da por cumplida: cuando se completó o, si la regla lo dice, su primer pago en partes."""
    if not regla.primer_pago:
        return d.f_completa
    en_partes = d.f_primer.notna() & ((d.n_pagos > 1) | d.f_completa.isna())
    return d.f_completa.mask(en_partes, d.f_primer)


def etiqueta(d: pd.DataFrame, regla: Regla) -> pd.Series:
    u = regla.umbral
    fecha = cumplimiento(d, regla)
    y = pd.Series(np.nan, index=d.index)
    comp = fecha.notna()
    y[comp] = ((fecha - d.vence).dt.days >= u)[comp].astype(float)
    y[~comp] = 1.0
    y[d.coment.eq("Refinanciada")] = float(regla.refinanciada_es_evento)
    y[d.vence + pd.Timedelta(days=u) > regla.limite_informacion] = np.nan     # aún no observable
    return y


def refin_en(d: pd.DataFrame, t: pd.Timestamp, regla: Regla) -> pd.Series:
    """Refinanciada tal como se conocía en `t`.

    En el corte final vale el comentario del Excel. Antes, según la hoja Definiciones: sin pago en esta cuota y con
    pago en la inmediatamente siguiente, observable en t (el comentario se escribe con lo ocurrido hasta el corte).
    """
    if t == regla.limite_informacion:
        return d.coment.eq("Refinanciada")
    pago_t = d.f_primer.notna() & (d.f_primer < t)
    comp_t = d.f_completa.notna() & (d.f_completa < t)
    pagadas = pd.MultiIndex.from_frame(d.loc[pago_t, ["cli", "n_cuota"]])
    siguiente = pd.MultiIndex.from_arrays([d.cli, d.n_cuota + 1])
    return ~pago_t & ~comp_t & pd.Series(siguiente.isin(pagadas), index=d.index)


def etiqueta_en(d: pd.DataFrame, t: pd.Timestamp, regla: Regla) -> pd.Series:
    """La etiqueta que se conocía en `t`: es la que se usa para entrenar al validar ese corte."""
    u = regla.umbral
    fecha = cumplimiento(d, regla)
    comp = fecha.notna() & (fecha < t)
    y = pd.Series(np.nan, index=d.index)
    y[comp] = ((fecha - d.vence).dt.days >= u)[comp].astype(float)
    y[~comp] = 1.0
    y[refin_en(d, t, regla)] = float(regla.refinanciada_es_evento)
    y[d.vence + pd.Timedelta(days=u) > t] = np.nan
    return y


def etiqueta_ventana(o: pd.DataFrame, t: pd.Timestamp, regla: Regla) -> pd.Series:
    """Resultado de las cuotas de la ventana del corte `t`, respetando la fecha límite de observación.

    La observación se cierra a la misma distancia del corte que en la entrega oficial. Una cuota que para entonces no
    cumplía el umbral cuenta como evento si seguía impaga.
    """
    cierre = t + pd.Timedelta(days=regla.dias_observacion)       # el día siguiente a la fecha límite, a las 00:00
    y = o.y.copy()
    recortadas = (o.vence + pd.Timedelta(days=regla.umbral) > cierre) & (o.vence < cierre)
    if cierre > regla.limite_informacion:                        # ese cierre todavía no se ha observado
        y[recortadas] = np.nan
        return y
    fecha = cumplimiento(o, regla)
    completada = fecha.notna() & (fecha < cierre)
    resultado = pd.Series(1.0, index=o.index)
    resultado[completada] = ((fecha - o.vence).dt.days >= regla.umbral)[completada].astype(float)
    resultado[o.coment.eq("Refinanciada")] = float(regla.refinanciada_es_evento)
    y[recortadas] = resultado[recortadas]
    return y


def pesos(d: pd.DataFrame, regla: Regla) -> pd.Series:
    """Cuánto cuenta cada cuota con evento en la métrica ponderada (0 si no hubo evento). No cambia probabilidades."""
    hubo = d.y.eq(1)
    if regla.ponderacion == "monto":
        if "monto" not in d:
            raise ErrorDeDatos("La ponderación por monto necesita una columna «Monto» en la hoja «Cuotas y pagos» "
                               "y este Excel no la trae. Usa ponderacion: null o dias_atraso.")
        return d.monto.fillna(0).where(hubo, 0.0)
    fin = cumplimiento(d, regla).fillna(regla.limite_informacion).clip(upper=regla.limite_informacion)
    return (fin - d.vence).dt.days.clip(lower=regla.umbral).astype(float).where(hubo, 0.0)
