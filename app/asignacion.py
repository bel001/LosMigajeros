"""Cartera por persona: qué ejecutivo (y por tanto qué equipo) atiende cada contrato.

La asignación es persistente. Solo se reparten los casos sin responsable; reasignar es una acción de supervisión
y queda auditada.
"""
from __future__ import annotations

from app import db, reloj


def ejecutivos(conexion, equipo: str | None = None) -> list[dict]:
    filas = db.filas(conexion, "SELECT id, nombre, equipo FROM usuarios WHERE rol = 'ejecutivo' AND activo = 1 "
                               "ORDER BY id")
    return [f for f in filas if equipo is None or f["equipo"] == equipo]


def de_contratos(conexion) -> dict[str, dict]:
    return {f["id_contrato"]: f for f in db.filas(conexion, "SELECT * FROM asignaciones")}


def repartir(conexion, equipo: str | None = None) -> int:
    """Asigna los casos de la semana sin responsable activo, equilibrando la carga y en orden de ranking."""
    from app import bandeja

    activos = ejecutivos(conexion, equipo)
    if not activos:
        return 0
    vigentes = {e["id"] for e in ejecutivos(conexion)}
    casos = sorted(bandeja.casos(conexion).values(), key=lambda c: (-c["riesgo"], c["id_contrato"]))
    actuales = de_contratos(conexion)
    carga = {e["id"]: 0 for e in activos}
    for c in casos:
        a = actuales.get(c["id_contrato"])
        if a and a["ejecutivo_id"] in carga:
            carga[a["ejecutivo_id"]] += 1
    nuevos = 0
    for c in casos:
        a = actuales.get(c["id_contrato"])
        if a and a["ejecutivo_id"] in vigentes:
            continue
        if a and equipo is None:  # su ejecutivo dejó de estar activo: se queda en el mismo equipo si se puede
            del_equipo = [e for e in activos if e["equipo"] == a["equipo"]]
        else:
            del_equipo = []
        elegido = min(del_equipo or activos, key=lambda e: (carga[e["id"]], e["id"]))
        carga[elegido["id"]] += 1
        conexion.execute(
            "INSERT OR REPLACE INTO asignaciones (id_contrato, equipo, ejecutivo_id, actualizado, motivo) "
            "VALUES (?,?,?,?,?)",
            (c["id_contrato"], elegido["equipo"], elegido["id"], reloj.ahora(conexion), "reparto automático"))
        nuevos += 1
    return nuevos


def reasignar(conexion, id_contrato: str, ejecutivo: dict, motivo: str) -> None:
    conexion.execute(
        "INSERT OR REPLACE INTO asignaciones (id_contrato, equipo, ejecutivo_id, actualizado, motivo) "
        "VALUES (?,?,?,?,?)",
        (id_contrato, ejecutivo["equipo"], ejecutivo["id"], reloj.ahora(conexion), motivo))
    # Lo planificado y aún sin atender se libera: el plan lo vuelve a ubicar si hay cupo.
    conexion.execute(
        "DELETE FROM plan_dia WHERE contexto = ? AND id_contrato = ? AND fecha >= ? AND NOT EXISTS ("
        "SELECT 1 FROM gestiones g WHERE g.id_contrato = plan_dia.id_contrato AND g.contexto = plan_dia.contexto "
        "AND substr(g.creado, 1, 10) = plan_dia.fecha)",
        (reloj.contexto(conexion), id_contrato, reloj.hoy(conexion).isoformat()))
