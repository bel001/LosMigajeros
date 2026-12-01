"""Modo sin LLM: consulta las herramientas y elige entre las acciones permitidas con reglas explícitas."""
from __future__ import annotations

from app.agente import herramientas, politicas
from app.agente.herramientas import Contexto, ejecutar

CONSULTAS = ("riesgo_contrato", "evidencia_financiera", "proximos_vencimientos", "promesas_de_pago",
             "deterioro_contractual", "evidencia_gps")


def razon(regla: str, resultados: dict) -> str:
    """Texto armado solo con lo que devolvieron las herramientas."""
    partes = [regla]
    riesgo = resultados["riesgo_contrato"]
    partes.append(f"Nivel de riesgo {riesgo['nivel']}.")
    finanzas = resultados["evidencia_financiera"]
    if finanzas.get("disponible") and finanzas["cuotas_sin_completar"]:
        partes.append(f"{finanzas['cuotas_sin_completar']} cuota(s) sin completar; la más antigua, "
                      f"{finanzas['dias_de_la_mas_antigua']} días.")
    elif not finanzas.get("disponible"):
        partes.append("Sin historial de pagos importado.")
    senales = resultados["deterioro_contractual"]["senales"]
    if resultados["deterioro_contractual"]["deterioro"] and senales:
        partes.append(f"{senales[0]}.")
    cuotas = resultados["proximos_vencimientos"]["cuotas"]
    if cuotas:
        partes.append(f"Próximo vencimiento: {cuotas[0]['vence']}.")
    return " ".join(partes)


def analizar(ctx: Contexto) -> str | None:
    """Devuelve una nota si no corresponde proponer nada."""
    resultados = {n: ejecutar(ctx, n, {"ref": ctx.ref}) for n in CONSULTAS}
    permitidas = ejecutar(ctx, "acciones_permitidas", {"ref": ctx.ref})
    if not permitidas["acciones"]:
        return permitidas.get("motivo") or "No hay acciones permitidas para la situación actual."
    eleccion = politicas.elegir(permitidas["hechos"], [a["accion"] for a in permitidas["acciones"]], ctx.cfg)
    if eleccion is None:
        return "Ninguna regla aplica: decide una persona."
    accion, regla = eleccion
    resultado = ejecutar(ctx, "proponer_accion",
                         {"ref": ctx.ref, "accion": accion, "razon": razon(regla, resultados)})
    return resultado.get("error")


__all__ = ["analizar", "herramientas"]
