"""«Mi jornada»: a quién atender hoy, cuánto cupo queda y qué está pendiente."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app import bandeja, db, dominio, gestiones, plan, propuestas, reloj
from app.dependencias import Identidad, base, configuracion, requiere

rutas = APIRouter(prefix="/api")


@rutas.get("/jornada")
def jornada(conexion=Depends(base), cfg=Depends(configuracion), quien: Identidad = Depends(requiere("cartera.ver"))):
    """Lista priorizada del día: el plan de hoy y las promesas vencidas, con su estado."""
    from app import ajustes

    solo = quien["id"] if quien["rol"] == "ejecutivo" else None
    ids = quien.contratos("cartera.ver")
    semana = plan.armar(conexion, cfg, ids, solo)
    casos = bandeja.casos(conexion, ids)
    registradas = gestiones.por_contrato(conexion)
    corte, hoy = db.leer_meta(conexion)["fecha_corte"], reloj.hoy(conexion)
    gracia = cfg["mora"]["dias_gracia_promesa"]
    abiertas = propuestas.abiertas_por_contrato(conexion)
    cuota = ajustes.leer(conexion, cfg)["cuota_semanal_promedio"]
    dia = next((d for d in semana["dias"] if d["hoy"]), None)
    del_dia = [c for g in (dia["ejecutivos"] if dia else []) for c in g["casos"]]
    por_ref = {c["ref"]: c for c in casos.values()}

    lista, vistos = [], set()
    atendidos = {k for k, gs in registradas.items() for g in gs if g["creado"][:10] == hoy.isoformat()}

    def agregar(identificador: str, tipo: str, hecho: bool):
        if identificador in vistos or identificador not in casos:
            return
        vistos.add(identificador)
        caso = casos[identificador]
        caso["estado"] = gestiones.estado_de_gestion(registradas.get(identificador, []), corte, hoy, gracia)
        tarjeta = bandeja.tarjeta(caso, cfg, cuota, corte, hoy)
        propuesta = abiertas.get(identificador)
        lista.append({**tarjeta, "tipo": tipo, "hecho": hecho,
                      "propuesta": propuesta and propuestas.ESTADOS[propuesta["estado"]]})

    # Primero las promesas vencidas de la cartera, luego el plan del día en su orden.
    for identificador, caso in sorted(casos.items(), key=lambda kv: -kv[1]["riesgo"]):
        if gestiones.estado_de_gestion(registradas.get(identificador, []), corte, hoy, gracia) == "promesa_vencida":
            if any(c["ref"] == caso["ref"] for c in del_dia):
                agregar(identificador, "promesa_vencida", identificador in atendidos)
    for fila in del_dia:
        agregar(por_ref[fila["ref"]]["id_contrato"], fila["tipo"], fila["estado"] == "hecho")
    lista.sort(key=lambda c: c["hecho"])  # orden estable: lo hecho al final

    mias = [p for p in propuestas.listado(conexion, cfg, quien) if p["vigente"]]
    hechos = sum(c["hecho"] for c in lista)
    atendidos_hoy = len({k for k, gs in registradas.items() for g in gs
                         if k in casos and g["creado"][:10] == hoy.isoformat()
                         and (solo is None or g["usuario_id"] == solo)})
    cupo = semana["por_dia"] * (1 if solo else max(len(semana["ejecutivos"]), 0))
    return {
        "fecha": dominio.dia_corto(hoy), "plan_terminado": semana["terminado"],
        "sin_plan_hoy": dia is None and not semana["terminado"],
        "proximo_dia": next((d["fecha"] for d in semana["dias"] if d["fecha_iso"] > hoy.isoformat() and d["total"]),
                            None),
        "casos_en_cartera": len(casos), "total": len(lista), "hechos": hechos, "pendientes": len(lista) - hechos,
        "cupo_diario": cupo, "cupo_restante": max(cupo - max(len(lista), atendidos_hoy), 0),
        "sin_cupo": semana["sin_cupo"], "en_espera": len(semana["en_espera"]),
        "siguiente": next((c["ref"] for c in lista if not c["hecho"]), None),
        "cola": [c["ref"] for c in lista if not c["hecho"]], "lista": lista,
        "promesas_vencidas": sum(gestiones.estado_de_gestion(
            registradas.get(k, []), corte, hoy, gracia) == "promesa_vencida" for k in casos),
        "devueltas": sum(p["estado"] == "devuelta" for p in mias),
        "por_ejecutar": sum(p["estado"] == "aprobada" for p in mias),
        "esperando_aprobacion": sum(p["estado"] == "pendiente_revision" for p in mias),
    }
