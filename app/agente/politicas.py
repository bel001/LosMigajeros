"""Qué acciones del catálogo (config.yaml) están permitidas según los hechos observados de un contrato."""
from __future__ import annotations

from app import reglas


def _condiciones(min_sin_senal: int) -> dict:
    return {
        "seguimiento_promesa": (lambda h: h["promesa"] in ("vencida", "vigente"), "hay una promesa vencida o vigente"),
        "plan_continuidad": (lambda h: h["deterioro"], "hay deterioro sostenido"),
        "acordar_pago": (lambda h: h["cuotas_abiertas"] > 0, "tiene cuotas sin completar"),
        "pago_en_partes": (lambda h: h["cuotas_abiertas"] > 0, "tiene cuotas sin completar"),
        "reprogramar": (lambda h: h["cuotas_abiertas"] > 0 or h["deterioro"], "tiene cuotas abiertas o deterioro"),
        "revision_gps": (lambda h: h["semanas_sin_senal"] >= min_sin_senal,
                         f"el rastreador no reporta hace {min_sin_senal} semanas o más"),
        "contacto_preventivo": (lambda h: h["cuotas_abiertas"] == 0 and h["promesa"] != "vencida", "está al día"),
    }


def _preferencia(min_sin_senal: int) -> tuple:
    return (
        ("seguimiento_promesa", lambda h: h["promesa"] == "vencida", "Hay una promesa de pago vencida."),
        ("plan_continuidad", lambda h: h["deterioro"], "Hay deterioro sostenido: primero un plan de continuidad."),
        ("seguimiento_promesa", lambda h: h["promesa"] == "vigente", "Hay una promesa vigente: toca acompañarla."),
        ("acordar_pago", lambda h: h["cuotas_abiertas"] > 0, "Tiene cuotas sin completar."),
        ("revision_gps", lambda h: h["semanas_sin_senal"] >= min_sin_senal,
         "Está al día y su rastreador no reporta."),
        ("contacto_preventivo", lambda h: True, "Está al día: contacto preventivo antes del vencimiento."),
    )


def permitidas(cfg: dict, hechos: dict) -> list[dict]:
    min_sin_senal = reglas.obtener(cfg)["filtros"]["semanas_gps_sin_senal_revision"]
    condiciones = _condiciones(min_sin_senal)
    salida = []
    for p in cfg["politicas"]:
        condicion = condiciones.get(p["id"])
        if condicion and condicion[0](hechos):
            salida.append({"accion": p["id"], "nombre": p["nombre"], "politica": p["politica"],
                           "requiere_supervisor": p["supervisor"], "porque": condicion[1]})
    return salida


def elegir(hechos: dict, disponibles: list[str], cfg: dict | None = None) -> tuple[str, str] | None:
    min_sin_senal = reglas.obtener(cfg)["filtros"]["semanas_gps_sin_senal_revision"]
    for accion, aplica, razon in _preferencia(min_sin_senal):
        if accion in disponibles and aplica(hechos):
            return accion, razon
    return None
