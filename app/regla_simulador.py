"""Probar un cambio de regla en la pantalla Reglas, solo con datos FICTICIOS (gerencia o administración).

    GET  /api/reglas/presets    los presets de reglas/
    POST /api/reglas/simular    ejecuta el modelo con la regla vigente y con un preset sobre los mismos datos ficticios

Devuelve solo cifras sumadas: cuántas alertas entran, cuántas salen y cómo cambia la tasa de eventos. No modifica la
base, la regla vigente ni ningún archivo real.
"""
from __future__ import annotations

import copy
import csv
import json
import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app import carpeta_local, modelo_api, reglas
from app.dependencias import configuracion, requiere_sin_datos
from app.esquema import ErrorDeDatos

rutas = APIRouter(prefix="/api/reglas")
permiso = requiere_sin_datos("reglas.simular")
NOTA = ("Datos ficticios generados en el momento: sirven para ver cómo se mueve el ranking, no para estimar cifras "
        "reales. No cambia la regla vigente.")


class Pedido(BaseModel):
    model_config = ConfigDict(extra="forbid")
    regla: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,60}$")


def _preset(cfg: dict, nombre: str) -> dict:
    ruta = modelo_api.PRESETS / f"{nombre}.yaml"
    if not ruta.is_file():
        raise reglas.ReglasInvalidas(f"No existe el preset reglas/{nombre}.yaml.")
    return reglas.con_preset(cfg, ruta)


@rutas.get("/presets")
def presets(cfg=Depends(configuracion), usuario: dict = Depends(permiso)):
    lista = []
    for ruta in sorted(modelo_api.PRESETS.glob("*.yaml")):
        try:
            r = reglas.con_preset(cfg, ruta)
        except reglas.ReglasInvalidas:
            continue
        t = reglas.textos(r)
        lista.append({"id": ruta.stem, "descripcion": r["reglas"]["descripcion"], "evento": t["evento"],
                      "alertas": t["alertas"], "filtro": t["filtro"], "horizonte_dias": r["reglas"]["horizonte_dias"]})
    return {"presets": lista}


def _correr(cfg: dict, entradas: dict, carpeta, cache: dict) -> dict:
    """Una corrida ligera del modelo. Se recuerda el resultado de cada regla mientras la app siga abierta."""
    from modelo import predecir

    clave = json.dumps([cfg["reglas"], cfg["demo"]["contratos_modelo"], str(carpeta)], sort_keys=True)
    if clave not in cache:
        cfg = copy.deepcopy(cfg)
        cfg["reglas"]["contratos_esperados"] = None
        salida = carpeta / cfg["reglas"]["id"]
        r = predecir.ejecutar(cfg, excel=entradas["excel"], gps=entradas["gps"], salida=salida, rapido=True)
        with open(salida / "bandeja_cobranzas.csv", encoding="utf-8", newline="") as f:
            alertados = [x["id_contrato"] for x in csv.DictReader(f)]
        with open(salida / "entrega.csv", encoding="utf-8-sig", newline="") as f:
            elegibles = [x["codigo_cliente"] for x in csv.DictReader(f)]
        cache[clave] = {"resumen": r, "alertados": set(alertados), "elegibles": set(elegibles)}
    return cache[clave]


def _publico(corrida: dict) -> dict:
    r = corrida["resumen"]
    return {"id": r["regla"]["id"], "descripcion": r["regla"]["descripcion"], "textos": r["textos_regla"],
            "filas": r["filas"], "alertas": r["alertas"], "tasa_eventos": r["tasa_eventos"],
            "recall": r["recall_medio_modelo"], "recall_regla_simple": r["recall_medio_regla_simple"],
            "regla_simple_gana": r["regla_simple_gana"], "avisos": r["avisos"]}


@rutas.post("/simular")
def simular(pedido: Pedido, peticion: Request, cfg=Depends(configuracion), usuario: dict = Depends(permiso)):
    if not modelo_api.es_demo(cfg):
        raise HTTPException(409, "La prueba de reglas solo funciona con datos ficticios.")
    try:
        from modelo import sintetico
    except ImportError as error:
        raise HTTPException(501, "Faltan las dependencias del modelo: pip install -r modelo/requirements.txt") from error
    if not modelo_api.EN_CURSO.acquire(blocking=False):
        raise HTTPException(409, "Ya hay una corrida del modelo en marcha.")
    try:
        inicio = time.perf_counter()
        nueva = _preset(cfg, pedido.regla)
        carpeta = carpeta_local(cfg) / "salidas" / "simulador"
        # Los mismos datos para las dos reglas (semilla fija); dependen de la fecha de corte vigente.
        datos = carpeta / "datos" / f"{cfg['reglas']['fecha_corte']}-{cfg['demo']['contratos_modelo']}"
        entradas = {"excel": datos / "ficticio_cuotas_pagos.xlsx", "gps": datos / "gps_semanal_ficticio.csv"}
        if not all(r.is_file() for r in entradas.values()):
            entradas = sintetico.generar(datos, cfg, contratos=cfg["demo"]["contratos_modelo"])
        cache = peticion.app.state.__dict__.setdefault("simulaciones", {})
        a = _correr(cfg, entradas, carpeta, cache)
        b = _correr(nueva, entradas, carpeta / "preset", cache)
    except (ErrorDeDatos, reglas.ReglasInvalidas) as error:
        raise HTTPException(422, str(error)) from None
    except Exception as error:
        logging.getLogger("pulse").error("La prueba de reglas falló: %s", type(error).__name__)
        raise HTTPException(500, f"No se pudo recalcular ({type(error).__name__}).") from None
    finally:
        modelo_api.EN_CURSO.release()
    modelo_api.auditar(cfg, usuario, "reglas.simular", pedido.regla, "datos ficticios")
    return {"ficticio": True, "nota": NOTA, "base": _publico(a), "nueva": _publico(b),
            "entran": len(b["alertados"] - a["alertados"]), "salen": len(a["alertados"] - b["alertados"]),
            "se_mantienen": len(a["alertados"] & b["alertados"]),
            "contratos_que_dejan_de_ser_elegibles": len(a["elegibles"] - b["elegibles"]),
            "contratos_nuevos_elegibles": len(b["elegibles"] - a["elegibles"]),
            "segundos": round(time.perf_counter() - inicio, 1)}
