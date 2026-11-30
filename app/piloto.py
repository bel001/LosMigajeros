"""Piloto A/B: los casos de la semana se reparten al azar entre PULSE y Proceso actual, con semilla guardada.

- La asignación es persistente: un contrato no cambia de grupo mientras dure el piloto.
- Cada contrato se sigue en SU ventana: las cuotas que vencen en el horizonte posterior al corte en que entró.
- Solo se juzga cuando todas esas cuotas ya pudieron llegar al evento; antes está "en seguimiento".
- Cuentan todos los asignados, se hayan gestionado o no (intención de tratar).
- Solo los pagos CONFIRMADOS suman dinero. Una promesa nunca es dinero recuperado.
El grupo de control no ve el escenario, el guion ni las propuestas (se filtra en el servidor).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import random
import secrets

from fastapi import APIRouter, Depends, HTTPException

from app import ajustes, auth, db, dominio, eventos, gestiones, reglas, reloj
from app.dependencias import Identidad, base, configuracion, requiere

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
    fila = conexion.execute("SELECT * FROM piloto WHERE fin IS NULL AND contexto = ? ORDER BY id DESC LIMIT 1",
                            (reloj.contexto(conexion),)).fetchone()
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
    ya = grupos(conexion)
    nuevos = [
        {"id_contrato": c["id_contrato"], "pestana": c["pestana"], "riesgo": c["riesgo"],
         "estrato": f"{c['pestana']}|{dominio.nivel(c['riesgo'], cfg['reglas']['niveles'])}"}
        for c in bandeja.casos(conexion).values() if c["id_contrato"] not in ya
    ]
    previos = {g: sum(v == g for v in ya.values()) for g in GRUPOS}
    reparto = repartir(nuevos, piloto["semilla"], previos)
    hasta = ventana(corte, cfg)[1].isoformat()
    esperadas = {f[0]: f[1] for f in conexion.execute(
        "SELECT id_contrato, COUNT(*) FROM cuotas WHERE vence > ? AND vence <= ? GROUP BY id_contrato",
        (corte, hasta))}
    conexion.executemany(
        "INSERT INTO piloto_asignacion (piloto_id, id_contrato, grupo, pestana, riesgo, fecha_corte, cuotas_esperadas) "
        "VALUES (?,?,?,?,?,?,?)",
        [(piloto["id"], c["id_contrato"], reparto[c["id_contrato"]], c["pestana"], c["riesgo"], corte,
          esperadas.get(c["id_contrato"])) for c in nuevos],
    )
    return len(nuevos)


def iniciar(conexion, cfg: dict, semilla: int | None = None) -> dict:
    if activo(conexion):
        raise HTTPException(409, "Ya hay un piloto en curso.")
    conexion.execute(
        "INSERT INTO piloto (semilla, inicio, fecha_corte, contexto, tipo, version_modelo, reglas) "
        "VALUES (?,?,?,?,'intervencion',?,?)",
        (secrets.randbelow(1_000_000) if semilla is None else semilla, reloj.ahora(conexion),
         db.leer_meta(conexion)["fecha_corte"], reloj.contexto(conexion), db.modelo_activo(conexion).get("version"),
         json.dumps({**cfg["reglas"], "politicas": [p["politica"] for p in cfg["politicas"]]}, ensure_ascii=False)),
    )
    asignar_nuevos(conexion, cfg)
    return activo(conexion)


# ---------------------------------------------------------------- seguimiento
def ventana(corte_asignacion: str, cfg: dict) -> tuple[dt.date, dt.date, dt.date]:
    """(primer vencimiento, último vencimiento, fin del seguimiento) de un contrato asignado en ese corte."""
    corte = dt.date.fromisoformat(corte_asignacion)
    ultimo = corte + dt.timedelta(days=cfg["reglas"]["horizonte_dias"])
    return corte + dt.timedelta(days=1), ultimo, ultimo + dt.timedelta(days=cfg["reglas"]["umbral_evento_dias"])


def evento_en_ventana(historial: list[dict], corte_asignacion: str, corte: str, cfg: dict,
                      esperadas: int | None = None) -> tuple[str, bool | None]:
    """('en_seguimiento' | 'sin_datos' | 'evaluado', hubo_evento). Nunca juzga antes de que la ventana madure."""
    desde, hasta, _ = ventana(corte_asignacion, cfg)
    dias = cfg["reglas"]["umbral_evento_dias"]
    if not eventos.observable(hasta, corte, dias):
        return "en_seguimiento", None
    # La fecha límite de observación es del reto oficial: el piloto sigue cada ventana hasta que madura.
    opciones = reglas.opciones_evento(cfg)
    resultados = [
        eventos.evento_cuota(f, corte, dias, **opciones) for f in historial
        if f["fecha_esperada"] and desde <= dt.date.fromisoformat(f["fecha_esperada"]) <= hasta
    ]
    resultados = [r for r in resultados if r is not None]
    evento = cfg["reglas"]["evento"]
    completas = bool(resultados) and not (esperadas and len(resultados) < esperadas)
    if evento["agregacion"] != "todas" and reglas.evento_contrato(resultados, cfg):
        return "evaluado", True            # ya ocurrió: más cuotas no lo cambian
    # Sin evento observado solo vale «sin evento» si están todas las cuotas de la ventana.
    if not completas:
        return "sin_datos", None
    return "evaluado", reglas.evento_contrato(resultados, cfg)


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
    dias, ventana_dias = cfg["reglas"]["umbral_evento_dias"], cfg["reglas"]["horizonte_dias"]
    c = cfg["contacto"]
    return {
        "pulse": (f"Prioridad por caída sostenida, escenario predictivo simulado, guion, propuestas con aprobación y "
                  f"contacto {c['pulse_hasta']} a {c['pulse_desde']} días antes del vencimiento."),
        "control": (f"Proceso actual: la misma lista, sin escenario, guion ni propuestas; recordatorio {c['actual']} "
                    "día antes."),
        "unidad": "Contrato, asignado al azar dentro de cada pestaña y nivel; no cambia de grupo.",
        "ventana": (f"Cuotas que vencen en los {ventana_dias} días siguientes al corte de asignación; se juzgan "
                    f"cuando todas pudieron llegar a {dias} días."),
        "analisis": ("Cuentan todos los asignados, se hayan gestionado o no. Cada contrato es una sola observación; "
                     "no se cambia de grupo después de ver resultados."),
    }


PILOTO_A = {
    "nombre": "Piloto A · priorización", "estado": "En espera de información de Millennium",
    "motivo": ("Para comparar cómo priorizar hace falta el procedimiento actual de Millennium (qué orden usa y con "
               "qué datos) y asignar con la misma capacidad a ambos. No está implementado."),
}


def resultados(conexion, cfg: dict) -> dict:
    piloto = activo(conexion)
    if not piloto:
        return {"activo": False, "definicion": definicion(cfg), "piloto_a": PILOTO_A}
    corte = db.leer_meta(conexion)["fecha_corte"]
    con_montos = ajustes.leer(conexion, cfg)["cuota_semanal_promedio"] is not None
    valores = ajustes.leer(conexion, cfg)
    estimado = cfg["operacion"]["horas_jornada"] * 60 / valores["llamadas_por_dia"]
    costo = valores["costo_por_gestion"]
    gracia = cfg["mora"]["dias_gracia_promesa"]
    hoy = reloj.hoy(conexion)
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
            estado, evento = evento_en_ventana(historial.get(a["id_contrato"], []), a["fecha_corte"], corte, cfg,
                                               a["cuotas_esperadas"])
            suma["evaluables" if estado == "evaluado" else estado] += 1
            suma["con_evento"] += bool(evento)
        suma["soles_por_gestion"] = (round(suma["soles_confirmados"] / suma["gestiones"], 2)
                                     if con_montos and suma["gestiones"] else None)
        for clave in ("soles_confirmados", "monto_sin_confirmar", "monto_prometido"):
            suma[clave] = round(suma[clave], 2) if con_montos else None
        suma["horas_medidas"], suma["horas_estimadas"] = round(medidos / 60, 1), round(estimados / 60, 1)
        suma["contactos_por_contrato"] = round(suma["gestiones"] / suma["casos"], 2) if suma["casos"] else None
        suma["costo_conocido"] = None if costo is None else round(costo * suma["gestiones"], 2)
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
    minimo = cfg["piloto"]["min_casos_por_grupo"]
    primer_corte = min((x["fecha_corte"] for x in asignados), default=None)
    return {
        "activo": True, "semilla": piloto["semilla"], "inicio": piloto["inicio"], "con_montos": con_montos,
        "preliminar": min(a["evaluables"], b["evaluables"]) < minimo, "min_casos": minimo,
        "dias_evento": cfg["reglas"]["umbral_evento_dias"], "minutos_estimados_por_gestion": round(estimado),
        "version_modelo": piloto["version_modelo"], "regla": json.loads(piloto["reglas"] or "{}").get("id"),
        "contexto": piloto["contexto"], "piloto_a": PILOTO_A,
        "evaluable_con_corte": (dominio.dia_corto(
            ventana(primer_corte, cfg)[1] + dt.timedelta(days=cfg["reglas"]["umbral_evento_dias"] - 1))
            if primer_corte else None),
        "continuidad": {"medida": False, "motivo": "No hay una etiqueta confiable de terminación de contratos."},
        "definicion": definicion(cfg), "grupos": por_grupo, "diferencias": diferencias,
    }


@rutas.get("/piloto")
def ver(conexion=Depends(base), cfg=Depends(configuracion), quien: Identidad = Depends(requiere("impacto.ver"))):
    return resultados(conexion, cfg)


@rutas.post("/piloto/iniciar", status_code=201)
def empezar(conexion=Depends(base), cfg=Depends(configuracion),
            quien: Identidad = Depends(requiere("piloto.gestionar"))):
    nuevo = iniciar(conexion, cfg)
    auth.registrar_evento(conexion, quien.usuario, "piloto.inicio", f"piloto {nuevo['id']}")
    return resultados(conexion, cfg)


@rutas.post("/piloto/terminar")
def terminar(conexion=Depends(base), quien: Identidad = Depends(requiere("piloto.gestionar"))):
    piloto = activo(conexion)
    if not piloto:
        raise HTTPException(409, "No hay un piloto en curso.")
    conexion.execute("UPDATE piloto SET fin = ? WHERE id = ?", (reloj.ahora(conexion), piloto["id"]))
    auth.registrar_evento(conexion, quien.usuario, "piloto.fin", f"piloto {piloto['id']}")
    return {"activo": False}
