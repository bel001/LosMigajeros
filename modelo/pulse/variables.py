"""Variables sin fuga de información.

Un corte `t` es un lunes 00:00: cada contrato se describe solo con pagos hechos antes de `t`. Una cuota abierta en
`t` cuenta su atraso hasta `t`. Del GPS solo entran semanas completas anteriores al corte.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from app import reglas as reglas_app
from modelo.pulse.etiqueta import etiqueta_ventana, pesos, refin_en
from modelo.pulse.reglas import Regla

FEATS_PAGOS = ["semanas_adelanto", "pagada_antes", "dia_semana_vence", "antiguedad_cuotas", "n_hist", "pct_mora7",
               "pct_tarde", "pct_adelantada", "pct_fraccionada", "atr_prom", "atr_max", "atr_ult", "atr_ult2_prom",
               "tendencia_atr", "racha_mora7", "n_abiertas", "n_parciales", "dias_abierta_max", "n_refin",
               "dias_desde_ult_pago"]
FEATS_DERIVA = ["dpp_ult2", "dpp_tend", "atr_max_ult4", "frac_ult4", "adelanto_perdido"]
TODAS_GPS = ["km_ult", "km_prom4", "ratio_km", "horas_ult", "ratio_horas", "dias_activos_ult", "semanas_sin_datos4",
             "km_hueco4", "dias_senal_ult", "pct_exceso_ult", "pct_noche_ult", "n_desconexion4", "n_brusco_ult",
             "n_parado_largo_ult", "senal_ult", "bat_min_ult"]
CONTEXTO = ["semanas_adelanto", "dia_semana_vence", "antiguedad_cuotas"]   # datos del contrato, no de pagos
HORAS = ("horas_ult", "ratio_horas")


class Fuentes:
    """Los datos de una corrida: cuotas, GPS semanal, regla y las variables de GPS que se pueden usar."""

    def __init__(self, df: pd.DataFrame, gps: pd.DataFrame, origen: str, regla: Regla):
        self.df, self.gps, self.origen, self.regla = df, gps, origen, regla
        self.feats_gps = list(TODAS_GPS) if not gps.empty else []
        if origen == "cache_legacy_no_certificada":   # las horas de esa tabla pueden usar puntos futuros
            self.feats_gps = [f for f in self.feats_gps if f not in HORAS]
        self._gps_cache: dict = {}

    def gps_en(self, unidades: list, t: pd.Timestamp, gps: pd.DataFrame | None = None) -> pd.DataFrame:
        if gps is not None and gps is not self.gps:
            return features_gps(gps, unidades, t)
        clave = (tuple(unidades), t)
        if clave not in self._gps_cache:
            self._gps_cache[clave] = features_gps(self.gps, unidades, t)
        return self._gps_cache[clave].copy()


def features_pagos(d: pd.DataFrame, t: pd.Timestamp, regla: Regla) -> pd.DataFrame:
    u = regla.umbral
    h = d[d.vence < t].copy()
    completa = h.f_completa.notna() & (h.f_completa < t)
    pago_algo = h.f_primer.notna() & (h.f_primer < t)
    h["atr_t"] = np.where(completa, (h.f_completa - h.vence).dt.days, (t - h.vence).dt.days)
    h["refin"] = refin_en(d, t, regla).reindex(h.index).fillna(False)
    h["abierta"] = ~completa & ~h.refin
    h["resuelta"] = completa | (h.atr_t >= u)
    h["mora7"] = h.resuelta & (h.atr_t >= u) & ~h.refin       # «7» es histórico: usa el umbral de la regla
    h["parcial"] = h.abierta & pago_algo
    h["adelantada"] = completa & (h.atr_t <= 0)
    h["fraccionada"] = completa & (h.n_pagos > 1)
    g = h.groupby("cli")
    f = pd.DataFrame({
        "n_hist": g.size(),
        "pct_mora7": g.apply(lambda x: x.loc[x.resuelta, "mora7"].mean() if x.resuelta.any() else np.nan),
        "pct_tarde": g.apply(lambda x: (x.loc[~x.refin, "atr_t"] > 0).mean()),
        "pct_adelantada": g.adelantada.mean(),
        "pct_fraccionada": g.fraccionada.mean(),
        "atr_prom": g.apply(lambda x: x.loc[~x.refin, "atr_t"].mean()),
        "atr_max": g.atr_t.max(),
        "atr_ult": g.atr_t.last(),
        "atr_ult2_prom": g.atr_t.apply(lambda s: s.tail(2).mean()),
        "tendencia_atr": g.atr_t.apply(
            lambda s: s.tail(2).mean() - s.head(len(s) - 2).mean() if len(s) >= 3 else np.nan),
        "racha_mora7": g.mora7.apply(lambda s: int(s[::-1].cumprod().sum())),
        "racha_resuelta": g.apply(lambda x: int(x.loc[x.resuelta & ~x.refin, "mora7"][::-1].cumprod().sum())),
        "n_abiertas": g.abierta.sum(),
        "n_parciales": g.parcial.sum(),
        "dias_abierta_max": g.apply(lambda x: x.loc[x.abierta, "atr_t"].max() if x.abierta.any() else 0),
        "n_refin": g.refin.sum(),
    })
    ultimo_pago = d[d.f_primer.notna() & (d.f_primer < t)].groupby("cli").f_primer.max()
    f["dias_desde_ult_pago"] = (t - ultimo_pago).dt.days.reindex(f.index)
    return f


def features_deriva(d: pd.DataFrame, t: pd.Timestamp) -> pd.DataFrame:
    """Cómo viene cambiando el pago de quien está al día (solo cuotas completadas antes de t)."""
    h = d[(d.vence < t) & d.f_completa.notna() & (d.f_completa < t)].copy()
    h["dpp"] = (h.f_primer - h.vence).dt.days          # días hasta el primer pago (negativo = adelantó)
    h["atr"] = (h.f_completa - h.vence).dt.days
    h["frac"] = (h.n_pagos > 1).astype(float)
    g = h.sort_values("vence").groupby("cli")
    return pd.DataFrame({
        "dpp_ult2": g.dpp.apply(lambda s: s.tail(2).mean()),
        "dpp_tend": g.dpp.apply(lambda s: s.tail(2).mean() - s.head(len(s) - 2).mean() if len(s) >= 4 else np.nan),
        "atr_max_ult4": g.atr.apply(lambda s: s.tail(4).max()),
        "frac_ult4": g.frac.apply(lambda s: s.tail(4).mean()),
        "adelanto_perdido": g.atr.apply(
            lambda s: float((s.head(len(s) - 2) <= -1).mean() - (s.tail(2) <= -1).mean()) if len(s) >= 4 else np.nan),
    })


def features_gps(gps: pd.DataFrame, unidades: list, t: pd.Timestamp) -> pd.DataFrame:
    """Variables GPS vistas en t (lunes): solo semanas completas antes del corte."""
    s = gps[gps.semana + pd.Timedelta(days=7) <= t]
    sem = pd.date_range(end=t - pd.Timedelta(days=7), periods=5, freq="W-MON")
    filas_f = []
    for u, x in s.groupby("unidad"):
        x = x.set_index("semana").reindex(sem)
        km = x.km.copy()
        # hueco de señal = semana descargada con 0 puntos. Semana sin archivo (no descargada) = desconocida.
        hueco = x.puntos.eq(0)
        descargadas4 = int(x.puntos[-4:].notna().sum())
        km_hueco = np.nan
        if hueco[-4:].any():
            fin_prev = s[(s.unidad == u) & (s.semana < sem[-4:][hueco[-4:].values][0])
                         ].sort_values("semana").odo_fin.dropna()
            ini_post = x.odo_ini[~hueco & (x.index > sem[-4:][hueco[-4:].values][-1])].dropna()
            if len(fin_prev) and len(ini_post):
                km_hueco = max(ini_post.iloc[0] - fin_prev.iloc[-1], 0)
        ult = x.iloc[-1]
        prev = x.iloc[:-1]
        filas_f.append({
            "unidad": u,
            "km_ult": km.iloc[-1], "km_prom4": prev.km.mean(),
            "horas_ult": ult.horas, "horas_prom4": prev.horas.mean(),
            "dias_activos_ult": ult.dias_activos,
            "semanas_sin_datos4": int(hueco[-4:].sum()) if descargadas4 else np.nan,
            "cobertura4": descargadas4 / 4,
            "km_hueco4": km_hueco,
            "dias_senal_ult": ult.dias_senal,
            "pct_exceso_ult": ult.pct_exceso, "pct_noche_ult": ult.pct_noche,
            "n_desconexion4": x.get("n_desconexion", pd.Series(dtype=float))[-4:].sum(min_count=1),
            "n_brusco_ult": ult.get("n_brusco", np.nan),
            "n_parado_largo_ult": ult.get("n_parado_largo", np.nan),
            "senal_ult": ult.senal, "bat_min_ult": ult.bat_min,
        })
    if not filas_f:   # ninguna semana GPS antes de este corte
        filas_f = [{"unidad": unidades[0], "km_ult": np.nan, "km_prom4": np.nan, "horas_ult": np.nan,
                    "horas_prom4": np.nan, "cobertura4": 0.0}]
    f = pd.DataFrame(filas_f).set_index("unidad").reindex(unidades)
    for c in ("dias_activos_ult", "semanas_sin_datos4", "km_hueco4", "dias_senal_ult", "pct_exceso_ult",
              "pct_noche_ult", "n_desconexion4", "n_brusco_ult", "n_parado_largo_ult", "senal_ult", "bat_min_ult",
              "cobertura4"):
        if c not in f:
            f[c] = np.nan
    f["ratio_km"] = f.km_ult / f.km_prom4.replace(0, np.nan)
    f["ratio_horas"] = f.horas_ult / f.horas_prom4.replace(0, np.nan)
    return f.reset_index().rename(columns={"index": "unidad"})


def _registros(d: pd.DataFrame) -> list[dict]:
    """Las cuotas con los nombres que usa el filtro de elegibilidad."""
    return pd.DataFrame({"codigo_cliente": d.cli, "unidad": d.unidad, "n_cuota": d.n_cuota,
                         "vence": d.vence.dt.strftime("%Y-%m-%d"), "comentario": d.coment,
                         "fila": d.index}).to_dict("records")


def elegibles(d: pd.DataFrame, ventana: pd.DataFrame, t: pd.Timestamp, regla: Regla) -> pd.Series:
    marca = pd.Series(True, index=ventana.index)
    if not regla.filtro:
        return marca
    propias, previas = {}, {}
    for r in _registros(ventana):
        propias.setdefault(r["codigo_cliente"], []).append(r)
    if any(c.get("ambito") == "historial" for c in regla.filtro):
        for r in _registros(d[d.vence < t]):
            previas.setdefault(r["codigo_cliente"], []).append(r)
    cuentan = {r["fila"] for cli, cuotas in propias.items()
               for r in reglas_app.elegibles(cuotas, previas.get(cli, []), regla.cfg)}
    marca[~marca.index.isin(cuentan)] = False
    return marca


def filas(fuentes: Fuentes, d: pd.DataFrame, t: pd.Timestamp, con_y: bool = True) -> pd.DataFrame:
    """Una fila por cuota que vence en la ventana del corte t, con las variables conocidas en t.

    La columna `elegible` marca las cuotas que cuentan según el filtro de la regla: solo esas se evalúan y predicen
    (se entrena con todas).
    """
    regla = fuentes.regla
    o = d[(d.vence >= t) & (d.vence < t + pd.Timedelta(days=regla.horizonte))].copy()
    o["elegible"] = elegibles(d, o, t, regla)
    if con_y:
        if regla.limite_recorta:
            o["y"] = etiqueta_ventana(o, t, regla)
        if regla.ponderacion:
            o["peso"] = pesos(o, regla)
    o["corte"] = t
    o["semanas_adelanto"] = (o.vence - t).dt.days // 7 + 1
    o["pagada_antes"] = (o.f_primer.notna() & (o.f_primer < t)).astype(int)
    o["dia_semana_vence"] = o.vence.dt.dayofweek
    o["antiguedad_cuotas"] = o.n_cuota
    o = o.join(features_pagos(d, t, regla), on="cli")
    if fuentes.feats_gps:
        o = o.merge(fuentes.gps_en(sorted(d.unidad.unique()), t), on="unidad", how="left").set_index(o.index)
    if not con_y:
        o = o.drop(columns="y", errors="ignore")
    return o
