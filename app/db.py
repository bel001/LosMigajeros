"""SQLite sin ORM. Las tablas del modelo se reemplazan en cada importación; las de trabajo se conservan.

Los registros de trabajo guardan su "contexto" (real, simulacion o demo): nunca se mezclan entre modos.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

TABLAS_MODELO = ["contratos", "alertas", "sorpresas", "cuotas", "historial", "gps", "evidencia"]
TABLAS_TRABAJO = ["gestiones", "piloto_asignacion", "piloto", "ajustes", "propuestas", "propuesta_eventos",
                  "agente_ejecuciones", "asignaciones", "plan_dia", "seguimientos", "casos_continuidad",
                  "continuidad_eventos", "erp_sincronizaciones"]
# Cuentas y auditoría: se conservan entre importaciones; se borran al cambiar entre datos ficticios y reales.
TABLAS_ACCESO = ["usuarios", "sesiones", "intentos", "auditoria"]
ABIERTAS = ("borrador", "propuesta", "pendiente_revision", "devuelta", "aprobada", "ejecutada", "en_seguimiento")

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
    duracion_min REAL, registrado_por TEXT, contexto TEXT NOT NULL DEFAULT 'real', usuario_id INTEGER,
    evento_id TEXT, propuesta_id INTEGER, riesgo_previo REAL, riesgo_cuota_previo REAL, dias_para_vencer INTEGER,
    politica TEXT);
CREATE TABLE IF NOT EXISTS ajustes (clave TEXT PRIMARY KEY, valor TEXT);
CREATE TABLE IF NOT EXISTS piloto (
    id INTEGER PRIMARY KEY AUTOINCREMENT, semilla INTEGER NOT NULL, inicio TEXT NOT NULL,
    fecha_corte TEXT NOT NULL, fin TEXT, contexto TEXT NOT NULL DEFAULT 'real',
    tipo TEXT NOT NULL DEFAULT 'intervencion', version_modelo TEXT, reglas TEXT);
CREATE TABLE IF NOT EXISTS piloto_asignacion (
    piloto_id INTEGER, id_contrato TEXT, grupo TEXT NOT NULL, pestana TEXT, riesgo REAL, fecha_corte TEXT,
    cuotas_esperadas INTEGER, PRIMARY KEY (piloto_id, id_contrato));

CREATE TABLE IF NOT EXISTS propuestas (
    id INTEGER PRIMARY KEY AUTOINCREMENT, id_contrato TEXT NOT NULL, fecha_corte TEXT NOT NULL, accion TEXT NOT NULL,
    politica TEXT NOT NULL, requiere_supervisor INTEGER NOT NULL, razon TEXT NOT NULL, evidencia TEXT NOT NULL,
    origen TEXT NOT NULL, estado TEXT NOT NULL, creado TEXT NOT NULL, creado_por TEXT NOT NULL, gestion_id INTEGER,
    contexto TEXT NOT NULL DEFAULT 'real', version_modelo TEXT, regla TEXT, aprobado_por TEXT, decidido_en TEXT,
    resultado_posterior TEXT, actualizado TEXT);
CREATE TABLE IF NOT EXISTS propuesta_eventos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, propuesta_id INTEGER NOT NULL, estado TEXT NOT NULL, usuario TEXT NOT NULL,
    rol TEXT NOT NULL, creado TEXT NOT NULL, comentario TEXT);
CREATE TABLE IF NOT EXISTS agente_ejecuciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT, id_contrato TEXT NOT NULL, creado TEXT NOT NULL, usuario TEXT NOT NULL,
    modo TEXT NOT NULL, modelo TEXT, pasos TEXT NOT NULL, nota TEXT, propuesta_id INTEGER,
    contexto TEXT NOT NULL DEFAULT 'real', pregunta TEXT, duracion_s REAL);

CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT, correo TEXT UNIQUE NOT NULL, nombre TEXT NOT NULL, rol TEXT NOT NULL,
    equipo TEXT, clave TEXT NOT NULL, activo INTEGER NOT NULL DEFAULT 1, creado TEXT NOT NULL,
    demo INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sesiones (
    huella TEXT PRIMARY KEY, usuario_id INTEGER NOT NULL, csrf TEXT NOT NULL, creado TEXT NOT NULL,
    expira TEXT NOT NULL, visto TEXT NOT NULL, revocada INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS intentos (id INTEGER PRIMARY KEY AUTOINCREMENT, correo TEXT NOT NULL, momento TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY AUTOINCREMENT, creado TEXT NOT NULL, usuario_id INTEGER, rol TEXT, accion TEXT NOT NULL,
    objeto TEXT, detalle TEXT);

CREATE TABLE IF NOT EXISTS asignaciones (
    id_contrato TEXT PRIMARY KEY, equipo TEXT NOT NULL, ejecutivo_id INTEGER NOT NULL, actualizado TEXT NOT NULL,
    motivo TEXT);
-- Plan persistente: un contrato, una sola vez por fecha.
CREATE TABLE IF NOT EXISTS plan_dia (
    id INTEGER PRIMARY KEY AUTOINCREMENT, contexto TEXT NOT NULL, fecha TEXT NOT NULL, id_contrato TEXT NOT NULL,
    ejecutivo_id INTEGER NOT NULL, tipo TEXT NOT NULL, orden INTEGER NOT NULL, creado TEXT NOT NULL, motivo TEXT,
    UNIQUE (contexto, fecha, id_contrato));
CREATE TABLE IF NOT EXISTS seguimientos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, contexto TEXT NOT NULL, id_contrato TEXT NOT NULL, fecha TEXT NOT NULL,
    motivo TEXT NOT NULL, propuesta_id INTEGER, creado_por INTEGER, creado TEXT NOT NULL, hecho_en TEXT);
CREATE TABLE IF NOT EXISTS casos_continuidad (
    contexto TEXT NOT NULL, id_contrato TEXT NOT NULL, estado TEXT NOT NULL, revision TEXT, actualizado TEXT NOT NULL,
    PRIMARY KEY (contexto, id_contrato));
CREATE TABLE IF NOT EXISTS continuidad_eventos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, contexto TEXT NOT NULL, id_contrato TEXT NOT NULL, estado TEXT NOT NULL,
    usuario_id INTEGER, creado TEXT NOT NULL, nota TEXT);
CREATE TABLE IF NOT EXISTS erp_sincronizaciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT, contexto TEXT NOT NULL, creado TEXT NOT NULL, usuario TEXT,
    sentido TEXT NOT NULL, recibidas INTEGER, nuevas INTEGER, repetidas INTEGER, rechazadas INTEGER, errores TEXT);
"""

# Bases creadas con versiones anteriores.
COLUMNAS_NUEVAS = [
    ("alertas", "caida_sostenida", "INTEGER"), ("historial", "refinanciada", "INTEGER"), ("gps", "puntos", "REAL"),
    ("gestiones", "fuente", "TEXT NOT NULL DEFAULT 'app'"),
    ("gestiones", "confirmado", "INTEGER NOT NULL DEFAULT 0"), ("gestiones", "monto_confirmado", "REAL"),
    ("gestiones", "confirmado_por", "TEXT"), ("gestiones", "confirmado_en", "TEXT"),
    ("gestiones", "duracion_min", "REAL"), ("gestiones", "registrado_por", "TEXT"),
    ("gestiones", "contexto", "TEXT NOT NULL DEFAULT 'real'"), ("gestiones", "usuario_id", "INTEGER"),
    ("gestiones", "evento_id", "TEXT"), ("gestiones", "propuesta_id", "INTEGER"),
    ("gestiones", "riesgo_previo", "REAL"), ("gestiones", "riesgo_cuota_previo", "REAL"),
    ("gestiones", "dias_para_vencer", "INTEGER"), ("gestiones", "politica", "TEXT"),
    ("piloto", "contexto", "TEXT NOT NULL DEFAULT 'real'"), ("piloto", "tipo", "TEXT NOT NULL DEFAULT 'intervencion'"),
    ("piloto", "version_modelo", "TEXT"), ("piloto", "reglas", "TEXT"),
    ("piloto_asignacion", "cuotas_esperadas", "INTEGER"),
    ("propuestas", "contexto", "TEXT NOT NULL DEFAULT 'real'"), ("propuestas", "version_modelo", "TEXT"),
    ("propuestas", "regla", "TEXT"), ("propuestas", "aprobado_por", "TEXT"), ("propuestas", "decidido_en", "TEXT"),
    ("propuestas", "resultado_posterior", "TEXT"), ("propuestas", "actualizado", "TEXT"),
    ("agente_ejecuciones", "contexto", "TEXT NOT NULL DEFAULT 'real'"), ("agente_ejecuciones", "pregunta", "TEXT"),
    ("agente_ejecuciones", "duracion_s", "REAL"),
]


def _migrar(conexion) -> None:
    for tabla, columna, definicion in COLUMNAS_NUEVAS:
        if columna not in [f[1] for f in conexion.execute(f"PRAGMA table_info({tabla})")]:
            conexion.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {definicion}")
    conexion.execute("UPDATE propuestas SET estado = 'pendiente_revision' WHERE estado = 'pendiente_aprobacion'")
    conexion.execute("DROP INDEX IF EXISTS una_propuesta_abierta")
    # Una sola propuesta activa por contrato, corte y modo, también con peticiones simultáneas.
    estados = ",".join(f"'{e}'" for e in ABIERTAS)
    conexion.execute("CREATE UNIQUE INDEX IF NOT EXISTS una_propuesta_activa ON propuestas "
                     f"(id_contrato, fecha_corte, contexto) WHERE estado IN ({estados})")


@contextmanager
def conectar(ruta: Path):
    """Conexión con transacción: confirma al salir bien y revierte ante cualquier error."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    # Cada petición usa su propia conexión, pero FastAPI puede repartir sus pasos entre hilos (uno a la vez).
    conexion = sqlite3.connect(ruta, timeout=10, check_same_thread=False)
    conexion.row_factory = sqlite3.Row
    try:
        version = conexion.execute("PRAGMA user_version").fetchone()[0]
        if version < 3:
            conexion.executescript(ESQUEMA)
            _migrar(conexion)
            conexion.execute("PRAGMA user_version = 3")
            conexion.commit()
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
