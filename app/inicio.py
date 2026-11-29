"""Pantalla "Hoy": cuánto falta de la semana y cuál es el siguiente caso a acompañar."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app import bandeja, dominio, plan
from app.dependencias import base, configuracion

rutas = APIRouter(prefix="/api")


@rutas.get("/hoy")
def hoy(ejecutivo: int | None = Query(None, ge=1, le=100), conexion=Depends(base), cfg=Depends(configuracion)):
    """Cola de trabajo en el orden del plan; las promesas vencidas pasan adelante."""
    p = plan.calcular(conexion, cfg)
    ejecutivos = p["ejecutivos"]
    elegido = ejecutivo if ejecutivo and ejecutivo <= ejecutivos else None
    propios = []
    for dia in p["dias"]:
        propios += p["agenda"][dia][elegido - 1::ejecutivos] if elegido else p["agenda"][dia]
    if not elegido:
        propios += p["sin_cupo"]
    unicos = {}
    for c in propios:  # un contrato cuenta una vez, aunque tenga además un seguimiento
        unicos.setdefault(c["id_contrato"], c)

    pendientes = sorted((c for c in unicos.values() if c["estado"] != "gestionado"),
                        key=lambda c: c["estado"] != "promesa_vencida")  # orden estable: respeta el plan
    cuota = p["valores"]["cuota_semanal_promedio"]
    alertas = conexion.execute("SELECT COUNT(*) FROM alertas").fetchone()[0]
    return {
        "inicio": dominio.dia_corto(p["dias"][0]), "ejecutivos": ejecutivos, "ejecutivo": elegido,
        "total": len(unicos), "gestionados": len(unicos) - len(pendientes), "pendientes": len(pendientes),
        "en_espera": len(p["en_espera"]),
        "promesas_vencidas": sum(c["estado"] == "promesa_vencida" for c in pendientes),
        "caidas_pendientes": sum(c["caida_sostenida"] for c in pendientes),
        "sorpresas_pendientes": sum(c["pestana"] == "sorpresas" for c in pendientes),
        "capacidad": dominio.resumen_capacidad(alertas, p["por_dia"]),
        "cola": [c["ref"] for c in pendientes],
        "siguientes": [bandeja.tarjeta(c, cfg, cuota, p["corte"]) for c in pendientes[:4]],
    }
