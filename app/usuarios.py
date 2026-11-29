"""Roles de DEMOSTRACIÓN: se elige un usuario ficticio, sin contraseña.

El servidor valida qué puede hacer cada rol, pero NO comprueba la identidad: cualquiera con acceso al equipo
puede elegir cualquier usuario. Antes de producción se necesita autenticación real (ver docs/SEGURIDAD.md).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from app.dependencias import configuracion

rutas = APIRouter(prefix="/api")
CABECERA = "x-usuario"


def actual(peticion: Request, cfg=Depends(configuracion)) -> dict:
    usuarios = {u["id"]: u for u in cfg["usuarios"]}
    pedido = peticion.headers.get(CABECERA) or cfg["usuarios"][0]["id"]
    if pedido not in usuarios:
        raise HTTPException(403, "Usuario no reconocido.")
    return usuarios[pedido]


def exigir_supervisor(usuario: dict) -> None:
    if usuario["rol"] != "supervisor":
        raise HTTPException(403, "Esta acción requiere a un supervisor.")


@rutas.get("/usuarios")
def listar(peticion: Request, cfg=Depends(configuracion)):
    return {"usuarios": cfg["usuarios"], "actual": actual(peticion, cfg)["id"], "demostracion": True}
