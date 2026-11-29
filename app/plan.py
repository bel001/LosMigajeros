"""Plan del lunes: reparte los casos de la semana entre días y ejecutivos según su capacidad."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, Query

from app import ajustes, bandeja, db, dominio, gestiones
from app.dependencias import base, configuracion

rutas = APIRouter(prefix="/api")


def dias_del_plan(corte: str, cuantos: int) -> list[dt.date]:
    """Días seguidos desde el lunes en que empieza el plan."""
    lunes = dominio.inicio_del_plan(corte)
    return [lunes + dt.timedelta(days=i) for i in range(cuantos)]


def programar(casos: list[dict], dias: list[dt.date], capacidad: int, cfg: dict):
    """Asigna cada caso a un día. Primero las caídas sostenidas; luego lo que vence antes.

    Un contrato al día no se contacta antes de que abra su ventana (2-3 días antes del vencimiento;
    1 día en el grupo "proceso actual" del piloto). Devuelve ({día: [casos]}, sin_cupo).
    """
    primero, ultimo = dias[0], dias[-1]
    pendientes = []
    for c in casos:
        urgente = c["pestana"] == "atrasados" or c.get("caida_sostenida")  # desde el lunes
        desde, hasta = (primero, primero) if urgente else dominio.ventana_de_contacto(
            c["proxima_cuota"], c.get("grupo_piloto"), cfg)
        if desde is None:
            desde, hasta = primero, ultimo
        pendientes.append({**c, "_desde": min(max(desde, primero), ultimo), "_hasta": max(hasta, primero),
                           "_limite": hasta})

    agenda: dict[dt.date, list[dict]] = {}
    for dia in dias:
        disponibles = sorted(
            (c for c in pendientes if c["_desde"] <= dia),
            key=lambda c: (not c.get("caida_sostenida"), c["_hasta"], c["pestana"] != "atrasados",
                           -c["riesgo"], c["id_contrato"]))
        agenda[dia] = [{**c, "tarde": dia > c["_limite"]} for c in disponibles[:capacidad]]
        elegidos = {c["id_contrato"] for c in agenda[dia]}
        pendientes = [c for c in pendientes if c["id_contrato"] not in elegidos]
    return agenda, pendientes


@rutas.get("/plan")
def plan(gestores: int | None = Query(None, ge=1, le=100), conexion=Depends(base), cfg=Depends(configuracion)):
    valores = ajustes.leer(conexion, cfg)
    ejecutivos = gestores or valores["gestores"]
    por_dia = valores["llamadas_por_dia"]
    corte = db.leer_meta(conexion)["fecha_corte"]
    casos = list(bandeja.casos(conexion).values())
    registradas = gestiones.por_contrato(conexion)
    agenda, sin_cupo = programar(
        casos, dias_del_plan(corte, valores["dias_por_semana"]), ejecutivos * por_dia, cfg)

    def fila(c):
        estado = gestiones.estado_de_gestion(
            registradas.get(c["id_contrato"], []), corte, dt.date.today(), cfg["mora"]["dias_gracia_promesa"])
        return {
            "ref": c["ref"], "id": c["id_contrato"], "pestana": c["pestana"], "estado": estado, "tarde": c["tarde"],
            "nivel": dominio.nivel(c["riesgo"], cfg["niveles"]),
            "contactar": bandeja.contacto(c, cfg, corte), "caida_sostenida": c["caida_sostenida"],
        }

    alertas = conexion.execute("SELECT COUNT(*) FROM alertas").fetchone()[0]
    return {
        "capacidad": dominio.resumen_capacidad(alertas, por_dia), "ejecutivos": ejecutivos, "por_dia": por_dia,
        "casos": len(casos), "fuera_de_alertas": len(casos) - alertas, "sin_cupo": len(sin_cupo),
        "dias": [
            {"fecha": dominio.dia_corto(dia), "total": len(lista),
             "caidas": sum(c["caida_sostenida"] for c in lista),
             "ejecutivos": [{"numero": i + 1, "casos": [fila(c) for c in lista[i::ejecutivos]]}
                            for i in range(min(ejecutivos, len(lista)))]}
            for dia, lista in agenda.items()
        ],
    }
