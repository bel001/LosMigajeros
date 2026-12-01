"""PULSE Optimizer: reparte el trabajo de la semana entre días y ejecutivos.

- Nadie recibe más de `llamadas_por_dia` clientes por día, contando lo que ya se atendió ese día.
- Primero las promesas vencidas, luego los seguimientos del día, la caída sostenida y lo que vence antes.
- Una parte de cada día se reserva para prevención; si no se usa, se libera.
- Una promesa vigente no se vuelve a llamar antes de su fecha.
- Solo ordena el trabajo: el ranking oficial del modelo no se modifica.
"""
from __future__ import annotations

import datetime as dt
import math

from fastapi import APIRouter, Depends, Query

from app import ajustes, bandeja, db, dominio, gestiones, reglas
from app.dependencias import base, configuracion

rutas = APIRouter(prefix="/api")


def dias_del_plan(corte: str, cuantos: int) -> list[dt.date]:
    """Días seguidos desde el lunes en que empieza el plan."""
    lunes = dominio.inicio_del_plan(corte)
    return [lunes + dt.timedelta(days=i) for i in range(cuantos)]


def _preparar(caso: dict, dias: list[dt.date], cfg: dict) -> dict:
    primero, ultimo = dias[0], dias[-1]
    seguimiento = caso.get("seguimiento")  # fecha en que toca revisar una promesa
    if seguimiento:
        desde, hasta = seguimiento, seguimiento
        tipo = "seguimiento"
    else:
        urgente = caso["pestana"] == "atrasados" or caso.get("caida_sostenida")  # desde el lunes
        desde, hasta = (primero, primero) if urgente else dominio.ventana_de_contacto(
            caso["proxima_cuota"], caso.get("grupo_piloto"), cfg)
        if desde is None:
            desde, hasta = primero, ultimo
        tipo = "cobranza" if caso["pestana"] == "atrasados" else "preventivo"
    return {**caso, "tipo": tipo, "_desde": min(max(desde, primero), ultimo), "_hasta": max(hasta, primero),
            "_limite": hasta}


def _prioridad(c: dict) -> tuple:
    clase = 0 if c.get("vencida") else 1 if c["tipo"] == "seguimiento" else 2
    # El último desempate es el ranking oficial.
    return (clase, not c.get("caida_sostenida"), c["_hasta"], c["pestana"] != "atrasados", -c["riesgo"],
            c["id_contrato"])


def programar(casos: list[dict], dias: list[dt.date], capacidad: int, cfg: dict,
              ocupados: dict[dt.date, int] | None = None, reserva: float = 0.0, desde_hoy: dt.date | None = None):
    """Asigna cada caso a un día sin pasar la capacidad. Devuelve ({día: [casos]}, sin_cupo).

    Un contrato al día no se contacta antes de que abra su ventana (2-3 días antes del vencimiento;
    1 día en el grupo "proceso actual" del piloto). `ocupados` son cupos ya usados cada día y los días
    anteriores a `desde_hoy` no reciben trabajo nuevo.
    """
    activos = [d for d in dias if desde_hoy is None or d >= desde_hoy] or dias
    pendientes = [_preparar(c, activos, cfg) for c in casos]
    agenda: dict[dt.date, list[dict]] = {}
    for dia in dias:
        libres = max(capacidad - (ocupados or {}).get(dia, 0), 0)
        if dia not in activos:
            agenda[dia] = []
            continue
        disponibles = sorted((c for c in pendientes if c["_desde"] <= dia), key=_prioridad)
        preventivos = [c for c in disponibles if c["tipo"] == "preventivo"]
        reservados = preventivos[:min(math.ceil(capacidad * reserva - 1e-9), libres)]
        elegidos = {c["id_contrato"] for c in reservados}
        resto = [c for c in disponibles if c["id_contrato"] not in elegidos][:libres - len(reservados)]
        del_dia = sorted(reservados + resto, key=_prioridad)
        agenda[dia] = [{**c, "tarde": dia > c["_limite"]} for c in del_dia]
        elegidos = {c["id_contrato"] for c in del_dia}
        pendientes = [c for c in pendientes if c["id_contrato"] not in elegidos]
    return agenda, pendientes


def calcular(conexion, cfg: dict, gestores: int | None = None, hoy: dt.date | None = None) -> dict:
    """Casos, hechos y agenda de la semana. Base común del Plan y de la pantalla Hoy."""
    hoy = hoy or dt.date.today()
    r = reglas.obtener(cfg)
    valores = ajustes.leer(conexion, cfg)
    ejecutivos, por_dia = gestores or valores["gestores"], valores["llamadas_por_dia"]
    corte = db.leer_meta(conexion)["fecha_corte"]
    gracia = r["atraso"]["dias_gracia_promesa"]
    dias = dias_del_plan(corte, valores["dias_por_semana"])
    registradas = gestiones.por_contrato(conexion)
    casos = list(bandeja.casos(conexion, cfg).values())

    hechos: dict[dt.date, list[dict]] = {d: [] for d in dias}
    nuevos, en_espera = [], []
    for c in casos:
        propias = registradas.get(c["id_contrato"], [])
        c["estado"] = gestiones.estado_de_gestion(propias, corte, hoy, gracia)
        estados = gestiones.estados_de_promesas(propias, hoy, gracia)
        ultima = max(estados) if estados else None
        seguimiento = None
        if ultima and estados[ultima] in ("vigente", "vencida") and c["estado"] != "gestionado" or (
                ultima and estados[ultima] == "vigente"):
            promesa = next(g for g in propias if g["id"] == ultima)
            seguimiento = dt.date.fromisoformat(promesa["promesa_fecha"]) + dt.timedelta(days=gracia)
        atendido = c["estado"] == "gestionado"
        if atendido:
            cuando = dt.date.fromisoformat(
                max(g["creado"] for g in propias if g["fecha_corte"] == corte)[:10])
            dia = next((d for d in reversed(dias) if d <= cuando), dias[0])
            hechos[dia].append({**c, "tipo": "hecho", "tarde": False})
        if seguimiento and seguimiento > dias[-1]:
            if not atendido:
                en_espera.append(c)
        elif seguimiento:
            nuevos.append({**c, "seguimiento": seguimiento, "vencida": c["estado"] == "promesa_vencida"})
        elif not atendido:
            nuevos.append(c)

    agenda, sin_cupo = programar(
        nuevos, dias, ejecutivos * por_dia, cfg, {d: len(v) for d, v in hechos.items()},
        r["alertas"]["reserva_prevencion"], hoy)
    return {
        "casos": casos, "dias": dias, "agenda": {d: hechos[d] + agenda[d] for d in dias}, "sin_cupo": sin_cupo,
        "en_espera": en_espera, "ejecutivos": ejecutivos, "por_dia": por_dia, "corte": corte, "valores": valores,
    }


def armar(conexion, cfg: dict, gestores: int | None = None, hoy: dt.date | None = None) -> dict:
    p = calcular(conexion, cfg, gestores, hoy)
    ejecutivos, corte = p["ejecutivos"], p["corte"]
    r = reglas.obtener(cfg)
    cortes = r["niveles_riesgo"]

    def fila(c):
        return {
            "ref": c["ref"], "id": c["id_contrato"], "pestana": c["pestana"], "estado": c["estado"],
            "tarde": c["tarde"], "tipo": c["tipo"], "nivel": dominio.nivel(c["riesgo"], cortes),
            "contactar": ("revisar la promesa" if c["tipo"] == "seguimiento"
                          else bandeja.contacto(c, cfg, corte)),
            "caida_sostenida": c["caida_sostenida"],
        }

    alertas = conexion.execute("SELECT COUNT(*) FROM alertas").fetchone()[0]
    dias = []
    for dia, lista in p["agenda"].items():
        dias.append({
            "fecha": dominio.dia_corto(dia), "total": len(lista),
            "caidas": sum(c["caida_sostenida"] for c in lista),
            "preventivos": sum(c["tipo"] == "preventivo" for c in lista),
            "seguimientos": sum(c["tipo"] == "seguimiento" for c in lista),
            "hechos": sum(c["tipo"] == "hecho" for c in lista),
            "tarde": sum(c["tarde"] for c in lista),
            "ejecutivos": [{"numero": i + 1, "casos": [fila(c) for c in lista[i::ejecutivos]]}
                           for i in range(min(ejecutivos, len(lista)))],
        })
    resumen = lambda c: {"ref": c["ref"], "id": c["id_contrato"], "pestana": c["pestana"],
                         "nivel": dominio.nivel(c["riesgo"], cortes)}
    return {
        "capacidad": dominio.resumen_capacidad(alertas, p["por_dia"]), "ejecutivos": ejecutivos,
        "por_dia": p["por_dia"], "casos": len(p["casos"]), "fuera_de_alertas": len(p["casos"]) - alertas,
        "reserva_prevencion": round(100 * r["alertas"]["reserva_prevencion"]),
        "sin_cupo": len(p["sin_cupo"]), "sin_cupo_casos": [resumen(c) for c in p["sin_cupo"]],
        "en_espera": [resumen(c) for c in p["en_espera"]], "dias": dias,
    }


@rutas.get("/plan")
def plan(gestores: int | None = Query(None, ge=1, le=100), conexion=Depends(base), cfg=Depends(configuracion)):
    return armar(conexion, cfg, gestores)
