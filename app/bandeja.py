"""Casos de la semana: pestañas 'Ya atrasados' y 'Sorpresas' (prevención, fuera del top oficial)."""
from __future__ import annotations

import datetime as dt
from typing import Literal

from fastapi import APIRouter, Depends

from app import db, dominio, reloj
from app.dependencias import Identidad, base, configuracion, requiere

rutas = APIRouter(prefix="/api")
PESTANAS = ("atrasados", "sorpresas")


def casos(conexion, ids: set[str] | None = None) -> dict[str, dict]:
    """Un caso por contrato. Atrasados: grupo 'Ya atrasado'. Sorpresas: sorpresas.csv + alertas al día.

    `ids` limita a los contratos que la persona puede ver (None = sin límite, solo para cálculos internos).
    """
    refs = {f["id_contrato"]: f["ref"] for f in conexion.execute("SELECT * FROM refs")}
    salida: dict[str, dict] = {}
    for a in db.filas(conexion, "SELECT * FROM alertas"):
        salida[a["id_contrato"]] = {
            **a, "pestana": "atrasados" if a["grupo"] == "atrasado" else "sorpresas", "oficial": True,
            "otros": dominio.separar_lista(a["otros_motivos"]),
        }
    for s in db.filas(conexion, "SELECT * FROM sorpresas"):
        senales = [s["senal_principal"], *dominio.separar_lista(s["otras_senales"])]
        caso = salida.get(s["id_contrato"])
        if caso is None:
            salida[s["id_contrato"]] = {
                "id_contrato": s["id_contrato"], "pestana": "sorpresas", "riesgo": s["riesgo"], "oficial": False,
                "proxima_cuota": s["proxima_cuota"], "riesgo_proxima": None, "motivo_principal": senales[0],
                "otros": senales[1:], "meta": None, "riesgo_con_meta": None, "ruta": None, "accion": s["accion"],
            }
        elif caso["pestana"] == "sorpresas":  # en ambas listas: se conserva la alerta y se suman señales
            ya = {caso["motivo_principal"], *caso["otros"]}
            caso["otros"] += [t for t in senales if t not in ya]
    if ids is not None:
        salida = {k: v for k, v in salida.items() if k in ids}
    from app import piloto  # importación diferida: el piloto reparte los casos de este módulo

    asignados = piloto.grupos(conexion)
    cuotas: dict[str, list[dict]] = {}
    corte = db.leer_meta(conexion)["fecha_corte"]
    for f in db.filas(conexion, "SELECT * FROM cuotas WHERE vence > ? ORDER BY vence, n_cuota", (corte,)):
        cuotas.setdefault(f["id_contrato"], []).append(f)
    for identificador, caso in salida.items():
        caso["cuotas"] = cuotas.get(identificador, [])  # probabilidad individual de cada vencimiento de la ventana
        caso["ref"] = refs[identificador]
        caso["grupo_piloto"] = asignados.get(identificador)
        if caso["grupo_piloto"] == "control":  # el proceso actual no ve la meta ni la ruta
            caso.update(meta=None, riesgo_con_meta=None, ruta=None)
        # La prioridad por caída sostenida es parte de PULSE: el grupo de control no la ve.
        caso["caida_sostenida"] = bool(caso.get("caida_sostenida")) and caso["grupo_piloto"] != "control"
    return salida


def vence_desde(caso: dict, hoy: dt.date) -> str | None:
    """Próximo vencimiento a partir de la fecha operativa (None si ya pasaron las cuotas de la ventana)."""
    siguiente = next((q["vence"] for q in caso.get("cuotas", []) if q["vence"] >= hoy.isoformat()), None)
    if siguiente or caso.get("cuotas"):
        return siguiente
    return caso.get("proxima_cuota")


def exposicion(caso: dict) -> float:
    """Cuotas que se espera que entren en mora. Ordena igual que el importe en soles (la cuota es constante)."""
    return sum(f["p"] for f in caso["cuotas"])


def importe(caso: dict, cuota: float | None) -> float | None:
    return dominio.importe_en_mora([f["p"] for f in caso["cuotas"]], cuota)


def contacto(caso: dict, cfg: dict, corte: str | None, hoy: dt.date | None = None) -> str:
    if caso["caida_sostenida"]:
        return "al inicio de la semana (caída sostenida)"
    vence = vence_desde(caso, hoy) if hoy else caso["proxima_cuota"]
    return dominio.texto_contacto(caso["pestana"], vence or caso["proxima_cuota"], caso["grupo_piloto"], cfg, corte,
                                  hoy)


def tarjeta(caso: dict, cfg: dict, cuota: float | None = None, corte: str | None = None,
            hoy: dt.date | None = None) -> dict:
    """Lo que viaja a la bandeja: nivel, nunca probabilidades ni porcentajes."""
    return {
        "ref": caso["ref"], "id": caso["id_contrato"], "pestana": caso["pestana"], "oficial": caso["oficial"],
        "nivel": dominio.nivel(caso["riesgo"], cfg["reglas"]["niveles"]),
        "motivo": dominio.sin_porcentajes(caso["motivo_principal"]),
        "proxima_cuota": dominio.texto_cuota(caso["proxima_cuota"]),
        "meta": dominio.sin_porcentajes(caso["meta"]),
        "accion": dominio.sin_porcentajes(caso["accion"]),
        "estado": caso.get("estado"), "grupo_piloto": caso["grupo_piloto"],
        "importe_mora": importe(caso, cuota), "caida_sostenida": caso["caida_sostenida"],
        "contactar": contacto(caso, cfg, corte, hoy), "responsable": caso.get("responsable"),
    }


@rutas.get("/bandeja")
def bandeja(
    pestana: Literal["atrasados", "sorpresas"] = "atrasados",
    nivel: Literal["Muy alto", "Alto", "Medio", "Bajo"] | None = None,
    orden: Literal["riesgo", "importe"] = "riesgo",
    estado: Literal["pendiente", "gestionado", "promesa_vencida"] | None = None,
    conexion=Depends(base), cfg=Depends(configuracion), quien: Identidad = Depends(requiere("cartera.ver")),
):
    from app import ajustes, asignacion, auth, gestiones  # importación diferida

    todos = list(casos(conexion, quien.contratos("cartera.ver")).values())
    registradas = gestiones.por_contrato(conexion)
    corte = db.leer_meta(conexion)["fecha_corte"]
    hoy = reloj.hoy(conexion)
    responsables = asignacion.de_contratos(conexion)
    nombres = {}
    for caso in todos:
        caso["estado"] = gestiones.estado_de_gestion(
            registradas.get(caso["id_contrato"], []), corte, hoy, cfg["mora"]["dias_gracia_promesa"])
        a = responsables.get(caso["id_contrato"])
        if a:
            if a["ejecutivo_id"] not in nombres:
                usuario = auth.usuario_por_id(conexion, a["ejecutivo_id"])
                nombres[a["ejecutivo_id"]] = usuario["nombre"] if usuario else None
            caso["responsable"] = nombres[a["ejecutivo_id"]]
    de_pestana = [c for c in todos if c["pestana"] == pestana]
    clave = exposicion if orden == "importe" else (lambda c: c["riesgo"])  # "riesgo" = ranking oficial
    de_pestana.sort(key=lambda c: (-clave(c), -c["riesgo"], c["id_contrato"]))
    cuota = ajustes.leer(conexion, cfg)["cuota_semanal_promedio"]
    tarjetas = [tarjeta(c, cfg, cuota, corte, hoy) for c in de_pestana]
    if nivel:
        tarjetas = [t for t in tarjetas if t["nivel"] == nivel]
    if estado:
        tarjetas = [t for t in tarjetas if t["estado"] == estado]
    return {
        "conteos": {p: sum(1 for c in todos if c["pestana"] == p) for p in PESTANAS},
        "total": len(tarjetas), "casos": tarjetas, "con_montos": cuota is not None,
    }
