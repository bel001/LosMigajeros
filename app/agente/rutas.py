"""Rutas del Copilot. Todo se ejecuta con los permisos de la persona autenticada."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import db, ficha, gestiones, propuestas, reloj
from app.agente import determinista, herramientas, orquestador, politicas
from app.dependencias import Identidad, base, configuracion, requiere

rutas = APIRouter(prefix="/api")


def _sin_datos_personales(texto: str) -> None:
    try:
        gestiones.NuevaGestion.sin_datos_personales(texto)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@rutas.get("/agente/estado")
def estado(conexion=Depends(base), cfg=Depends(configuracion),
           quien: Identidad = Depends(requiere("agente.consultar"))):
    ctx = herramientas.Contexto(conexion, cfg, quien, escritura=True)
    return {**orquestador.estado(conexion), "ejemplos": list(determinista.EJEMPLOS),
            "herramientas": [{"nombre": n, "descripcion": herramientas.HERRAMIENTAS[n][1],
                              "escribe": herramientas.HERRAMIENTAS[n][3] is not None}
                             for n in herramientas.disponibles(ctx)]}


class Consulta(BaseModel):
    pregunta: str = Field(min_length=3, max_length=400)
    ref: int | None = None


@rutas.post("/agente/consulta")
def consulta(datos: Consulta, conexion=Depends(base), cfg=Depends(configuracion),
             quien: Identidad = Depends(requiere("agente.consultar"))):
    _sin_datos_personales(datos.pregunta)
    if datos.ref is not None:
        ficha.buscar_caso(conexion, datos.ref, quien.contratos("agente.consultar"))
    return orquestador.consultar(conexion, cfg, datos.pregunta, quien, datos.ref)


@rutas.get("/clientes/{ref}/copiloto")
def ver(ref: int, conexion=Depends(base), cfg=Depends(configuracion),
        quien: Identidad = Depends(requiere("ficha.ver"))):
    """Lo que ya se hizo: última ejecución, propuestas del contrato y acciones permitidas ahora."""
    caso = ficha.buscar_caso(conexion, ref, quien.contratos("ficha.ver"))
    if caso["grupo_piloto"] == "control":
        return {"control": True, "propuestas": [], "ejecucion": None, "permitidas": []}
    filas = db.filas(conexion, "SELECT * FROM propuestas WHERE id_contrato = ? AND contexto = ? ORDER BY id DESC "
                               "LIMIT 10", (caso["id_contrato"], reloj.contexto(conexion)))
    ultima = conexion.execute(
        "SELECT * FROM agente_ejecuciones WHERE id_contrato = ? AND contexto = ? AND pregunta IS NULL "
        "ORDER BY id DESC LIMIT 1", (caso["id_contrato"], reloj.contexto(conexion))).fetchone()
    return {
        "control": False,
        "propuestas": [propuestas.vista(conexion, cfg, p, {caso["id_contrato"]: ref}, quien) for p in filas],
        "ejecucion": ultima and {"modo": ultima["modo"], "modelo": ultima["modelo"], "nota": ultima["nota"],
                                 "creado": ultima["creado"], "pasos": json.loads(ultima["pasos"])},
        "permitidas": politicas.permitidas(cfg, politicas.hechos(conexion, cfg, caso)),
    }


@rutas.post("/clientes/{ref}/analizar")
def analizar(ref: int, conexion=Depends(base), cfg=Depends(configuracion),
             quien: Identidad = Depends(requiere("propuesta.crear"))):
    ficha.buscar_caso(conexion, ref, quien.contratos("propuesta.crear"))
    return orquestador.analizar(conexion, cfg, ref, quien)


class Manual(BaseModel):
    accion: str = Field(max_length=60)
    razon: str = Field(min_length=5, max_length=600)


@rutas.post("/clientes/{ref}/propuestas", status_code=201)
def proponer(ref: int, datos: Manual, conexion=Depends(base), cfg=Depends(configuracion),
             quien: Identidad = Depends(requiere("propuesta.crear"))):
    """Propuesta escrita por una persona: nace como borrador y pasa por las mismas políticas y aprobación."""
    caso = ficha.buscar_caso(conexion, ref, quien.contratos("propuesta.crear"))
    _sin_datos_personales(datos.razon)
    numero = propuestas.crear(conexion, cfg, caso, datos.accion, datos.razon, ["escrita por una persona"],
                              "Persona", quien.usuario, estado="borrador")
    return propuestas.una(conexion, cfg, numero, quien)
