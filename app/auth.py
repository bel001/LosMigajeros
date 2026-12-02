"""Usuarios, contraseñas (Argon2id) y sesiones revocables guardadas en la base local."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app import db, permisos

HASHER = PasswordHasher()  # Argon2id con los parámetros recomendados por la biblioteca
_SEÑUELO = HASHER.hash("contraseña-que-no-es-de-nadie")  # para tardar igual si el correo no existe
LARGO_MINIMO = 10


class ErrorDeAcceso(Exception):
    def __init__(self, mensaje: str, codigo: int = 401):
        super().__init__(mensaje)
        self.codigo = codigo


def _ahora() -> dt.datetime:
    return dt.datetime.now()  # hora real: nunca la del reloj operativo


def _texto(momento: dt.datetime) -> str:
    return momento.isoformat(timespec="seconds")


def _huella(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalizar_correo(correo: str) -> str:
    return correo.strip().lower()


def registrar_evento(conexion, usuario: dict | None, accion: str, objeto: str = "", detalle: str = "") -> None:
    """Auditoría técnica: quién hizo qué. No se escriben cifras ni datos del cliente."""
    conexion.execute(
        "INSERT INTO auditoria (creado, usuario_id, rol, accion, objeto, detalle) VALUES (?,?,?,?,?,?)",
        (_texto(_ahora()), usuario and usuario.get("id"), usuario and usuario.get("rol"), accion, objeto,
         detalle[:300]))


def publico(usuario: dict) -> dict:
    return {k: usuario[k] for k in ("id", "correo", "nombre", "rol", "equipo", "activo")}


def crear_usuario(conexion, correo: str, nombre: str, rol: str, equipo: str | None, clave: str,
                  demo: bool = False) -> int:
    correo = normalizar_correo(correo)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", correo):
        raise ErrorDeAcceso("El correo no es válido.", 422)
    if rol not in permisos.ROLES:
        raise ErrorDeAcceso("Rol desconocido.", 422)
    equipo = (equipo or "").strip() or None
    if rol in ("ejecutivo", "supervisor") and not equipo:
        raise ErrorDeAcceso("Ejecutivos y supervisores necesitan un equipo.", 422)
    if len(clave) < LARGO_MINIMO:
        raise ErrorDeAcceso(f"La contraseña debe tener al menos {LARGO_MINIMO} caracteres.", 422)
    if conexion.execute("SELECT 1 FROM usuarios WHERE correo = ?", (correo,)).fetchone():
        raise ErrorDeAcceso("Ya existe un usuario con ese correo.", 409)
    return conexion.execute(
        "INSERT INTO usuarios (correo, nombre, rol, equipo, clave, activo, creado, demo) VALUES (?,?,?,?,?,1,?,?)",
        (correo, " ".join(nombre.split())[:80] or correo, rol, equipo, HASHER.hash(clave), _texto(_ahora()),
         int(demo))).lastrowid


def usuario_por_id(conexion, numero: int) -> dict | None:
    fila = conexion.execute("SELECT * FROM usuarios WHERE id = ?", (numero,)).fetchone()
    return dict(fila) if fila else None


def abrir_sesion(conexion, cfg: dict, usuario: dict) -> tuple[str, str]:
    """Devuelve (token de la cookie, token CSRF). En la base solo queda la huella del token."""
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    ahora = _ahora()
    conexion.execute(
        "INSERT INTO sesiones (huella, usuario_id, csrf, creado, expira, visto, revocada) VALUES (?,?,?,?,?,?,0)",
        (_huella(token), usuario["id"], csrf, _texto(ahora),
         _texto(ahora + dt.timedelta(minutes=cfg["sesion"]["duracion_minutos"])), _texto(ahora)))
    return token, csrf


def entrar(conexion, cfg: dict, correo: str, clave: str) -> tuple[dict, str, str]:
    correo = normalizar_correo(correo)
    reglas = cfg["sesion"]
    desde = _texto(_ahora() - dt.timedelta(minutes=reglas["ventana_intentos_minutos"]))
    fallos = conexion.execute("SELECT COUNT(*) FROM intentos WHERE correo = ? AND momento > ?",
                              (correo, desde)).fetchone()[0]
    if fallos >= reglas["intentos_maximos"]:
        raise ErrorDeAcceso("Demasiados intentos. Espera unos minutos.", 429)
    fila = conexion.execute("SELECT * FROM usuarios WHERE correo = ?", (correo,)).fetchone()
    try:
        HASHER.verify(fila["clave"] if fila else _SEÑUELO, clave)
        valido = bool(fila and fila["activo"])
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        valido = False
    if not valido:
        conexion.execute("INSERT INTO intentos (correo, momento) VALUES (?, ?)", (correo, _texto(_ahora())))
        registrar_evento(conexion, None, "acceso.fallido", correo[:3] + "…")
        conexion.commit()  # el intento queda aunque la petición termine en error
        raise ErrorDeAcceso("Correo o contraseña incorrectos.")
    conexion.execute("DELETE FROM intentos WHERE correo = ?", (correo,))
    usuario = dict(fila)
    token, csrf = abrir_sesion(conexion, cfg, usuario)
    registrar_evento(conexion, usuario, "acceso.entrada")
    return usuario, token, csrf


def sesion(conexion, cfg: dict, token: str | None) -> tuple[dict, str] | None:
    """(usuario, csrf) si la sesión existe, no venció, no fue revocada y la persona sigue activa."""
    if not token:
        return None
    fila = conexion.execute("SELECT * FROM sesiones WHERE huella = ?", (_huella(token),)).fetchone()
    if fila is None or fila["revocada"]:
        return None
    ahora = _ahora()
    inactiva = dt.timedelta(minutes=cfg["sesion"]["inactividad_minutos"])
    if ahora >= dt.datetime.fromisoformat(fila["expira"]) or ahora - dt.datetime.fromisoformat(fila["visto"]) > inactiva:
        conexion.execute("UPDATE sesiones SET revocada = 1 WHERE huella = ?", (fila["huella"],))
        return None
    usuario = usuario_por_id(conexion, fila["usuario_id"])
    if not usuario or not usuario["activo"]:
        return None
    if ahora - dt.datetime.fromisoformat(fila["visto"]) > dt.timedelta(seconds=30):
        conexion.execute("UPDATE sesiones SET visto = ? WHERE huella = ?", (_texto(ahora), fila["huella"]))
    return usuario, fila["csrf"]


def csrf_correcto(esperado: str, recibido: str | None) -> bool:
    return bool(recibido) and hmac.compare_digest(esperado, recibido)


def cerrar(conexion, token: str | None) -> None:
    if token:
        conexion.execute("UPDATE sesiones SET revocada = 1 WHERE huella = ?", (_huella(token),))


def revocar_de(conexion, usuario_id: int) -> None:
    conexion.execute("UPDATE sesiones SET revocada = 1 WHERE usuario_id = ?", (usuario_id,))


def cambiar_clave(conexion, usuario_id: int, clave: str) -> None:
    if len(clave) < LARGO_MINIMO:
        raise ErrorDeAcceso(f"La contraseña debe tener al menos {LARGO_MINIMO} caracteres.", 422)
    conexion.execute("UPDATE usuarios SET clave = ? WHERE id = ?", (HASHER.hash(clave), usuario_id))
    revocar_de(conexion, usuario_id)


def sembrar_demo(conexion, cfg: dict) -> int:
    """Cuentas FICTICIAS de la demostración (solo cuando los datos son ficticios)."""
    if db.leer_meta(conexion).get("origen") != "demo":
        return 0
    nuevas = 0
    for c in cfg["demo"]["cuentas"]:
        if not conexion.execute("SELECT 1 FROM usuarios WHERE correo = ?", (c["correo"],)).fetchone():
            crear_usuario(conexion, c["correo"], c["nombre"], c["rol"], c.get("equipo"), cfg["demo"]["clave"],
                          demo=True)
            nuevas += 1
    return nuevas
