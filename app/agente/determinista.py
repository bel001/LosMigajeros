"""Modo sin LLM: reconoce la intención, consulta las herramientas y responde o propone con reglas explícitas."""
from __future__ import annotations

from app import dominio
from app.agente import politicas
from app.agente.herramientas import Contexto, ejecutar

CONSULTAS = ("riesgo_contrato", "evidencia_financiera", "proximos_vencimientos", "promesas_de_pago",
             "historial_de_gestiones", "deterioro_contractual", "evidencia_gps")
EJEMPLOS = (
    "¿A quién debo contactar primero?", "Organiza mi jornada", "¿Qué hago con las promesas vencidas?",
    "¿Qué casos requieren revisión de supervisión?", "¿Qué contratos presentan deterioro sostenido?",
    "¿Qué resultados produjo mi equipo?",
)
# (intención, palabras que la delatan, necesita contrato)
INTENCIONES = (
    ("falta", ("falta", "informacion", "dato"), True),
    ("porque", ("por que", "porque", "motivo", "en riesgo", "explica"), True),
    ("supervision", ("supervision", "supervisor", "revision", "aprobacion", "aprobar"), False),
    ("jornada", ("organiza", "jornada", "mi dia", "agenda", "40"), False),
    ("promesas", ("promesa", "compromiso"), False),
    ("intervencion", ("intervencion", "que hago", "siguiente accion", "propon", "recomienda"), True),
    ("deterioro", ("deterioro", "continuidad", "terminacion"), False),
    ("piloto", ("piloto", "experimento"), False),
    ("equipo", ("equipo", "resultado", "produjo", "logramos"), False),
    ("capacidad", ("capacidad", "cupo", "ejecutivos"), False),
    ("politicas", ("politica", "permitido", "puedo ofrecer"), False),
    ("prioridad", ("primero", "contactar", "priorid", "siguiente cliente", "a quien"), False),
    ("cartera", ("cartera", "resumen", "riesgo"), False),
)


def razon(regla: str, resultados: dict) -> str:
    """Texto armado solo con lo que devolvieron las herramientas."""
    partes = [regla]
    partes.append(f"Nivel de riesgo {resultados['riesgo_contrato']['nivel']}.")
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
    """Analiza un contrato y propone. Devuelve una nota si no corresponde proponer nada."""
    resultados = {n: ejecutar(ctx, n, {"ref": ctx.ref}) for n in CONSULTAS}
    permitidas = ejecutar(ctx, "acciones_permitidas", {"ref": ctx.ref})
    if not permitidas.get("acciones"):
        return permitidas.get("motivo") or permitidas.get("error") or "No hay acciones permitidas."
    eleccion = politicas.elegir(permitidas["hechos"], [a["accion"] for a in permitidas["acciones"]], ctx.cfg)
    if eleccion is None:
        return "Ninguna regla aplica: decide una persona."
    accion, regla = eleccion
    resultado = ejecutar(ctx, "proponer_accion",
                         {"ref": ctx.ref, "accion": accion, "razon": razon(regla, resultados)})
    return resultado.get("error")


def intencion(pregunta: str, hay_contrato: bool) -> str | None:
    texto = dominio.normalizar(pregunta)
    if not hay_contrato and ("este contrato" in texto or "este cliente" in texto):
        return "sin_contrato"
    for nombre, palabras, necesita in INTENCIONES:
        if any(p in texto for p in palabras):
            return nombre if hay_contrato or not necesita else "sin_contrato"
    return None


def _casos(lista: list[dict], extra: str | None = None) -> str:
    return "\n".join(f"• {c['contrato']} · riesgo {c['nivel']}" + (f" · {c[extra]}" if extra and c.get(extra) else "")
                     for c in lista)


def _porque(ctx: Contexto) -> str:
    r = ejecutar(ctx, "riesgo_contrato", {"ref": ctx.ref})
    f = ejecutar(ctx, "evidencia_financiera", {"ref": ctx.ref})
    g = ejecutar(ctx, "evidencia_gps", {"ref": ctx.ref})
    if "error" in r:
        return r["error"]
    lineas = [f"{r['contrato']} tiene riesgo {r['nivel']} ({r['grupo'].lower()}).", "Señales del modelo:"]
    lineas += [f"• {m}" for m in r["motivos"]]
    if f.get("disponible"):
        lineas.append(f"Pagos observados: {f['cuotas_sin_completar']} cuota(s) sin completar; "
                      f"{f['cuotas_seguidas_con_atraso_largo']} seguidas con atraso largo.")
    else:
        lineas.append("No hay historial de pagos importado.")
    if g.get("disponible") and g["cambio_km_pct"] is not None:
        lineas.append(f"GPS: kilómetros de la última semana {g['cambio_km_pct']} % respecto a su promedio. "
                      "No explica por sí solo la causa.")
    else:
        lineas.append("GPS: sin dato suficiente.")
    return "\n".join(lineas)


def responder(ctx: Contexto, pregunta: str) -> str:
    cual = intencion(pregunta, ctx.ref is not None)
    if ctx.agregado and cual not in ("equipo", "piloto", "capacidad", "politicas", "cartera"):
        return ("Tu rol ve cifras agregadas. Puedes preguntar por la cartera, los resultados, el piloto, "
                "la capacidad o las políticas.")
    if cual == "sin_contrato":
        return "Abre la ficha de un contrato y pregunta desde allí, para saber a cuál te refieres."
    if cual == "porque":
        return _porque(ctx)
    if cual == "falta":
        r = ejecutar(ctx, "calidad_de_datos", {"ref": ctx.ref})
        return r.get("error") or "Falta o conviene confirmar:\n" + "\n".join(f"• {x}" for x in r["falta"])
    if cual == "intervencion":
        r = ejecutar(ctx, "sugerir_intervencion", {"ref": ctx.ref})
        if not r.get("sugerencia"):
            return r.get("motivo") or r.get("error")
        extra = " Requiere aprobación de supervisión." if r["requiere_supervisor"] else ""
        return (f"Corresponde: {r['sugerencia']} ({r['politica']}). {r['motivo']}{extra} "
                "Usa «Analizar» para crear la propuesta.")
    if cual == "prioridad":
        r = ejecutar(ctx, "prioridad_de_hoy", {})
        if "error" in r:
            return r["error"]
        if not r["primeros"]:
            return "No quedan contratos pendientes en tu lista de hoy." + (
                " El plan de este corte ya terminó." if r["plan_terminado"] else "")
        return (f"Orden de hoy ({r['fecha']}), según {r['criterio']}:\n"
                + "\n".join(f"{i}. {c['contrato']} · riesgo {c['nivel']} · {c['motivo']} · contactar {c['contactar']}"
                            for i, c in enumerate(r["primeros"], 1)))
    if cual == "jornada":
        r = ejecutar(ctx, "organizar_jornada", {})
        if "error" in r:
            return r["error"]
        tipos = ", ".join(f"{n} {t.replace('_', ' ')}" for t, n in r["por_tipo"].items()) or "nada pendiente"
        return (f"Jornada del {r['fecha']}: {r['en_la_lista']} contratos para un cupo de {r['cupo_del_dia']} "
                f"({tipos}). Atendidos: {r['ya_atendidos']}; pendientes: {r['pendientes']}. "
                f"Sin cupo esta semana: {r['sin_cupo_esta_semana']}.\nPrimeros: {', '.join(r['orden'][:10]) or '—'}")
    if cual == "promesas":
        if ctx.ref is not None:
            r = ejecutar(ctx, "promesas_de_pago", {"ref": ctx.ref})
            if "error" in r or not r["promesas"]:
                return r.get("error") or "Este contrato no tiene promesas registradas."
            return "Promesas:\n" + "\n".join(f"• {p['fecha_prometida']}: {p['estado']}" for p in r["promesas"])
        r = ejecutar(ctx, "promesas_vencidas", {})
        if "error" in r:
            return r["error"]
        if not r["total"]:
            return "No hay promesas vencidas en tu cartera."
        return f"{r['total']} promesa(s) vencida(s). {r['politica']}\n{_casos(r['casos'])}"
    if cual == "supervision":
        r = ejecutar(ctx, "pendientes_de_supervision", {})
        if "error" in r:
            return r["error"]
        texto = f"Esperando aprobación: {r['total_esperando']}.\n{_casos(r['esperando_aprobacion'], 'accion')}"
        return texto + (f"\nDeterioro urgente sin plan: {r['total_sin_plan']}.\n"
                        f"{_casos(r['deterioro_urgente_sin_plan'])}")
    if cual == "deterioro":
        if ctx.ref is not None:
            r = ejecutar(ctx, "deterioro_contractual", {"ref": ctx.ref})
            if "error" in r or not r["deterioro"]:
                return r.get("error") or "No hay deterioro sostenido observado en este contrato."
            return f"Deterioro sostenido, urgencia {r['urgencia']} porque {r['porque']}.\n" + "\n".join(
                f"• {s}" for s in r["senales"]) + f"\n{r['nota']}"
        r = ejecutar(ctx, "casos_con_deterioro", {})
        if "error" in r:
            return r["error"]
        return f"{r['total']} contratos con deterioro sostenido. {r['nota']}\n{_casos(r['casos'], 'urgencia')}"
    if cual == "equipo":
        r = ejecutar(ctx, "resultados_equipo", {})
        return (f"Observado: {r['gestiones']} gestiones en {r['contratos_gestionados']} contratos; "
                f"{r['pagos_confirmados']} pagos confirmados, {r['pagos_por_confirmar']} por confirmar; "
                f"{r['promesas']} promesas, {r['promesas_cumplidas_con_pago_confirmado']} cumplidas con pago "
                f"confirmado. {r['nota']}")
    if cual == "piloto":
        r = ejecutar(ctx, "resultados_piloto", {})
        if not r["activo"]:
            return r["nota"]
        return "Piloto en curso" + (" (preliminar):\n" if r["preliminar"] else ":\n") + "\n".join(
            f"• {g['grupo']}: {g['casos']} asignados, {g['evaluables']} evaluables, {g['con_evento']} con evento, "
            f"{g['en_seguimiento']} en seguimiento" for g in r["grupos"])
    if cual == "capacidad":
        r = ejecutar(ctx, "capacidad_ejecutivos", {})
        return (f"{r['ejecutivos']} ejecutivo(s) con {r['clientes_por_ejecutivo_y_dia']} clientes por día, "
                f"{r['dias_por_semana']} días: {r['cupos_de_la_semana']} cupos para {r['casos_de_la_semana']} casos.")
    if cual == "politicas":
        r = ejecutar(ctx, "politicas_cobranza", {})
        return "Acciones permitidas:\n" + "\n".join(
            f"• {p['politica']} {p['nombre']}{' (supervisión)' if p['supervisor'] else ''}" for p in r["acciones"]
        ) + f"\nNo se permite: {r['prohibido']}"
    if cual == "cartera":
        r = ejecutar(ctx, "riesgo_cartera", {})
        niveles = ", ".join(f"{n}: {c}" for n, c in r["por_nivel"].items())
        return (f"{r['casos_de_la_semana']} casos ({niveles}). {r['con_caida_sostenida']} con caída sostenida; "
                f"{r['promesas_vencidas']} con promesa vencida; {r['preventivos']} preventivos.")
    return "No reconocí la pregunta. Puedes preguntar, por ejemplo:\n" + "\n".join(f"• {e}" for e in EJEMPLOS)
