"""Hechos observados de un contrato y qué acciones del catálogo (config.yaml) están permitidas con ellos.

Esta validación es determinista y la exige el servidor, venga la propuesta de una persona, de las reglas o de un
modelo de lenguaje.
"""
from __future__ import annotations

from app import continuidad, db, ficha, gestiones, reloj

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


def ultima_promesa(conexion, cfg: dict, identificador: str) -> tuple[str | None, list[dict]]:
    propias = gestiones.de_contrato(conexion, identificador)
    estados = gestiones.estados_de_promesas(propias, reloj.hoy(conexion), cfg["mora"]["dias_gracia_promesa"])
    lista = [{**g, "estado": estados[g["id"]]} for g in propias if g["id"] in estados]
    return (lista[-1]["estado"] if lista else None), lista


def hechos(conexion, cfg: dict, caso: dict) -> dict:
    corte = db.leer_meta(conexion)["fecha_corte"]
    historial = db.filas(conexion, "SELECT * FROM historial WHERE id_contrato = ? ORDER BY n_cuota",
                         (caso["id_contrato"],))
    evaluado = continuidad.evaluar(conexion, caso, cfg, corte, historial)
    s = evaluado["situacion"]
    trabajo = ficha.trabajo(conexion, caso["id_contrato"], corte)
    recientes = trabajo["semanas"][-2:] if trabajo else []
    return {
        "cuotas_abiertas": s["cuotas_abiertas"] if s else int(caso["pestana"] == "atrasados"),
        "fuente_cuotas": "historial de pagos" if s else "grupo de la bandeja (sin historial)",
        "deterioro": evaluado["deterioro"], "promesa": ultima_promesa(conexion, cfg, caso["id_contrato"])[0],
        "semanas_sin_senal": sum(x["sin_senal"] for x in recientes) if len(recientes) == 2 else 0,
        "dias_para_vencer": evaluado["dias_para_vencer"],
    }


def permitidas(cfg: dict, hechos_: dict) -> list[dict]:
    salida = []
    for p in cfg["politicas"]:
        condicion = CONDICIONES.get(p["id"])
        if condicion and condicion[0](hechos_):
            salida.append({"accion": p["id"], "nombre": p["nombre"], "politica": p["politica"],
                           "requiere_supervisor": p["supervisor"], "porque": condicion[1]})
    return salida


def elegir(hechos_: dict, disponibles: list[str]) -> tuple[str, str] | None:
    for accion, aplica, razon in PREFERENCIA:
        if accion in disponibles and aplica(hechos_):
            return accion, razon
    return None
