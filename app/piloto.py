"""Piloto A/B: las alertas se reparten al azar entre PULSE y Proceso actual, con semilla guardada.

El grupo de control ve la bandeja sin meta de rescate ni guion (se filtra en el servidor).
"""
from __future__ import annotations

import datetime as dt
import math
import random
import secrets

from fastapi import APIRouter, Depends, HTTPException

from app import ajustes, db, dominio, gestiones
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
    ya = grupos(conexion)
    nuevos = [
        {"id_contrato": c["id_contrato"], "pestana": c["pestana"], "riesgo": c["riesgo"],
         "estrato": f"{c['pestana']}|{dominio.nivel(c['riesgo'], cfg['niveles'])}"}
        for c in bandeja.casos(conexion).values() if c["id_contrato"] not in ya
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


def mora_observada(historial: list[dict], desde: str, corte: str, dias: int) -> bool | None:
    """¿Cayó en mora alguna cuota posterior a la asignación? None si aún no hay cuotas que juzgar."""
    juzgables = []
    for f in historial:
        esperada = f["fecha_esperada"]
        if not esperada or esperada < desde:
            continue
        transcurridos = (dt.date.fromisoformat(corte) - dt.date.fromisoformat(esperada)).days
        if transcurridos < dias:
            continue
        sin_completar = f["dias_atraso"] is None and not f["fecha_completada"]
        juzgables.append(sin_completar or (f["dias_atraso"] or 0) >= dias)
    return any(juzgables) if juzgables else None


def resultados(conexion, cfg: dict) -> dict:
    piloto = activo(conexion)
    if not piloto:
        return {"activo": False}
    corte = db.leer_meta(conexion)["fecha_corte"]
    con_montos = ajustes.leer(conexion, cfg)["cuota_semanal_promedio"] is not None
    asignados = db.filas(conexion, "SELECT * FROM piloto_asignacion WHERE piloto_id = ?", (piloto["id"],))
    registradas = gestiones.por_contrato(conexion)
    historial: dict[str, list] = {}
    for f in db.filas(conexion, "SELECT * FROM historial"):
        historial.setdefault(f["id_contrato"], []).append(f)

    por_grupo = {}
    for grupo, nombre in GRUPOS.items():
        propios = [a for a in asignados if a["grupo"] == grupo]
        datos = {"grupo": nombre, "casos": len(propios), "gestionados": 0, "promesas_resueltas": 0,
                 "promesas_cumplidas": 0, "pagos": 0, "evaluables": 0, "en_mora": 0, "_soles": []}
        for a in propios:
            desde_inicio = [g for g in registradas.get(a["id_contrato"], []) if g["creado"] >= piloto["inicio"]]
            estados = gestiones.estados_de_promesas(desde_inicio, dt.date.today(), cfg["mora"]["dias_gracia_promesa"])
            datos["gestionados"] += bool(desde_inicio)
            datos["promesas_resueltas"] += sum(e in ("cumplida", "vencida") for e in estados.values())
            datos["promesas_cumplidas"] += sum(e == "cumplida" for e in estados.values())
            pagos = [g for g in desde_inicio if g["resultado"] == "pago"]
            datos["pagos"] += len(pagos)
            datos["_soles"].append(sum(g["monto"] or 0 for g in pagos))
            mora = mora_observada(historial.get(a["id_contrato"], []), a["fecha_corte"], corte, cfg["mora"]["dias"])
            if mora is not None:
                datos["evaluables"] += 1
                datos["en_mora"] += mora
        por_grupo[grupo] = datos

    a, b = por_grupo["pulse"], por_grupo["control"]
    diferencias = {
        "mora": diferencia_proporciones(a["en_mora"], a["evaluables"], b["en_mora"], b["evaluables"]),
        "promesas": diferencia_proporciones(a["promesas_cumplidas"], a["promesas_resueltas"],
                                            b["promesas_cumplidas"], b["promesas_resueltas"]),
        "soles": diferencia_medias(a["_soles"], b["_soles"]) if con_montos and (a["pagos"] or b["pagos"]) else None,
    }
    minimo = cfg["piloto"]["min_casos_por_grupo"]
    for datos in por_grupo.values():
        soles = datos.pop("_soles")
        datos["soles"] = round(sum(soles), 2) if con_montos else None
    return {
        "activo": True, "semilla": piloto["semilla"], "inicio": piloto["inicio"], "con_montos": con_montos,
        "preliminar": min(a["evaluables"], b["evaluables"]) < minimo, "min_casos": minimo,
        "grupos": list(por_grupo.values()), "diferencias": diferencias,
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
