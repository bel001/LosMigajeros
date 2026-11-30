"""Propuestas de intervención y su aprobación.

borrador / propuesta → pendiente_revision → aprobada | rechazada | devuelta
devuelta → (corregida) → pendiente_revision
aprobada → ejecutada → en_seguimiento → cerrada

- Nada se ejecuta sin una aprobación registrada.
- Las acciones especiales las aprueba un supervisor distinto de quien las creó y de quien las envió.
- Un cambio de acción o de razón después de aprobar anula la aprobación.
- "Ejecutar" significa que una persona registra lo que hizo: la app no envía mensajes ni cambia contratos.
"""
from __future__ import annotations

import json
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import auth, bandeja, db, dominio, ficha, gestiones, reloj
from app.agente import politicas
from app.dependencias import Identidad, base, configuracion, requiere

rutas = APIRouter(prefix="/api")
ESTADOS = {
    "borrador": "Borrador", "propuesta": "Propuesta generada", "pendiente_revision": "Pendiente de revisión",
    "aprobada": "Aprobada", "rechazada": "Rechazada", "devuelta": "Devuelta para corrección",
    "ejecutada": "Ejecutada", "en_seguimiento": "En seguimiento", "cerrada": "Cerrada",
}
ABIERTAS = db.ABIERTAS
EDITABLES = ("borrador", "propuesta", "devuelta", "aprobada", "pendiente_revision")
RESULTADOS = {"cumplida": "Se logró", "sin_cambio": "Sin cambio", "incumplida": "No se logró",
              "escalada": "Escalada"}


def politica(cfg: dict, accion: str) -> dict:
    encontrada = next((p for p in cfg["politicas"] if p["id"] == accion), None)
    if encontrada is None:
        raise HTTPException(422, "Esa acción no está en las políticas de cobranza.")
    return encontrada


def _anotar(conexion, propuesta: int, estado: str, usuario: dict, comentario: str | None = None) -> None:
    ahora = reloj.ahora(conexion)
    conexion.execute(
        "INSERT INTO propuesta_eventos (propuesta_id, estado, usuario, rol, creado, comentario) VALUES (?,?,?,?,?,?)",
        (propuesta, estado, str(usuario.get("id")), usuario.get("rol"), ahora, comentario))
    conexion.execute("UPDATE propuestas SET actualizado = ? WHERE id = ?", (ahora, propuesta))
    auth.registrar_evento(conexion, usuario, f"propuesta.{estado}", f"propuesta {propuesta}")


def abiertas_por_contrato(conexion) -> dict[str, dict]:
    """La propuesta activa del corte y modo actuales de cada contrato."""
    marcas = ",".join("?" * len(ABIERTAS))
    filas = db.filas(
        conexion, f"SELECT * FROM propuestas WHERE fecha_corte = ? AND contexto = ? AND estado IN ({marcas})",
        (db.leer_meta(conexion)["fecha_corte"], reloj.contexto(conexion), *ABIERTAS))
    return {f["id_contrato"]: f for f in filas}


def _texto_valido(cfg: dict, texto: str, maximo: int = 600) -> str:
    texto = " ".join(texto.split())[:maximo]
    if dominio.terminos_en(texto, cfg["terminos_prohibidos"]):
        raise HTTPException(422, "El texto contiene lenguaje no permitido.")
    return texto


def _permitida(conexion, cfg: dict, caso: dict, accion: str) -> dict:
    if caso.get("grupo_piloto") == "control":
        raise HTTPException(409, "Contrato del grupo de control del piloto: sigue el proceso actual, sin propuestas.")
    regla = politica(cfg, accion)
    disponibles = [a["accion"] for a in politicas.permitidas(cfg, politicas.hechos(conexion, cfg, caso))]
    if accion not in disponibles:
        raise HTTPException(422, "Esa acción no está permitida para la situación actual de este contrato.")
    return regla


def crear(conexion, cfg: dict, caso: dict, accion: str, razon: str, evidencia: list[str], origen: str,
          usuario: dict, estado: str = "propuesta") -> int:
    """El motor de políticas decide si la acción está permitida: el servidor siempre la exige."""
    regla = _permitida(conexion, cfg, caso, accion)
    if caso["id_contrato"] in abiertas_por_contrato(conexion):
        raise HTTPException(409, "Este contrato ya tiene una propuesta abierta.")
    razon = _texto_valido(cfg, razon)
    ahora = reloj.ahora(conexion)
    try:
        numero = conexion.execute(
            "INSERT INTO propuestas (id_contrato, fecha_corte, accion, politica, requiere_supervisor, razon, "
            "evidencia, origen, estado, creado, creado_por, contexto, version_modelo, regla, actualizado) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (caso["id_contrato"], db.leer_meta(conexion)["fecha_corte"], accion,
             f"{regla['politica']} · {regla['texto']}", int(regla["supervisor"]), razon,
             json.dumps(evidencia, ensure_ascii=False), origen, estado, ahora, str(usuario.get("id")),
             reloj.contexto(conexion), db.modelo_activo(conexion).get("version"), cfg["reglas"]["id"],
             ahora)).lastrowid
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, "Este contrato ya tiene una propuesta abierta.") from error
    _anotar(conexion, numero, estado, usuario, origen)
    return numero


def _buscar(conexion, numero: int, quien: Identidad, accion: str) -> dict:
    """La propuesta, solo si es del modo actual y de un contrato que la persona alcanza."""
    fila = conexion.execute("SELECT * FROM propuestas WHERE id = ? AND contexto = ?",
                            (numero, reloj.contexto(conexion))).fetchone()
    permitidos = quien.contratos(accion)
    if fila is None or (permitidos is not None and fila["id_contrato"] not in permitidos):
        raise HTTPException(404, "No existe esa propuesta en tu cartera.")
    return dict(fila)


def _exigir(conexion, p: dict, estados: tuple[str, ...]) -> None:
    if p["estado"] not in estados:
        esperados = " o ".join(f"«{ESTADOS[e]}»" for e in estados)
        raise HTTPException(409, f"La propuesta está «{ESTADOS[p['estado']]}»; se necesita {esperados}.")
    if p["fecha_corte"] != db.leer_meta(conexion)["fecha_corte"]:
        raise HTTPException(409, "La propuesta es de un corte anterior: vuelve a analizar el contrato.")


def _pasar(conexion, p: dict, nuevo: str, usuario: dict, comentario: str | None = None) -> None:
    # La condición sobre el estado anterior evita que dos peticiones simultáneas repitan el paso.
    cambio = conexion.execute("UPDATE propuestas SET estado = ? WHERE id = ? AND estado = ?",
                              (nuevo, p["id"], p["estado"]))
    if cambio.rowcount != 1:
        raise HTTPException(409, "La propuesta cambió mientras tanto. Vuelve a cargarla.")
    _anotar(conexion, p["id"], nuevo, usuario, comentario)


def _enviada_por(conexion, numero: int) -> str | None:
    fila = conexion.execute(
        "SELECT usuario FROM propuesta_eventos WHERE propuesta_id = ? AND estado = 'pendiente_revision' "
        "ORDER BY id DESC LIMIT 1", (numero,)).fetchone()
    return fila["usuario"] if fila else None


def puede_decidir(conexion, p: dict, usuario: dict) -> tuple[bool, str]:
    if not p["requiere_supervisor"]:
        return True, ""
    if usuario["rol"] != "supervisor":
        return False, "Es una acción especial: la aprueba supervisión."
    yo = str(usuario["id"])
    if yo in (p["creado_por"], _enviada_por(conexion, p["id"])):
        return False, "Quien crea o envía una acción especial no puede aprobarla."
    return True, ""


def _comentario(cfg: dict, texto: str | None, obligatorio: bool) -> str | None:
    texto = _texto_valido(cfg, texto or "", 280) or None
    if obligatorio and not texto:
        raise HTTPException(422, "Hay que indicar el motivo.")
    if texto:
        try:
            gestiones.NuevaGestion.sin_datos_personales(texto)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
    return texto


def vista(conexion, cfg: dict, p: dict, refs: dict[str, int], quien: Identidad | None = None) -> dict:
    regla = next((x for x in cfg["politicas"] if x["id"] == p["accion"]), {"nombre": p["accion"]})
    historia = db.filas(conexion, "SELECT * FROM propuesta_eventos WHERE propuesta_id = ? ORDER BY id", (p["id"],))
    nombres = {str(f[0]): f[1] for f in conexion.execute("SELECT id, nombre FROM usuarios")}
    vigente = p["fecha_corte"] == db.leer_meta(conexion)["fecha_corte"]
    salida = {
        "id": p["id"], "ref": refs.get(p["id_contrato"]), "contrato": p["id_contrato"], "accion": p["accion"],
        "nombre": regla["nombre"], "politica": p["politica"], "requiere_supervisor": bool(p["requiere_supervisor"]),
        "razon": p["razon"], "evidencia": json.loads(p["evidencia"]), "origen": p["origen"], "estado": p["estado"],
        "estado_texto": ESTADOS[p["estado"]], "creado": p["creado"], "vigente": vigente,
        "solicitante": nombres.get(p["creado_por"], "Sin dato"), "aprobador": nombres.get(p["aprobado_por"]),
        "version_modelo": p["version_modelo"], "regla": p["regla"],
        "resultado": RESULTADOS.get(p["resultado_posterior"]),
        "historia": [{"estado": ESTADOS.get(e["estado"], e["estado"]),
                      "responsable": nombres.get(e["usuario"], "Sin dato"),
                      "fecha": f"{dominio.texto_cuota(e['creado'][:10])}, {e['creado'][11:16]}",
                      "comentario": e["comentario"] if e["estado"] not in ("propuesta", "borrador") else None}
                     for e in historia],
        "puede": {}, "impedimento": None,
    }
    if quien and vigente:
        estado = p["estado"]
        crea, aprueba = quien.puede("propuesta.crear"), quien.puede("propuesta.aprobar")
        decide, motivo = puede_decidir(conexion, p, quien.usuario) if aprueba else (False, "")
        salida["puede"] = {
            "editar": crea and estado in EDITABLES, "enviar": crea and estado in ("borrador", "propuesta", "devuelta"),
            "decidir": decide and estado == "pendiente_revision",
            "ejecutar": quien.puede("gestion.registrar") and estado == "aprobada",
            "cerrar": crea and estado in ("ejecutada", "en_seguimiento"),
        }
        if estado == "pendiente_revision" and not decide:
            salida["impedimento"] = motivo or "Pendiente de quien puede aprobar."
    return salida


def _refs(conexion) -> dict[str, int]:
    return {f["id_contrato"]: f["ref"] for f in conexion.execute("SELECT * FROM refs")}


def una(conexion, cfg: dict, numero: int, quien: Identidad | None = None) -> dict:
    fila = conexion.execute("SELECT * FROM propuestas WHERE id = ?", (numero,)).fetchone()
    if fila is None:
        raise HTTPException(404, "No existe esa propuesta.")
    return vista(conexion, cfg, dict(fila), _refs(conexion), quien)


def listado(conexion, cfg: dict, quien: Identidad, accion: str = "cartera.ver") -> list[dict]:
    permitidos = quien.contratos(accion)
    filas = db.filas(conexion, "SELECT * FROM propuestas WHERE contexto = ? ORDER BY id DESC LIMIT 500",
                     (reloj.contexto(conexion),))
    refs = _refs(conexion)
    return [vista(conexion, cfg, p, refs, quien) for p in filas
            if permitidos is None or p["id_contrato"] in permitidos]


@rutas.get("/propuestas")
def listar(conexion=Depends(base), cfg=Depends(configuracion), quien: Identidad = Depends(requiere("cartera.ver"))):
    lista = listado(conexion, cfg, quien)
    return {"rol": quien["rol"], "propuestas": lista,
            "conteos": {e: sum(p["estado"] == e and p["vigente"] for p in lista) for e in ESTADOS}}


class Edicion(BaseModel):
    accion: str = Field(max_length=60)
    razon: str = Field(min_length=5, max_length=600)


@rutas.put("/propuestas/{numero}")
def editar(numero: int, datos: Edicion, conexion=Depends(base), cfg=Depends(configuracion),
           quien: Identidad = Depends(requiere("propuesta.crear"))):
    p = _buscar(conexion, numero, quien, "propuesta.crear")
    _exigir(conexion, p, EDITABLES)
    razon = _texto_valido(cfg, datos.razon)
    _comentario(cfg, razon[:280], False)
    ref = _refs(conexion)[p["id_contrato"]]
    regla = _permitida(conexion, cfg, ficha.buscar_caso(conexion, ref), datos.accion)
    if (datos.accion, razon) == (p["accion"], p["razon"]):
        return una(conexion, cfg, numero, quien)
    # Cambio material: si ya estaba aprobada o en revisión, vuelve a empezar y hay que aprobarla de nuevo.
    nuevo = "propuesta" if p["estado"] in ("aprobada", "pendiente_revision") else p["estado"]
    cambio = conexion.execute(
        "UPDATE propuestas SET accion = ?, razon = ?, politica = ?, requiere_supervisor = ?, estado = ?, "
        "aprobado_por = NULL, decidido_en = NULL, creado_por = ? WHERE id = ? AND estado = ?",
        (datos.accion, razon, f"{regla['politica']} · {regla['texto']}", int(regla["supervisor"]), nuevo,
         str(quien["id"]), numero, p["estado"]))
    if cambio.rowcount != 1:
        raise HTTPException(409, "La propuesta cambió mientras tanto. Vuelve a cargarla.")
    _anotar(conexion, numero, nuevo, quien.usuario, "Modificada: requiere nueva aprobación")
    return una(conexion, cfg, numero, quien)


@rutas.post("/propuestas/{numero}/enviar")
def enviar(numero: int, conexion=Depends(base), cfg=Depends(configuracion),
           quien: Identidad = Depends(requiere("propuesta.crear"))):
    p = _buscar(conexion, numero, quien, "propuesta.crear")
    _exigir(conexion, p, ("borrador", "propuesta", "devuelta"))
    _pasar(conexion, p, "pendiente_revision", quien.usuario)
    return una(conexion, cfg, numero, quien)


class Decision(BaseModel):
    comentario: str | None = Field(default=None, max_length=280)


def _decidir(conexion, cfg: dict, numero: int, quien: Identidad, destino: str, texto: str | None) -> dict:
    p = _buscar(conexion, numero, quien, "propuesta.aprobar")
    _exigir(conexion, p, ("pendiente_revision",))
    puede, motivo = puede_decidir(conexion, p, quien.usuario)
    if not puede:
        raise HTTPException(403, motivo)
    comentario = _comentario(cfg, texto, destino != "aprobada")
    _pasar(conexion, p, destino, quien.usuario, comentario)
    conexion.execute("UPDATE propuestas SET aprobado_por = ?, decidido_en = ? WHERE id = ?",
                     (str(quien["id"]) if destino == "aprobada" else None, reloj.ahora(conexion), numero))
    return una(conexion, cfg, numero, quien)


@rutas.post("/propuestas/{numero}/aprobar")
def aprobar(numero: int, datos: Decision, conexion=Depends(base), cfg=Depends(configuracion),
            quien: Identidad = Depends(requiere("propuesta.aprobar"))):
    return _decidir(conexion, cfg, numero, quien, "aprobada", datos.comentario)


@rutas.post("/propuestas/{numero}/rechazar")
def rechazar(numero: int, datos: Decision, conexion=Depends(base), cfg=Depends(configuracion),
             quien: Identidad = Depends(requiere("propuesta.aprobar"))):
    return _decidir(conexion, cfg, numero, quien, "rechazada", datos.comentario)


@rutas.post("/propuestas/{numero}/devolver")
def devolver(numero: int, datos: Decision, conexion=Depends(base), cfg=Depends(configuracion),
             quien: Identidad = Depends(requiere("propuesta.aprobar"))):
    return _decidir(conexion, cfg, numero, quien, "devuelta", datos.comentario)


@rutas.post("/propuestas/{numero}/ejecutar")
def ejecutar(numero: int, datos: gestiones.NuevaGestion, conexion=Depends(base), cfg=Depends(configuracion),
             quien: Identidad = Depends(requiere("gestion.registrar"))):
    """Registra la gestión que la persona hizo con una propuesta aprobada."""
    p = _buscar(conexion, numero, quien, "gestion.registrar")
    _exigir(conexion, p, ("aprobada",))
    caso = ficha.buscar_caso(conexion, _refs(conexion)[p["id_contrato"]])
    _pasar(conexion, p, "ejecutada", quien.usuario)
    gestion = gestiones.insertar(conexion, cfg, caso, datos, quien.usuario, propuesta=p)
    conexion.execute("UPDATE propuestas SET gestion_id = ? WHERE id = ?", (gestion, numero))
    seguimiento = ficha.seguimiento(conexion, p["id_contrato"], cfg)
    if seguimiento:
        _pasar(conexion, {**p, "estado": "ejecutada"}, "en_seguimiento", quien.usuario,
               f"Revisar el {seguimiento['revisar']}")
    return {**una(conexion, cfg, numero, quien), "seguimiento": seguimiento,
            "gestiones": gestiones.linea_de_tiempo(conexion, p["id_contrato"], cfg)}


class Cierre(BaseModel):
    resultado: str = Field(max_length=20)
    comentario: str | None = Field(default=None, max_length=280)


@rutas.post("/propuestas/{numero}/cerrar")
def cerrar(numero: int, datos: Cierre, conexion=Depends(base), cfg=Depends(configuracion),
           quien: Identidad = Depends(requiere("propuesta.crear"))):
    p = _buscar(conexion, numero, quien, "propuesta.crear")
    _exigir(conexion, p, ("ejecutada", "en_seguimiento"))
    if datos.resultado not in RESULTADOS:
        raise HTTPException(422, f"El resultado debe ser uno de: {', '.join(RESULTADOS)}.")
    comentario = _comentario(cfg, datos.comentario, datos.resultado != "cumplida")
    _pasar(conexion, p, "cerrada", quien.usuario, f"{RESULTADOS[datos.resultado]}. {comentario or ''}".strip())
    conexion.execute("UPDATE propuestas SET resultado_posterior = ? WHERE id = ?", (datos.resultado, numero))
    conexion.execute("UPDATE seguimientos SET hecho_en = ? WHERE propuesta_id = ? AND hecho_en IS NULL",
                     (reloj.ahora(conexion), numero))
    return una(conexion, cfg, numero, quien)


def casos_pendientes_de_supervision(conexion, ids: set[str] | None) -> list[str]:
    casos = bandeja.casos(conexion, ids)
    return [c for c, p in abiertas_por_contrato(conexion).items()
            if c in casos and p["estado"] == "pendiente_revision" and p["requiere_supervisor"]]
