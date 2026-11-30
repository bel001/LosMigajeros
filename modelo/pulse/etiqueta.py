"""Etiqueta: la cuota terminó con `umbral` o más días de atraso, o seguía sin completar `umbral` días después.

Solo se usan las cuotas plenamente observables, para no sesgar con cuotas recién vencidas.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from modelo.pulse.reglas import Regla


def etiqueta(d: pd.DataFrame, regla: Regla) -> pd.Series:
    u = regla.umbral
    y = pd.Series(np.nan, index=d.index)
    comp = d.f_completa.notna()
    y[comp] = ((d.f_completa - d.vence).dt.days >= u)[comp].astype(float)
    y[~comp] = 1.0
    y[d.coment.eq("Refinanciada")] = 0.0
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
    comp = d.f_completa.notna() & (d.f_completa < t)
    y = pd.Series(np.nan, index=d.index)
    y[comp] = ((d.f_completa - d.vence).dt.days >= u)[comp].astype(float)
    y[~comp] = 1.0
    y[refin_en(d, t, regla)] = 0.0
    y[d.vence + pd.Timedelta(days=u) > t] = np.nan
    return y
