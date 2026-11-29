"""Qué acciones del catálogo (config.yaml) están permitidas según los hechos observados de un contrato."""
from __future__ import annotations

# acción: (condición sobre los hechos, explicación de la condición)
CONDICIONES = {
    "seguimiento_promesa": (lambda h: h["promesa"] in ("vencida", "vigente"), "hay una promesa vencida o vigente"),
    "plan_continuidad": (lambda h: h["deterioro"], "hay deterioro sostenido"),
    "acordar_pago": (lambda h: h["cuotas_abiertas"] > 0, "tiene cuotas sin completar"),
    "pago_en_partes": (lambda h: h["cuotas_abiertas"] > 0, "tiene cuotas sin completar"),
    "reprogramar": (lambda h: h["cuotas_abiertas"] > 0 or h["deterioro"], "tiene cuotas abiertas o deterioro"),
    "revision_gps": (lambda h: h["semanas_sin_senal"] >= 2, "el rastreador no reporta hace 2 semanas o más"),
    "contacto_preventivo": (lambda h: h["cuotas_abiertas"] == 0 and h["promesa"] != "vencida", "está al día"),
}

# Orden de preferencia del modo sin LLM: la primera regla que aplica.
PREFERENCIA = (
    ("seguimiento_promesa", lambda h: h["promesa"] == "vencida", "Hay una promesa de pago vencida."),
    ("plan_continuidad", lambda h: h["deterioro"], "Hay deterioro sostenido: primero un plan de continuidad."),
    ("seguimiento_promesa", lambda h: h["promesa"] == "vigente", "Hay una promesa vigente: toca acompañarla."),
    ("acordar_pago", lambda h: h["cuotas_abiertas"] > 0, "Tiene cuotas sin completar."),
    ("revision_gps", lambda h: h["semanas_sin_senal"] >= 2, "Está al día y su rastreador no reporta."),
    ("contacto_preventivo", lambda h: True, "Está al día: contacto preventivo antes del vencimiento."),
)


def permitidas(cfg: dict, hechos: dict) -> list[dict]:
    salida = []
    for p in cfg["politicas"]:
        condicion = CONDICIONES.get(p["id"])
        if condicion and condicion[0](hechos):
            salida.append({"accion": p["id"], "nombre": p["nombre"], "politica": p["politica"],
                           "requiere_supervisor": p["supervisor"], "porque": condicion[1]})
    return salida


def elegir(hechos: dict, disponibles: list[str]) -> tuple[str, str] | None:
    for accion, aplica, razon in PREFERENCIA:
        if accion in disponibles and aplica(hechos):
            return accion, razon
    return None
