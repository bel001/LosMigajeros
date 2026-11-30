"""Validación temporal, aporte del GPS (Signal Delta e incertidumbre) y revisiones descriptivas.

Anti-fuga: para validar el corte `t` solo se entrena con cuotas cuya etiqueta se conocía en `t`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss

from app.dominio import NIVELES
from app.esquema import ErrorDeDatos
from modelo.pulse import entrenar as ml
from modelo.pulse.etiqueta import etiqueta_en
from modelo.pulse.variables import (CONTEXTO, FEATS_PAGOS, Fuentes, features_deriva, features_pagos, filas)

ENCOGIMIENTOS = [(0.01, 0.97), (0.02, 0.97), (0.02, 0.95), (0.03, 0.95)]   # comparación de ajustes (diagnóstico)


def cortes_de_historia(fuentes: Fuentes) -> pd.DatetimeIndex:
    """Lunes desde una semana después de la primera cuota hasta la semana anterior al límite de información."""
    primera = fuentes.df.vence.min().normalize()
    return pd.date_range(primera + pd.Timedelta(days=7),
                         fuentes.regla.limite_informacion - pd.Timedelta(days=7), freq="W-MON")


def tabla_de_entrenamiento(fuentes: Fuentes) -> tuple[pd.DataFrame, pd.DatetimeIndex]:
    cortes = cortes_de_historia(fuentes)
    if not len(cortes):
        raise ErrorDeDatos("La historia es demasiado corta: no hay ningún corte para entrenar.")
    datos = pd.concat([filas(fuentes, fuentes.df, t) for t in cortes])
    datos = datos[datos.y.notna()]
    if datos.empty:
        raise ErrorDeDatos("Ninguna cuota tiene todavía un resultado observable con esta regla.")
    return datos, cortes


class Entrenamiento:
    """Filas con las que se puede entrenar en cada fecha, con la etiqueta que se conocía entonces."""

    def __init__(self, fuentes: Fuentes, datos: pd.DataFrame):
        self.fuentes, self.datos, self._etiquetas = fuentes, datos, {}

    def en(self, t: pd.Timestamp) -> pd.DataFrame:
        regla = self.fuentes.regla
        tr = self.datos[self.datos.vence + pd.Timedelta(days=regla.umbral) <= t].copy()
        if t not in self._etiquetas:
            df = self.fuentes.df
            self._etiquetas[t] = df.assign(_y=etiqueta_en(df, t, regla)).set_index(["cli", "n_cuota"])._y
        tr["y"] = self._etiquetas[t].reindex(pd.MultiIndex.from_frame(tr[["cli", "n_cuota"]])).values
        tr = tr[tr.y.notna()]
        if tr.y.nunique() < 2:
            raise ErrorDeDatos("No hay suficientes casos con y sin evento para entrenar en un corte de validación: "
                               "la regla deja muy pocos datos observables.")
        return tr


def conjuntos(fuentes: Fuentes) -> dict[str, list[str]]:
    c = {"M1_pagos": FEATS_PAGOS}
    if fuentes.feats_gps:
        c["M2_solo_gps"] = CONTEXTO + fuentes.feats_gps
        c["M3_pagos_gps"] = FEATS_PAGOS + fuentes.feats_gps
    return c


def utilizable(entrenamiento: Entrenamiento, t: pd.Timestamp) -> bool:
    """¿Se puede validar en `t`? Hace falta con qué entrenar (casos con y sin evento) y algún evento que medir."""
    regla = entrenamiento.fuentes.regla
    try:
        tr = entrenamiento.en(t)
    except ErrorDeDatos:
        return False
    if tr.y.value_counts().min() < regla.tecnico["minimo_casos_por_clase"]:
        return False
    evaluadas = entrenamiento.datos[(entrenamiento.datos.corte == t) & entrenamiento.datos.elegible]
    return not evaluadas.empty and ml.a_contrato(evaluadas.assign(p=0.0), regla).y.sum() > 0


def cortes_de_validacion(entrenamiento: Entrenamiento, cortes: pd.DatetimeIndex) -> list[pd.Timestamp]:
    """Los últimos cortes con la ventana completa ya observada y datos suficientes para entrenar y medir.

    Con umbrales u horizontes largos los cortes más antiguos aún no tienen con qué entrenar: se omiten.
    """
    regla = entrenamiento.fuentes.regla
    espera = regla.horizonte + regla.umbral
    if regla.limite_recorta:        # la ventana se cierra en la fecha límite de observación
        espera = min(espera, regla.dias_observacion)
    limite = regla.limite_informacion - pd.Timedelta(days=espera)
    observables = [t for t in cortes if t <= limite]
    if not observables:
        raise ErrorDeDatos("Ningún corte tiene la ventana completa observable: acorta el horizonte o el umbral.")
    elegidos = []
    for t in reversed(observables):
        if utilizable(entrenamiento, t):
            elegidos.insert(0, t)
        if len(elegidos) == regla.cortes_validacion:
            break
    if not elegidos:
        raise ErrorDeDatos(
            "Ningún corte de validación tiene datos suficientes con esta regla: la historia es muy corta para ese "
            f"umbral y horizonte (hacen falta al menos {regla.tecnico['minimo_casos_por_clase']} casos con evento y "
            "otros tantos sin él para entrenar). Acorta el umbral o el horizonte, o usa un Excel con más historia.")
    return elegidos


@dataclass
class Validacion:
    cortes: list
    tabla: pd.DataFrame                    # backtest.csv
    resumen: pd.DataFrame                  # promedio por modelo
    casos: dict = field(default_factory=dict)   # (corte, conjunto, algoritmo) -> ranking con resultado


def validar(entrenamiento: Entrenamiento, cortes_val: list, algoritmos: list[str]) -> Validacion:
    fuentes, datos, regla = entrenamiento.fuentes, entrenamiento.datos, entrenamiento.fuentes.regla
    filas_r, casos = [], {}
    for t in cortes_val:
        tr = entrenamiento.en(t)
        te = datos[(datos.corte == t) & datos.elegible].copy()
        if te.empty:
            raise ErrorDeDatos("Un corte de validación no tiene cuotas elegibles: revisa el filtro de la regla.")
        w = regla.tecnico["regla_simple"]
        te["p"] = (te.dias_abierta_max.fillna(0) * w["dias_abierta"] + te.atr_ult.fillna(0) * w["atraso_ultima"]
                   + w["fraccion_con_evento"] * te.pct_mora7.fillna(0)).rank(pct=True)
        c = ml.a_contrato(te, regla)
        if not c.y.sum():
            raise ErrorDeDatos("Un corte de validación no tiene ningún evento: no se puede medir el recall.")
        filas_r.append({"corte": t.date(), "modelo": "regla_simple", "recall_top20": ml.recall_top(c, regla),
                        "pr_auc": average_precision_score(c.y, c.p), "brier": np.nan, "moras": int(c.y.sum())})
        casos[(t, "regla_simple", None)] = c
        for conjunto, feats in conjuntos(fuentes).items():
            for algoritmo in algoritmos:
                te["p"] = ml.predecir(ml.entrenar(algoritmo, tr, feats, regla), te)
                c = ml.a_contrato(te, regla)
                casos[(t, conjunto, algoritmo)] = c
                filas_r.append({"corte": t.date(), "modelo": f"{conjunto}·{algoritmo}",
                                "recall_top20": ml.recall_top(c, regla), "pr_auc": average_precision_score(c.y, c.p),
                                "brier": brier_score_loss(c.y, c.p), "moras": int(c.y.sum())})
    tabla = pd.DataFrame(filas_r)
    resumen = tabla.groupby("modelo")[["recall_top20", "pr_auc", "brier"]].mean().sort_values(
        "recall_top20", ascending=False)
    return Validacion(cortes_val, tabla, resumen, casos)


def predicciones_fuera_de_muestra(v: Validacion, fuentes: Fuentes, algoritmo: str = "logistica") -> pd.DataFrame:
    """oof_validacion.csv (privado: tiene resultados por cliente)."""
    regla = fuentes.regla
    columnas = ["cli", "corte", "y", "p", *(["peso"] if regla.ponderacion else [])]
    oof = pd.concat([v.casos[(t, "M1_pagos", algoritmo)].assign(corte=t) for t in v.cortes]
                    )[columnas].rename(columns={"p": "p_solo_pagos"})
    modelos = ["p_solo_pagos"]
    if fuentes.feats_gps:
        oof = oof.merge(pd.concat([v.casos[(t, "M3_pagos_gps", algoritmo)].assign(corte=t) for t in v.cortes]
                                  )[["cli", "corte", "p"]].rename(columns={"p": "p_pagos_gps"}), on=["cli", "corte"])
        modelos.append("p_pagos_gps")
    for col in modelos:
        oof["top20_" + col[2:]] = oof.groupby("corte")[col].transform(
            lambda s: s.rank(ascending=False, method="first") <= regla.k(len(s))).astype(int)
    if fuentes.feats_gps:
        oof["evento_ganado_gps"] = ((oof.top20_pagos_gps == 1) & (oof.top20_solo_pagos == 0) & (oof.y == 1)).astype(int)
        oof["evento_perdido_gps"] = ((oof.top20_pagos_gps == 0) & (oof.top20_solo_pagos == 1) & (oof.y == 1)
                                     ).astype(int)
    return oof


def incertidumbre_gps(oof: pd.DataFrame, regla) -> dict:
    """Remuestreo de contratos completos: los mismos contratos aparecen en varios cortes."""
    def recall_pesado(c, pesos):
        captadas = total = 0.0
        for _, g in c.groupby("corte"):
            g = g.assign(w=g.cli.map(pesos).fillna(0)).query("w > 0").sort_values("p", ascending=False)
            valor = g.y * g.peso if "peso" in g else g.y
            k = np.ceil(regla.fraccion * g.w.sum())
            acumulado = g.w.cumsum()
            tomados = np.minimum(g.w, np.maximum(k - (acumulado - g.w), 0))
            captadas += (tomados * valor).sum()
            total += (g.w * valor).sum()
        return captadas / total if total else 0.0

    a = oof.rename(columns={"p_solo_pagos": "p"})
    b = oof.rename(columns={"p_pagos_gps": "p"})
    azar = np.random.default_rng(regla.tecnico["semilla"])
    contratos = oof.cli.unique()
    muestras = []
    for _ in range(regla.tecnico["repeticiones_bootstrap"]):
        pesos = pd.Series(azar.choice(contratos, len(contratos))).value_counts()
        muestras.append(recall_pesado(b, pesos) - recall_pesado(a, pesos))
    muestras = np.array(muestras)
    delta = ml.recall_top(b, regla) - ml.recall_top(a, regla)
    bajo, alto = np.quantile(muestras, [.025, .975])
    return {"delta_recall": round(delta, 4), "IC95_bootstrap_contratos": [round(float(bajo), 4), round(float(alto), 4)],
            "fraccion_bootstrap_positiva": round(float((muestras > 0).mean()), 3)}


def ajuste_de_probabilidades(v: Validacion, regla, conjunto: str, algoritmo: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Comparación (diagnóstica) de ajustes sobre las predicciones de validación. Devuelve (tabla, casos juntos)."""
    juntos = pd.concat([v.casos[(t, conjunto, algoritmo)] for t in v.cortes], ignore_index=True)

    def metricas(c):
        return {"recall_top20": ml.recall_top(c, regla), "pr_auc": average_precision_score(c.y, c.p),
                "brier": brier_score_loss(c.y, c.p), "log_loss": log_loss(c.y.astype(int), np.clip(c.p, 1e-6, 1 - 1e-6)),
                "max_prob": c.p.max()}

    variantes = {"sin ajuste": juntos.copy()}
    for bajo, alto in ENCOGIMIENTOS:   # encoger baja los extremos sin crear empates
        x = juntos.copy()
        x["p"] = bajo + (alto - bajo) * x.p
        variantes[f"encoger a {bajo:.0%}–{alto:.0%}"] = x
    return pd.DataFrame({k: metricas(x) for k, x in variantes.items()}).T, juntos


def calibracion(v: Validacion, regla, conjunto: str, algoritmo: str) -> pd.DataFrame:
    c = pd.concat([v.casos[(t, conjunto, algoritmo)] for t in v.cortes])
    c["p"] = regla.ajustar(c.p)            # se mide con la MISMA transformación que va en entrega.csv
    c["nivel"] = c.p.map(regla.nivel)
    return (c.groupby("nivel").agg(contratos=("y", "size"), riesgo_predicho=("p", "mean"), mora_real=("y", "mean"))
            .reindex(list(NIVELES)).fillna({"contratos": 0}).astype({"contratos": int}))   # un nivel puede quedar vacío


def preventivos_historicos(v: Validacion, fuentes: Fuentes, datos: pd.DataFrame, conjunto: str, algoritmo: str,
                           cortes: pd.DatetimeIndex) -> pd.DataFrame:
    """backtest_sorpresas.csv: contratos al día en el corte y fuera del top oficial, frente a elegir al azar."""
    regla, df = fuentes.regla, fuentes.df
    deriva = {t: features_deriva(df, t) for t in cortes}
    tabla = pd.concat([deriva[t].assign(corte=t) for t in cortes]).rename_axis("cli").reset_index().set_index(
        ["cli", "corte"])
    al_dia = datos[(datos.n_abiertas.fillna(0) == 0) & datos.elegible].join(tabla, on=["cli", "corte"])
    salida = []
    for t in v.cortes:
        base = v.casos[(t, conjunto, algoritmo)].copy()
        oficial = set(base.nlargest(regla.k(len(base)), "p").cli)
        elegibles = set(al_dia.loc[al_dia.corte == t, "cli"]) - oficial
        b = base[base.cli.isin(elegibles)].copy()
        b["p"] = regla.ajustar(b.p)
        k = min(regla.top_preventivos, len(b))
        salida.append({"corte": t.date(), "contratos_al_dia": len(b), "moras": int(b.y.sum()),
                       "azar": k * b.y.mean() if k else 0, "modelo_principal": int(b.nlargest(k, "p").y.sum())})
    return pd.DataFrame(salida)


def equidad(v: Validacion, fuentes: Fuentes, datos: pd.DataFrame, conjunto: str, algoritmo: str
            ) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """Cobertura por antigüedad del contrato y, con GPS, por trabajo nocturno. Descriptivo: no certifica equidad."""
    regla, df = fuentes.regla, fuentes.df
    nuevos, medios = regla.tecnico["equidad_antiguedad_cuotas"]
    datos = datos[datos.elegible]
    etiquetas = [f"nuevos (≤{nuevos} cuotas)", f"medios ({nuevos + 1}–{medios})", f"antiguos (>{medios})"]
    filas_e = []
    for t in v.cortes:
        c = v.casos[(t, conjunto, algoritmo)].set_index("cli")
        antiguedad = df[df.vence < t].groupby("cli").n_cuota.max()
        grupo = pd.cut(antiguedad.reindex(c.index), [0, nuevos, medios, np.inf], labels=etiquetas)
        top = set(c.nlargest(regla.k(len(c)), "p").index)
        for g, x in c.groupby(grupo, observed=True):
            alertado = x.index.isin(top)
            filas_e.append({"corte": t.date(), "grupo": g, "n": len(x), "mora_real": x.y.mean(),
                            "alertados": alertado.mean(), "recall": x.y[alertado].sum() / max(x.y.sum(), 1),
                            "precision": x.y[alertado].mean() if alertado.any() else np.nan})
    por_antiguedad = pd.DataFrame(filas_e).groupby("grupo").agg(
        n=("n", "sum"), mora_real=("mora_real", "mean"), alertados=("alertados", "mean"), recall=("recall", "mean"),
        precision=("precision", "mean"))
    if "pct_noche_ult" not in fuentes.feats_gps:
        return por_antiguedad.round(3), None
    noche = datos[datos.corte.isin(v.cortes)].groupby(["corte", "cli"]).pct_noche_ult.first()
    casos = pd.concat([v.casos[(t, conjunto, algoritmo)].set_index(["corte", "cli"]) for t in v.cortes]).join(noche)
    try:
        etiquetas_noche = ["poca noche", "media", "mucha noche"]
        terciles = pd.qcut(casos.pct_noche_ult, 3, labels=etiquetas_noche, duplicates="drop")
    except ValueError:      # sin variación suficiente para formar tercios
        return por_antiguedad.round(3), None
    casos["alerta"] = casos.groupby(level=0).p.transform(lambda s: s.rank(ascending=False) <= regla.k(len(s)))
    por_noche = casos.groupby(terciles, observed=True).agg(
        mora_real=("y", "mean"), alertados=("alerta", "mean"), riesgo_medio=("p", "mean"))
    return por_antiguedad.round(3), por_noche.round(3)


def caida_sostenida(fuentes: Fuentes) -> pd.Series:
    """Contratos con varias cuotas seguidas con evento al corte (van primero en la bandeja)."""
    racha = features_pagos(fuentes.df, fuentes.regla.limite_informacion, fuentes.regla).racha_resuelta
    return racha.fillna(0).ge(fuentes.regla.cfg["protect"]["cuotas_seguidas"])
