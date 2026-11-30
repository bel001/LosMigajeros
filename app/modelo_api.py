"""El modelo como API local (docs/API_MODELO.md). Solo administración. Nada sale de este equipo.

    POST /api/modelo/ejecutar   corre el mismo proceso por lotes que `python -m modelo.predecir`
    GET  /api/modelo/ultima     resumen de la última corrida (sin datos de contratos)
    GET  /api/modelo/entrega    descarga entrega.csv de la última corrida

Con la base de demostración solo se usan datos ficticios generados en el momento (o archivos subidos): nunca los de
datos_locales/. Las corridas ficticias y las reales se guardan en carpetas distintas.
"""
from __future__ import annotations

import base64
import binascii
import copy
import datetime as dt
import json
import logging
import shutil
import threading
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from app import RAIZ, auth, carpeta_local, db, reglas, ruta_base
from app.dependencias import configuracion, requiere_sin_datos
from app.esquema import ErrorDeDatos

rutas = APIRouter(prefix="/api/modelo")
EN_CURSO = threading.Lock()
PRESETS = RAIZ / "reglas"
MAXIMO_BASE64 = 40_000_000
NOMBRES = {"excel": "cuotas_y_pagos.xlsx", "gps": "gps_semanal.csv", "plantilla": "plantilla_predicciones.csv"}
permiso = requiere_sin_datos("modelo.ejecutar")


class Archivo(BaseModel):
    contenido_base64: str = Field(min_length=1, max_length=MAXIMO_BASE64)


class Corrida(BaseModel):
    model_config = ConfigDict(extra="forbid")
    regla: str | None = Field(None, pattern=r"^[a-z0-9][a-z0-9-]{0,60}$")
    excel: Archivo | None = None
    gps: Archivo | None = None
    plantilla: Archivo | None = None
    sin_plantilla: bool = False
    rapido: bool = False


def es_demo(cfg: dict) -> bool:
    with db.conectar(ruta_base(cfg)) as conexion:
        return db.leer_meta(conexion).get("origen") == "demo"


def _carpeta(cfg: dict, demo: bool) -> Path:
    return carpeta_local(cfg) / "salidas" / ("api-ficticia" if demo else "api")


def auditar(cfg: dict, usuario: dict, accion: str, objeto: str, detalle: str) -> None:
    with db.conectar(ruta_base(cfg)) as conexion:
        auth.registrar_evento(conexion, usuario, accion, objeto, detalle)


def _guardar_subidas(datos: Corrida, carpeta: Path) -> dict:
    shutil.rmtree(carpeta, ignore_errors=True)
    carpeta.mkdir(parents=True)
    rutas_ = {"excel": None, "gps": None, "plantilla": None}
    for clave, nombre in NOMBRES.items():
        archivo = getattr(datos, clave)
        if archivo is None:
            continue
        try:
            contenido = base64.b64decode(archivo.contenido_base64, validate=True)
        except (binascii.Error, ValueError):
            raise ErrorDeDatos(f"El archivo '{clave}' no está en base64.") from None
        rutas_[clave] = carpeta / nombre
        rutas_[clave].write_bytes(contenido)
    return rutas_


def _correr(cfg: dict, datos: Corrida, demo: bool) -> dict:
    try:
        from modelo import predecir, sintetico
    except ImportError as error:
        raise HTTPException(501, "Faltan las dependencias del modelo: pip install -r modelo/requirements.txt") from error
    cfg = copy.deepcopy(cfg)
    if datos.regla:
        preset = PRESETS / f"{datos.regla}.yaml"
        if not preset.is_file():
            raise reglas.ReglasInvalidas(f"No existe el preset reglas/{datos.regla}.yaml.")
        cfg = reglas.con_preset(cfg, preset)
    destino = _carpeta(cfg, demo)
    destino.mkdir(parents=True, exist_ok=True)

    if datos.excel:
        origen, entradas = "subidos", _guardar_subidas(datos, destino / "subidos")
    elif datos.gps or datos.plantilla:
        raise ErrorDeDatos("Si subes archivos, incluye también el Excel: no se mezclan con los del equipo.")
    elif demo:
        origen = "ficticios"
        cfg["reglas"]["contratos_esperados"] = None
        entradas = sintetico.generar(destino / "entradas", cfg, contratos=cfg["demo"].get("contratos_modelo", 120))
    else:
        necesarias = {"excel", "gps"} | (set() if datos.sin_plantilla else {"plantilla"})
        origen, entradas = "locales", predecir.entradas_locales(cfg, necesarias)
        if entradas["excel"] is None:
            raise ErrorDeDatos("No encontré el Excel de cuotas y pagos en datos_locales/.")
    if datos.sin_plantilla:
        entradas["plantilla"] = None
    resumen = predecir.ejecutar(cfg, salida=destino / cfg["reglas"]["id"], rapido=datos.rapido, **entradas)
    local = carpeta_local(cfg)
    resumen.update(creado=dt.datetime.now().isoformat(timespec="seconds"), origen_archivos=origen,
                   salida=Path(resumen["salida"]).relative_to(local).as_posix(), descarga="/api/modelo/entrega")
    resumen["entrega"] = f"{resumen['salida']}/entrega.csv"
    (destino / "ultima.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=1), encoding="utf-8")
    return resumen


def _ultima(cfg: dict) -> dict | None:
    ruta = _carpeta(cfg, es_demo(cfg)) / "ultima.json"
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@rutas.post("/ejecutar")
def ejecutar(datos: Corrida, peticion: Request, cfg=Depends(configuracion), usuario: dict = Depends(permiso)):
    if not EN_CURSO.acquire(blocking=False):
        raise HTTPException(409, "Ya hay una corrida del modelo en marcha.")
    try:
        demo = es_demo(cfg)
        try:
            resumen = _correr(cfg, datos, demo)
        except (ErrorDeDatos, reglas.ReglasInvalidas) as error:
            auditar(cfg, usuario, "modelo.ejecutar", datos.regla or cfg["reglas"]["id"], "rechazada")
            raise HTTPException(422, str(error)) from None
        except HTTPException:
            raise
        except Exception as error:  # sin el mensaje ni la traza: podrían citar datos
            logging.getLogger("pulse").error("El modelo falló: %s", type(error).__name__)
            auditar(cfg, usuario, "modelo.ejecutar", datos.regla or cfg["reglas"]["id"], "error")
            raise HTTPException(500, f"El modelo falló ({type(error).__name__}). Revisa los archivos de entrada.") \
                from None
        auditar(cfg, usuario, "modelo.ejecutar", resumen["regla"]["id"], f"ok · {resumen['origen_archivos']}")
        return resumen
    finally:
        EN_CURSO.release()


@rutas.get("/ultima")
def ultima(cfg=Depends(configuracion), usuario: dict = Depends(permiso)):
    return {"ultima": _ultima(cfg), "en_curso": EN_CURSO.locked()}


@rutas.get("/entrega")
def entrega(cfg=Depends(configuracion), usuario: dict = Depends(permiso)):
    resumen = _ultima(cfg)
    ruta = resumen and carpeta_local(cfg) / resumen["entrega"]
    if not resumen or not ruta.is_file():
        raise HTTPException(404, "Aún no hay una entrega generada.")
    auditar(cfg, usuario, "modelo.descargar", resumen["regla"]["id"], resumen["origen_archivos"])
    return FileResponse(ruta, media_type="text/csv", filename="entrega.csv")
