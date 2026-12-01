"""Reglas sobre las cuotas, iguales a las del cuaderno v18.1 que entrena el modelo.

El "límite de información" es el día siguiente al corte: el corte incluye todo ese día.
Evento = la cuota se completó con `dias` o más de atraso, o seguía sin completar `dias` después de vencer.
Una cuota «Refinanciada» no cuenta como impaga.
"""
from __future__ import annotations

import datetime as dt

from app import reglas
from app.dominio import fecha_de


def limite(corte: str, cfg: dict | None = None) -> dt.date:
    dias_despues = reglas.obtener(cfg)["evento_nuevo_atraso"]["dias_limite_despues_corte"]
    return dt.date.fromisoformat(corte) + dt.timedelta(days=dias_despues)


def observable(vence: dt.date, corte: str, dias: int | None = None, cfg: dict | None = None) -> bool:
    umbral = reglas.obtener(cfg)["evento_nuevo_atraso"]["umbral_dias_atraso"] if dias is None else dias
    return vence + dt.timedelta(days=umbral) <= limite(corte, cfg=cfg)


def _completada(f: dict, fin: dt.date) -> bool:
    if f.get("fecha_completada"):
        return fecha_de(f["fecha_completada"]) < fin
    return f.get("dias_atraso") is not None


def _atraso(f: dict, vence: dt.date) -> int | None:
    if f.get("fecha_completada"):
        return (fecha_de(f["fecha_completada"]) - vence).days
    return f.get("dias_atraso")


def _cumple_umbral(atraso: int, umbral: int, comparador: str) -> bool:
    return atraso > umbral if comparador == ">" else atraso >= umbral


def evento_cuota(f: dict, corte: str, dias: int | None = None, cfg: dict | None = None) -> bool | None:
    """True/False si la cuota ya se puede juzgar a la fecha de corte; None si aún no."""
    ev = reglas.obtener(cfg)["evento_nuevo_atraso"]
    umbral = ev["umbral_dias_atraso"] if dias is None else dias
    vence = fecha_de(f.get("fecha_esperada"))
    if vence is None or not observable(vence, corte, umbral, cfg=cfg):
        return None
    if ev["excluir_refinanciadas"] and f.get("refinanciada"):
        return False
    if _completada(f, limite(corte, cfg=cfg)):
        atraso = _atraso(f, vence)
        return False if atraso is None else _cumple_umbral(atraso, umbral, ev["comparador"])
    return bool(ev["contar_cuotas_abiertas"])


def evento_contrato(resultados: list[bool], cfg: dict | None = None) -> bool:
    """Agrega resultados de cuotas según la forma configurada del evento 'nuevo atraso'."""
    ev = reglas.obtener(cfg)["evento_nuevo_atraso"]
    minimo = 1 if ev["regla_contrato"] == "al_menos_una" else ev["minimo_cuotas_con_evento"]
    return sum(bool(r) for r in resultados) >= minimo


def inferir_refinanciadas(filas: list[dict], corte: str, cfg: dict | None = None) -> list[int]:
    """Regla observable de la hoja Definiciones, para cuando el Excel no trae el comentario.

    Sin pago en esta cuota y con pago en la inmediatamente siguiente. Devuelve los n_cuota.
    Es una aproximación: puede marcar alguna cuota que el comentario oficial no marca.
    """
    fin = limite(corte, cfg=cfg)
    pago = lambda f: bool(f.get("fecha_primer_pago")) and fecha_de(f["fecha_primer_pago"]) < fin
    por_numero = {f["n_cuota"]: f for f in filas}
    return sorted(
        n for n, f in por_numero.items()
        if (vence := fecha_de(f.get("fecha_esperada"))) and vence < fin
        and not pago(f) and not _completada(f, fin)
        and n + 1 in por_numero and pago(por_numero[n + 1])
    )


def situacion(filas: list[dict], corte: str, dias: int | None = None, cfg: dict | None = None) -> dict:
    """Cuotas abiertas y caída sostenida (cuotas resueltas seguidas con `dias`+ de atraso) al corte."""
    ev = reglas.obtener(cfg)["evento_nuevo_atraso"]
    umbral = ev["umbral_dias_atraso"] if dias is None else dias
    fin = limite(corte, cfg=cfg)
    vencidas = sorted(
        ((fecha_de(f["fecha_esperada"]), f) for f in filas
         if fecha_de(f.get("fecha_esperada")) and fecha_de(f["fecha_esperada"]) < fin),
        key=lambda x: x[0])
    abiertas, racha = [], 0
    for vence, f in vencidas:
        if ev["excluir_refinanciadas"] and f.get("refinanciada"):
            continue
        completa = _completada(f, fin)
        atraso = _atraso(f, vence) if completa else (fin - vence).days
        if not completa:
            abiertas.append((fin - vence).days)
        supera = atraso is not None and _cumple_umbral(atraso, umbral, ev["comparador"])
        if completa or supera:  # resuelta: ya se sabe si llegó al umbral
            racha = racha + 1 if supera else 0
    pagos = [fecha_de(f["fecha_primer_pago"]) for f in filas
             if f.get("fecha_primer_pago") and fecha_de(f["fecha_primer_pago"]) < fin]
    return {
        "cuotas_abiertas": len(abiertas), "dias_abierta_max": max(abiertas, default=0), "racha": racha,
        "refinanciadas": sum(bool(f.get("refinanciada")) for _, f in vencidas),
        "ultimo_pago": max(pagos).isoformat() if pagos else None, "cuotas_vistas": len(vencidas),
    }
