"""Herramientas del Copilot. Actúan con los permisos de la persona que pregunta.

Ningún resultado incluye códigos de cliente: los contratos se nombran por su número interno (`ref`). Solo tres
herramientas escriben (propuesta, solicitud de aprobación y seguimiento) y ninguna aprueba ni ejecuta nada.
"""
from __future__ import annotations

import datetime as dt

from fastapi import HTTPException

from app import ajustes, bandeja, continuidad, db, dominio, ficha, gestiones, inicio, piloto, plan, propuestas, reloj
from app.agente import politicas
from app.dependencias import Identidad


class ErrorDeHerramienta(Exception):
    pass


class Contexto:
    """Una ejecución del agente: quién pregunta, qué puede ver y los pasos que REALMENTE se ejecutaron."""

    def __init__(self, conexion, cfg: dict, quien: Identidad, ref: int | None = None, origen: str = "agente",
                 escritura: bool = False):
        self.conexion, self.cfg, self.quien, self.ref = conexion, cfg, quien, ref
        self.origen, self.escritura = origen, escritura
        quien.exigir("agente.consultar")
        self.corte = db.leer_meta(conexion)["fecha_corte"]
        self.pasos: list[dict] = []
        self.propuesta: int | None = None
        permitidos = quien.contratos("agente.consultar")
        self.agregado = quien["rol"] == "gerente"  # gerencia: cifras sumadas, sin contratos individuales
        self._propios = {} if self.agregado else bandeja.casos(conexion, permitidos)
        self._permitidos = permitidos
        self.referencias: dict[int, str] = {}  # ref -> código, solo para la pantalla de quien está autorizado

    def casos(self) -> dict[str, dict]:
        if self.agregado:
            raise ErrorDeHerramienta("tu rol solo accede a cifras agregadas, no a contratos individuales")
        return self._propios

    def cartera(self) -> dict[str, dict]:
        """Para cifras sumadas: toda la cartera en gerencia, la propia en los demás roles."""
        return bandeja.casos(self.conexion) if self.agregado else self._propios

    def caso(self, ref) -> dict:
        if not isinstance(ref, int) or isinstance(ref, bool):
            raise ErrorDeHerramienta("ref debe ser un número entero")
        if self.ref is not None and ref != self.ref:
            raise ErrorDeHerramienta("esta ejecución solo puede consultar el contrato analizado")
        encontrado = next((c for c in self.casos().values() if c["ref"] == ref), None)
        if encontrado is None:
            raise ErrorDeHerramienta("ese contrato no está en tu cartera de la semana")
        self.referencias[ref] = encontrado["id_contrato"]
        return encontrado

    def anotar(self, caso: dict) -> str:
        self.referencias[caso["ref"]] = caso["id_contrato"]
        return f"C-{caso['ref']}"

    def historial(self, caso: dict) -> list[dict]:
        return db.filas(self.conexion, "SELECT * FROM historial WHERE id_contrato = ? ORDER BY n_cuota",
                        (caso["id_contrato"],))

    def breve(self, caso: dict, **extra) -> dict:
        return {"contrato": self.anotar(caso), "ref": caso["ref"],
                "nivel": dominio.nivel(caso["riesgo"], self.cfg["reglas"]["niveles"]), **extra}


# ---------------------------------------------------------------- consultas de cartera (agregadas)
def riesgo_cartera(ctx: Contexto) -> dict:
    casos = list(ctx.cartera().values())
    registradas = gestiones.por_contrato(ctx.conexion)
    hoy = reloj.hoy(ctx.conexion)
    return {
        "casos_de_la_semana": len(casos),
        "por_nivel": {n: sum(dominio.nivel(c["riesgo"], ctx.cfg["reglas"]["niveles"]) == n for c in casos)
                      for n in dominio.NIVELES},
        "ya_atrasados": sum(c["pestana"] == "atrasados" for c in casos),
        "preventivos": sum(c["pestana"] == "sorpresas" for c in casos),
        "con_caida_sostenida": sum(c["caida_sostenida"] for c in casos),
        "promesas_vencidas": sum(gestiones.estado_de_gestion(
            registradas.get(c["id_contrato"], []), ctx.corte, hoy,
            ctx.cfg["mora"]["dias_gracia_promesa"]) == "promesa_vencida" for c in casos),
    }


def politicas_cobranza(ctx: Contexto) -> dict:
    return {"acciones": [{k: p[k] for k in ("id", "nombre", "politica", "texto", "supervisor")}
                         for p in ctx.cfg["politicas"]],
            "prohibido": "Cualquier medida contra el cliente o su vehículo, envíos automáticos y cambios al contrato."}


def capacidad_ejecutivos(ctx: Contexto) -> dict:
    v = ajustes.leer(ctx.conexion, ctx.cfg)
    activos = ctx.conexion.execute("SELECT COUNT(*) FROM usuarios WHERE rol = 'ejecutivo' AND activo = 1 AND "
                                   "(? IS NULL OR equipo = ?)", (ctx.quien["equipo"], ctx.quien["equipo"])).fetchone()[0]
    return {"ejecutivos": activos, "clientes_por_ejecutivo_y_dia": v["llamadas_por_dia"],
            "dias_por_semana": v["dias_por_semana"],
            "cupos_de_la_semana": activos * v["llamadas_por_dia"] * v["dias_por_semana"],
            "casos_de_la_semana": len(ctx.cartera())}


def resultados_equipo(ctx: Contexto) -> dict:
    registradas = gestiones.por_contrato(ctx.conexion)
    propios = ctx.cartera()
    todas = [g for k, lista in registradas.items() if k in propios for g in lista]
    d = piloto.dinero(todas, reloj.hoy(ctx.conexion), ctx.cfg["mora"]["dias_gracia_promesa"])
    return {"gestiones": len(todas), "contratos_gestionados": sum(k in propios for k in registradas),
            "pagos_confirmados": d["pagos_confirmados"] + d["pagos_confirmados_sin_monto"],
            "pagos_por_confirmar": d["pagos_sin_confirmar"], "promesas": d["promesas"],
            "promesas_cumplidas_con_pago_confirmado": d["promesas_cumplidas"],
            "nota": "Conteos observados; no miden el efecto de la herramienta."}


def resultados_piloto(ctx: Contexto) -> dict:
    r = piloto.resultados(ctx.conexion, ctx.cfg)
    if not r["activo"]:
        return {"activo": False, "nota": "No hay un piloto en curso: no existen resultados."}
    campos = ("grupo", "casos", "evaluables", "con_evento", "en_seguimiento", "sin_datos", "gestiones")
    return {"activo": True, "preliminar": r["preliminar"], "grupos": [{k: g[k] for k in campos} for g in r["grupos"]]}


# ---------------------------------------------------------------- consultas de la propia cartera
def prioridad_de_hoy(ctx: Contexto) -> dict:
    ctx.casos()
    j = inicio.jornada(ctx.conexion, ctx.cfg, ctx.quien)
    por_ref = {c["ref"]: c for c in ctx.casos().values()}
    siguientes = [c for c in j["lista"] if not c["hecho"]][:5]
    return {"fecha": j["fecha"], "pendientes": j["pendientes"], "plan_terminado": j["plan_terminado"],
            "criterio": "promesas vencidas, seguimientos del día, caída sostenida, vencimiento y ranking oficial",
            "primeros": [ctx.breve(por_ref[c["ref"]], motivo=c["motivo"], contactar=c["contactar"],
                                   tipo=c["tipo"]) for c in siguientes]}


def organizar_jornada(ctx: Contexto) -> dict:
    ctx.casos()
    j = inicio.jornada(ctx.conexion, ctx.cfg, ctx.quien)
    tipos = {}
    for c in j["lista"]:
        tipos[c["tipo"]] = tipos.get(c["tipo"], 0) + 1
    return {"fecha": j["fecha"], "cupo_del_dia": j["cupo_diario"], "en_la_lista": j["total"],
            "ya_atendidos": j["hechos"], "pendientes": j["pendientes"], "cupo_restante": j["cupo_restante"],
            "sin_cupo_esta_semana": j["sin_cupo"], "por_tipo": tipos, "plan_terminado": j["plan_terminado"],
            "orden": [f"C-{c['ref']}" for c in j["lista"] if not c["hecho"]][:40]}


def promesas_vencidas(ctx: Contexto) -> dict:
    registradas = gestiones.por_contrato(ctx.conexion)
    hoy = reloj.hoy(ctx.conexion)
    vencidas = [c for k, c in ctx.casos().items() if gestiones.estado_de_gestion(
        registradas.get(k, []), ctx.corte, hoy, ctx.cfg["mora"]["dias_gracia_promesa"]) == "promesa_vencida"]
    vencidas.sort(key=lambda c: -c["riesgo"])
    return {"total": len(vencidas), "casos": [ctx.breve(c) for c in vencidas[:15]],
            "politica": propuestas.politica(ctx.cfg, "seguimiento_promesa")["texto"]}


def casos_con_deterioro(ctx: Contexto) -> dict:
    ids = set(ctx.casos())
    lista = continuidad.listar(ctx.conexion, ctx.cfg, ids)
    por_ref = {c["ref"]: c for c in ctx.casos().values()}
    return {"total": len(lista), "nota": continuidad.NOTA,
            "casos": [ctx.breve(por_ref[c["ref"]], urgencia=c["urgencia"], etapa=c["etapa_nombre"])
                      for c in lista[:15]]}


def pendientes_de_supervision(ctx: Contexto) -> dict:
    ids = set(ctx.casos())
    abiertas = propuestas.abiertas_por_contrato(ctx.conexion)
    por_id = ctx.casos()
    esperando = [(por_id[k], p) for k, p in abiertas.items() if k in ids and p["estado"] == "pendiente_revision"]
    sin_plan = [c for c in continuidad.listar(ctx.conexion, ctx.cfg, ids)
                if c["urgencia"] == "Inmediata" and not c["propuesta"]]
    por_ref = {c["ref"]: c for c in por_id.values()}
    return {
        "esperando_aprobacion": [ctx.breve(c, accion=propuestas.politica(ctx.cfg, p["accion"])["nombre"])
                                 for c, p in esperando[:15]],
        "total_esperando": len(esperando),
        "deterioro_urgente_sin_plan": [ctx.breve(por_ref[c["ref"]]) for c in sin_plan[:10]],
        "total_sin_plan": len(sin_plan),
    }


def plan_operativo(ctx: Contexto) -> dict:
    v = plan.armar(ctx.conexion, ctx.cfg, set(ctx.cartera()))
    return {"sin_cupo": v["sin_cupo"], "plan_terminado": v["terminado"], "dias": [
        {"fecha": d["fecha"], "casos": d["total"], "con_caida": d["caidas"], "preventivos": d["preventivos"],
         "seguimientos": d["seguimientos"], "tarde": d["tarde"]} for d in v["dias"]]}


# ---------------------------------------------------------------- consultas de un contrato
def riesgo_contrato(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    proxima = ficha.proxima_probabilidad(c)
    return {
        "contrato": f"C-{ref}", "nivel": dominio.nivel(c["riesgo"], ctx.cfg["reglas"]["niveles"]),
        "riesgo_contrato": dominio.porcentaje(c["riesgo"]), "riesgo_proxima_cuota": dominio.porcentaje(proxima),
        "grupo": "Ya atrasado" if c["pestana"] == "atrasados" else "Preventivo",
        "motivos": [dominio.tope_porcentajes(t) for t in [c["motivo_principal"], *c["otros"]] if t],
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
    t = ficha.trabajo(ctx.conexion, ctx.caso(ref)["id_contrato"], ctx.corte, ctx.cfg["ficha"]["semanas_visibles"])
    if t is None:
        return {"disponible": False, "motivo": "No hay GPS semanal para este contrato."}
    return {"disponible": True, "cambio_km_pct": t["cambio_pct"]["km"], **t["calidad"]}


def calidad_de_datos(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    financiera, gps = evidencia_financiera(ctx, ref), evidencia_gps(ctx, ref)
    faltan = []
    if not financiera["disponible"]:
        faltan.append("historial de pagos")
    if not gps["disponible"]:
        faltan.append("GPS semanal")
    else:
        if gps["sin_senal"]:
            faltan.append(f"señal GPS en {gps['sin_senal']} semana(s)")
        if not gps["horas_certificadas"]:
            faltan.append("horas GPS certificadas")
    if ficha.proxima_probabilidad(c) is None:
        faltan.append("probabilidad de la próxima cuota")
    faltan.append("motivo declarado por el cliente (solo se conoce conversando)")
    return {"falta": faltan, "historial": financiera["disponible"], "gps": gps["disponible"]}


def proximos_vencimientos(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    hoy = reloj.hoy(ctx.conexion)
    return {"cuotas": [
        {"vence": dominio.texto_cuota(q["vence"]), "dias_para_vencer": (dt.date.fromisoformat(q["vence"]) - hoy).days,
         "riesgo": dominio.porcentaje(q["p"])} for q in c["cuotas"]]}


def promesas_de_pago(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    ultima, lista = politicas.ultima_promesa(ctx.conexion, ctx.cfg, c["id_contrato"])
    return {"ultima": ultima, "promesas": [
        {"fecha_prometida": dominio.texto_cuota(g["promesa_fecha"]), "estado": g["estado"]} for g in lista[-5:]]}


def historial_de_gestiones(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    lista = gestiones.de_contrato(ctx.conexion, c["id_contrato"])
    return {"total": len(lista), "ultimas": [
        {"fecha": dominio.texto_cuota(g["creado"][:10]), "canal": gestiones.CANALES[g["canal"]],
         "resultado": gestiones.RESULTADOS[g["resultado"]]} for g in lista[-5:]]}


def deterioro_contractual(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    e = continuidad.evaluar(ctx.conexion, c, ctx.cfg, ctx.corte, ctx.historial(c))
    return {k: e[k] for k in ("deterioro", "urgencia", "porque", "senales", "calidad")} | {"nota": continuidad.NOTA}


def acciones_permitidas(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    if c["grupo_piloto"] == "control":
        return {"acciones": [], "motivo": "Contrato del grupo de control del piloto."}
    hechos = politicas.hechos(ctx.conexion, ctx.cfg, c)
    return {"hechos": hechos, "acciones": politicas.permitidas(ctx.cfg, hechos)}


def sugerir_intervencion(ctx: Contexto, ref: int) -> dict:
    """Qué correspondería hacer ahora, sin crear nada."""
    permitidas = acciones_permitidas(ctx, ref)
    if not permitidas["acciones"]:
        return {"sugerencia": None, "motivo": permitidas.get("motivo", "No hay acciones permitidas.")}
    eleccion = politicas.elegir(permitidas["hechos"], [a["accion"] for a in permitidas["acciones"]], ctx.cfg)
    if eleccion is None:
        return {"sugerencia": None, "motivo": "Ninguna regla aplica: decide una persona."}
    accion = next(a for a in permitidas["acciones"] if a["accion"] == eleccion[0])
    return {"sugerencia": accion["nombre"], "accion": accion["accion"], "politica": accion["politica"],
            "requiere_supervisor": accion["requiere_supervisor"], "motivo": eleccion[1]}


def explicar_recomendacion(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    fila = ctx.conexion.execute(
        "SELECT * FROM propuestas WHERE id_contrato = ? AND contexto = ? ORDER BY id DESC LIMIT 1",
        (c["id_contrato"], reloj.contexto(ctx.conexion))).fetchone()
    if fila is None:
        return {"hay_propuesta": False}
    p = propuestas.vista(ctx.conexion, ctx.cfg, dict(fila), {c["id_contrato"]: ref})
    return {"hay_propuesta": True, "accion": p["nombre"], "estado": p["estado_texto"], "razon": p["razon"],
            "politica": p["politica"], "herramientas_consultadas": p["evidencia"]}


# ---------------------------------------------------------------- las tres que escriben
def proponer_accion(ctx: Contexto, ref: int, accion: str, razon: str) -> dict:
    c = ctx.caso(ref)
    if ctx.propuesta is not None:
        raise ErrorDeHerramienta("ya se creó una propuesta en esta ejecución")
    if not isinstance(accion, str) or not isinstance(razon, str) or not razon.strip():
        raise ErrorDeHerramienta("accion y razon son obligatorias")
    evidencia = [p["herramienta"] for p in ctx.pasos if p["ok"]]
    ctx.propuesta = propuestas.crear(ctx.conexion, ctx.cfg, c, accion, razon, evidencia, ctx.origen, ctx.quien.usuario)
    return {"propuesta": ctx.propuesta, "estado": "Propuesta generada",
            "siguiente": "Una persona debe enviarla y aprobarla. Nada se ejecuta solo."}


def solicitar_aprobacion(ctx: Contexto, ref: int) -> dict:
    c = ctx.caso(ref)
    abierta = propuestas.abiertas_por_contrato(ctx.conexion).get(c["id_contrato"])
    if not abierta or abierta["estado"] not in ("borrador", "propuesta", "devuelta"):
        raise ErrorDeHerramienta("no hay una propuesta por enviar en este contrato")
    propuestas.enviar(abierta["id"], ctx.conexion, ctx.cfg, ctx.quien)
    return {"propuesta": abierta["id"], "estado": "Pendiente de revisión",
            "nota": "La aprueba una persona autorizada; el Copilot no puede aprobar."}


def programar_seguimiento(ctx: Contexto, ref: int, fecha: str, motivo: str) -> dict:
    c = ctx.caso(ref)
    dia = dominio.fecha_de(fecha) if isinstance(fecha, str) else None
    if dia is None or not isinstance(motivo, str) or len(motivo.strip()) < 3:
        raise ErrorDeHerramienta("fecha (AAAA-MM-DD) y motivo son obligatorios")
    try:
        gestiones.NuevaGestion.sin_datos_personales(motivo)
    except ValueError as error:
        raise ErrorDeHerramienta(str(error)) from error
    if dominio.terminos_en(motivo, ctx.cfg["terminos_prohibidos"]):
        raise ErrorDeHerramienta("el motivo contiene lenguaje no permitido")
    gestiones.programar_seguimiento(ctx.conexion, c["id_contrato"], dia, motivo, ctx.quien.usuario)
    return {"seguimiento": dominio.dia_corto(dia), "motivo": motivo}


_REF = {"ref": {"type": "integer", "description": "Número interno del contrato"}}
_TEXTO = lambda descripcion: {"type": "string", "description": descripcion}
# nombre: (función, descripción, parámetros, permiso para escribir o None)
HERRAMIENTAS = {
    "riesgo_cartera": (riesgo_cartera, "Resumen de riesgo de los casos de la semana.", {}, None),
    "politicas_cobranza": (politicas_cobranza, "Catálogo de acciones permitidas y prohibiciones.", {}, None),
    "capacidad_ejecutivos": (capacidad_ejecutivos, "Cupos de atención disponibles.", {}, None),
    "resultados_equipo": (resultados_equipo, "Gestiones, pagos y promesas observados.", {}, None),
    "resultados_piloto": (resultados_piloto, "Estado y resultados del piloto A/B.", {}, None),
    "plan_operativo": (plan_operativo, "Plan de la semana por día.", {}, None),
    "prioridad_de_hoy": (prioridad_de_hoy, "A quién contactar primero hoy y por qué.", {}, None),
    "organizar_jornada": (organizar_jornada, "La jornada de hoy dentro del cupo.", {}, None),
    "promesas_vencidas": (promesas_vencidas, "Contratos con promesas vencidas.", {}, None),
    "casos_con_deterioro": (casos_con_deterioro, "Contratos con deterioro sostenido.", {}, None),
    "pendientes_de_supervision": (pendientes_de_supervision, "Casos que requieren revisión de supervisión.", {}, None),
    "riesgo_contrato": (riesgo_contrato, "Nivel, riesgo y motivos de un contrato.", _REF, None),
    "evidencia_financiera": (evidencia_financiera, "Pagos observados: cuotas abiertas, atrasos, refinanciadas.",
                             _REF, None),
    "evidencia_gps": (evidencia_gps, "Trabajo del vehículo y calidad de la señal.", _REF, None),
    "calidad_de_datos": (calidad_de_datos, "Qué información falta para decidir.", _REF, None),
    "proximos_vencimientos": (proximos_vencimientos, "Cuotas que vencen en la ventana.", _REF, None),
    "promesas_de_pago": (promesas_de_pago, "Promesas de un contrato y su estado.", _REF, None),
    "historial_de_gestiones": (historial_de_gestiones, "Gestiones anteriores de un contrato.", _REF, None),
    "deterioro_contractual": (deterioro_contractual, "Deterioro sostenido, urgencia y calidad del dato.", _REF, None),
    "acciones_permitidas": (acciones_permitidas, "Acciones autorizadas para un contrato según los hechos.", _REF, None),
    "sugerir_intervencion": (sugerir_intervencion, "La siguiente intervención que corresponde, sin crearla.", _REF, None),
    "explicar_recomendacion": (explicar_recomendacion, "Explica la última propuesta del contrato.", _REF, None),
    "proponer_accion": (proponer_accion, "Crea una propuesta (requiere aprobación humana).", {
        **_REF, "accion": _TEXTO("id de una acción permitida"),
        "razon": _TEXTO("Por qué, usando solo datos consultados")}, "propuesta.crear"),
    "solicitar_aprobacion": (solicitar_aprobacion, "Envía a revisión la propuesta de un contrato.", _REF,
                             "propuesta.crear"),
    "programar_seguimiento": (programar_seguimiento, "Agenda una revisión de un contrato.", {
        **_REF, "fecha": _TEXTO("AAAA-MM-DD"), "motivo": _TEXTO("Qué revisar, sin datos personales")},
        "gestion.registrar"),
}
AGREGADAS = ("riesgo_cartera", "politicas_cobranza", "capacidad_ejecutivos", "resultados_equipo", "resultados_piloto")


def disponibles(ctx: Contexto) -> list[str]:
    salida = []
    for nombre, (_, _, _, permiso) in HERRAMIENTAS.items():
        if ctx.agregado and nombre not in AGREGADAS:
            continue
        if permiso and not (ctx.escritura and ctx.quien.puede(permiso)):
            continue
        salida.append(nombre)
    return salida


def esquemas(ctx: Contexto) -> list[dict]:
    """Definiciones, en el formato de funciones de Ollama y las API compatibles, de lo que ESTA persona puede usar."""
    return [{"type": "function", "function": {
        "name": nombre, "description": HERRAMIENTAS[nombre][1],
        "parameters": {"type": "object", "properties": HERRAMIENTAS[nombre][2],
                       "required": list(HERRAMIENTAS[nombre][2]), "additionalProperties": False}}}
        for nombre in disponibles(ctx)]


def ejecutar(ctx: Contexto, nombre: str, argumentos: dict) -> dict:
    """Ejecuta una herramienta autorizada y deja constancia, también de los intentos fallidos."""
    try:
        if nombre not in HERRAMIENTAS:
            raise ErrorDeHerramienta("herramienta desconocida")
        if nombre not in disponibles(ctx):
            raise ErrorDeHerramienta("herramienta no autorizada para esta persona o esta solicitud")
        funcion, _, parametros, _ = HERRAMIENTAS[nombre]
        if not isinstance(argumentos, dict) or set(argumentos) != set(parametros):
            raise ErrorDeHerramienta(f"argumentos esperados: {sorted(parametros)}")
        resultado, ok = funcion(ctx, **argumentos), True
    except ErrorDeHerramienta as error:
        resultado, ok = {"error": str(error)}, False
    except HTTPException as error:
        resultado, ok = {"error": str(error.detail)}, False
    ctx.pasos.append({"herramienta": nombre, "argumentos": argumentos, "resultado": resultado, "ok": ok})
    return resultado
