"""Rutas del Copilot."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import db, ficha, propuestas, usuarios
from app.agente import herramientas, orquestador, politicas
from app.dependencias import base, configuracion

rutas = APIRouter(prefix="/api")


@rutas.get("/agente/estado")
def estado(conexion=Depends(base), cfg=Depends(configuracion)):
    return {**orquestador.estado(conexion),
            "herramientas": [{"nombre": n, "descripcion": d} for n, (_, d, _p) in herramientas.HERRAMIENTAS.items()]}


@rutas.get("/clientes/{ref}/copiloto")
def ver(ref: int, conexion=Depends(base), cfg=Depends(configuracion), usuario=Depends(usuarios.actual)):
    """Lo que ya se hizo: última ejecución, propuestas del contrato y acciones permitidas ahora."""
    caso = ficha.buscar_caso(conexion, ref, cfg)
    if caso["grupo_piloto"] == "control":
        return {"control": True, "propuestas": [], "ejecucion": None, "permitidas": []}
    filas = db.filas(conexion, "SELECT * FROM propuestas WHERE id_contrato = ? ORDER BY id DESC LIMIT 10",
                     (caso["id_contrato"],))
    ultima = conexion.execute("SELECT * FROM agente_ejecuciones WHERE id_contrato = ? ORDER BY id DESC LIMIT 1",
                              (caso["id_contrato"],)).fetchone()
    ctx = herramientas.Contexto(conexion, cfg, usuario, ref)
    return {
        "control": False, "propuestas": [propuestas.vista(conexion, cfg, p, {caso["id_contrato"]: ref})
                                         for p in filas],
        "ejecucion": ultima and {"modo": ultima["modo"], "modelo": ultima["modelo"], "nota": ultima["nota"],
                                 "creado": ultima["creado"], "pasos": json.loads(ultima["pasos"])},
        "permitidas": politicas.permitidas(cfg, ctx.hechos(caso)),
    }


@rutas.post("/clientes/{ref}/analizar")
def analizar(ref: int, conexion=Depends(base), cfg=Depends(configuracion), usuario=Depends(usuarios.actual)):
    ficha.buscar_caso(conexion, ref)
    return orquestador.analizar(conexion, cfg, ref, usuario)


class Manual(BaseModel):
    accion: str = Field(max_length=60)
    razon: str = Field(min_length=5, max_length=600)


@rutas.post("/clientes/{ref}/propuestas", status_code=201)
def proponer(ref: int, datos: Manual, conexion=Depends(base), cfg=Depends(configuracion),
             usuario=Depends(usuarios.actual)):
    """Propuesta escrita por una persona: pasa por las mismas políticas y la misma aprobación."""
    caso = ficha.buscar_caso(conexion, ref, cfg)
    ctx = herramientas.Contexto(conexion, cfg, usuario, ref)
    disponibles = [a["accion"] for a in politicas.permitidas(cfg, ctx.hechos(caso))]
    from app import gestiones

    try:
        gestiones.NuevaGestion.sin_datos_personales(datos.razon)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    numero = propuestas.crear(conexion, cfg, caso, datos.accion, datos.razon, ["escrita por una persona"],
                              "Persona", usuario, disponibles)
    return propuestas.una(conexion, cfg, numero)
