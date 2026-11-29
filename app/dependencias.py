"""Dependencias compartidas por las rutas."""
from fastapi import HTTPException, Request

from app import db, ruta_base


def configuracion(peticion: Request) -> dict:
    return peticion.app.state.cfg


def base(peticion: Request):
    """Conexión transaccional a la base; 503 claro si aún no se importó nada."""
    ruta = ruta_base(peticion.app.state.cfg)
    sin_datos = HTTPException(503, "Aún no hay datos. Ejecuta: python -m app.importar --demo")
    if not ruta.exists():
        raise sin_datos
    with db.conectar(ruta) as conexion:
        if "fecha_corte" not in db.leer_meta(conexion):
            raise sin_datos
        yield conexion
