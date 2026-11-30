"""PULSE Optimizer: plan persistente por fecha, contrato y ejecutivo.

- Nadie recibe más de `llamadas_por_dia` clientes por día, contando lo ya planificado y lo ya atendido.
- Primero las promesas vencidas, luego los seguimientos del día, la caída sostenida y lo que vence antes.
- Una parte de cada día se reserva para prevención; si no se usa, se libera.
- Regenerar solo llena cupos libres: no mueve ni amplía lo ya asignado.
- Nunca se programa en fechas pasadas. Si el horizonte del corte terminó, no hay asignaciones nuevas.
- Solo ordena el trabajo: el ranking oficial del modelo no se modifica.
"""
from __future__ import annotations

import datetime as dt
import math

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import ajustes, asignacion, auth, bandeja, db, dominio, gestiones, reloj
from app.dependencias import Identidad, base, configuracion, requiere

rutas = APIRouter(prefix="/api")


def dias_del_plan(corte: str, cuantos: int) -> list[dt.date]:
    """Días seguidos desde el lunes en que empieza el primer plan del corte."""
    lunes = dominio.inicio_del_plan(corte)
    return [lunes + dt.timedelta(days=i) for i in range(cuantos)]


def semana(corte: str, cfg: dict, hoy: dt.date, cuantos: int) -> list[dt.date]:
    """Días hábiles del plan desde la fecha operativa. Lista vacía si el horizonte del corte ya terminó."""
    primero = dominio.inicio_del_plan(corte)
    fin = dt.date.fromisoformat(corte) + dt.timedelta(days=cfg["reglas"]["horizonte_dias"])
    lunes = max(primero, hoy - dt.timedelta(days=hoy.weekday()))
    for _ in range(2):  # si lo que queda de esta semana no tiene días hábiles, se pasa a la siguiente
        dias = [d for d in (lunes + dt.timedelta(days=i) for i in range(cuantos)) if hoy <= d <= fin]
        if dias:
            return dias
        lunes += dt.timedelta(days=7)
    return []


def _preparar(caso: dict, dias: list[dt.date], cfg: dict) -> dict:
    primero, ultimo = dias[0], dias[-1]
    seguimiento = caso.get("seguimiento")  # fecha en que toca revisar una promesa o un compromiso
    if seguimiento:
        desde, hasta = seguimiento, seguimiento
        tipo = "seguimiento"
    else:
        urgente = caso["pestana"] == "atrasados" or caso.get("caida_sostenida")
        desde, hasta = (primero, primero) if urgente else dominio.ventana_de_contacto(
            caso["proxima_cuota"], caso.get("grupo_piloto"), cfg)
        if desde is None:
            desde, hasta = primero, ultimo
        tipo = "cobranza" if caso["pestana"] == "atrasados" else "preventivo"
    return {**caso, "tipo": tipo, "_desde": min(max(desde, primero), ultimo), "_hasta": max(hasta, primero),
            "_limite": hasta}


def _prioridad(c: dict) -> tuple:
    clase = 0 if c.get("vencida") else 1 if c["tipo"] == "seguimiento" else 2
    # El último desempate es el ranking oficial.
    return (clase, not c.get("caida_sostenida"), c["_hasta"], c["pestana"] != "atrasados", -c["riesgo"],
            c["id_contrato"])


def programar(casos: list[dict], dias: list[dt.date], capacidad: int, cfg: dict,
              ocupados: dict[dt.date, int] | None = None, reserva: float = 0.0, desde_hoy: dt.date | None = None):
    """Asigna cada caso a un día sin pasar la capacidad. Devuelve ({día: [casos]}, sin_cupo).

    Un contrato al día no se contacta antes de que abra su ventana (2-3 días antes del vencimiento;
    1 día en el grupo "proceso actual" del piloto). `ocupados` son cupos ya usados cada día.
    """
    activos = [d for d in dias if desde_hoy is None or d >= desde_hoy]
    if not activos:
        return {d: [] for d in dias}, list(casos)
    pendientes = [_preparar(c, activos, cfg) for c in casos]
    agenda: dict[dt.date, list[dict]] = {}
    for dia in dias:
        libres = max(capacidad - (ocupados or {}).get(dia, 0), 0)
        if dia not in activos:
            agenda[dia] = []
            continue
        disponibles = sorted((c for c in pendientes if c["_desde"] <= dia), key=_prioridad)
        preventivos = [c for c in disponibles if c["tipo"] == "preventivo"]
        reservados = preventivos[:min(math.ceil(capacidad * reserva - 1e-9), libres)]
        elegidos = {c["id_contrato"] for c in reservados}
        resto = [c for c in disponibles if c["id_contrato"] not in elegidos][:libres - len(reservados)]
        del_dia = sorted(reservados + resto, key=_prioridad)
        agenda[dia] = [{**c, "tarde": dia > c["_limite"]} for c in del_dia]
        elegidos = {c["id_contrato"] for c in del_dia}
        pendientes = [c for c in pendientes if c["id_contrato"] not in elegidos]
    return agenda, pendientes


def _entradas(conexion, desde: str, hasta: str) -> list[dict]:
    return db.filas(conexion, "SELECT * FROM plan_dia WHERE contexto = ? AND fecha BETWEEN ? AND ? "
                              "ORDER BY fecha, orden, id", (reloj.contexto(conexion), desde, hasta))


def _atendidos(registradas: dict[str, list[dict]]) -> set[tuple[str, str]]:
    return {(c, g["creado"][:10]) for c, lista in registradas.items() for g in lista}


def generar(conexion, cfg: dict) -> dict:
    """Llena los cupos libres de cada ejecutivo desde la fecha operativa. Es idempotente."""
    valores = ajustes.leer(conexion, cfg)
    por_dia, corte, hoy = valores["llamadas_por_dia"], db.leer_meta(conexion)["fecha_corte"], reloj.hoy(conexion)
    dias = semana(corte, cfg, hoy, valores["dias_por_semana"])
    resultado = {"dias": dias, "por_dia": por_dia, "sin_cupo": [], "en_espera": [], "corte": corte, "hoy": hoy}
    if not dias:
        return resultado
    asignacion.repartir(conexion)
    casos = bandeja.casos(conexion)
    responsables = asignacion.de_contratos(conexion)
    registradas = gestiones.por_contrato(conexion)
    gracia = cfg["mora"]["dias_gracia_promesa"]
    contexto = reloj.contexto(conexion)
    programados = db.filas(conexion, "SELECT * FROM plan_dia WHERE contexto = ? AND fecha >= ?",
                           (contexto, dias[0].isoformat()))
    ya_en_plan = {p["id_contrato"] for p in programados if p["fecha"] >= hoy.isoformat()}
    pendientes_seguimiento = {}
    for f in db.filas(conexion, "SELECT * FROM seguimientos WHERE contexto = ? AND hecho_en IS NULL ORDER BY fecha DESC",
                      (contexto,)):
        pendientes_seguimiento[f["id_contrato"]] = dt.date.fromisoformat(f["fecha"])
    gestiones_del_dia: dict[tuple[int, str], set[str]] = {}
    for contrato, lista in registradas.items():
        for g in lista:
            if g["usuario_id"]:
                gestiones_del_dia.setdefault((g["usuario_id"], g["creado"][:10]), set()).add(contrato)

    for ejecutivo in asignacion.ejecutivos(conexion):
        propios = [c for k, c in casos.items() if responsables.get(k, {}).get("ejecutivo_id") == ejecutivo["id"]]
        ocupados = {}
        for d in dias:
            planificados = {p["id_contrato"] for p in programados
                            if p["fecha"] == d.isoformat() and p["ejecutivo_id"] == ejecutivo["id"]}
            ocupados[d] = len(planificados | gestiones_del_dia.get((ejecutivo["id"], d.isoformat()), set()))
        candidatos = []
        for c in propios:
            propias = registradas.get(c["id_contrato"], [])
            estado = gestiones.estado_de_gestion(propias, corte, hoy, gracia)
            seguimiento = pendientes_seguimiento.get(c["id_contrato"])
            estados = gestiones.estados_de_promesas(propias, hoy, gracia)
            ultima = max(estados) if estados else None
            if ultima and estados[ultima] in ("vigente", "vencida") and not (
                    estado == "gestionado" and estados[ultima] == "vencida"):
                promesa = next(g for g in propias if g["id"] == ultima)
                seguimiento = dt.date.fromisoformat(promesa["promesa_fecha"]) + dt.timedelta(days=gracia)
            if c["id_contrato"] in ya_en_plan:
                continue
            vencimiento = bandeja.vence_desde(c, hoy)
            c = {**c, "proxima_cuota": vencimiento or c["proxima_cuota"]}
            if seguimiento:
                if seguimiento > dias[-1]:
                    if estado != "gestionado":
                        resultado["en_espera"].append(c)
                else:
                    candidatos.append({**c, "seguimiento": seguimiento, "vencida": estado == "promesa_vencida"})
            elif estado != "gestionado":
                candidatos.append(c)
        agenda, sin_cupo = programar(candidatos, dias, por_dia, cfg, ocupados, cfg["plan"]["reserva_prevencion"], hoy)
        resultado["sin_cupo"] += sin_cupo
        for dia, lista in agenda.items():
            base_orden = 1000 * len([p for p in programados
                                     if p["fecha"] == dia.isoformat() and p["ejecutivo_id"] == ejecutivo["id"]])
            for i, c in enumerate(lista):
                conexion.execute(
                    "INSERT OR IGNORE INTO plan_dia (contexto, fecha, id_contrato, ejecutivo_id, tipo, orden, creado, "
                    "motivo) VALUES (?,?,?,?,?,?,?,?)",
                    (contexto, dia.isoformat(), c["id_contrato"], ejecutivo["id"], c["tipo"], base_orden + i,
                     reloj.ahora(conexion), "fuera de su ventana" if c["tarde"] else None))
    return resultado


def armar(conexion, cfg: dict, ids: set[str] | None = None, ejecutivo: int | None = None) -> dict:
    """El plan de la semana tal como quedó guardado, limitado a lo que la persona puede ver."""
    generado = generar(conexion, cfg)
    dias, hoy, corte = generado["dias"], generado["hoy"], generado["corte"]
    casos = bandeja.casos(conexion, ids)
    registradas = gestiones.por_contrato(conexion)
    atendidos = _atendidos(registradas)
    gracia = cfg["mora"]["dias_gracia_promesa"]
    personas = {e["id"]: e for e in asignacion.ejecutivos(conexion)}
    lunes = hoy - dt.timedelta(days=hoy.weekday())
    visibles = _entradas(conexion, lunes.isoformat(), dias[-1].isoformat()) if dias else []
    fechas = sorted({e["fecha"] for e in visibles} | {d.isoformat() for d in dias})

    def fila(e):
        c = casos[e["id_contrato"]]
        hecho = (e["id_contrato"], e["fecha"]) in atendidos
        return {
            "ref": c["ref"], "id": c["id_contrato"], "pestana": c["pestana"], "tipo": e["tipo"],
            "estado": "hecho" if hecho else "no_atendido" if e["fecha"] < hoy.isoformat() else "pendiente",
            "promesa_vencida": gestiones.estado_de_gestion(
                registradas.get(c["id_contrato"], []), corte, hoy, gracia) == "promesa_vencida",
            "tarde": e["motivo"] == "fuera de su ventana",
            "nivel": dominio.nivel(c["riesgo"], cfg["reglas"]["niveles"]), "caida_sostenida": c["caida_sostenida"],
            "contactar": ("revisar el compromiso" if e["tipo"] == "seguimiento"
                          else bandeja.contacto(c, cfg, corte, hoy)),
        }

    salida = []
    for fecha in fechas:
        del_dia = [e for e in visibles if e["fecha"] == fecha and e["id_contrato"] in casos
                   and (ejecutivo is None or e["ejecutivo_id"] == ejecutivo)]
        grupos = []
        for numero in sorted({e["ejecutivo_id"] for e in del_dia}):
            filas = [fila(e) for e in del_dia if e["ejecutivo_id"] == numero]
            grupos.append({"ejecutivo_id": numero,
                           "nombre": personas.get(numero, {}).get("nombre", "Sin ejecutivo activo"), "casos": filas})
        todos = [c for g in grupos for c in g["casos"]]
        salida.append({
            "fecha_iso": fecha, "fecha": dominio.dia_corto(dt.date.fromisoformat(fecha)), "hoy": fecha == hoy.isoformat(),
            "total": len(todos), "hechos": sum(c["estado"] == "hecho" for c in todos),
            "caidas": sum(c["caida_sostenida"] for c in todos),
            "preventivos": sum(c["tipo"] == "preventivo" for c in todos),
            "seguimientos": sum(c["tipo"] == "seguimiento" for c in todos),
            "tarde": sum(c["tarde"] for c in todos), "ejecutivos": grupos,
        })
    resumen = lambda c: {"ref": c["ref"], "id": c["id_contrato"], "pestana": c["pestana"],
                         "nivel": dominio.nivel(c["riesgo"], cfg["reglas"]["niveles"])}
    sin_cupo = [resumen(c) for c in generado["sin_cupo"] if c["id_contrato"] in casos]
    alertas = sum(c["oficial"] for c in casos.values())
    return {
        "capacidad": dominio.resumen_capacidad(alertas, generado["por_dia"]), "por_dia": generado["por_dia"],
        "ejecutivos": [{"id": e["id"], "nombre": e["nombre"], "equipo": e["equipo"]} for e in personas.values()],
        "casos": len(casos), "preventivos_fuera_del_top": len(casos) - alertas,
        "reserva_prevencion": round(100 * cfg["plan"]["reserva_prevencion"]),
        "terminado": not dias, "sin_cupo": len(sin_cupo), "sin_cupo_casos": sin_cupo,
        "en_espera": [resumen(c) for c in generado["en_espera"] if c["id_contrato"] in casos], "dias": salida,
    }


@rutas.get("/plan")
def plan(conexion=Depends(base), cfg=Depends(configuracion), quien: Identidad = Depends(requiere("cartera.ver"))):
    solo = quien["id"] if quien["rol"] == "ejecutivo" else None
    vista = armar(conexion, cfg, quien.contratos("cartera.ver"), solo)
    if quien["rol"] == "ejecutivo":
        vista["ejecutivos"] = [e for e in vista["ejecutivos"] if e["id"] == quien["id"]]
    elif quien["equipo"]:
        vista["ejecutivos"] = [e for e in vista["ejecutivos"] if e["equipo"] == quien["equipo"]]
    return vista


class Movimiento(BaseModel):
    ref: int
    ejecutivo_id: int
    motivo: str = Field(min_length=3, max_length=200)


@rutas.post("/asignaciones")
def reasignar(datos: Movimiento, conexion=Depends(base), cfg=Depends(configuracion),
              quien: Identidad = Depends(requiere("asignacion.cambiar"))):
    """Supervisión mueve un contrato de su equipo a otra persona de su equipo, con cupo y motivo auditados."""
    from app import ficha

    caso = ficha.buscar_caso(conexion, datos.ref, quien.contratos("asignacion.cambiar"))
    destino = next((e for e in asignacion.ejecutivos(conexion, quien["equipo"]) if e["id"] == datos.ejecutivo_id), None)
    if destino is None:
        raise HTTPException(404, "Ese ejecutivo no está en tu equipo.")
    hoy, contexto = reloj.hoy(conexion).isoformat(), reloj.contexto(conexion)
    if conexion.execute(
            "SELECT 1 FROM gestiones WHERE id_contrato = ? AND contexto = ? AND substr(creado, 1, 10) = ?",
            (caso["id_contrato"], contexto, hoy)).fetchone():
        raise HTTPException(409, "Ese contrato ya fue atendido hoy: no se reasigna.")
    por_dia = ajustes.leer(conexion, cfg)["llamadas_por_dia"]
    usados = conexion.execute(  # lo planificado y lo ya atendido hoy ocupan cupo
        "SELECT COUNT(*) FROM (SELECT id_contrato FROM plan_dia WHERE contexto = ? AND fecha = ? AND ejecutivo_id = ? "
        "UNION SELECT id_contrato FROM gestiones WHERE contexto = ? AND substr(creado, 1, 10) = ? AND usuario_id = ?) "
        "WHERE id_contrato <> ?",
        (contexto, hoy, destino["id"], contexto, hoy, destino["id"], caso["id_contrato"])).fetchone()[0]
    estaba_hoy = conexion.execute("SELECT 1 FROM plan_dia WHERE contexto = ? AND fecha = ? AND id_contrato = ?",
                                  (contexto, hoy, caso["id_contrato"])).fetchone()
    if estaba_hoy and usados >= por_dia:
        raise HTTPException(409, f"{destino['nombre']} ya tiene {por_dia} clientes hoy.")
    motivo = " ".join(datos.motivo.split())
    try:
        gestiones.NuevaGestion.sin_datos_personales(motivo)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    asignacion.reasignar(conexion, caso["id_contrato"], destino, motivo)
    if estaba_hoy:  # conserva su lugar en el día, ahora con la nueva persona
        conexion.execute(
            "INSERT OR IGNORE INTO plan_dia (contexto, fecha, id_contrato, ejecutivo_id, tipo, orden, creado, motivo) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (contexto, hoy, caso["id_contrato"], destino["id"], "cobranza" if caso["pestana"] == "atrasados"
             else "preventivo", 100000, reloj.ahora(conexion), "reasignado"))
    auth.registrar_evento(conexion, quien.usuario, "cartera.reasignacion", f"ref {datos.ref}",
                          f"a usuario {destino['id']}: {motivo}")
    return {"ref": datos.ref, "ejecutivo": destino["nombre"]}
