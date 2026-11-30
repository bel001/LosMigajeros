"""Montos y supuestos del negocio. config.yaml da el valor inicial; lo editado en pantalla se guarda en la base
local (no en config.yaml, que va a git). Solo gerencia puede cambiarlos."""
from __future__ import annotations

import json

import yaml
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app import RAIZ, auth, db
from app.dependencias import Identidad, base, configuracion

rutas = APIRouter(prefix="/api")


class Ajustes(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    cuota_semanal_promedio: float | None = Field(default=None, gt=0, le=1_000_000)
    costo_por_gestion: float | None = Field(default=None, ge=0, le=1_000_000)
    tasa_recuperacion_gestion: float | None = Field(default=None, ge=0, le=1)
    costo_sistema: float | None = Field(default=None, ge=0, le=100_000_000)
    gestores: int | None = Field(default=None, ge=1, le=1000)
    llamadas_por_dia: int | None = Field(default=None, ge=1, le=1000)
    dias_por_semana: int | None = Field(default=None, ge=1, le=7)


def negocio(cfg: dict) -> dict:
    """Valores del negocio en un archivo local opcional (fuera de git)."""
    camino = RAIZ / cfg["datos"]["negocio"]
    if not camino.is_file():
        return {}
    return yaml.safe_load(camino.read_text(encoding="utf-8")) or {}


def leer(conexion, cfg: dict) -> dict:
    """Prioridad: lo escrito en pantalla > archivo local del negocio > config.yaml.

    El archivo local con datos del negocio nunca se aplica a datos ficticios.
    """
    ficticios = db.leer_meta(conexion).get("origen") == "demo"
    local = {} if ficticios else negocio(cfg).get("montos", {})
    valores = {**cfg["montos"], **cfg["calculadora"], **local}
    valores.update({f["clave"]: json.loads(f["valor"]) for f in conexion.execute("SELECT * FROM ajustes")})
    for clave, inicial in cfg["calculadora"].items():  # los supuestos operativos nunca quedan vacíos
        if valores[clave] is None:
            valores[clave] = inicial
    return valores


def _ver(peticion: Request, conexion=Depends(base)) -> Identidad:
    usuario = peticion.state.usuario
    identidad = Identidad(usuario, conexion) if usuario else None
    if identidad is None or not (identidad.puede("negocio.editar") or identidad.puede("operaciones.ver")):
        raise HTTPException(403, "Tu rol no permite esta acción.")
    return identidad


@rutas.get("/ajustes")
def ver(conexion=Depends(base), cfg=Depends(configuracion), quien: Identidad = Depends(_ver)):
    ficticios = db.leer_meta(conexion).get("origen") == "demo"
    return {**leer(conexion, cfg), "cuota_rango": None if ficticios else negocio(cfg).get("cuota_rango"),
            "editable": quien.puede("negocio.editar")}


@rutas.put("/ajustes")
def guardar(cambios: Ajustes, conexion=Depends(base), cfg=Depends(configuracion), quien: Identidad = Depends(_ver)):
    """Solo cambia lo enviado. Un valor null deja el campo vacío."""
    quien.exigir("negocio.editar")
    enviados = cambios.model_dump(exclude_unset=True)
    conexion.executemany("INSERT OR REPLACE INTO ajustes VALUES (?, ?)",
                         [(k, json.dumps(v)) for k, v in enviados.items()])
    auth.registrar_evento(conexion, quien.usuario, "negocio.ajustes", ", ".join(sorted(enviados)))
    return leer(conexion, cfg)
