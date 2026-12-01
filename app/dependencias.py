"""Dependencias compartidas por las rutas."""
from fastapi import HTTPException, Request

from app import cargar_config, db, ruta_base


def configuracion(peticion: Request) -> dict:
    estado = peticion.app.state
    if not getattr(estado, "cfg_fija", True) and getattr(estado, "cfg_ruta", None):
        ruta = estado.cfg_ruta
        if ruta.is_file():
            mtime = ruta.stat().st_mtime
            if mtime != getattr(estado, "cfg_mtime", None):
                estado.cfg = cargar_config(ruta)
                estado.cfg_mtime = mtime
    return estado.cfg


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
