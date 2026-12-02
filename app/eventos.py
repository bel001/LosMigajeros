"""Reglas sobre las cuotas, iguales a las del cuaderno v18.1 que entrena el modelo.

El "límite de información" es el día siguiente al corte: el corte incluye todo ese día.
Evento = la cuota se completó con `dias` o más de atraso, o seguía sin completar `dias` después de vencer (o al
cerrarse la observación). Los parámetros salen de `config.yaml → reglas` (ver `reglas.opciones_evento`).
"""
from __future__ import annotations

import datetime as dt

from app.dominio import fecha_de


def limite(corte: str) -> dt.date:
    return dt.date.fromisoformat(corte) + dt.timedelta(days=1)


def observable(vence: dt.date, corte: str, dias: int) -> bool:
    return vence + dt.timedelta(days=dias) <= limite(corte)


def _completada(f: dict, fin: dt.date) -> bool:
    if f.get("fecha_completada"):
        return fecha_de(f["fecha_completada"]) < fin
    return f.get("dias_atraso") is not None


def _atraso(f: dict, vence: dt.date) -> int | None:
    if f.get("fecha_completada"):
        return (fecha_de(f["fecha_completada"]) - vence).days
    return f.get("dias_atraso")


def evento_cuota(f: dict, corte: str, dias: int, refinanciada_es_evento: bool = False, primer_pago: bool = False,
                 limite_observacion: str | None = None) -> bool | None:
    """True/False si la cuota ya se puede juzgar a la fecha de corte; None si aún no.

    `limite_observacion`: si ese día ya pasó, una cuota vencida que aún no cumplía `dias` se juzga entonces: cuenta
    como evento si seguía impaga. `primer_pago`: una cuota pagada en partes se mide hasta su primer pago.
    """
    vence = fecha_de(f.get("fecha_esperada"))
    if vence is None:
        return None
    fin, cerrada = limite(corte), False
    if limite_observacion and fecha_de(limite_observacion) + dt.timedelta(days=1) <= fin:
        fin, cerrada = fecha_de(limite_observacion) + dt.timedelta(days=1), True
    if vence + dt.timedelta(days=dias) > fin and not (cerrada and vence < fin):
        return None
    if f.get("refinanciada"):
        return refinanciada_es_evento
    if primer_pago and f.get("fecha_primer_pago") and ((f.get("n_pagos") or 0) > 1 or not f.get("fecha_completada")):
        f = {**f, "fecha_completada": f["fecha_primer_pago"]}
    if _completada(f, fin):
        return _atraso(f, vence) >= dias
    return True


def inferir_refinanciadas(filas: list[dict], corte: str) -> list[int]:
    """Regla observable de la hoja Definiciones, para cuando el Excel no trae el comentario.

    Sin pago en esta cuota y con pago en la inmediatamente siguiente. Devuelve los n_cuota.
    Es una aproximación: puede marcar alguna cuota que el comentario oficial no marca.
    """
    fin = limite(corte)
    pago = lambda f: bool(f.get("fecha_primer_pago")) and fecha_de(f["fecha_primer_pago"]) < fin
    por_numero = {f["n_cuota"]: f for f in filas}
    return sorted(
        n for n, f in por_numero.items()
        if (vence := fecha_de(f.get("fecha_esperada"))) and vence < fin
        and not pago(f) and not _completada(f, fin)
        and n + 1 in por_numero and pago(por_numero[n + 1])
    )


def situacion(filas: list[dict], corte: str, dias: int) -> dict:
    """Cuotas abiertas y caída sostenida (cuotas resueltas seguidas con `dias`+ de atraso) al corte."""
    fin = limite(corte)
    vencidas = sorted(
        ((fecha_de(f["fecha_esperada"]), f) for f in filas
         if fecha_de(f.get("fecha_esperada")) and fecha_de(f["fecha_esperada"]) < fin),
        key=lambda x: x[0])
    abiertas, racha = [], 0
    for vence, f in vencidas:
        if f.get("refinanciada"):
            continue
        completa = _completada(f, fin)
        atraso = _atraso(f, vence) if completa else (fin - vence).days
        if not completa:
            abiertas.append((fin - vence).days)
        if completa or atraso >= dias:  # resuelta: ya se sabe si llegó a `dias`
            racha = racha + 1 if atraso >= dias else 0
    pagos = [fecha_de(f["fecha_primer_pago"]) for f in filas
             if f.get("fecha_primer_pago") and fecha_de(f["fecha_primer_pago"]) < fin]
    return {
        "cuotas_abiertas": len(abiertas), "dias_abierta_max": max(abiertas, default=0), "racha": racha,
        "refinanciadas": sum(bool(f.get("refinanciada")) for _, f in vencidas),
        "ultimo_pago": max(pagos).isoformat() if pagos else None, "cuotas_vistas": len(vencidas),
    }
