"""Administración: usuarios, permisos, auditoría y estado técnico. Sin montos ni datos de clientes."""
from __future__ import annotations

import json
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app import asignacion, auth, db, permisos, reglas, reloj, ruta_base
from app.agente import llm
from app.dependencias import Identidad, base, configuracion, requiere

rutas = APIRouter(prefix="/api")


@rutas.get("/admin/usuarios")
def usuarios(conexion=Depends(base), quien: Identidad = Depends(requiere("usuarios.administrar"))):
    filas = db.filas(conexion, "SELECT id, correo, nombre, rol, equipo, activo, demo FROM usuarios ORDER BY rol, id")
    return {"usuarios": filas, "roles": permisos.ROLES,
            "equipos": sorted({f["equipo"] for f in filas if f["equipo"]})}


class Alta(BaseModel):
    correo: str = Field(max_length=120)
    nombre: str = Field(min_length=2, max_length=80)
    rol: str = Field(max_length=20)
    equipo: str | None = Field(default=None, max_length=40)
    clave: str = Field(max_length=200)


@rutas.post("/admin/usuarios", status_code=201)
def crear(datos: Alta, conexion=Depends(base), quien: Identidad = Depends(requiere("usuarios.administrar"))):
    try:
        numero = auth.crear_usuario(conexion, datos.correo, datos.nombre, datos.rol, datos.equipo, datos.clave,
                                    demo=db.leer_meta(conexion).get("origen") == "demo")
    except auth.ErrorDeAcceso as error:
        raise HTTPException(error.codigo, str(error)) from error
    auth.registrar_evento(conexion, quien.usuario, "usuarios.alta", f"usuario {numero}", f"rol {datos.rol}")
    if datos.rol == "ejecutivo":
        asignacion.repartir(conexion)
    return {"id": numero}


class Cambio(BaseModel):
    rol: str | None = Field(default=None, max_length=20)
    equipo: str | None = Field(default=None, max_length=40)
    activo: bool | None = None
    clave: str | None = Field(default=None, max_length=200)


@rutas.put("/admin/usuarios/{numero}")
def modificar(numero: int, datos: Cambio, conexion=Depends(base),
              quien: Identidad = Depends(requiere("usuarios.administrar"))):
    actual = auth.usuario_por_id(conexion, numero)
    if actual is None:
        raise HTTPException(404, "No existe ese usuario.")
    if numero == quien["id"]:
        raise HTTPException(409, "No puedes cambiar tu propio rol, estado o contraseña desde aquí.")
    rol = datos.rol or actual["rol"]
    equipo = (datos.equipo if datos.equipo is not None else actual["equipo"]) or None
    activo = actual["activo"] if datos.activo is None else int(datos.activo)
    if rol not in permisos.ROLES or (rol in ("ejecutivo", "supervisor") and not equipo):
        raise HTTPException(422, "Rol desconocido o falta el equipo.")
    if actual["rol"] == "admin" and (rol != "admin" or not activo) and conexion.execute(
            "SELECT COUNT(*) FROM usuarios WHERE rol = 'admin' AND activo = 1").fetchone()[0] <= 1:
        raise HTTPException(409, "Debe quedar al menos un administrador activo.")
    conexion.execute("UPDATE usuarios SET rol = ?, equipo = ?, activo = ? WHERE id = ?",
                     (rol, equipo, activo, numero))
    if datos.clave:
        try:
            auth.cambiar_clave(conexion, numero, datos.clave)
        except auth.ErrorDeAcceso as error:
            raise HTTPException(error.codigo, str(error)) from error
    auth.revocar_de(conexion, numero)  # los permisos nuevos rigen desde ya
    if rol != "ejecutivo" or equipo != actual["equipo"] or not activo:
        conexion.execute("DELETE FROM asignaciones WHERE ejecutivo_id = ?", (numero,))
        conexion.execute("DELETE FROM plan_dia WHERE ejecutivo_id = ? AND fecha >= ?",
                         (numero, reloj.hoy(conexion).isoformat()))
    asignacion.repartir(conexion)
    cambios = [k for k, v in datos.model_dump().items() if v is not None]
    auth.registrar_evento(conexion, quien.usuario, "usuarios.cambio", f"usuario {numero}", ", ".join(cambios))
    return auth.publico(auth.usuario_por_id(conexion, numero))


@rutas.get("/admin/permisos")
def matriz(quien: Identidad = Depends(requiere("usuarios.administrar"))):
    return {"roles": permisos.ROLES, "matriz": permisos.tabla()}


@rutas.get("/admin/auditoria")
def auditoria(conexion=Depends(base), quien: Identidad = Depends(requiere("auditoria.ver"))):
    filas = db.filas(conexion, "SELECT a.creado, a.accion, a.objeto, a.detalle, a.rol, u.nombre FROM auditoria a "
                               "LEFT JOIN usuarios u ON u.id = a.usuario_id ORDER BY a.id DESC LIMIT 200")
    return {"eventos": filas}


@rutas.get("/modelo")
def modelo(conexion=Depends(base), cfg=Depends(configuracion), quien: Identidad = Depends(requiere("modelo.ver"))):
    meta = db.leer_meta(conexion)
    return {"modelo": db.modelo_activo(conexion), "fecha_corte": meta["fecha_corte"],
            "importado_en": meta["importado_en"], "origen": meta.get("origen"),
            "avisos": json.loads(meta["avisos"]), "faltantes": json.loads(meta["faltantes"]),
            "reglas": reglas.publicas(cfg), "regla_importada": meta.get("regla"),
            "regla_coincide": meta.get("regla") == cfg["reglas"]["id"]}


@rutas.get("/admin/sistema")
def sistema(peticion: Request, conexion=Depends(base), cfg=Depends(configuracion),
            quien: Identidad = Depends(requiere("sistema.ver"))):
    cuenta = lambda sql: conexion.execute(sql).fetchone()[0]
    try:
        ia = llm.configuracion()
        ia = {"configurado": ia is not None, "proveedor": ia and ia["proveedor"], "modelo": ia and ia["modelo"],
              "nota": None if ia else "Sin modelo de lenguaje: el Copilot usa reglas."}
    except llm.ErrorLLM as error:
        ia = {"configurado": False, "proveedor": None, "modelo": None, "nota": str(error)}
    sincronizacion = conexion.execute("SELECT creado, sentido, nuevas, rechazadas FROM erp_sincronizaciones "
                                      "ORDER BY id DESC LIMIT 1").fetchone()
    contratos = cuenta("SELECT COUNT(*) FROM contratos")
    return {
        "servicios": [
            {"nombre": "Base de datos local", "estado": "operativa",
             "detalle": f"{ruta_base(cfg).stat().st_size // 1024} KB"},
            {"nombre": "Servidor", "estado": "solo este equipo (127.0.0.1)",
             "detalle": "HTTPS" if cfg["servidor"].get("https") else "sin HTTPS: no exponer en red"},
            {"nombre": "ERP", "estado": "integración preparada, sin ERP conectado"
             if sincronizacion is None else "con intercambios registrados",
             "detalle": "conector REST con credencial" if os.environ.get("PULSE_ERP_TOKEN")
             else "sin credencial de conector"},
        ],
        "ia": ia,
        "calidad": {
            "contratos": contratos,
            "con_historial": cuenta("SELECT COUNT(DISTINCT id_contrato) FROM historial"),
            "con_gps": cuenta("SELECT COUNT(DISTINCT id_contrato) FROM gps"),
            "semanas_gps_sin_senal": cuenta("SELECT COUNT(*) FROM gps WHERE puntos = 0"),
            "sin_responsable": cuenta("SELECT COUNT(*) FROM alertas WHERE id_contrato NOT IN "
                                      "(SELECT id_contrato FROM asignaciones)"),
        },
        "ultima_sincronizacion": dict(sincronizacion) if sincronizacion else None,
        "reloj": reloj.estado(conexion),
    }
