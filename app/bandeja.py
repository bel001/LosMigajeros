"""Casos de la semana: pestañas 'Ya atrasados' y 'Sorpresas'."""
from __future__ import annotations

import datetime as dt
from typing import Literal

from fastapi import APIRouter, Depends

from app import db, dominio, reglas
from app.dependencias import base, configuracion

rutas = APIRouter(prefix="/api")
PESTANAS = ("atrasados", "sorpresas")


def _cuotas_en_ventana(conexion, corte: str, r: dict) -> dict[str, list[dict]]:
    fecha_corte = dt.date.fromisoformat(corte)
    desde = (fecha_corte + dt.timedelta(days=r["filtros"]["incluir_cuotas_desde_dias"])).isoformat()
    if r["filtros"]["limitar_cuotas_a_ventana"]:
        hasta = (fecha_corte + dt.timedelta(days=r["ventanas"]["prediccion_dias"])).isoformat()
        filas = db.filas(conexion, "SELECT * FROM cuotas WHERE vence BETWEEN ? AND ? ORDER BY vence, n_cuota",
                         (desde, hasta))
    else:
        filas = db.filas(conexion, "SELECT * FROM cuotas WHERE vence >= ? ORDER BY vence, n_cuota", (desde,))
    cuotas: dict[str, list[dict]] = {}
    for f in filas:
        cuotas.setdefault(f["id_contrato"], []).append(f)
    return cuotas


def casos(conexion, cfg: dict | None = None) -> dict[str, dict]:
    """Un caso por contrato. Atrasados: grupo 'Ya atrasado'. Sorpresas: sorpresas.csv + alertas al día."""
    r = reglas.obtener(cfg)
    refs = {f["id_contrato"]: f["ref"] for f in conexion.execute("SELECT * FROM refs")}
    salida: dict[str, dict] = {}
    for a in db.filas(conexion, "SELECT * FROM alertas"):
        salida[a["id_contrato"]] = {
            **a, "pestana": "atrasados" if a["grupo"] == "atrasado" else "sorpresas",
            "otros": dominio.separar_lista(a["otros_motivos"]),
        }
    for s in db.filas(conexion, "SELECT * FROM sorpresas"):
        senales = [s["senal_principal"], *dominio.separar_lista(s["otras_senales"])]
        caso = salida.get(s["id_contrato"])
        if caso is None:
            salida[s["id_contrato"]] = {
                "id_contrato": s["id_contrato"], "pestana": "sorpresas", "riesgo": s["riesgo"],
                "proxima_cuota": s["proxima_cuota"], "riesgo_proxima": None, "motivo_principal": senales[0],
                "otros": senales[1:], "meta": None, "riesgo_con_meta": None, "ruta": None, "accion": s["accion"],
            }
        elif caso["pestana"] == "sorpresas":  # en ambas listas: se conserva la alerta y se suman señales
            ya = {caso["motivo_principal"], *caso["otros"]}
            caso["otros"] += [t for t in senales if t not in ya]
    from app import piloto  # importación diferida: el piloto reparte los casos de este módulo

    asignados = piloto.grupos(conexion)
    corte = db.leer_meta(conexion)["fecha_corte"]
    cuotas = _cuotas_en_ventana(conexion, corte, r)
    excluir_control = r["filtros"]["excluir_control_de_pulse"]
    for identificador, caso in salida.items():
        caso["cuotas"] = cuotas.get(identificador, [])  # probabilidad individual de cada vencimiento de la ventana
        caso["ref"] = refs[identificador]
        caso["grupo_piloto"] = asignados.get(identificador)
        if excluir_control and caso["grupo_piloto"] == "control":  # el proceso actual no ve la meta ni la ruta
            caso.update(meta=None, riesgo_con_meta=None, ruta=None)
        # La prioridad por caída sostenida es parte de PULSE: el grupo de control no la ve.
        caso["caida_sostenida"] = bool(caso.get("caida_sostenida")) and not (
            excluir_control and caso["grupo_piloto"] == "control"
        )
    return salida


def exposicion(caso: dict) -> float:
    """Cuotas que se espera que entren en mora. Ordena igual que el importe en soles (la cuota es constante)."""
    return sum(f["p"] for f in caso["cuotas"])


def importe(caso: dict, cuota: float | None) -> float | None:
    return dominio.importe_en_mora([f["p"] for f in caso["cuotas"]], cuota)


def contacto(caso: dict, cfg: dict, corte: str | None) -> str:
    if caso["caida_sostenida"]:
        return "al inicio de la semana (caída sostenida)"
    return dominio.texto_contacto(caso["pestana"], caso["proxima_cuota"], caso["grupo_piloto"], cfg, corte)


def tarjeta(caso: dict, cfg: dict, cuota: float | None = None, corte: str | None = None) -> dict:
    """Lo que viaja a la bandeja: nivel, nunca probabilidades ni porcentajes."""
    cortes = reglas.obtener(cfg)["niveles_riesgo"]
    return {
        "ref": caso["ref"], "id": caso["id_contrato"], "pestana": caso["pestana"],
        "nivel": dominio.nivel(caso["riesgo"], cortes),
        "motivo": dominio.sin_porcentajes(caso["motivo_principal"]),
        "proxima_cuota": dominio.texto_cuota(caso["proxima_cuota"]),
        "meta": dominio.sin_porcentajes(caso["meta"]),
        "accion": dominio.sin_porcentajes(caso["accion"]),
        "estado": caso.get("estado"), "grupo_piloto": caso["grupo_piloto"],
        "importe_mora": importe(caso, cuota), "caida_sostenida": caso["caida_sostenida"],
        "contactar": contacto(caso, cfg, corte),
    }


@rutas.get("/bandeja")
def bandeja(
    pestana: Literal["atrasados", "sorpresas"] = "atrasados",
    nivel: Literal["Muy alto", "Alto", "Medio", "Bajo"] | None = None,
    orden: Literal["riesgo", "importe"] = "riesgo",
    estado: Literal["pendiente", "gestionado", "promesa_vencida"] | None = None,
    conexion=Depends(base), cfg=Depends(configuracion),
):
    from app import ajustes, gestiones  # importación diferida: gestiones usa los casos de este módulo

    todos = list(casos(conexion, cfg).values())
    registradas = gestiones.por_contrato(conexion)
    corte = db.leer_meta(conexion)["fecha_corte"]
    gracia = reglas.obtener(cfg)["atraso"]["dias_gracia_promesa"]
    for caso in todos:
        caso["estado"] = gestiones.estado_de_gestion(
            registradas.get(caso["id_contrato"], []), corte, dt.date.today(), gracia)
    de_pestana = [c for c in todos if c["pestana"] == pestana]
    clave = exposicion if orden == "importe" else (lambda c: c["riesgo"])  # "riesgo" = ranking oficial
    de_pestana.sort(key=lambda c: (-clave(c), -c["riesgo"], c["id_contrato"]))
    cuota = ajustes.leer(conexion, cfg)["cuota_semanal_promedio"]
    tarjetas = [tarjeta(c, cfg, cuota, corte) for c in de_pestana]
    if nivel:
        tarjetas = [t for t in tarjetas if t["nivel"] == nivel]
    if estado:
        tarjetas = [t for t in tarjetas if t["estado"] == estado]
    return {
        "conteos": {p: sum(1 for c in todos if c["pestana"] == p) for p in PESTANAS},
        "total": len(tarjetas), "casos": tarjetas, "con_montos": cuota is not None,
    }
