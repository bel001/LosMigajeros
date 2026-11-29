"""SQLite sin ORM. Las tablas del modelo se reemplazan en cada importación;
las de trabajo (gestiones, ajustes, piloto) se conservan."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

TABLAS_MODELO = ["contratos", "alertas", "sorpresas", "cuotas", "historial", "gps", "evidencia"]
TABLAS_TRABAJO = ["gestiones", "piloto_asignacion", "piloto", "ajustes", "propuestas", "propuesta_eventos",
                  "agente_ejecuciones"]

ESQUEMA = """
CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor TEXT);
-- 'ref' es el identificador que viaja en las URL: así los códigos de cliente no quedan en registros.
CREATE TABLE IF NOT EXISTS refs (ref INTEGER PRIMARY KEY AUTOINCREMENT, id_contrato TEXT UNIQUE NOT NULL);

CREATE TABLE IF NOT EXISTS contratos (id_contrato TEXT PRIMARY KEY, fecha_corte TEXT, probabilidad REAL);
CREATE TABLE IF NOT EXISTS alertas (
    id_contrato TEXT PRIMARY KEY, riesgo REAL, grupo TEXT, proxima_cuota TEXT, riesgo_proxima REAL,
    motivo_principal TEXT, otros_motivos TEXT, meta TEXT, riesgo_con_meta REAL, ruta TEXT, accion TEXT,
    caida_sostenida INTEGER);
CREATE TABLE IF NOT EXISTS sorpresas (
    id_contrato TEXT PRIMARY KEY, riesgo REAL, proxima_cuota TEXT, senal_principal TEXT,
    otras_senales TEXT, accion TEXT);
CREATE TABLE IF NOT EXISTS cuotas (
    id_contrato TEXT, n_cuota INTEGER, vence TEXT, p REAL, PRIMARY KEY (id_contrato, n_cuota));
CREATE TABLE IF NOT EXISTS historial (
    id_contrato TEXT, n_cuota INTEGER, fecha_esperada TEXT, n_pagos INTEGER, fecha_primer_pago TEXT,
    fecha_completada TEXT, dias_primer_pago INTEGER, dias_atraso INTEGER, sin_pagos INTEGER,
    refinanciada INTEGER, PRIMARY KEY (id_contrato, n_cuota));
CREATE TABLE IF NOT EXISTS gps (
    id_contrato TEXT, semana TEXT, km REAL, horas REAL, puntos REAL, PRIMARY KEY (id_contrato, semana));
CREATE TABLE IF NOT EXISTS evidencia (nombre TEXT PRIMARY KEY, filas TEXT);

CREATE TABLE IF NOT EXISTS gestiones (
    id INTEGER PRIMARY KEY AUTOINCREMENT, id_contrato TEXT NOT NULL, fecha_corte TEXT, creado TEXT NOT NULL,
    canal TEXT NOT NULL, resultado TEXT NOT NULL, promesa_fecha TEXT, monto REAL, nota TEXT,
    grupo_piloto TEXT, es_ejemplo INTEGER NOT NULL DEFAULT 0, fuente TEXT NOT NULL DEFAULT 'app',
    confirmado INTEGER NOT NULL DEFAULT 0, monto_confirmado REAL, confirmado_por TEXT, confirmado_en TEXT,
    duracion_min REAL, registrado_por TEXT);
CREATE TABLE IF NOT EXISTS ajustes (clave TEXT PRIMARY KEY, valor TEXT);
CREATE TABLE IF NOT EXISTS propuestas (
    id INTEGER PRIMARY KEY AUTOINCREMENT, id_contrato TEXT NOT NULL, fecha_corte TEXT NOT NULL, accion TEXT NOT NULL,
    politica TEXT NOT NULL, requiere_supervisor INTEGER NOT NULL, razon TEXT NOT NULL, evidencia TEXT NOT NULL,
    origen TEXT NOT NULL, estado TEXT NOT NULL, creado TEXT NOT NULL, creado_por TEXT NOT NULL, gestion_id INTEGER);
-- Una sola propuesta abierta por contrato y corte, también con peticiones simultáneas.
CREATE UNIQUE INDEX IF NOT EXISTS una_propuesta_abierta ON propuestas (id_contrato, fecha_corte)
    WHERE estado IN ('propuesta', 'pendiente_aprobacion', 'aprobada');
CREATE TABLE IF NOT EXISTS propuesta_eventos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, propuesta_id INTEGER NOT NULL, estado TEXT NOT NULL, usuario TEXT NOT NULL,
    rol TEXT NOT NULL, creado TEXT NOT NULL, comentario TEXT);
CREATE TABLE IF NOT EXISTS agente_ejecuciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT, id_contrato TEXT NOT NULL, creado TEXT NOT NULL, usuario TEXT NOT NULL,
    modo TEXT NOT NULL, modelo TEXT, pasos TEXT NOT NULL, nota TEXT, propuesta_id INTEGER);
CREATE TABLE IF NOT EXISTS piloto (
    id INTEGER PRIMARY KEY AUTOINCREMENT, semilla INTEGER NOT NULL, inicio TEXT NOT NULL,
    fecha_corte TEXT NOT NULL, fin TEXT);
CREATE TABLE IF NOT EXISTS piloto_asignacion (
    piloto_id INTEGER, id_contrato TEXT, grupo TEXT NOT NULL, pestana TEXT, riesgo REAL, fecha_corte TEXT,
    PRIMARY KEY (piloto_id, id_contrato));
"""


COLUMNAS_NUEVAS = [("gestiones", "fuente", "TEXT NOT NULL DEFAULT 'app'"),
                   ("alertas", "caida_sostenida", "INTEGER"),
                   ("historial", "refinanciada", "INTEGER"),
                   ("gps", "puntos", "REAL"),
                   ("gestiones", "confirmado", "INTEGER NOT NULL DEFAULT 0"),
                   ("gestiones", "monto_confirmado", "REAL"), ("gestiones", "confirmado_por", "TEXT"),
                   ("gestiones", "confirmado_en", "TEXT"), ("gestiones", "duracion_min", "REAL"),
                   ("gestiones", "registrado_por", "TEXT")]


@contextmanager
def conectar(ruta: Path):
    """Conexión con transacción: confirma al salir bien y revierte ante cualquier error."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    # Cada petición usa su propia conexión, pero FastAPI puede repartir sus pasos entre hilos (uno a la vez).
    conexion = sqlite3.connect(ruta, timeout=10, check_same_thread=False)
    conexion.row_factory = sqlite3.Row
    try:
        conexion.executescript(ESQUEMA)
        for tabla, columna, definicion in COLUMNAS_NUEVAS:  # bases creadas con versiones anteriores
            if columna not in [f[1] for f in conexion.execute(f"PRAGMA table_info({tabla})")]:
                conexion.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {definicion}")
        with conexion:
            yield conexion
    finally:
        conexion.close()


def filas(conexion, sql: str, parametros: tuple = ()) -> list[dict]:
    return [dict(f) for f in conexion.execute(sql, parametros)]


def leer_meta(conexion) -> dict[str, str]:
    return {f["clave"]: f["valor"] for f in conexion.execute("SELECT clave, valor FROM meta")}


def modelo_activo(conexion) -> dict:
    """Versión, estado y límites del modelo importado (vacío si la base es anterior)."""
    return json.loads(leer_meta(conexion).get("modelo") or "{}")


def guardar_meta(conexion, **valores) -> None:
    conexion.executemany("INSERT OR REPLACE INTO meta VALUES (?, ?)", [(k, str(v)) for k, v in valores.items()])
