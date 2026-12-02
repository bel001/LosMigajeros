"""Control de operaciones del supervisor: carga del equipo y lo que requiere una decisión."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app import asignacion, bandeja, continuidad, db, dominio, gestiones, plan, propuestas, reloj
from app.dependencias import Identidad, base, configuracion, requiere

rutas = APIRouter(prefix="/api")


@rutas.get("/operaciones")
def operaciones(conexion=Depends(base), cfg=Depends(configuracion),
                quien: Identidad = Depends(requiere("operaciones.ver"))):
    ids = quien.contratos("operaciones.ver")
    semana = plan.armar(conexion, cfg, ids)
    casos = bandeja.casos(conexion, ids)
    registradas = gestiones.por_contrato(conexion)
    corte, hoy = db.leer_meta(conexion)["fecha_corte"], reloj.hoy(conexion)
    gracia = cfg["mora"]["dias_gracia_promesa"]
    responsables = asignacion.de_contratos(conexion)
    dia = next((d for d in semana["dias"] if d["hoy"]), None)
    abiertas = [p for p in propuestas.listado(conexion, cfg, quien, "propuesta.aprobar") if p["vigente"]]
    protect = continuidad.listar(conexion, cfg, ids)
    vencidas = [c for k, c in casos.items() if gestiones.estado_de_gestion(
        registradas.get(k, []), corte, hoy, gracia) == "promesa_vencida"]

    equipo = []
    for e in asignacion.ejecutivos(conexion, quien["equipo"]):
        propios = [k for k in casos if responsables.get(k, {}).get("ejecutivo_id") == e["id"]]
        del_dia = [c for g in (dia["ejecutivos"] if dia else []) if g["ejecutivo_id"] == e["id"] for c in g["casos"]]
        hechos = len({k for k in propios for g in registradas.get(k, []) if g["creado"][:10] == hoy.isoformat()})
        equipo.append({
            "id": e["id"], "nombre": e["nombre"], "cartera": len(propios), "planificados_hoy": len(del_dia),
            "atendidos_hoy": hechos, "cupo": semana["por_dia"],
            "libre_hoy": max(semana["por_dia"] - max(len(del_dia), hechos), 0),
            "promesas_vencidas": sum(c["id_contrato"] in propios for c in vencidas),
            "devueltas": sum(p["estado"] == "devuelta" and p["contrato"] in propios for p in abiertas),
        })

    resumen = lambda c: {"ref": c["ref"], "id": c["id_contrato"],
                         "nivel": dominio.nivel(c["riesgo"], cfg["reglas"]["niveles"]),
                         "responsable": next((e["nombre"] for e in equipo
                                              if e["id"] == responsables.get(c["id_contrato"], {}).get("ejecutivo_id")),
                                             None)}
    return {
        "fecha": dominio.dia_corto(hoy), "equipo_nombre": quien["equipo"], "equipo": equipo,
        "plan_terminado": semana["terminado"], "sin_cupo": semana["sin_cupo"],
        "sin_cupo_casos": semana["sin_cupo_casos"][:30],
        "aprobaciones": [p for p in abiertas if p["estado"] == "pendiente_revision"],
        "promesas_vencidas": [resumen(c) for c in sorted(vencidas, key=lambda c: -c["riesgo"])[:30]],
        "criticos": [c for c in protect if c["urgencia"] == "Inmediata" and not c["propuesta"]
                     and c["etapa"] not in ("estabilizado", "escalado")][:30],
        "indicadores": {
            "cartera": len(casos), "planificados_hoy": sum(e["planificados_hoy"] for e in equipo),
            "atendidos_hoy": sum(e["atendidos_hoy"] for e in equipo),
            "por_aprobar": sum(p["estado"] == "pendiente_revision" for p in abiertas),
            "promesas_vencidas": len(vencidas), "continuidad": len(protect),
        },
    }
