"""Métrica oficial Recall@top, PR-AUC, dispersión entre cortes y bootstrap por CONTRATO."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score


def _preparar(score: np.ndarray):
    """Orden descendente y comienzo de cada grupo de puntajes empatados."""
    orden = np.argsort(-score, kind="mergesort")
    ordenado = score[orden]
    inicios = np.flatnonzero(np.r_[True, ordenado[1:] != ordenado[:-1]])
    return orden, inicios


def _recall_preparado(y, pesos, orden, inicios, frac) -> float:
    w = pesos[orden]
    positivos = w * y[orden]
    total = positivos.sum()
    if total == 0:
        return np.nan
    peso_grupo = np.add.reduceat(w, inicios)
    pos_grupo = np.add.reduceat(positivos, inicios)
    cupo = np.ceil(frac * w.sum() - 1e-9)
    antes = np.cumsum(peso_grupo) - peso_grupo
    # Fracción de cada grupo empatado que cabe en el cupo (empates = orden al azar, en promedio).
    dentro = np.clip((cupo - antes) / np.where(peso_grupo > 0, peso_grupo, 1), 0, 1)
    return float((pos_grupo * dentro).sum() / total)


def recall_top(y, score, frac: float, pesos=None) -> float:
    """Proporción de positivos reales dentro del `frac` con puntaje más alto."""
    y, score = np.asarray(y, float), np.asarray(score, float)
    pesos = np.ones(len(y)) if pesos is None else np.asarray(pesos, float)
    return _recall_preparado(y, pesos, *_preparar(score), frac)


def metricas_por_corte(preds: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    frac = cfg["reglas_negocio"]["pct_top"]
    filas = []
    for (modelo, algoritmo, corte), g in preds.groupby(["modelo", "algoritmo", "fecha_corte"]):
        positivos = int(g["y"].sum())
        filas.append(
            {
                "modelo": modelo, "algoritmo": algoritmo, "fecha_corte": corte,
                "n": len(g), "positivos": positivos,
                "recall": recall_top(g["y"], g["score"], frac),
                "pr_auc": average_precision_score(g["y"], g["score"]) if positivos else np.nan,
            }
        )
    return pd.DataFrame(filas)


def resumen_modelos(preds: pd.DataFrame, por_corte: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    filas = []
    for (modelo, algoritmo), g in por_corte.groupby(["modelo", "algoritmo"]):
        g = g[g["positivos"] > 0]  # sin positivos el recall no está definido
        todas = preds[(preds["modelo"] == modelo) & (preds["algoritmo"] == algoritmo)]
        filas.append(
            {
                "modelo": modelo, "algoritmo": algoritmo,
                "recall_media": g["recall"].mean(), "recall_std": g["recall"].std(ddof=1),
                "recall_global": (g["recall"] * g["positivos"]).sum() / g["positivos"].sum(),
                "pr_auc_media": g["pr_auc"].mean(),
                "pr_auc_global": average_precision_score(todas["y"], todas["score"]),
                "n_cortes": int(len(g)),
                "n_positivos": int(g["positivos"].sum()),
                "tasa_base": float(todas["y"].mean()),
                "principal": algoritmo in (cfg["modelo"]["algoritmo_principal"], "reglas"),
            }
        )
    return pd.DataFrame(filas)


def bootstrap_diferencia(preds: pd.DataFrame, cfg: dict, algoritmo: str,
                         modelo_a: str = "pagos_gps", modelo_b: str = "pagos") -> dict:
    """IC de la diferencia de Recall@top medio entre cortes, remuestreando contratos completos."""
    frac = cfg["reglas_negocio"]["pct_top"]
    v = cfg["validacion"]
    claves = ["contrato_id", "fecha_corte", "y"]
    propias = preds[preds["algoritmo"] == algoritmo]
    a = propias[propias["modelo"] == modelo_a][claves + ["score"]]
    b = propias[propias["modelo"] == modelo_b][claves + ["score"]]
    tabla = a.merge(b, on=claves, suffixes=("_a", "_b"), validate="one_to_one")

    codigos, contratos = pd.factorize(tabla["contrato_id"], sort=True)
    cortes = []
    for _, indices in tabla.groupby("fecha_corte").indices.items():
        y = tabla["y"].to_numpy(float)[indices]
        cortes.append(
            (codigos[indices], y,
             _preparar(tabla["score_a"].to_numpy(float)[indices]),
             _preparar(tabla["score_b"].to_numpy(float)[indices]))
        )

    def diferencia(multiplicidad: np.ndarray) -> float:
        valores = []
        for idx, y, prep_a, prep_b in cortes:
            w = multiplicidad[idx]
            if (w * y).sum() > 0:
                valores.append(_recall_preparado(y, w, *prep_a, frac) - _recall_preparado(y, w, *prep_b, frac))
        return float(np.mean(valores)) if valores else np.nan

    n = len(contratos)
    puntual = diferencia(np.ones(n))
    rng = np.random.default_rng(cfg["semilla"])
    muestras = np.array(
        [diferencia(np.bincount(rng.integers(0, n, n), minlength=n).astype(float))
         for _ in range(v["bootstrap_repeticiones"])]
    )
    muestras = muestras[~np.isnan(muestras)]
    alfa = (1 - v["nivel_confianza"]) / 2
    bajo, alto = np.quantile(muestras, [alfa, 1 - alfa])

    if bajo > 0:
        veredicto, texto = "a_favor", "Evidencia a favor: agregar GPS mejora frente a usar solo pagos."
    elif alto < 0:
        veredicto, texto = "en_contra", "Evidencia en contra: agregar GPS empeora frente a usar solo pagos."
    else:
        veredicto, texto = "insuficiente", (
            "Evidencia insuficiente: el intervalo cruza cero; no se puede afirmar que el GPS "
            "mejore a los pagos con estos datos."
        )
    positivos = tabla.loc[tabla["y"] == 1, "contrato_id"].nunique()
    return {
        "algoritmo": algoritmo, "modelo_a": modelo_a, "modelo_b": modelo_b,
        "diferencia_pp": 100 * puntual, "ic_bajo_pp": 100 * float(bajo), "ic_alto_pp": 100 * float(alto),
        "nivel_confianza": v["nivel_confianza"], "repeticiones": int(len(muestras)),
        "contratos": int(n), "contratos_con_positivo": int(positivos), "cortes": len(cortes),
        "veredicto": veredicto, "texto": texto,
    }


SENALES_HIPOTESIS = {
    "var_km_pct": ("<=", "Caída de km frente a la línea base"),
    "var_dias_activos": ("<=", "Menos días activos que en la línea base"),
    "cambio_zonas": (">=", "Cambio brusco en el patrón de zonas"),
    "dias_sin_senal": (">=", "Varios días sin señal"),
    "dias_atraso_actual": (">=", "Algún día de atraso al corte (referencia de pagos)"),
}


def evidencia_hipotesis(dataset: pd.DataFrame, cfg: dict) -> list[dict]:
    """Descriptivo y agregado: ¿con qué frecuencia aparece cada señal antes de un atraso nuevo?"""
    v = cfg["validacion"]
    minimo = cfg["salidas"]["min_grupo_agregado"]
    etiquetadas = dataset[dataset["etiqueta"].notna()]
    rng = np.random.default_rng(cfg["semilla"])
    alfa = (1 - v["nivel_confianza"]) / 2
    salida = []
    for feature, (op, nombre) in SENALES_HIPOTESIS.items():
        umbral = cfg["explicacion"]["adverso"][feature]
        t = etiquetadas.dropna(subset=[feature])
        hay = (t[feature] <= umbral) if op == "<=" else (t[feature] >= umbral)
        pos = t["etiqueta"] == 1
        conteos = pd.DataFrame(
            {"c": t["contrato_id"], "hp": hay & pos, "np": pos, "hn": hay & ~pos, "nn": ~pos}
        ).groupby("c").sum().to_numpy(float)
        contratos_pos = int(t.loc[pos, "contrato_id"].nunique())
        contratos_neg = int(t.loc[~pos, "contrato_id"].nunique())
        if min(contratos_pos, contratos_neg) < minimo:
            continue  # grupo demasiado pequeño para publicar un agregado
        n = len(conteos)
        pesos = rng.multinomial(n, np.full(n, 1 / n), size=v["bootstrap_repeticiones"])
        sumas = pesos @ conteos
        with np.errstate(invalid="ignore", divide="ignore"):
            diferencias = sumas[:, 0] / sumas[:, 1] - sumas[:, 2] / sumas[:, 3]
        bajo, alto = np.nanquantile(diferencias, [alfa, 1 - alfa])
        total = conteos.sum(axis=0)
        salida.append(
            {
                "senal": nombre, "feature": feature, "umbral": umbral,
                "pct_con_atraso_nuevo": float(100 * total[0] / total[1]),
                "pct_sin_atraso_nuevo": float(100 * total[2] / total[3]),
                "ic_bajo_pp": float(100 * bajo), "ic_alto_pp": float(100 * alto),
                "contratos_con_atraso_nuevo": contratos_pos,
            }
        )
    return salida
