"""Piloto A/B: los casos de la semana se reparten al azar entre PULSE y Proceso actual, con semilla guardada.

- La asignación es persistente: un contrato no cambia de grupo mientras dure el piloto.
- Cada contrato se sigue en SU ventana: las cuotas que vencen en los 14 días siguientes al corte en que entró.
- Solo se juzga cuando todas esas cuotas ya pudieron llegar al evento (7+ días); antes está "en seguimiento".
- Cuentan todos los asignados, se hayan gestionado o no (intención de tratar).
- Solo los pagos CONFIRMADOS suman dinero. Una promesa nunca es dinero recuperado.
El grupo de control no ve el escenario, el guion ni las propuestas (se filtra en el servidor).
"""
from __future__ import annotations

import datetime as dt
import math
import random
import secrets

from fastapi import APIRouter, Depends, HTTPException

from app import ajustes, db, dominio, eventos, gestiones, reglas
from app.dependencias import base, configuracion

rutas = APIRouter(prefix="/api")
GRUPOS = {"pulse": "PULSE", "control": "Proceso actual"}


def repartir(casos: list[dict], semilla: int, previos: dict[str, int] | None = None) -> dict[str, str]:
    """Asignación reproducible y equilibrada dentro de cada estrato (pestaña y nivel).

    casos: [{id_contrato, estrato}]. El resultado no depende del orden de entrada.
    previos: cuántos hay ya en cada grupo, para mantener el equilibrio al sumar casos nuevos.
    """
    orden: list[str] = []
    for estrato in sorted({c["estrato"] for c in casos}):
        ids = sorted(c["id_contrato"] for c in casos if c["estrato"] == estrato)
        random.Random(f"{semilla}:{estrato}").shuffle(ids)
        orden += ids
    conteo = {g: (previos or {}).get(g, 0) for g in GRUPOS}
    primero = random.Random(semilla).choice(list(GRUPOS))
    salida = {}
    for identificador in orden:
        menor = min(conteo.values())
        empatados = [g for g in GRUPOS if conteo[g] == menor]
        grupo = primero if primero in empatados else empatados[0]
        salida[identificador] = grupo
        conteo[grupo] += 1
    return salida


def activo(conexion) -> dict | None:
    fila = conexion.execute("SELECT * FROM piloto WHERE fin IS NULL ORDER BY id DESC LIMIT 1").fetchone()
    return dict(fila) if fila else None


def grupos(conexion) -> dict[str, str]:
    """id_contrato -> grupo, solo del piloto en curso."""
    piloto = activo(conexion)
    if not piloto:
        return {}
    return {
        f["id_contrato"]: f["grupo"]
        for f in conexion.execute("SELECT id_contrato, grupo FROM piloto_asignacion WHERE piloto_id = ?",
                                  (piloto["id"],))
    }


def asignar_nuevos(conexion, cfg: dict) -> int:
    """Suma al piloto en curso los casos que aún no tienen grupo. Los ya asignados no cambian."""
    from app import bandeja  # importación diferida: la bandeja consulta los grupos de este módulo

    piloto = activo(conexion)
    if not piloto:
        return 0
    corte = db.leer_meta(conexion)["fecha_corte"]
    cortes = reglas.obtener(cfg)["niveles_riesgo"]
    ya = grupos(conexion)
    nuevos = [
        {"id_contrato": c["id_contrato"], "pestana": c["pestana"], "riesgo": c["riesgo"],
         "estrato": f"{c['pestana']}|{dominio.nivel(c['riesgo'], cortes)}"}
        for c in bandeja.casos(conexion, cfg).values() if c["id_contrato"] not in ya
    ]
    previos = {g: sum(v == g for v in ya.values()) for g in GRUPOS}
    reparto = repartir(nuevos, piloto["semilla"], previos)
    conexion.executemany(
        "INSERT INTO piloto_asignacion VALUES (?,?,?,?,?,?)",
        [(piloto["id"], c["id_contrato"], reparto[c["id_contrato"]], c["pestana"], c["riesgo"], corte) for c in nuevos],
    )
    return len(nuevos)


def iniciar(conexion, cfg: dict, semilla: int | None = None) -> dict:
    if activo(conexion):
        raise HTTPException(409, "Ya hay un piloto en curso.")
    conexion.execute(
        "INSERT INTO piloto (semilla, inicio, fecha_corte) VALUES (?,?,?)",
        (secrets.randbelow(1_000_000) if semilla is None else semilla,
         dt.datetime.now().isoformat(timespec="seconds"), db.leer_meta(conexion)["fecha_corte"]),
    )
    asignar_nuevos(conexion, cfg)
    return activo(conexion)


# ---------------------------------------------------------------- seguimiento
def ventana(corte_asignacion: str, cfg: dict) -> tuple[dt.date, dt.date, dt.date]:
    """(primer vencimiento, último vencimiento, fin del seguimiento) de un contrato asignado en ese corte."""
    r = reglas.obtener(cfg)
    corte = dt.date.fromisoformat(corte_asignacion)
    desde_dias = r["filtros"]["incluir_cuotas_desde_dias"]
    ultimo = corte + dt.timedelta(days=r["ventanas"]["piloto_dias"])
    return (corte + dt.timedelta(days=desde_dias), ultimo,
            ultimo + dt.timedelta(days=r["evento_nuevo_atraso"]["umbral_dias_atraso"]))


def evento_en_ventana(historial: list[dict], corte_asignacion: str, corte: str, cfg: dict) -> tuple[str, bool | None]:
    """('en_seguimiento' | 'sin_datos' | 'evaluado', hubo_evento). Nunca juzga antes de que la ventana madure."""
    desde, hasta, _ = ventana(corte_asignacion, cfg)
    dias = reglas.obtener(cfg)["evento_nuevo_atraso"]["umbral_dias_atraso"]
    if not eventos.observable(hasta, corte, dias, cfg=cfg):
        return "en_seguimiento", None
    resultados = [
        eventos.evento_cuota(f, corte, dias, cfg=cfg) for f in historial
        if f["fecha_esperada"] and desde <= dt.date.fromisoformat(f["fecha_esperada"]) <= hasta
    ]
    resultados = [r for r in resultados if r is not None]
    return ("evaluado", eventos.evento_contrato(resultados, cfg)) if resultados else ("sin_datos", None)


def dinero(propias: list[dict], hoy: dt.date, gracia: int) -> dict:
    """Separa pagos confirmados, montos desconocidos, pagos por confirmar y promesas."""
    pagos = [g for g in propias if g["resultado"] == "pago"]
    confirmados = [g for g in pagos if g["confirmado"]]
    pendientes = [g for g in pagos if not g["confirmado"]]
    solo_confirmados = [g for g in propias if g["resultado"] != "pago" or g["confirmado"]]
    estados = gestiones.estados_de_promesas(solo_confirmados, hoy, gracia)
    segun_reporte = gestiones.estados_de_promesas(propias, hoy, gracia)
    por_confirmar = {i for i, e in segun_reporte.items() if e == "cumplida" and estados.get(i) != "cumplida"}
    promesas = [g for g in propias if g["resultado"] == "promesa"]
    return {
        "pagos_confirmados": sum(g["monto_confirmado"] is not None for g in confirmados),
        "soles_confirmados": sum(g["monto_confirmado"] or 0 for g in confirmados),
        "pagos_confirmados_sin_monto": sum(g["monto_confirmado"] is None for g in confirmados),
        "pagos_sin_confirmar": len(pendientes), "monto_sin_confirmar": sum(g["monto"] or 0 for g in pendientes),
        "promesas": len(promesas), "monto_prometido": sum(g["monto"] or 0 for g in promesas),
        "promesas_resueltas": sum(e in ("cumplida", "vencida") for i, e in estados.items() if i not in por_confirmar),
        "promesas_cumplidas": sum(e == "cumplida" for e in estados.values()),
        "promesas_por_confirmar": len(por_confirmar),
    }


# ---------------------------------------------------------------- resultados
def diferencia_proporciones(exitos_a: int, n_a: int, exitos_b: int, n_b: int) -> dict | None:
    """A − B con intervalo del 95 % (Agresti–Caffo, razonable con pocos casos)."""
    if not n_a or not n_b:
        return None
    pa, pb = (exitos_a + 1) / (n_a + 2), (exitos_b + 1) / (n_b + 2)
    margen = 1.96 * math.sqrt(pa * (1 - pa) / (n_a + 2) + pb * (1 - pb) / (n_b + 2))
    return {"diferencia": exitos_a / n_a - exitos_b / n_b,
            "bajo": max(pa - pb - margen, -1), "alto": min(pa - pb + margen, 1)}


def diferencia_medias(a: list[float], b: list[float]) -> dict | None:
    """Media(A) − media(B) con intervalo normal aproximado (varianzas distintas)."""
    if len(a) < 2 or len(b) < 2:
        return None

    def momentos(x):
        media = sum(x) / len(x)
        return media, sum((v - media) ** 2 for v in x) / (len(x) - 1) / len(x)

    (ma, va), (mb, vb) = momentos(a), momentos(b)
    margen = 1.96 * math.sqrt(va + vb)
    return {"diferencia": ma - mb, "bajo": ma - mb - margen, "alto": ma - mb + margen}


def definicion(cfg: dict) -> dict:
    r = reglas.obtener(cfg)
    dias = r["evento_nuevo_atraso"]["umbral_dias_atraso"]
    ventana_dias = r["ventanas"]["piloto_dias"]
    v = r["ventanas"]
    return {
        "pulse": (f"Prioridad por caída sostenida, escenario predictivo simulado, guion, propuestas con aprobación y "
                  f"contacto {v['contacto_preventivo_hasta_dias']} a {v['contacto_preventivo_desde_dias']} días "
                  "antes del vencimiento."),
        "control": (f"Proceso actual: la misma lista, sin escenario, guion ni propuestas; recordatorio "
                    f"{v['contacto_control_dias']} día antes."),
        "unidad": "Contrato, asignado al azar dentro de cada pestaña y nivel; no cambia de grupo.",
        "ventana": (f"Cuotas que vencen en los {ventana_dias} días siguientes al corte de asignación; se juzgan "
                    f"cuando todas pudieron llegar a {dias} días."),
        "analisis": "Cuentan todos los asignados, se hayan gestionado o no.",
    }


def resultados(conexion, cfg: dict) -> dict:
    piloto = activo(conexion)
    if not piloto:
        return {"activo": False, "definicion": definicion(cfg)}
    r = reglas.obtener(cfg)
    corte = db.leer_meta(conexion)["fecha_corte"]
    con_montos = ajustes.leer(conexion, cfg)["cuota_semanal_promedio"] is not None
    estimado = cfg["operacion"]["horas_jornada"] * 60 / ajustes.leer(conexion, cfg)["llamadas_por_dia"]
    gracia = r["atraso"]["dias_gracia_promesa"]
    hoy = dt.date.today()
    asignados = db.filas(conexion, "SELECT * FROM piloto_asignacion WHERE piloto_id = ?", (piloto["id"],))
    registradas = gestiones.por_contrato(conexion)
    historial: dict[str, list] = {}
    for f in db.filas(conexion, "SELECT * FROM historial"):
        historial.setdefault(f["id_contrato"], []).append(f)

    inicio = piloto["inicio"][:10]
    por_grupo, soles, horas = [], {}, {}
    for grupo, nombre in GRUPOS.items():
        propios = [a for a in asignados if a["grupo"] == grupo]
        suma = {"grupo": nombre, "casos": len(propios), "gestionados": 0, "gestiones": 0, "evaluables": 0,
                "con_evento": 0, "en_seguimiento": 0, "sin_datos": 0, "gestiones_medidas": 0,
                **dinero([], hoy, gracia)}
        medidos = estimados = 0.0
        soles[grupo], horas[grupo] = [], []
        for a in propios:
            fin = ventana(a["fecha_corte"], cfg)[2].isoformat()
            suyas = [g for g in registradas.get(a["id_contrato"], []) if inicio <= g["creado"][:10] <= fin]
            plata = dinero(suyas, hoy, gracia)
            for clave, valor in plata.items():
                suma[clave] += valor
            medidas = [g["duracion_min"] for g in suyas if g["duracion_min"] is not None]
            sin_medir = (len(suyas) - len(medidas)) * estimado
            suma["gestionados"] += bool(suyas)
            suma["gestiones"] += len(suyas)
            suma["gestiones_medidas"] += len(medidas)
            medidos += sum(medidas)
            estimados += sin_medir
            soles[grupo].append(plata["soles_confirmados"])
            horas[grupo].append((sum(medidas) + sin_medir) / 60)
            estado, evento = evento_en_ventana(historial.get(a["id_contrato"], []), a["fecha_corte"], corte, cfg)
            suma["evaluables" if estado == "evaluado" else estado] += 1
            suma["con_evento"] += bool(evento)
        suma["soles_por_gestion"] = (round(suma["soles_confirmados"] / suma["gestiones"], 2)
                                     if con_montos and suma["gestiones"] else None)
        for clave in ("soles_confirmados", "monto_sin_confirmar", "monto_prometido"):
            suma[clave] = round(suma[clave], 2) if con_montos else None
        suma["horas_medidas"], suma["horas_estimadas"] = round(medidos / 60, 1), round(estimados / 60, 1)
        por_grupo.append(suma)

    a, b = por_grupo
    hay_pagos = a["pagos_confirmados"] or b["pagos_confirmados"]
    diferencias = {
        "evento": diferencia_proporciones(a["con_evento"], a["evaluables"], b["con_evento"], b["evaluables"]),
        "soles": diferencia_medias(soles["pulse"], soles["control"]) if con_montos and hay_pagos else None,
        "horas": (diferencia_medias(horas["pulse"], horas["control"])
                  if a["gestiones"] or b["gestiones"] else None),
        "promesas": diferencia_proporciones(a["promesas_cumplidas"], a["promesas_resueltas"],
                                            b["promesas_cumplidas"], b["promesas_resueltas"]),
    }
    minimo = r["alertas"]["piloto_min_casos_por_grupo"]
    dias_evento = r["evento_nuevo_atraso"]["umbral_dias_atraso"]
    primer_corte = min((x["fecha_corte"] for x in asignados), default=None)
    return {
        "activo": True, "semilla": piloto["semilla"], "inicio": piloto["inicio"], "con_montos": con_montos,
        "preliminar": min(a["evaluables"], b["evaluables"]) < minimo, "min_casos": minimo,
        "dias_evento": dias_evento, "minutos_estimados_por_gestion": round(estimado),
        "evaluable_con_corte": (dominio.dia_corto(
            ventana(primer_corte, cfg)[1] + dt.timedelta(days=dias_evento - 1)) if primer_corte else None),
        "continuidad": {"medida": False, "motivo": "No hay una etiqueta confiable de terminación de contratos."},
        "definicion": definicion(cfg), "grupos": por_grupo, "diferencias": diferencias,
    }


@rutas.get("/piloto")
def ver(conexion=Depends(base), cfg=Depends(configuracion)):
    return resultados(conexion, cfg)


@rutas.post("/piloto/iniciar", status_code=201)
def empezar(conexion=Depends(base), cfg=Depends(configuracion)):
    iniciar(conexion, cfg)
    return resultados(conexion, cfg)


@rutas.post("/piloto/terminar")
def terminar(conexion=Depends(base)):
    piloto = activo(conexion)
    if not piloto:
        raise HTTPException(409, "No hay un piloto en curso.")
    conexion.execute("UPDATE piloto SET fin = ? WHERE id = ?",
                     (dt.datetime.now().isoformat(timespec="seconds"), piloto["id"]))
    return {"activo": False}
