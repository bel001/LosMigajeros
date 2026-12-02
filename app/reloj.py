"""Reloj operativo único: operación real, simulación histórica o demostración sintética.

La fecha operativa gobierna planificación, vencimientos, compromisos, seguimientos, Copilot, continuidad y piloto.
Cada registro de trabajo guarda el modo en que se creó ("contexto"): lo hecho en una simulación nunca aparece en
la operación real, ni al revés. El reloj no cambia ningún dato importado.

Las sesiones y la auditoría usan siempre la hora real del equipo.
"""
from __future__ import annotations

import datetime as dt

from app import db

MODOS = {"real": "Operación real", "simulacion": "Simulación histórica", "demo": "Demostración sintética"}


def _hoy_real() -> dt.date:
    return dt.date.today()


def estado(conexion) -> dict:
    meta = db.leer_meta(conexion)
    modo = meta.get("reloj_modo") or ("demo" if meta.get("origen") == "demo" else "real")
    if modo == "real":
        fecha = _hoy_real()
    else:
        fecha = dt.date.fromisoformat(meta.get("reloj_fecha") or _dia_siguiente(meta["fecha_corte"]))
    return {"modo": modo, "nombre": MODOS[modo], "fecha": fecha.isoformat(), "simulada": modo != "real"}


def _dia_siguiente(corte: str) -> str:
    return (dt.date.fromisoformat(corte) + dt.timedelta(days=1)).isoformat()


def hoy(conexion) -> dt.date:
    return dt.date.fromisoformat(estado(conexion)["fecha"])


def ahora(conexion) -> str:
    """Fecha operativa con la hora real: 'AAAA-MM-DDTHH:MM:SS'."""
    return f"{hoy(conexion).isoformat()}T{dt.datetime.now():%H:%M:%S}"


def contexto(conexion) -> str:
    return estado(conexion)["modo"]


def fijar(conexion, modo: str, fecha: str | None = None) -> dict:
    meta = db.leer_meta(conexion)
    ficticios = meta.get("origen") == "demo"
    if modo not in MODOS:
        raise ValueError(f"Modo desconocido. Usa: {', '.join(MODOS)}.")
    if modo == "demo" and not ficticios:
        raise ValueError("La demostración sintética solo existe con datos ficticios.")
    if modo == "real" and ficticios:
        raise ValueError("Los datos ficticios no representan una operación real.")
    if modo != "real":
        corte = dt.date.fromisoformat(meta["fecha_corte"])
        elegida = dt.date.fromisoformat(fecha or _dia_siguiente(meta["fecha_corte"]))
        if not corte < elegida <= corte + dt.timedelta(days=60):
            raise ValueError("La fecha operativa debe estar entre el día siguiente al corte y 60 días después.")
        db.guardar_meta(conexion, reloj_modo=modo, reloj_fecha=elegida.isoformat())
    else:
        db.guardar_meta(conexion, reloj_modo=modo, reloj_fecha="")
    return estado(conexion)
