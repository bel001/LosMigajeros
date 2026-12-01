"""Herramientas del Copilot. Cada una lee la base local; solo `proponer_accion` escribe (una propuesta).

Ningún resultado incluye códigos de cliente: los contratos se nombran por su número interno (`ref`).
"""
from __future__ import annotations

import datetime as dt

from fastapi import HTTPException

from app import ajustes, bandeja, continuidad, db, dominio, ficha, gestiones, plan, propuestas, reglas
from app.agente import politicas


class ErrorDeHerramienta(Exception):
    pass


class Contexto:
    """Una ejecución del agente: conexión, usuario y los pasos que REALMENTE se ejecutaron."""

    def __init__(self, conexion, cfg: dict, usuario: dict, ref: int | None = None, origen: str = "agente"):
        self.conexion, self.cfg, self.usuario, self.ref, self.origen = conexion, cfg, usuario, ref, origen
        self.corte = db.leer_meta(conexion)["fecha_corte"]
        self.pasos: list[dict] = []
        self.propuesta: int | None = None
        self._casos = bandeja.casos(conexion, cfg)

    def caso(self, ref) -> dict:
        if not isinstance(ref, int) or isinstance(ref, bool):
            raise ErrorDeHerramienta("ref debe ser un número entero")
        if self.ref is not None and ref != self.ref:
            raise ErrorDeHerramienta("esta ejecución solo puede consultar el contrato analizado")
        encontrado = next((c for c in self._casos.values() if c["ref"] == ref), None)
        if encontrado is None:
            raise ErrorDeHerramienta("ese contrato no está en la bandeja de la semana")
        return encontrado

    def historial(self, caso: dict) -> list[dict]:
        return db.filas(self.conexion, "SELECT * FROM historial WHERE id_contrato = ? ORDER BY n_cuota",
                        (caso["id_contrato"],))

    def promesa(self, caso: dict) -> tuple[str | None, list[dict]]:
        propias = db.filas(self.conexion, "SELECT * FROM gestiones WHERE id_contrato = ? ORDER BY creado, id",
                           (caso["id_contrato"],))
        gracia = reglas.obtener(self.cfg)["atraso"]["dias_gracia_promesa"]
        estados = gestiones.estados_de_promesas(propias, dt.date.today(), gracia)
        lista = [{"fecha_prometida": dominio.texto_cuota(g["promesa_fecha"]), "estado": estados[g["id"]]}
                 for g in propias if g["id"] in estados]
        return (lista[-1]["estado"] if lista else None), lista

    def hechos(self, caso: dict) -> dict:
        evaluado = continuidad.evaluar(self.conexion, caso, self.cfg, self.corte, self.historial(caso))
        s = evaluado["situacion"]
        trabajo = ficha.trabajo(self.conexion, caso["id_contrato"], self.corte, self.cfg)
        n_gps = reglas.obtener(self.cfg)["filtros"]["semanas_gps_sin_senal_revision"]
        recientes = trabajo["semanas"][-n_gps:] if trabajo else []
        return {
            "cuotas_abiertas": s["cuotas_abiertas"] if s else int(caso["pestana"] == "atrasados"),
            "fuente_cuotas": "historial de pagos" if s else "grupo de la bandeja (sin historial)",
            "deterioro": evaluado["deterioro"], "promesa": self.promesa(caso)[0],
            "semanas_sin_senal": sum(x["sin_senal"] for x in recientes) if len(recientes) == n_gps else 0,
            "dias_para_vencer": evaluado["dias_para_vencer"],
        }


# ---------------------------------------------------------------- herramientas
def riesgo_cartera(ctx: Contexto) -> dict:
    casos = list(ctx._casos.values())
    registradas = gestiones.por_contrato(ctx.conexion)
    r = reglas.obtener(ctx.cfg)
    cortes = r["niveles_riesgo"]
    gracia = r["atraso"]["dias_gracia_promesa"]
    return {
        "casos_de_la_semana": len(casos),
        "por_nivel": {n: sum(dominio.nivel(c["riesgo"], cortes) == n for c in casos)
                      for n in dominio.NIVELES},
        "ya_atrasados": sum(c["pestana"] == "atrasados" for c in casos),
        "preventivos": sum(c["pestana"] == "sorpresas" for c in casos),
        "con_caida_sostenida": sum(c["caida_sostenida"] for c in casos),
        "promesas_vencidas": sum(gestiones.estado_de_gestion(
            registradas.get(c["id_contrato"], []), ctx.corte, dt.date.today(), gracia) == "promesa_vencida"
            for c in casos),
    }


def riesgo_contrato(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    proxima = ficha.proxima_probabilidad(c)
    cortes = reglas.obtener(ctx.cfg)["niveles_riesgo"]
    return {
        "contrato": f"C-{ref}", "nivel": dominio.nivel(c["riesgo"], cortes),
        "riesgo_contrato": dominio.porcentaje(c["riesgo"], ctx.cfg),
        "riesgo_proxima_cuota": dominio.porcentaje(proxima, ctx.cfg),
        "grupo": "Ya atrasado" if c["pestana"] == "atrasados" else "Preventivo",
        "motivos": [dominio.tope_porcentajes(t, ctx.cfg) for t in [c["motivo_principal"], *c["otros"]] if t],
    }


def evidencia_financiera(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    historial = ctx.historial(c)
    if not historial:
        return {"disponible": False, "motivo": "No se importó el historial de pagos."}
    s = continuidad.evaluar(ctx.conexion, c, ctx.cfg, ctx.corte, historial)["situacion"]
    return {
        "disponible": True, "cuotas_observadas": s["cuotas_vistas"], "cuotas_sin_completar": s["cuotas_abiertas"],
        "dias_de_la_mas_antigua": s["dias_abierta_max"], "cuotas_seguidas_con_atraso_largo": s["racha"],
        "refinanciadas": s["refinanciadas"], "ultimo_pago": dominio.texto_cuota(s["ultimo_pago"]),
    }


def evidencia_gps(ctx: Contexto, ref: int) -> dict:
    t = ficha.trabajo(ctx.conexion, ctx.caso(ref)["id_contrato"], ctx.corte, ctx.cfg)
    if t is None:
        return {"disponible": False, "motivo": "No hay GPS semanal para este contrato."}
    return {"disponible": True, "cambio_km_pct": t["cambio_pct"]["km"], **t["calidad"]}


def proximos_vencimientos(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    desde = dominio.inicio_del_plan(ctx.corte)
    return {"cuotas": [
        {"vence": dominio.texto_cuota(q["vence"]), "dias_desde_inicio_del_plan":
            (dt.date.fromisoformat(q["vence"]) - desde).days, "riesgo": dominio.porcentaje(q["p"], ctx.cfg)}
        for q in c["cuotas"]]}


def promesas_de_pago(ctx: Contexto, ref: int) -> dict:
    ultima, lista = ctx.promesa(ctx.caso(ref))
    return {"ultima": ultima, "promesas": lista[-5:]}


def deterioro_contractual(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    e = continuidad.evaluar(ctx.conexion, c, ctx.cfg, ctx.corte, ctx.historial(c))
    return {k: e[k] for k in ("deterioro", "urgencia", "porque", "senales", "calidad")} | {"nota": continuidad.NOTA}


def politicas_cobranza(ctx: Contexto) -> dict:
    return {"acciones": [{k: p[k] for k in ("id", "nombre", "politica", "texto", "supervisor")}
                         for p in ctx.cfg["politicas"]],
            "prohibido": "Cualquier medida contra el cliente o su vehículo, envíos automáticos y cambios al contrato."}


def capacidad_ejecutivos(ctx: Contexto) -> dict:
    v = ajustes.leer(ctx.conexion, ctx.cfg)
    return {"ejecutivos": v["gestores"], "clientes_por_ejecutivo_y_dia": v["llamadas_por_dia"],
            "dias_por_semana": v["dias_por_semana"],
            "cupos_de_la_semana": v["gestores"] * v["llamadas_por_dia"] * v["dias_por_semana"],
            "casos_de_la_semana": len(ctx._casos)}


def plan_operativo(ctx: Contexto) -> dict:
    p = plan.armar(ctx.conexion, ctx.cfg)
    return {"sin_cupo": p["sin_cupo"], "dias": [
        {"fecha": d["fecha"], "casos": d["total"], "con_caida": d["caidas"], "preventivos": d["preventivos"],
         "seguimientos": d["seguimientos"], "tarde": d["tarde"]} for d in p["dias"]]}


def acciones_permitidas(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    if c["grupo_piloto"] == "control":
        return {"acciones": [], "motivo": "Contrato del grupo de control del piloto."}
    hechos = ctx.hechos(c)
    return {"hechos": hechos, "acciones": politicas.permitidas(ctx.cfg, hechos)}


def proponer_accion(ctx: Contexto, ref: int, accion: str, razon: str) -> dict:
    c = ctx.caso(ref)
    if ctx.propuesta is not None:
        raise ErrorDeHerramienta("ya se creó una propuesta en esta ejecución")
    if not isinstance(accion, str) or not isinstance(razon, str) or not razon.strip():
        raise ErrorDeHerramienta("accion y razon son obligatorias")
    hechos = ctx.hechos(c)
    disponibles = [a["accion"] for a in politicas.permitidas(ctx.cfg, hechos)]
    evidencia = [f"{p['herramienta']}" for p in ctx.pasos if p["ok"]]
    try:
        ctx.propuesta = propuestas.crear(ctx.conexion, ctx.cfg, c, accion, razon, evidencia, ctx.origen,
                                         ctx.usuario, disponibles)
    except HTTPException as error:
        raise ErrorDeHerramienta(error.detail) from error
    return {"propuesta": ctx.propuesta, "estado": "Propuesta",
            "siguiente": "Una persona debe enviarla y aprobarla. Nada se ejecuta solo."}


def explicar_recomendacion(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    fila = ctx.conexion.execute("SELECT id FROM propuestas WHERE id_contrato = ? ORDER BY id DESC LIMIT 1",
                                (c["id_contrato"],)).fetchone()
    if fila is None:
        return {"hay_propuesta": False}
    p = propuestas.una(ctx.conexion, ctx.cfg, fila["id"])
    return {"hay_propuesta": True, "accion": p["nombre"], "estado": p["estado_texto"], "razon": p["razon"],
            "politica": p["politica"], "herramientas_consultadas": p["evidencia"]}


_REF = {"ref": {"type": "integer", "description": "Número interno del contrato"}}
# nombre: (función, descripción, parámetros)
HERRAMIENTAS = {
    "riesgo_cartera": (riesgo_cartera, "Resumen de riesgo de los casos de la semana.", {}),
    "riesgo_contrato": (riesgo_contrato, "Nivel, riesgo y motivos de un contrato.", _REF),
    "evidencia_financiera": (evidencia_financiera, "Pagos observados: cuotas abiertas, atrasos, refinanciadas.", _REF),
    "evidencia_gps": (evidencia_gps, "Trabajo del vehículo y calidad de la señal.", _REF),
    "proximos_vencimientos": (proximos_vencimientos, "Cuotas que vencen en la ventana.", _REF),
    "promesas_de_pago": (promesas_de_pago, "Promesas registradas y su estado.", _REF),
    "deterioro_contractual": (deterioro_contractual, "Deterioro sostenido, urgencia y calidad del dato.", _REF),
    "politicas_cobranza": (politicas_cobranza, "Catálogo de acciones permitidas y prohibiciones.", {}),
    "capacidad_ejecutivos": (capacidad_ejecutivos, "Cupos de atención disponibles.", {}),
    "plan_operativo": (plan_operativo, "Plan de la semana por día.", {}),
    "acciones_permitidas": (acciones_permitidas, "Acciones autorizadas para este contrato según los hechos.", _REF),
    "proponer_accion": (proponer_accion, "Crea una propuesta (requiere aprobación humana).", {
        **_REF, "accion": {"type": "string", "description": "id de una acción permitida"},
        "razon": {"type": "string", "description": "Por qué, usando solo datos consultados"}}),
    "explicar_recomendacion": (explicar_recomendacion, "Explica la última propuesta del contrato.", _REF),
}


def esquemas() -> list[dict]:
    """Definiciones en el formato de funciones que entienden Ollama y las API compatibles."""
    return [{"type": "function", "function": {
        "name": nombre, "description": descripcion,
        "parameters": {"type": "object", "properties": parametros, "required": list(parametros)}}}
        for nombre, (_, descripcion, parametros) in HERRAMIENTAS.items()]


def ejecutar(ctx: Contexto, nombre: str, argumentos: dict) -> dict:
    """Ejecuta una herramienta y deja constancia, también de los intentos fallidos."""
    try:
        if nombre not in HERRAMIENTAS:
            raise ErrorDeHerramienta("herramienta desconocida")
        funcion, _, parametros = HERRAMIENTAS[nombre]
        if not isinstance(argumentos, dict) or set(argumentos) != set(parametros):
            raise ErrorDeHerramienta(f"argumentos esperados: {sorted(parametros)}")
        resultado, ok = funcion(ctx, **argumentos), True
    except ErrorDeHerramienta as error:
        resultado, ok = {"error": str(error)}, False
    ctx.pasos.append({"herramienta": nombre, "argumentos": argumentos, "resultado": resultado, "ok": ok})
    return resultado
