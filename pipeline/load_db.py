"""Escribe en SQLite lo que el backend muestra. No guarda zonas, horarios ni datos del titular."""
from __future__ import annotations

import json
import sqlite3

import numpy as np
import pandas as pd

from pipeline import ruta
from pipeline.cleaning import DatosLimpios
from pipeline.cutoff import vista_al_corte

ESQUEMA = {
    "alertas": """contrato_id TEXT PRIMARY KEY, fecha_corte TEXT, posicion INTEGER, puntaje REAL,
        nivel_riesgo TEXT, en_top INTEGER, segmento TEXT, segmento_nombre TEXT, motivo TEXT,
        factores TEXT, accion TEXT, prioridad TEXT, requiere_revision INTEGER, producto TEXT,
        pct_cobertura REAL, dias_sin_senal INTEGER, lat REAL, lon REAL""",
    "historial": """contrato_id TEXT, semana TEXT, dias_atraso INTEGER, km_dia REAL,
        dias_con_datos INTEGER, dias_sin_senal INTEGER, PRIMARY KEY (contrato_id, semana)""",
    "metricas_modelos": """modelo TEXT, algoritmo TEXT, recall_media REAL, recall_std REAL,
        recall_global REAL, pr_auc_media REAL, pr_auc_global REAL, n_cortes INTEGER,
        n_positivos INTEGER, tasa_base REAL, principal INTEGER, PRIMARY KEY (modelo, algoritmo)""",
    "metricas_cortes": """modelo TEXT, algoritmo TEXT, fecha_corte TEXT, n INTEGER,
        positivos INTEGER, recall REAL, pr_auc REAL""",
    "documentos": "clave TEXT PRIMARY KEY, valor TEXT",
}


def historial_semanal(datos: DatosLimpios, contratos_id, corte: pd.Timestamp, semanas: int = 12) -> pd.DataFrame:
    """Resumen semanal por contrato, también a través de la función central de corte."""
    vista = vista_al_corte(datos, contratos_id, corte)

    def semana_de(fechas: pd.Series) -> pd.Series:
        indice = ((corte - fechas).dt.days - 1) // 7  # 0 = semana anterior al corte
        return corte - pd.to_timedelta((indice + 1) * 7, unit="D")

    diario = vista.diario.assign(semana=semana_de(vista.diario["fecha"]))
    diario["km_valido"] = diario["km"].where(diario["dia_valido"])
    uso = diario.groupby(["contrato_id", "semana"]).agg(
        km_dia=("km_valido", "mean"), dias_con_datos=("dia_valido", "sum"), dias_sin_senal=("sin_senal", "sum")
    ).reset_index()
    pagos = vista.estados.assign(semana=semana_de(vista.estados["fecha_medicion"]))
    pagos = pagos.groupby(["contrato_id", "semana"])["dias_atraso"].max().reset_index()
    tabla = uso.merge(pagos, on=["contrato_id", "semana"], how="outer")
    return tabla[tabla["semana"] >= corte - pd.Timedelta(weeks=semanas)].sort_values(["contrato_id", "semana"])


def _nativo(valor):
    """Convierte tipos de numpy/pandas a tipos que SQLite entiende (NaN -> NULL)."""
    if isinstance(valor, (list, dict)):
        return json.dumps(valor, ensure_ascii=False)
    if pd.isna(valor):
        return None
    if isinstance(valor, pd.Timestamp):
        return valor.date().isoformat()
    if isinstance(valor, (bool, np.bool_)):
        return int(valor)
    if isinstance(valor, np.generic):
        return valor.item()
    return valor


def guardar(cfg: dict, tablas: dict[str, pd.DataFrame], documentos: dict) -> str:
    """Reemplaza todo el contenido en una sola transacción (seguro aunque el servidor esté leyendo)."""
    destino = ruta(cfg["salidas"]["base_datos"])
    destino.parent.mkdir(parents=True, exist_ok=True)
    conexion = sqlite3.connect(destino, isolation_level=None, timeout=30)
    try:
        conexion.execute("BEGIN IMMEDIATE")
        for nombre, columnas_sql in ESQUEMA.items():
            conexion.execute(f"DROP TABLE IF EXISTS {nombre}")
            conexion.execute(f"CREATE TABLE {nombre} ({columnas_sql})")
        for nombre, tabla in tablas.items():
            columnas = [fila[1] for fila in conexion.execute(f"PRAGMA table_info({nombre})")]
            if nombre == "alertas":
                tabla = tabla.assign(**{c: None for c in ("lat", "lon") if c not in tabla})
            marcas = ",".join("?" * len(columnas))
            conexion.executemany(
                f"INSERT INTO {nombre} ({','.join(columnas)}) VALUES ({marcas})",
                [[_nativo(v) for v in fila] for fila in tabla[columnas].itertuples(index=False, name=None)],
            )
        conexion.executemany(
            "INSERT INTO documentos VALUES (?, ?)",
            [(clave, json.dumps(valor, ensure_ascii=False, default=str)) for clave, valor in documentos.items()],
        )
        conexion.execute("COMMIT")
    except Exception:
        conexion.execute("ROLLBACK")
        raise
    finally:
        conexion.close()
    return str(destino)
