"""Ficha del cliente: riesgo, escenario predictivo simulado, motivos, historial, trabajo y guion."""
from __future__ import annotations

import datetime as dt
import re

from fastapi import APIRouter, Depends, HTTPException

from app import bandeja, db, dominio, reglas
from app.dependencias import base, configuracion
from app.esquema import fecha_iso

rutas = APIRouter(prefix="/api")
SEMANAS_VISIBLES = 9


def riesgo(p: float | None, cfg: dict) -> dict | None:
    if p is None:
        return None
    cortes = reglas.obtener(cfg)["niveles_riesgo"]
    return {"nivel": dominio.nivel(p, cortes), "texto": dominio.porcentaje(p, cfg), "barra": dominio.barra(p, cfg)}


NOTA_ESCENARIO = ("Simulación del modelo sobre la próxima cuota: cuánto cambiaría su estimación si cambiara esa "
                  "señal. No demuestra que la acción cause ese resultado; eso lo mide el piloto.")


def proxima_probabilidad(caso: dict) -> float | None:
    """Probabilidad de la próxima cuota: la de la bandeja o, si no la trae, la de su predicción individual."""
    if caso["riesgo_proxima"] is not None:
        return caso["riesgo_proxima"]
    return caso["cuotas"][0]["p"] if caso["cuotas"] else None


def escalera(caso: dict, cfg: dict) -> dict | None:
    """Escenario simulado. La base y los pasos se refieren a la MISMA cuota, nunca al riesgo del contrato."""
    pasos = dominio.parsear_ruta(caso["ruta"])
    if pasos is None:
        if not caso["ruta"]:
            return None
        return {"pasos": [], "texto": dominio.tope_porcentajes(caso["ruta"], cfg), "nota": NOTA_ESCENARIO}
    meta_texto = dominio.normalizar(dominio.sin_porcentajes(caso["meta"]) or "")
    indice = next((i for i, p in enumerate(pasos) if dominio.normalizar(p["paso"]) == meta_texto), None)
    if indice is None and caso["riesgo_con_meta"] is not None:
        indice = min(range(len(pasos)), key=lambda i: abs(pasos[i]["riesgo"] - caso["riesgo_con_meta"]))
    base = proxima_probabilidad(caso)
    filas = [] if base is None else [{"paso": "Sin cambios", "es_meta": False, **riesgo(base, cfg)}]
    filas += [{"paso": p["paso"], "es_meta": i == indice, **riesgo(p["riesgo"], cfg)} for i, p in enumerate(pasos)]
    return {"pasos": filas, "texto": None, "nota": NOTA_ESCENARIO}


def historial(conexion, identificador: str, corte: str, cfg: dict | None = None) -> list[dict] | None:
    """Últimas cuotas ya vencidas a la fecha de corte. None si no se importó el Excel para este contrato."""
    filas = db.filas(conexion, "SELECT * FROM historial WHERE id_contrato = ? ORDER BY n_cuota", (identificador,))
    if not filas:
        return None
    visibles = reglas.obtener(cfg)["ventanas"]["historial_semanas_visibles"]
    fecha_corte = dt.date.fromisoformat(corte)
    salida = []
    for f in filas:
        esperada = f["fecha_esperada"]
        if esperada and esperada > corte:
            continue
        refinanciada = bool(f["refinanciada"])
        pendiente = not refinanciada and f["dias_atraso"] is None and not f["fecha_completada"]
        transcurridos = (fecha_corte - dt.date.fromisoformat(esperada)).days if pendiente and esperada else None
        dias = f["dias_atraso"]
        salida.append({
            # Días negativos en el Excel = se completó antes de vencer: no es atraso.
            "n": f["n_cuota"], "fecha": dominio.texto_cuota(esperada),
            "dias": None if dias is None else max(dias, 0), "adelanto": max(-(dias or 0), 0),
            "pendiente": pendiente, "dias_transcurridos": transcurridos, "sin_pagos": bool(f["sin_pagos"]),
            "pagos": f["n_pagos"], "refinanciada": refinanciada,
        })
    return salida[-visibles:]


def _orden_semana(texto: str):
    """Fechas por calendario; otros formatos ('2026-W9', '10') por sus números."""
    try:
        return (0, fecha_iso(texto), [])
    except ValueError:
        return (1, "", [int(n) for n in re.findall(r"\d+", texto)])


LIMITES_GPS = (
    "Describe trabajo del vehículo; no demuestra por qué una cuota se atrasa.",
    "Una semana sin señal es desconocida: no significa que no haya trabajado.",
)
LIMITE_HORAS = "Las horas vienen de una caché anterior sin certificar: no se muestran ni se usan como evidencia."


def trabajo(conexion, identificador: str, corte: str, cfg: dict | None = None) -> dict | None:
    """Termómetro de trabajo: última semana frente al promedio de las anteriores. Solo con GPS semanal."""
    semanas = db.filas(conexion, "SELECT semana, km, horas, puntos FROM gps WHERE id_contrato = ?", (identificador,))
    certificado = bool(db.modelo_activo(conexion).get("gps_certificado"))
    visibles = reglas.obtener(cfg)["ventanas"]["historial_semanas_visibles"]
    # No se muestran semanas posteriores al corte (cuando la semana es una fecha).
    semanas = [s for s in semanas if not (_orden_semana(s["semana"])[0] == 0 and _orden_semana(s["semana"])[1] >= corte)]
    semanas = sorted(semanas, key=lambda s: _orden_semana(s["semana"]))[-visibles:]
    if not semanas:
        return None
    if not certificado:
        semanas = [{**s, "horas": None} for s in semanas]
    cambios = {}
    for campo in ("km", "horas"):
        previos = [s[campo] for s in semanas[:-1] if s[campo] is not None]
        ultimo = semanas[-1][campo]
        promedio = sum(previos) / len(previos) if previos else 0
        cambios[campo] = round(100 * (ultimo - promedio) / promedio) if ultimo is not None and promedio else None
    return {
        "semanas": [{**s, "etiqueta": dominio.texto_cuota(s["semana"]), "sin_senal": s["puntos"] == 0}
                    for s in semanas],
        "cambio_pct": cambios,
        "calidad": {
            "semanas": len(semanas), "con_km": sum(s["km"] is not None for s in semanas),
            "sin_senal": sum(s["puntos"] == 0 for s in semanas), "ultima": dominio.texto_cuota(semanas[-1]["semana"]),
            "horas_certificadas": certificado,
            "limitaciones": [*LIMITES_GPS, *([] if certificado else [LIMITE_HORAS])],
        },
    }


def guion(caso: dict, cfg: dict, corte: str | None = None) -> dict:
    accion = dominio.normalizar(caso["accion"])
    especial = next((g for g in cfg["guiones"] if g.get("si_caida_sostenida")), None)
    elegido = (especial if caso.get("caida_sostenida") else None) or next(
        (g for g in cfg["guiones"] if any(dominio.normalizar(t) in accion for t in g.get("si_accion_contiene", []))),
        None,
    ) or next(g for g in cfg["guiones"] if g.get("pestana") == caso["pestana"])
    meta = dominio.sin_porcentajes(caso["meta"]) or (
        "ponerse al día" if caso["pestana"] == "atrasados" else "pagar a tiempo la próxima cuota")
    variables = {
        "meta": meta, "proxima_cuota": dominio.texto_cuota(caso["proxima_cuota"]) or "la fecha acordada",
        "contactar": bandeja.contacto({"grupo_piloto": None, "caida_sostenida": False, **caso}, cfg, corte),
    }
    rellenar = lambda t: re.sub(r"\{(\w+)\}", lambda m: variables.get(m.group(1), m.group(0)), t)
    return {"llamada": [rellenar(p) for p in elegido["llamada"]], "whatsapp": rellenar(elegido["whatsapp"])}


def buscar_caso(conexion, ref: int, cfg: dict | None = None) -> dict:
    caso = next((c for c in bandeja.casos(conexion, cfg).values() if c["ref"] == ref), None)
    if caso is None:
        raise HTTPException(404, "Este caso no está en la bandeja de la semana.")
    return caso


def seguimiento(conexion, identificador: str, cfg: dict) -> dict | None:
    """Qué toca revisar después: la última promesa abierta y su fecha de revisión."""
    from app import gestiones

    propias = db.filas(conexion, "SELECT * FROM gestiones WHERE id_contrato = ? ORDER BY creado, id",
                       (identificador,))
    gracia = reglas.obtener(cfg)["atraso"]["dias_gracia_promesa"]
    estados = gestiones.estados_de_promesas(propias, dt.date.today(), gracia)
    if not estados or estados[max(estados)] not in ("vigente", "vencida"):
        return None
    promesa = next(g for g in propias if g["id"] == max(estados))
    revisar = dt.date.fromisoformat(promesa["promesa_fecha"]) + dt.timedelta(days=gracia)
    return {"estado": estados[max(estados)], "promesa": dominio.texto_cuota(promesa["promesa_fecha"]),
            "revisar": dominio.dia_corto(revisar), "monto": promesa["monto"]}


@rutas.get("/clientes/{ref}")
def ficha(ref: int, conexion=Depends(base), cfg=Depends(configuracion)):
    caso = buscar_caso(conexion, ref, cfg)
    corte = db.leer_meta(conexion)["fecha_corte"]
    proxima = proxima_probabilidad(caso)
    escenario = escalera(caso, cfg)
    r = reglas.obtener(cfg)
    from app import ajustes, gestiones  # importación diferida: gestiones usa buscar_caso de este módulo

    cuota = ajustes.leer(conexion, cfg)["cuota_semanal_promedio"]

    return {
        "gestiones": gestiones.linea_de_tiempo(conexion, caso["id_contrato"], cfg),
        "seguimiento": seguimiento(conexion, caso["id_contrato"], cfg),
        "con_montos": cuota is not None,
        "importe": {
            "esperado": bandeja.importe(caso, cuota),
            "programado": None if cuota is None or not caso["cuotas"] else round(cuota * len(caso["cuotas"]), 2),
            "cuotas": [{"vence": dominio.texto_cuota(q["vence"]), "riesgo": riesgo(q["p"], cfg),
                        "monto_esperado": dominio.importe_en_mora([q["p"]], cuota)} for q in caso["cuotas"]],
            "nota": "Suma de la probabilidad de cada cuota por la cuota semanal promedio. No es una pérdida definitiva.",
        },
        "contactar": bandeja.contacto(caso, cfg, corte),
        "caida_sostenida": caso["caida_sostenida"],
        "accion_caida": dominio.CAIDA_SOSTENIDA if caso["caida_sostenida"] else None,
        "ref": ref, "id": caso["id_contrato"], "pestana": caso["pestana"],
        "riesgo": riesgo(caso["riesgo"], cfg), "riesgo_proxima": riesgo(proxima, cfg),
        "proxima_cuota": dominio.texto_cuota(caso["proxima_cuota"]),
        "motivo_principal": dominio.tope_porcentajes(caso["motivo_principal"], cfg),
        "otros_motivos": [dominio.tope_porcentajes(t, cfg) for t in caso["otros"]],
        "accion": dominio.tope_porcentajes(caso["accion"], cfg),
        "meta": dominio.sin_porcentajes(caso["meta"]), "riesgo_con_meta": riesgo(caso["riesgo_con_meta"], cfg),
        "escenario": escenario, "grupo_piloto": caso["grupo_piloto"],
        "guion": None if caso["grupo_piloto"] == "control" else guion(caso, cfg, corte),
        "historial": historial(conexion, caso["id_contrato"], corte, cfg),
        "dias_mora": r["atraso"]["dias_mora"],
        "dias_evento": r["evento_nuevo_atraso"]["umbral_dias_atraso"],
        "trabajo": trabajo(conexion, caso["id_contrato"], corte, cfg),
    }
