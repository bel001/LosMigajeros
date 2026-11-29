"""Pantalla "Hoy": cuánto falta de la semana y cuál es el siguiente caso a acompañar."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, Query

from app import ajustes, bandeja, db, dominio, gestiones, plan
from app.dependencias import base, configuracion

rutas = APIRouter(prefix="/api")


@rutas.get("/hoy")
def hoy(ejecutivo: int | None = Query(None, ge=1, le=100), conexion=Depends(base), cfg=Depends(configuracion)):
    """Cola de trabajo en el orden del plan; las promesas vencidas pasan adelante."""
    valores = ajustes.leer(conexion, cfg)
    ejecutivos, por_dia = valores["gestores"], valores["llamadas_por_dia"]
    corte = db.leer_meta(conexion)["fecha_corte"]
    casos = list(bandeja.casos(conexion).values())
    registradas = gestiones.por_contrato(conexion)
    for c in casos:
        c["estado"] = gestiones.estado_de_gestion(
            registradas.get(c["id_contrato"], []), corte, dt.date.today(), cfg["mora"]["dias_gracia_promesa"])

    dias = plan.dias_del_plan(corte, valores["dias_por_semana"])
    agenda, sin_cupo = plan.programar(casos, dias, ejecutivos * por_dia, cfg)
    elegido = ejecutivo if ejecutivo and ejecutivo <= ejecutivos else None
    propios = []
    for dia in dias:
        propios += agenda[dia][elegido - 1::ejecutivos] if elegido else agenda[dia]
    if not elegido:
        propios += sin_cupo

    pendientes = sorted((c for c in propios if c["estado"] != "gestionado"),
                        key=lambda c: c["estado"] != "promesa_vencida")  # orden estable: respeta el plan
    cuota = valores["cuota_semanal_promedio"]
    alertas = conexion.execute("SELECT COUNT(*) FROM alertas").fetchone()[0]
    return {
        "inicio": dominio.dia_corto(dias[0]), "ejecutivos": ejecutivos, "ejecutivo": elegido,
        "total": len(propios), "gestionados": len(propios) - len(pendientes), "pendientes": len(pendientes),
        "promesas_vencidas": sum(c["estado"] == "promesa_vencida" for c in pendientes),
        "caidas_pendientes": sum(c["caida_sostenida"] for c in pendientes),
        "sorpresas_pendientes": sum(c["pestana"] == "sorpresas" for c in pendientes),
        "capacidad": dominio.resumen_capacidad(alertas, por_dia),
        "cola": [c["ref"] for c in pendientes],
        "siguientes": [bandeja.tarjeta(c, cfg, cuota, corte) for c in pendientes[:4]],
    }
