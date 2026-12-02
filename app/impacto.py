"""Inteligencia de cartera (gerencia), simulador económico y registro de aprendizaje.

Separa lo observado de lo estimado y de lo hipotético. Solo cifras agregadas: ningún contrato individual.
"""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app import ajustes, asignacion, bandeja, continuidad, db, dominio, eventos, gestiones, piloto, reglas, reloj
from app.dependencias import Identidad, base, configuracion, requiere

rutas = APIRouter(prefix="/api")


def _soles(cantidad: float, cuota: float | None) -> int | None:
    return None if cuota is None else round(cantidad * cuota)


@rutas.get("/gerencia")
def gerencia(conexion=Depends(base), cfg=Depends(configuracion),
             quien: Identidad = Depends(requiere("impacto.ver"))):
    meta = db.leer_meta(conexion)
    corte, hoy = meta["fecha_corte"], reloj.hoy(conexion)
    valores = ajustes.leer(conexion, cfg)
    cuota = valores["cuota_semanal_promedio"]
    probabilidades = [f[0] for f in conexion.execute("SELECT probabilidad FROM contratos")]
    esperado_cuotas, programadas = conexion.execute(
        "SELECT IFNULL(SUM(p), 0), COUNT(*) FROM cuotas WHERE vence > ?", (corte,)).fetchone()
    historial = continuidad.historiales(conexion)
    umbral = cfg["reglas"]["umbral_evento_dias"]
    situaciones = [eventos.situacion(h, corte, umbral) for h in historial.values()]
    abiertas = sum(s["cuotas_abiertas"] for s in situaciones)
    casos = bandeja.casos(conexion)
    registradas = gestiones.por_contrato(conexion)
    todas = [g for lista in registradas.values() for g in lista]
    gracia = cfg["mora"]["dias_gracia_promesa"]
    plata = piloto.dinero(todas, hoy, gracia)
    protect = continuidad.listar(conexion, cfg, None)

    equipos = {}
    responsables = asignacion.de_contratos(conexion)
    for identificador in casos:
        nombre = responsables.get(identificador, {}).get("equipo", "Sin equipo")
        e = equipos.setdefault(nombre, {"equipo": nombre, "casos": 0, "gestiones": 0, "con_gestion": 0,
                                        "pagos_confirmados": 0, "soles_confirmados": 0.0, "promesas_resueltas": 0,
                                        "promesas_cumplidas": 0})
        propias = registradas.get(identificador, [])
        d = piloto.dinero(propias, hoy, gracia)
        e["casos"] += 1
        e["gestiones"] += len(propias)
        e["con_gestion"] += bool(propias)
        e["pagos_confirmados"] += d["pagos_confirmados"] + d["pagos_confirmados_sin_monto"]
        e["soles_confirmados"] += d["soles_confirmados"]
        e["promesas_resueltas"] += d["promesas_resueltas"]
        e["promesas_cumplidas"] += d["promesas_cumplidas"]
    for e in equipos.values():
        e["soles_confirmados"] = round(e["soles_confirmados"]) if cuota is not None else None

    costo = valores["costo_por_gestion"]
    return {
        "cartera": {
            "evaluados": len(probabilidades),
            "por_nivel": [{"nivel": n, "contratos": sum(
                dominio.nivel(p, cfg["reglas"]["niveles"]) == n for p in probabilidades)} for n in dominio.NIVELES],
            "alertas_oficiales": sum(c["oficial"] for c in casos.values()),
            "preventivos": sum(not c["oficial"] for c in casos.values()),
        },
        "observado_al_corte": None if not situaciones else {
            "contratos_con_historial": len(situaciones),
            "con_cuotas_sin_completar": sum(s["cuotas_abiertas"] > 0 for s in situaciones),
            "con_cuota_sin_completar_larga": sum(s["dias_abierta_max"] >= umbral for s in situaciones),
            "cuotas_sin_completar": abiertas, "dias": umbral,
        },
        "importes": {
            "con_montos": cuota is not None, "cuotas_programadas": programadas,
            "programado": _soles(programadas, cuota),
            "pendiente_al_corte": _soles(abiertas, cuota) if situaciones else None,
            "esperado_en_mora": _soles(esperado_cuotas, cuota),
            "pagos_confirmados": None if cuota is None else round(plata["soles_confirmados"]),
            "pagos_sin_monto": plata["pagos_confirmados_sin_monto"],
            "pagos_por_confirmar": None if cuota is None else round(plata["monto_sin_confirmar"]),
            "promesas": None if cuota is None else round(plata["monto_prometido"]),
            "costo_gestiones": None if costo is None else round(costo * len(todas)),
            "gestiones": len(todas),
        },
        "continuidad": {
            "casos": len(protect),
            "por_urgencia": {u: sum(c["urgencia"] == u for c in protect) for u in continuidad.URGENCIAS},
            "por_etapa": {continuidad.ETAPAS[k]: sum(c["etapa"] == k for c in protect) for k in continuidad.ETAPAS},
            "nota": continuidad.NOTA,
        },
        "equipos": sorted(equipos.values(), key=lambda e: e["equipo"]),
        "politicas": [{k: p[k] for k in ("politica", "nombre", "supervisor", "texto")} for p in cfg["politicas"]],
        "reglas": reglas.publicas(cfg), "reloj": reloj.estado(conexion),
    }


# ---------------------------------------------------------------- simulador
class Simulacion(BaseModel):
    """Todos los valores son supuestos de quien simula. Vacío = no se calcula esa línea."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    cuota_semanal: float = Field(gt=0, le=1_000_000)
    contratos: int = Field(ge=1, le=100_000)
    ejecutivos: int = Field(ge=1, le=1000)
    capacidad_diaria: int = Field(ge=1, le=1000)
    dias_por_semana: int | None = Field(default=None, ge=1, le=7)   # vacío: el de config.yaml
    recuperacion_adicional: float | None = Field(default=None, ge=0, le=1)
    costo_por_intervencion: float | None = Field(default=None, ge=0, le=1_000_000)
    terminaciones_evitadas: int | None = Field(default=None, ge=0, le=100_000)
    valor_por_terminacion: float | None = Field(default=None, ge=0, le=100_000_000)


def simular(s: Simulacion, cfg: dict) -> dict:
    cuotas = cfg["reglas"]["cuotas_por_contrato"] or 1
    semanas = max(cfg["reglas"]["horizonte_dias"] // 7, 1)
    dias = s.dias_por_semana or cfg["calculadora"]["dias_por_semana"]
    capacidad = s.ejecutivos * s.capacidad_diaria * dias * semanas
    atendidos = min(s.contratos, capacidad)
    programado = s.contratos * cuotas * s.cuota_semanal
    recuperacion = (None if s.recuperacion_adicional is None
                    else atendidos * cuotas * s.cuota_semanal * s.recuperacion_adicional)
    costo = None if s.costo_por_intervencion is None else atendidos * s.costo_por_intervencion
    terminaciones = (None if s.terminaciones_evitadas is None or s.valor_por_terminacion is None
                     else s.terminaciones_evitadas * s.valor_por_terminacion)
    redondear = lambda v: None if v is None else round(v, 2)
    return {
        "capacidad_del_horizonte": capacidad, "contratos_atendibles": atendidos, "semanas": semanas,
        "cuotas_por_contrato": cuotas, "importe_programado": redondear(programado),
        "recuperacion_hipotetica": redondear(recuperacion), "costo_hipotetico": redondear(costo),
        "terminaciones_hipoteticas": redondear(terminaciones),
        "diferencia_recuperacion_menos_costo": redondear(
            None if recuperacion is None or costo is None else recuperacion - costo),
        "avisos": [
            "Simulación con supuestos ingresados a mano: no son resultados observados.",
            "El importe programado no es dinero recuperado, pérdida evitada ni utilidad.",
            "No existe una estimación validada de terminaciones evitadas.",
        ],
    }


@rutas.get("/simulador")
def iniciales(conexion=Depends(base), cfg=Depends(configuracion),
              quien: Identidad = Depends(requiere("impacto.ver"))):
    v = ajustes.leer(conexion, cfg)
    ficticios = db.leer_meta(conexion).get("origen") == "demo"
    return {
        "cuota_semanal": v["cuota_semanal_promedio"],
        "cuota_rango": None if ficticios else ajustes.negocio(cfg).get("cuota_rango"),
        "contratos": conexion.execute("SELECT COUNT(*) FROM alertas").fetchone()[0],
        "ejecutivos": max(len(asignacion.ejecutivos(conexion)), 1) if asignacion.ejecutivos(conexion)
        else v["gestores"],
        "capacidad_diaria": v["llamadas_por_dia"], "dias_por_semana": v["dias_por_semana"],
        "costo_por_intervencion": v["costo_por_gestion"],
    }


@rutas.post("/simulador")
def calcular(datos: Simulacion, cfg=Depends(configuracion), quien: Identidad = Depends(requiere("impacto.ver"))):
    return simular(datos, cfg)


# ---------------------------------------------------------------- aprendizaje
@rutas.get("/aprendizaje")
def aprendizaje(conexion=Depends(base), cfg=Depends(configuracion),
                quien: Identidad = Depends(requiere("impacto.ver"))):
    """Qué intervenciones se hicieron y qué pasó después. Registro para el futuro: no estima efectos."""
    ids = None if quien["rol"] == "gerente" else quien.contratos("impacto.ver")
    hoy, gracia = reloj.hoy(conexion), cfg["mora"]["dias_gracia_promesa"]
    horizonte = dt.timedelta(days=cfg["reglas"]["horizonte_dias"])
    nombres = {p["politica"]: p["nombre"] for p in cfg["politicas"]}
    grupos: dict[tuple, dict] = {}
    for identificador, propias in gestiones.por_contrato(conexion).items():
        if ids is not None and identificador not in ids:
            continue
        estados = gestiones.estados_de_promesas(propias, hoy, gracia)
        for g in propias:
            clave = (g["politica"], g["canal"])
            fila = grupos.setdefault(clave, {
                "intervencion": nombres.get(g["politica"], "Gestión sin propuesta"),
                "canal": gestiones.CANALES[g["canal"]], "gestiones": 0, "con_pago_confirmado": 0, "promesas": 0,
                "promesas_cumplidas": 0})
            limite = (dt.date.fromisoformat(g["creado"][:10]) + horizonte).isoformat()
            fila["gestiones"] += 1
            fila["con_pago_confirmado"] += any(
                x["resultado"] == "pago" and x["confirmado"] and g["creado"] <= x["creado"] <= limite + "T99"
                for x in propias)
            fila["promesas"] += g["resultado"] == "promesa"
            fila["promesas_cumplidas"] += estados.get(g["id"]) == "cumplida"
    return {
        "filas": sorted(grupos.values(), key=lambda f: -f["gestiones"]),
        "nota": ("Conteos descriptivos. Quien recibe cada intervención no se eligió al azar, así que no miden su "
                 "efecto. No hay datos suficientes para modelar efectividad."),
    }
