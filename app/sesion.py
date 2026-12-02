"""Inicio y cierre de sesión, estado de la sesión y reloj operativo."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import auth, db, permisos, reglas, reloj
from app.dependencias import Identidad, base, configuracion, requiere

rutas = APIRouter(prefix="/api")


class Acceso(BaseModel):
    correo: str = Field(max_length=120)
    clave: str = Field(max_length=200)


class Rapido(BaseModel):
    correo: str = Field(max_length=120)


def _estado(conexion, cfg: dict, usuario: dict | None, csrf: str | None) -> dict:
    meta = db.leer_meta(conexion)
    demo = meta.get("origen") == "demo"
    salida = {"autenticado": usuario is not None, "demo": demo, "https": cfg["servidor"].get("https", False)}
    if demo:  # el acceso rápido existe SOLO con datos ficticios
        salida["accesos"] = [{"correo": c["correo"], "nombre": c["nombre"], "rol": c["rol"]}
                             for c in cfg["demo"]["cuentas"] if c.get("acceso_rapido")]
    if usuario is None:
        salida["sin_cuentas"] = not conexion.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone()
        return salida
    modelo = db.modelo_activo(conexion)
    return {
        **salida, "csrf": csrf,
        "usuario": {**auth.publico(usuario), "rol_nombre": permisos.ROLES[usuario["rol"]]},
        "permisos": permisos.de_rol(usuario["rol"]),
        "reloj": reloj.estado(conexion), "reglas": reglas.publicas(cfg),
        "fecha_corte": meta["fecha_corte"], "importado_en": meta["importado_en"],
        "modelo": {k: modelo.get(k) for k in ("version", "estado", "declarado")},
    }


@rutas.get("/sesion")
def sesion(peticion: Request, conexion=Depends(base), cfg=Depends(configuracion)):
    return _estado(conexion, cfg, peticion.state.usuario, getattr(peticion.state, "csrf", None))


def _abrir(conexion, cfg: dict, usuario: dict, token: str, csrf: str) -> JSONResponse:
    respuesta = JSONResponse(_estado(conexion, cfg, usuario, csrf))
    respuesta.set_cookie(
        "pulse_sesion", token, max_age=cfg["sesion"]["duracion_minutos"] * 60, httponly=True, samesite="strict",
        secure=cfg["servidor"].get("https", False), path="/")
    return respuesta


@rutas.post("/entrar")
def entrar(datos: Acceso, conexion=Depends(base), cfg=Depends(configuracion)):
    try:
        usuario, token, csrf = auth.entrar(conexion, cfg, datos.correo, datos.clave)
    except auth.ErrorDeAcceso as error:
        raise HTTPException(error.codigo, str(error)) from error
    return _abrir(conexion, cfg, usuario, token, csrf)


@rutas.post("/demo/entrar")
def entrar_demo(datos: Rapido, conexion=Depends(base), cfg=Depends(configuracion)):
    if db.leer_meta(conexion).get("origen") != "demo":
        raise HTTPException(404, "El acceso rápido solo existe en la demostración con datos ficticios.")
    permitidas = {c["correo"] for c in cfg["demo"]["cuentas"] if c.get("acceso_rapido")}
    fila = conexion.execute("SELECT * FROM usuarios WHERE correo = ? AND demo = 1 AND activo = 1",
                            (datos.correo,)).fetchone()
    if datos.correo not in permitidas or fila is None:
        raise HTTPException(404, "Esa cuenta de demostración no existe.")
    usuario = dict(fila)
    token, csrf = auth.abrir_sesion(conexion, cfg, usuario)
    auth.registrar_evento(conexion, usuario, "acceso.demo")
    return _abrir(conexion, cfg, usuario, token, csrf)


@rutas.post("/salir")
def salir(peticion: Request, conexion=Depends(base)):
    auth.cerrar(conexion, peticion.cookies.get("pulse_sesion"))
    auth.registrar_evento(conexion, peticion.state.usuario, "acceso.salida")
    respuesta = JSONResponse({"autenticado": False})
    respuesta.delete_cookie("pulse_sesion", path="/")
    return respuesta


class Reloj(BaseModel):
    modo: str = Field(max_length=20)
    fecha: str | None = Field(default=None, max_length=10)


@rutas.put("/reloj")
def cambiar_reloj(datos: Reloj, conexion=Depends(base), quien: Identidad = Depends(requiere("reloj.cambiar"))):
    try:
        nuevo = reloj.fijar(conexion, datos.modo, datos.fecha)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    auth.registrar_evento(conexion, quien.usuario, "reloj.cambio", nuevo["modo"], nuevo["fecha"])
    return nuevo
