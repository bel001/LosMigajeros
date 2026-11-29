"""PULSE Protect: protocolo de atención para contratos con deterioro sostenido.

Es un indicador OPERATIVO calculado con pagos observados. No es una probabilidad de terminación anticipada:
no existe una etiqueta confiable con la que validarlo.
"""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends

from app import bandeja, db, dominio, eventos, ficha
from app.dependencias import base, configuracion

rutas = APIRouter(prefix="/api")
URGENCIAS = ("Inmediata", "Alta", "Seguimiento")
NOTA = ("Indicador operativo a partir de pagos observados. No es una probabilidad validada de que el contrato "
        "termine antes de tiempo.")


def historiales(conexion) -> dict[str, list[dict]]:
    salida: dict[str, list[dict]] = {}
    for f in db.filas(conexion, "SELECT * FROM historial ORDER BY n_cuota"):
        salida.setdefault(f["id_contrato"], []).append(f)
    return salida


def evaluar(conexion, caso: dict, cfg: dict, corte: str, historial: list[dict]) -> dict:
    """Señales observadas, urgencia, próximo vencimiento y calidad de la información de un contrato."""
    dias = cfg["evento"]["dias"]
    s = eventos.situacion(historial, corte, dias) if historial else None
    deterioro = bool(caso.get("caida_sostenida")) or bool(s and s["racha"] >= cfg["protect"]["cuotas_seguidas"])
    vence = dominio.fecha_de(caso["cuotas"][0]["vence"] if caso["cuotas"] else caso["proxima_cuota"])
    faltan = (vence - dominio.inicio_del_plan(corte)).days if vence else None

    senales = []
    if s:
        if s["racha"] >= cfg["protect"]["cuotas_seguidas"]:
            senales.append(f"{s['racha']} cuotas seguidas con {dias} días o más de atraso")
        if s["cuotas_abiertas"]:
            senales.append(f"{s['cuotas_abiertas']} cuota(s) sin completar; la más antigua lleva "
                           f"{s['dias_abierta_max']} días")
        if s["refinanciadas"]:
            senales.append(f"{s['refinanciadas']} cuota(s) refinanciadas en el historial")
    elif caso.get("caida_sostenida"):
        senales.append("El cuaderno marca caída sostenida (sin historial importado para detallarla)")
    trabajo = ficha.trabajo(conexion, caso["id_contrato"], corte)
    if trabajo and trabajo["cambio_pct"]["km"] is not None and trabajo["cambio_pct"]["km"] < 0:
        senales.append("Su última semana con señal registra menos kilómetros que su promedio")

    reglas = cfg["protect"]
    if not deterioro:
        urgencia, porque = None, None
    elif faltan is not None and faltan <= reglas["inmediata_si_vence_en_dias"]:
        urgencia = "Inmediata"
        porque = f"vence una cuota en los primeros {reglas['inmediata_si_vence_en_dias']} días del plan"
    elif s and s["dias_abierta_max"] >= reglas["inmediata_si_dias_sin_completar"]:
        urgencia, porque = "Inmediata", f"hay una cuota sin completar hace {s['dias_abierta_max']} días"
    elif s is None or s["cuotas_abiertas"]:
        urgencia, porque = "Alta", "tiene cuotas sin completar" if s else "sin historial para descartarlo"
    else:
        urgencia, porque = "Seguimiento", "no tiene cuotas abiertas hoy"

    calidad = trabajo["calidad"] if trabajo else None
    return {
        "deterioro": deterioro, "urgencia": urgencia, "porque": porque, "senales": senales,
        "proximo_vencimiento": dominio.dia_corto(vence) if vence else None, "dias_para_vencer": faltan,
        "situacion": s,
        "calidad": {
            "historial": f"{s['cuotas_vistas']} cuotas observadas" if s else "Sin historial de pagos",
            "gps": ("Sin GPS" if not calidad else
                    f"{calidad['con_km']} de {calidad['semanas']} semanas con kilómetros; "
                    f"{calidad['sin_senal']} sin señal"),
            "completa": bool(s) and bool(calidad) and not calidad["sin_senal"],
        },
    }


@rutas.get("/continuidad")
def continuidad(conexion=Depends(base), cfg=Depends(configuracion)):
    from app import gestiones, propuestas

    corte = db.leer_meta(conexion)["fecha_corte"]
    todo = historiales(conexion)
    registradas = gestiones.por_contrato(conexion)
    abiertas = propuestas.abiertas_por_contrato(conexion)
    casos = []
    for caso in bandeja.casos(conexion).values():
        if caso["grupo_piloto"] == "control":  # el protocolo es parte de PULSE
            continue
        e = evaluar(conexion, caso, cfg, corte, todo.get(caso["id_contrato"], []))
        if not e["deterioro"]:
            continue
        propuesta = abiertas.get(caso["id_contrato"])
        del e["situacion"]
        casos.append({
            **e, "ref": caso["ref"], "id": caso["id_contrato"],
            "nivel": dominio.nivel(caso["riesgo"], cfg["niveles"]), "_riesgo": caso["riesgo"],
            "accion": propuestas.politica(cfg, "plan_continuidad")["nombre"],
            "requiere_supervisor": True,
            "propuesta": propuesta and {"id": propuesta["id"], "estado": propuesta["estado"]},
            "gestionado": any(g["fecha_corte"] == corte for g in registradas.get(caso["id_contrato"], [])),
        })
    casos.sort(key=lambda c: (URGENCIAS.index(c["urgencia"]), -c["_riesgo"], c["id"]))
    for c in casos:
        del c["_riesgo"]
    return {"nota": NOTA, "total": len(casos),
            "por_urgencia": {u: sum(c["urgencia"] == u for c in casos) for u in URGENCIAS}, "casos": casos}
