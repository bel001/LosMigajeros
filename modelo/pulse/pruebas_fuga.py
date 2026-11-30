"""Pruebas automáticas de fuga de información (inyección de futuro).

Se reemplaza por valores aleatorios todo lo ocurrido en el corte o después. Si alguna variable cambia, hay fuga.
Además, cada etiqueta de entrenamiento debe conocerse en la fecha de validación, y un control positivo (una variable
con fuga a propósito) debe ser detectado.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from modelo.pulse.etiqueta import etiqueta_en
from modelo.pulse.gps import semanas_unidad
from modelo.pulse.variables import FEATS_PAGOS, features_deriva, features_pagos, filas

COMENTARIOS = ["Refinanciada", "Fraccionada (acuerdo de pago), completada", None]


def futuro_basura(d: pd.DataFrame, t: pd.Timestamp, regla, azar) -> pd.DataFrame:
    d = d.copy()
    n = len(d)
    sin_primer = d.f_primer.isna() | (d.f_primer >= t)
    sin_completar = d.f_completa.isna() | (d.f_completa >= t)
    fechas = t + pd.to_timedelta(azar.integers(0, 60, n), unit="D")
    d.loc[sin_primer, "f_primer"] = fechas[sin_primer.values]
    d.loc[sin_completar, "f_completa"] = (fechas + pd.to_timedelta(azar.integers(0, 30, n), unit="D")
                                          )[sin_completar.values]
    d.loc[sin_completar, "n_pagos"] = azar.integers(1, 6, sin_completar.sum())
    for c in ("dias_primer", "atraso"):
        d.loc[sin_completar, c] = azar.integers(-5, 90, sin_completar.sum())
    if t < regla.limite_informacion:  # al corte final el comentario de la hoja sí está disponible
        d.loc[sin_completar, "coment"] = azar.choice(COMENTARIOS, sin_completar.sum())
    futuras = d.vence + pd.Timedelta(days=regla.umbral) > t
    d.loc[futuras, "y"] = azar.integers(0, 2, futuras.sum())
    return d


def _gps_basura(g: pd.DataFrame, t: pd.Timestamp, azar) -> pd.DataFrame:
    g = g.copy()
    futuras = g.semana + pd.Timedelta(days=7) > t
    for c in g.columns:
        if c not in ("semana", "unidad") and pd.api.types.is_numeric_dtype(g[c]):
            g[c] = g[c].astype(float)
            g.loc[futuras, c] = azar.uniform(0, 5000, futuras.sum())
    return g


def _igual(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    a, b = a.sort_index(axis=1).sort_index(), b.sort_index(axis=1).sort_index()
    numero = lambda s: pd.to_numeric(s, errors="coerce").fillna(-999)
    return a.shape == b.shape and all(np.allclose(numero(a[c]), numero(b[c])) for c in a.columns)


def ejecutar(entrenamiento, cortes_val: list) -> dict[str, list[bool]]:
    fuentes, datos = entrenamiento.fuentes, entrenamiento.datos
    df, regla = fuentes.df, fuentes.regla
    azar = np.random.default_rng(7)
    pruebas: dict[str, list[bool]] = {}
    anotar = lambda nombre, ok: pruebas.setdefault(nombre, []).append(bool(ok))
    unidades = sorted(df.unidad.unique())
    for t in [*cortes_val, regla.limite_informacion]:
        basura = futuro_basura(df, t, regla, azar)
        anotar("pagos: inyectar futuro no cambia las variables",
               _igual(features_pagos(df, t, regla), features_pagos(basura, t, regla)))
        anotar("deriva (Sorpresas): igual", _igual(features_deriva(df, t), features_deriva(basura, t)))
        a, b = filas(fuentes, df, t, con_y=False), filas(fuentes, basura, t, con_y=False)
        columnas = [f for f in FEATS_PAGOS + fuentes.feats_gps if f in a]
        anotar("tabla completa del corte (pagos + GPS): igual",
               _igual(a[columnas].reset_index(drop=True), b[columnas].reset_index(drop=True)))
        if fuentes.feats_gps:
            anotar("GPS: inyectar semanas futuras no cambia las variables", _igual(
                fuentes.gps_en(unidades, t).set_index("unidad"),
                fuentes.gps_en(unidades, t, _gps_basura(fuentes.gps, t, azar)).set_index("unidad")))
    for t in cortes_val:
        tr = entrenamiento.en(t)
        anotar("entrenamiento: vencimiento + umbral ≤ fecha de validación",
               (tr.vence + pd.Timedelta(days=regla.umbral) <= t).all())
        anotar("entrenamiento: etiqueta ya conocida en la fecha de validación",
               (tr.y.values == etiqueta_en(df, t, regla).reindex(tr.index).values).all())
        anotar("el corte validado no entra al entrenamiento", not (tr.corte == t).any())

    def con_fuga(d, t):
        ultima = d.groupby("cli").f_completa.max().fillna(pd.Timestamp(0)).astype("int64")
        return features_pagos(d, t, regla).assign(fuga=ultima)

    t = cortes_val[-1]
    anotar("control positivo: una variable con fuga SÍ se detecta",
           not _igual(con_fuga(df, t), con_fuga(futuro_basura(df, t, regla, azar), t)))
    lunes = regla.limite_informacion - pd.Timedelta(days=regla.limite_informacion.weekday())
    puntos = pd.DataFrame({"t": [str(lunes - pd.Timedelta(minutes=1)), str(lunes + pd.Timedelta(minutes=5))],
                           "vel": [20., 20.], "odo": [10., 12.], "senal": [90., 90.], "bat": [12., 12.]})
    ajustes = regla.tecnico["gps"]
    anotar("GPS crudo sintético: punto futuro no cambia semana anterior",
           semanas_unidad(puntos.iloc[:1].copy(), None, ajustes).horas.iloc[0]
           == semanas_unidad(puntos.copy(), None, ajustes).horas.iloc[0])
    refinanciadas = df.coment.eq("Refinanciada") & df.y.notna()
    anotar("etiqueta final respeta refinanciadas",
           df.loc[refinanciadas, "y"].eq(float(regla.refinanciada_es_evento)).all())
    return pruebas


def tabla(pruebas: dict) -> pd.DataFrame:
    return pd.DataFrame([{"prueba": k, "pasan": sum(v), "cortes": len(v)} for k, v in pruebas.items()])
