"""API de solo lectura sobre la base que escribe el pipeline, y servidor del frontend.

    uvicorn backend.main:app          (escucha solo en 127.0.0.1)
"""
from __future__ import annotations

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from pipeline import RAIZ, cargar_config, ruta

cfg = cargar_config()

# Sin /docs: esa página carga recursos de internet y aquí todo debe quedarse en local.
app = FastAPI(title="Alertas tempranas de cobranza", docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=cfg["servidor"]["hosts_permitidos"])


@app.middleware("http")
async def cabeceras_de_seguridad(peticion: Request, siguiente):
    respuesta = await siguiente(peticion)
    respuesta.headers["Cache-Control"] = "no-store"  # datos confidenciales: no cachear
    respuesta.headers["X-Content-Type-Options"] = "nosniff"
    respuesta.headers["Referrer-Policy"] = "no-referrer"
    respuesta.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; frame-ancestors 'self'"
    return respuesta


def consultar(sql: str, parametros: tuple = ()) -> list[dict]:
    base = ruta(cfg["salidas"]["base_datos"])
    if not base.exists():
        raise HTTPException(503, "Aún no hay resultados. Ejecuta: python run_pipeline.py")
    try:
        with closing(sqlite3.connect(f"{base.as_uri()}?mode=ro", uri=True, timeout=10)) as conexion:
            conexion.row_factory = sqlite3.Row
            return [dict(fila) for fila in conexion.execute(sql, parametros)]
    except sqlite3.OperationalError as error:
        raise HTTPException(503, f"No se pudo leer la base ({error}). Ejecuta: python run_pipeline.py") from error


def documento(clave: str):
    filas = consultar("SELECT valor FROM documentos WHERE clave = ?", (clave,))
    return json.loads(filas[0]["valor"]) if filas else None


def _alerta(fila: dict) -> dict:
    fila["factores"] = json.loads(fila["factores"])
    fila["en_top"] = bool(fila["en_top"])
    fila["requiere_revision"] = bool(fila["requiere_revision"])
    return fila


@app.get("/api/alertas")
def alertas(segmento: str | None = None, riesgo: Literal["alto", "medio", "bajo"] | None = None):
    condiciones, parametros = [], []
    if segmento:
        condiciones.append("segmento = ?")
        parametros.append(segmento)
    if riesgo:
        condiciones.append("nivel_riesgo = ?")
        parametros.append(riesgo)
    donde = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""  # solo cláusulas fijas; valores parametrizados
    filas = [_alerta(f) for f in consultar(f"SELECT * FROM alertas {donde} ORDER BY posicion", tuple(parametros))]
    return {"meta": documento("meta"), "total": len(filas), "alertas": filas}


@app.get("/api/contrato/{contrato_id}")
def contrato(contrato_id: str):
    filas = consultar("SELECT * FROM alertas WHERE contrato_id = ?", (contrato_id,))
    if not filas:
        raise HTTPException(404, "Contrato no incluido en el corte actual")
    historial = consultar(
        "SELECT semana, dias_atraso, km_dia, dias_con_datos, dias_sin_senal FROM historial "
        "WHERE contrato_id = ? ORDER BY semana",
        (contrato_id,),
    )
    return {"meta": documento("meta"), "alerta": _alerta(filas[0]), "historial": historial}


@app.get("/api/metricas")
def metricas():
    return {
        "meta": documento("meta"),
        "modelos": consultar("SELECT * FROM metricas_modelos ORDER BY algoritmo, recall_media DESC"),
        "cortes": consultar("SELECT * FROM metricas_cortes ORDER BY fecha_corte, modelo, algoritmo"),
        "comparacion": documento("comparacion"),
        "comparaciones": documento("comparaciones"),
    }


@app.get("/api/resumen")
def resumen():
    """Solo agregados: es lo único que usa la página de presentación."""
    conteo = lambda columna, extra="": {
        f["clave"]: f["n"]
        for f in consultar(f"SELECT {columna} AS clave, COUNT(*) AS n FROM alertas {extra} GROUP BY {columna}")
    }
    return {
        "meta": documento("meta"),
        "universo": documento("universo_actual"),
        "por_riesgo": conteo("nivel_riesgo"),
        "por_segmento": conteo("segmento", "WHERE en_top = 1"),
        "comparacion": documento("comparacion"),
        "evidencia": documento("evidencia"),
        "calidad_datos": documento("calidad_datos"),
    }


# Se monta al final para que /api tenga prioridad.
app.mount("/", StaticFiles(directory=RAIZ / "frontend", html=True), name="frontend")
