"""Dataset, modelos (pagos, GPS, pagos+GPS), línea base de reglas y validación temporal.

Validación "rolling origin" con separación por contrato. Para cada corte de prueba T:
  * entrenamiento: solo cortes cuyo resultado ya se conocía en T (corte + horizonte <= T);
  * además, los contratos se reparten en pliegues: el contrato que se puntúa en T NUNCA está
    en el entrenamiento de su modelo;
  * las puntuaciones de todos los pliegues se juntan en un único ranking del corte T.
"""
from __future__ import annotations

import hashlib
import operator

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from pipeline import features_activas, features_gps, features_pagos, labels
from pipeline.cleaning import DatosLimpios
from pipeline.cutoff import generar_cortes, vista_al_corte

FAMILIAS = ["pagos", "gps", "pagos_gps"]
OPERADORES = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le}


def calcular_features(datos: DatosLimpios, contratos_id, fecha_corte, cfg: dict) -> pd.DataFrame:
    """Único punto de construcción de features: primero se corta, después se calcula."""
    vista = vista_al_corte(datos, contratos_id, fecha_corte)
    return features_pagos.calcular(vista, cfg).join(features_gps.calcular(vista, cfg))


def construir_dataset(datos: DatosLimpios, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Devuelve (filas elegibles con features y etiqueta, universo completo con exclusiones)."""
    cortes = generar_cortes(datos.estados, cfg)
    universo = labels.construir_universo(datos.estados, cortes, cfg)
    partes = []
    for corte, filas in universo[universo["elegible"]].groupby("fecha_corte"):
        features = calcular_features(datos, filas["contrato_id"], corte, cfg)
        partes.append(filas.merge(features, left_on="contrato_id", right_index=True, how="inner"))
    if not partes:
        raise ValueError("No hay contratos elegibles: revisa reglas_negocio y el periodo de datos.")
    return pd.concat(partes, ignore_index=True), universo


def matriz(df: pd.DataFrame, nombres: list[str], cfg: dict) -> pd.DataFrame:
    """Matriz numérica; 'producto' se codifica con categorías fijas tomadas de config."""
    columnas = {}
    for nombre in nombres:
        if nombre == "producto":
            for categoria in cfg["features"]["productos"]:
                columnas[f"producto__{categoria}"] = (df["producto"] == categoria).astype(float)
        else:
            columnas[nombre] = df[nombre].astype(float)
    return pd.DataFrame(columnas, index=df.index)


class Modelo:
    """Envoltura mínima: puntaje y contribución de cada columna al puntaje."""

    def __init__(self, algoritmo: str, cfg: dict):
        self.algoritmo, self.cfg = algoritmo, cfg
        self.constante = None
        self.estimador = None

    def ajustar(self, X: pd.DataFrame, y: np.ndarray) -> "Modelo":
        if len(np.unique(y)) < 2:  # sin ambas clases no hay nada que aprender
            self.constante = float(y.mean()) if len(y) else 0.0
            return self
        if self.algoritmo == "logistica":
            p = self.cfg["modelo"]["logistica"]
            self.estimador = make_pipeline(
                SimpleImputer(strategy="median", keep_empty_features=True),
                StandardScaler(),
                LogisticRegression(C=p["C"], max_iter=p["max_iter"]),  # L2 por defecto
            )
        elif self.algoritmo == "lightgbm":
            from lightgbm import LGBMClassifier

            self.estimador = LGBMClassifier(
                **self.cfg["modelo"]["lightgbm"], random_state=self.cfg["semilla"],
                n_jobs=1, deterministic=True, force_row_wise=True, verbose=-1,
            )
        else:
            raise ValueError(f"Algoritmo desconocido: {self.algoritmo}")
        self.estimador.fit(X, y)
        return self

    def puntuar(self, X: pd.DataFrame) -> np.ndarray:
        if self.estimador is None:
            return np.full(len(X), self.constante)
        return self.estimador.predict_proba(X)[:, 1]

    def contribuciones(self, X: pd.DataFrame) -> pd.DataFrame:
        if self.estimador is None:
            return pd.DataFrame(0.0, index=X.index, columns=X.columns)
        if self.algoritmo == "logistica":
            transformado = self.estimador[:-1].transform(X)
            valores = transformado * self.estimador[-1].coef_[0]
        else:
            valores = self.estimador.booster_.predict(X, pred_contrib=True)[:, :-1]
        return pd.DataFrame(valores, index=X.index, columns=X.columns)


def asignar_pliegues(contratos_id, cfg: dict) -> dict[str, int]:
    """Pliegue de cada contrato a partir de un hash de su id.

    No mira etiquetas ni depende de qué otros contratos existan (tampoco de los futuros).
    """
    k = cfg["validacion"]["n_pliegues_contrato"]
    huella = lambda c: hashlib.sha256(f"{cfg['semilla']}:{c}".encode()).hexdigest()
    return {str(c): int(huella(c), 16) % k for c in set(contratos_id)}


def particiones(dataset: pd.DataFrame, corte: pd.Timestamp, pliegues: dict, cfg: dict):
    """Genera (índices_entrenamiento, índices_prueba) para puntuar el corte dado."""
    horizonte = pd.Timedelta(weeks=cfg["reglas_negocio"]["horizonte_semanas"])
    pliegue = dataset["contrato_id"].map(pliegues)
    conocido = dataset["etiqueta"].notna() & (dataset["fecha_corte"] + horizonte <= corte)
    en_corte = dataset["fecha_corte"] == corte
    for k in range(cfg["validacion"]["n_pliegues_contrato"]):
        prueba = dataset.index[en_corte & (pliegue == k)]
        if len(prueba):
            yield dataset.index[conocido & (pliegue != k)], prueba


def puntuar_corte(dataset, corte, familia, algoritmo, pliegues, cfg, explicar=False):
    """Puntúa todos los contratos de un corte. Devuelve (puntajes, contribuciones | None)."""
    nombres = features_activas(cfg, familia)
    X = matriz(dataset, nombres, cfg)
    puntajes, contribuciones = [], []
    for entrenamiento, prueba in particiones(dataset, corte, pliegues, cfg):
        modelo = Modelo(algoritmo, cfg).ajustar(X.loc[entrenamiento], dataset.loc[entrenamiento, "etiqueta"].to_numpy())
        puntajes.append(pd.Series(modelo.puntuar(X.loc[prueba]), index=prueba))
        if explicar:
            contribuciones.append(modelo.contribuciones(X.loc[prueba]))
    puntajes = pd.concat(puntajes)
    if not explicar:
        return puntajes, None
    tabla = pd.concat(contribuciones)
    columnas_producto = [c for c in tabla.columns if c.startswith("producto__")]
    if columnas_producto:
        tabla["producto"] = tabla[columnas_producto].sum(axis=1)
        tabla = tabla.drop(columns=columnas_producto)
    return puntajes, tabla


def puntuar_reglas(df: pd.DataFrame, cfg: dict) -> pd.Series:
    """Línea base sin aprendizaje: suma de puntos. Un valor NaN no cumple ninguna regla."""
    puntos = pd.Series(0.0, index=df.index)
    for regla in cfg["reglas_baseline"]:
        cumple = OPERADORES[regla["op"]](df[regla["feature"]].astype(float), regla["valor"])
        puntos += cumple.astype(float) * regla["puntos"]
    return puntos


def cortes_de_prueba(dataset: pd.DataFrame, cfg: dict) -> list[pd.Timestamp]:
    horizonte = pd.Timedelta(weeks=cfg["reglas_negocio"]["horizonte_semanas"])
    etiquetados = dataset[dataset["etiqueta"].notna()]
    validos = [
        corte for corte in sorted(etiquetados["fecha_corte"].unique())
        if etiquetados.loc[etiquetados["fecha_corte"] + horizonte <= corte, "etiqueta"].sum()
        >= cfg["validacion"]["min_positivos_entrenamiento"]
    ]
    if not validos:
        raise ValueError("Ningún corte tiene suficientes positivos previos (validacion.min_positivos_entrenamiento).")
    return [pd.Timestamp(c) for c in validos[-cfg["validacion"]["n_cortes_prueba"]:]]


def validar(dataset: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Predicciones fuera de muestra de todos los modelos sobre exactamente las mismas filas."""
    pliegues = asignar_pliegues(dataset["contrato_id"], cfg)
    resultados = []
    for corte in cortes_de_prueba(dataset, cfg):
        filas = dataset[(dataset["fecha_corte"] == corte) & dataset["etiqueta"].notna()]
        base = filas[["contrato_id", "fecha_corte"]].assign(y=filas["etiqueta"].astype(int))
        for algoritmo in cfg["modelo"]["algoritmos_comparar"]:
            for familia in FAMILIAS:
                puntajes, _ = puntuar_corte(dataset, corte, familia, algoritmo, pliegues, cfg)
                resultados.append(base.assign(modelo=familia, algoritmo=algoritmo, score=puntajes.reindex(base.index)))
        resultados.append(base.assign(modelo="reglas", algoritmo="reglas", score=puntuar_reglas(filas, cfg)))
    return pd.concat(resultados, ignore_index=True)


def puntuar_actual(dataset: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Puntúa el corte más reciente con el modelo principal pagos+GPS (mismo esquema de la validación)."""
    corte = dataset["fecha_corte"].max()
    pliegues = asignar_pliegues(dataset["contrato_id"], cfg)
    puntajes, contribuciones = puntuar_corte(
        dataset, corte, "pagos_gps", cfg["modelo"]["algoritmo_principal"], pliegues, cfg, explicar=True
    )
    actuales = dataset.loc[puntajes.index].assign(score=puntajes)
    return actuales, contribuciones
