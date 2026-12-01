"""Propuestas de acción y su aprobación.

propuesta → pendiente_aprobacion → aprobada | rechazada → ejecutada

- Ninguna acción se ejecuta sin una aprobación registrada.
- Las acciones especiales las aprueba un supervisor distinto de quien las envió.
- "Ejecutar" significa que una persona registra lo que hizo: la app no envía mensajes ni cambia contratos.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import db, dominio, ficha, gestiones, usuarios
from app.dependencias import base, configuracion

rutas = APIRouter(prefix="/api")
ESTADOS = {"propuesta": "Propuesta", "pendiente_aprobacion": "Pendiente de aprobación", "aprobada": "Aprobada",
           "rechazada": "Rechazada", "ejecutada": "Ejecutada"}
ABIERTAS = ("propuesta", "pendiente_aprobacion", "aprobada")


def politica(cfg: dict, accion: str) -> dict:
    encontrada = next((p for p in cfg["politicas"] if p["id"] == accion), None)
    if encontrada is None:
        raise HTTPException(422, "Esa acción no está en las políticas de cobranza.")
    return encontrada


def _ahora() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _anotar(conexion, propuesta: int, estado: str, usuario: dict, comentario: str | None = None) -> None:
    conexion.execute(
        "INSERT INTO propuesta_eventos (propuesta_id, estado, usuario, rol, creado, comentario) VALUES (?,?,?,?,?,?)",
        (propuesta, estado, usuario["id"], usuario["rol"], _ahora(), comentario))


def abiertas_por_contrato(conexion) -> dict[str, dict]:
    """La propuesta abierta del corte actual de cada contrato."""
    corte = db.leer_meta(conexion)["fecha_corte"]
    marcas = ",".join("?" * len(ABIERTAS))
    filas = db.filas(conexion, f"SELECT * FROM propuestas WHERE fecha_corte = ? AND estado IN ({marcas})",
                     (corte, *ABIERTAS))
    return {f["id_contrato"]: f for f in filas}


def crear(conexion, cfg: dict, caso: dict, accion: str, razon: str, evidencia: list[str], origen: str,
          usuario: dict, permitidas: list[str]) -> int:
    """`permitidas` la calcula el motor de políticas con los datos del contrato: el servidor la exige."""
    if caso.get("grupo_piloto") == "control":
        raise HTTPException(409, "Contrato del grupo de control del piloto: sigue el proceso actual, sin propuestas.")
    regla = politica(cfg, accion)
    if accion not in permitidas:
        raise HTTPException(422, "Esa acción no está permitida para la situación actual de este contrato.")
    if caso["id_contrato"] in abiertas_por_contrato(conexion):
        raise HTTPException(409, "Este contrato ya tiene una propuesta abierta.")
    razon = " ".join(razon.split())[:600]
    if dominio.terminos_en(razon, cfg["terminos_prohibidos"]):
        raise HTTPException(422, "El texto contiene lenguaje no permitido.")
    try:
        numero = conexion.execute(
            "INSERT INTO propuestas (id_contrato, fecha_corte, accion, politica, requiere_supervisor, razon, "
            "evidencia, origen, estado, creado, creado_por) VALUES (?,?,?,?,?,?,?,?,'propuesta',?,?)",
            (caso["id_contrato"], db.leer_meta(conexion)["fecha_corte"], accion,
             f"{regla['politica']} · {regla['texto']}", int(regla["supervisor"]), razon,
             json.dumps(evidencia, ensure_ascii=False), origen, _ahora(), usuario["id"])).lastrowid
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, "Este contrato ya tiene una propuesta abierta.") from error
    _anotar(conexion, numero, "propuesta", usuario, origen)
    return numero


def _buscar(conexion, numero: int) -> dict:
    fila = conexion.execute("SELECT * FROM propuestas WHERE id = ?", (numero,)).fetchone()
    if fila is None:
        raise HTTPException(404, "No existe esa propuesta.")
    return dict(fila)


def _exigir(conexion, p: dict, estado: str) -> None:
    if p["estado"] != estado:
        raise HTTPException(409, f"La propuesta está «{ESTADOS[p['estado']]}»; se necesita «{ESTADOS[estado]}».")
    if p["fecha_corte"] != db.leer_meta(conexion)["fecha_corte"]:
        raise HTTPException(409, "La propuesta es de un corte anterior: vuelve a analizar el contrato.")


def _pasar(conexion, p: dict, nuevo: str, usuario: dict, comentario: str | None = None) -> None:
    # La condición sobre el estado anterior evita que dos peticiones simultáneas repitan el paso.
    cambio = conexion.execute("UPDATE propuestas SET estado = ? WHERE id = ? AND estado = ?",
                              (nuevo, p["id"], p["estado"]))
    if cambio.rowcount != 1:
        raise HTTPException(409, "La propuesta cambió mientras tanto. Vuelve a cargarla.")
    _anotar(conexion, p["id"], nuevo, usuario, comentario)


def enviar(conexion, numero: int, usuario: dict) -> None:
    p = _buscar(conexion, numero)
    _exigir(conexion, p, "propuesta")
    _pasar(conexion, p, "pendiente_aprobacion", usuario)


def decidir(conexion, numero: int, usuario: dict, aprobar: bool, comentario: str | None) -> None:
    p = _buscar(conexion, numero)
    _exigir(conexion, p, "pendiente_aprobacion")
    if p["requiere_supervisor"]:
        usuarios.exigir_supervisor(usuario)
        enviada = conexion.execute(
            "SELECT usuario FROM propuesta_eventos WHERE propuesta_id = ? AND estado = 'pendiente_aprobacion'",
            (numero,)).fetchone()
        if enviada and enviada["usuario"] == usuario["id"]:
            raise HTTPException(403, "Quien envía una acción especial no puede aprobarla.")
    comentario = " ".join((comentario or "").split())[:280] or None
    if not aprobar and not comentario:
        raise HTTPException(422, "Para rechazar hay que indicar el motivo.")
    if comentario:
        try:
            gestiones.NuevaGestion.sin_datos_personales(comentario)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
    _pasar(conexion, p, "aprobada" if aprobar else "rechazada", usuario, comentario)


def vista(conexion, cfg: dict, p: dict, refs: dict[str, int]) -> dict:
    regla = next((x for x in cfg["politicas"] if x["id"] == p["accion"]), {"nombre": p["accion"]})
    eventos_ = db.filas(conexion, "SELECT * FROM propuesta_eventos WHERE propuesta_id = ? ORDER BY id", (p["id"],))
    nombres = {u["id"]: u["nombre"] for u in cfg["usuarios"]}
    return {
        "id": p["id"], "ref": refs.get(p["id_contrato"]), "contrato": p["id_contrato"], "accion": p["accion"],
        "nombre": regla["nombre"], "politica": p["politica"], "requiere_supervisor": bool(p["requiere_supervisor"]),
        "razon": p["razon"], "evidencia": json.loads(p["evidencia"]), "origen": p["origen"], "estado": p["estado"],
        "estado_texto": ESTADOS[p["estado"]], "creado": p["creado"],
        "vigente": p["fecha_corte"] == db.leer_meta(conexion)["fecha_corte"],
        "historia": [{"estado": ESTADOS[e["estado"]], "responsable": nombres.get(e["usuario"], e["usuario"]),
                      "fecha": f"{dominio.texto_cuota(e['creado'][:10])}, {e['creado'][11:16]}",
                      "comentario": e["comentario"] if e["estado"] != "propuesta" else None} for e in eventos_],
    }


def una(conexion, cfg: dict, numero: int) -> dict:
    refs = {f["id_contrato"]: f["ref"] for f in conexion.execute("SELECT * FROM refs")}
    return vista(conexion, cfg, _buscar(conexion, numero), refs)


@rutas.get("/propuestas")
def listar(conexion=Depends(base), cfg=Depends(configuracion), usuario=Depends(usuarios.actual)):
    refs = {f["id_contrato"]: f["ref"] for f in conexion.execute("SELECT * FROM refs")}
    filas = db.filas(conexion, "SELECT * FROM propuestas ORDER BY id DESC LIMIT 200")
    lista = [vista(conexion, cfg, p, refs) for p in filas]
    return {"rol": usuario["rol"], "propuestas": lista,
            "conteos": {e: sum(p["estado"] == e and p["vigente"] for p in lista) for e in ESTADOS}}


class Decision(BaseModel):
    comentario: str | None = Field(default=None, max_length=280)


@rutas.post("/propuestas/{numero}/enviar")
def ruta_enviar(numero: int, conexion=Depends(base), cfg=Depends(configuracion), usuario=Depends(usuarios.actual)):
    enviar(conexion, numero, usuario)
    return una(conexion, cfg, numero)


@rutas.post("/propuestas/{numero}/aprobar")
def aprobar(numero: int, datos: Decision, conexion=Depends(base), cfg=Depends(configuracion),
            usuario=Depends(usuarios.actual)):
    decidir(conexion, numero, usuario, True, datos.comentario)
    return una(conexion, cfg, numero)


@rutas.post("/propuestas/{numero}/rechazar")
def rechazar(numero: int, datos: Decision, conexion=Depends(base), cfg=Depends(configuracion),
             usuario=Depends(usuarios.actual)):
    decidir(conexion, numero, usuario, False, datos.comentario)
    return una(conexion, cfg, numero)


@rutas.post("/propuestas/{numero}/ejecutar")
def ejecutar(numero: int, datos: gestiones.NuevaGestion, conexion=Depends(base), cfg=Depends(configuracion),
             usuario=Depends(usuarios.actual)):
    """Registra la gestión que la persona hizo con una propuesta aprobada."""
    p = _buscar(conexion, numero)
    _exigir(conexion, p, "aprobada")
    ref = conexion.execute("SELECT ref FROM refs WHERE id_contrato = ?", (p["id_contrato"],)).fetchone()["ref"]
    caso = ficha.buscar_caso(conexion, ref, cfg)
    _pasar(conexion, p, "ejecutada", usuario)
    gestion = gestiones.insertar(conexion, caso, datos, usuario)
    conexion.execute("UPDATE propuestas SET gestion_id = ? WHERE id = ?", (gestion, numero))
    return {**una(conexion, cfg, numero), "gestiones": gestiones.linea_de_tiempo(conexion, p["id_contrato"], cfg)}
