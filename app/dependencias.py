"""Dependencias compartidas por las rutas: configuración, base, identidad y alcance."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request

from app import db, permisos, ruta_base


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


class Identidad:
    """Quién hace la petición y sobre qué contratos puede hacer una acción."""

    def __init__(self, usuario: dict, conexion):
        self.usuario, self._conexion = usuario, conexion

    def __getitem__(self, clave):
        return self.usuario[clave]

    def puede(self, accion: str) -> bool:
        return permisos.alcance(self.usuario["rol"], accion) is not None

    def exigir(self, accion: str) -> None:
        if not self.puede(accion):
            raise HTTPException(403, "Tu rol no permite esta acción.")

    def contratos(self, accion: str) -> set[str] | None:
        """Contratos alcanzables para la acción. None = sin restricción por contrato (solo para el conector ERP)."""
        self.exigir(accion)
        alcance = permisos.alcance(self.usuario["rol"], accion)
        if self.usuario.get("servicio"):
            return None
        if alcance == "propios":
            sql, valor = "ejecutivo_id = ?", self.usuario["id"]
        elif alcance == "equipo":
            sql, valor = "equipo = ?", self.usuario["equipo"]
        else:
            return set()  # agregado y sistema: ningún contrato individual
        return {f[0] for f in self._conexion.execute(f"SELECT id_contrato FROM asignaciones WHERE {sql}", (valor,))}


def requiere(accion: str):
    """Dependencia de ruta: exige sesión (la pone el middleware) y el permiso. Lo no declarado se deniega."""

    def comprobar(peticion: Request, conexion=Depends(base)) -> Identidad:
        usuario = getattr(peticion.state, "usuario", None)
        if usuario is None:
            raise HTTPException(401, "Inicia sesión para continuar.")
        identidad = Identidad(usuario, conexion)
        identidad.exigir(accion)
        return identidad

    comprobar.accion = accion
    return comprobar


def requiere_sin_datos(accion: str):
    """Como `requiere`, para rutas que funcionan antes de la primera importación (p. ej. ejecutar el modelo)."""

    def comprobar(peticion: Request) -> dict:
        usuario = getattr(peticion.state, "usuario", None)
        if usuario is None:
            raise HTTPException(401, "Inicia sesión para continuar.")
        if permisos.alcance(usuario["rol"], accion) is None:
            raise HTTPException(403, "Tu rol no permite esta acción.")
        return usuario

    comprobar.accion = accion
    return comprobar
