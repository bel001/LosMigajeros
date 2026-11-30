"""Modelos, probabilidad por contrato y la métrica oficial (recall en la parte alta del ranking)."""
from __future__ import annotations

import importlib.util

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from modelo.pulse.reglas import Regla


def disponibles(algoritmos: list[str]) -> tuple[list[str], list[str]]:
    """(algoritmos que se pueden usar, los que faltan instalar)."""
    faltan = [a for a in algoritmos if a == "catboost" and importlib.util.find_spec("catboost") is None]
    return [a for a in algoritmos if a not in faltan], faltan


def nuevo_modelo(nombre: str, semilla: int):
    if nombre == "logistica":
        return make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler(),
                             LogisticRegression(C=0.3, max_iter=3000))
    if nombre == "hgb":
        return HistGradientBoostingClassifier(max_iter=250, learning_rate=0.04, max_leaf_nodes=8, min_samples_leaf=30,
                                              l2_regularization=2.0, random_state=semilla)
    if nombre == "catboost":
        from catboost import CatBoostClassifier
        return CatBoostClassifier(iterations=400, depth=4, learning_rate=0.05, l2_leaf_reg=5, verbose=0,
                                  random_seed=semilla, thread_count=2, allow_writing_files=False)
    raise ValueError(f"algoritmo desconocido: {nombre}")


def entrenar(nombre: str, tr: pd.DataFrame, feats: list[str], regla: Regla):
    feats = [f for f in feats if tr[f].notna().any()]
    m = nuevo_modelo(nombre, regla.tecnico["semilla"]).fit(tr[feats], tr.y.astype(int))
    m.feats_ = feats
    return m


def predecir(modelo, x: pd.DataFrame) -> np.ndarray:
    return modelo.predict_proba(x[modelo.feats_])[:, 1]


def a_contrato(x: pd.DataFrame, regla: Regla, col: str = "p") -> pd.DataFrame:
    """Probabilidad (y resultado) del contrato a partir de sus cuotas, según `reglas.evento.agregacion`."""
    g = x.groupby(["cli", "corte"])
    out = pd.DataFrame({"p": g[col].apply(regla.agregar)})
    if "y" in x:
        if regla.agregacion == "alguna":
            out["y"] = g.y.max()
        elif regla.agregacion == "todas":
            out["y"] = g.y.min()
        else:
            out["y"] = (g.y.sum() >= regla.k_evento).astype(float)
        if "peso" in x:
            out["peso"] = g.peso.max() if regla.ponderacion == "dias_atraso" else g.peso.sum()
    return out.reset_index()


def recall_top(c: pd.DataFrame, regla: Regla) -> float:
    captadas = total = 0
    for _, g in c.groupby("corte"):
        peso = g.peso if "peso" in g else 1
        g = g.assign(_valor=g.y * peso)
        captadas += g.nlargest(regla.k(len(g)), "p")._valor.sum()
        total += g._valor.sum()
    return captadas / total if total else float("nan")
