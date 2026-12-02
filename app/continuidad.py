"""PULSE Protect: atención de contratos con deterioro sostenido.

Detectado → En evaluación → Plan propuesto → En revisión → En seguimiento → Estabilizado o Escalado.

Es un indicador OPERATIVO calculado con pagos observados. No es una probabilidad de terminación anticipada:
no existe una etiqueta confiable con la que validarlo.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import auth, bandeja, db, dominio, eventos, ficha, reloj
from app.dependencias import Identidad, base, configuracion, requiere

rutas = APIRouter(prefix="/api")
URGENCIAS = ("Inmediata", "Alta", "Seguimiento")
NOTA = ("Indicador operativo a partir de pagos observados. No es una probabilidad validada de que el contrato "
        "termine antes de tiempo.")
ETAPAS = {"detectado": "Detectado", "evaluacion": "En evaluación", "plan": "Plan propuesto",
          "revision": "En revisión", "seguimiento": "En seguimiento", "estabilizado": "Estabilizado",
          "escalado": "Escalado"}
# Etapas que fija una persona. Las demás salen del estado de la propuesta de continuidad.
MANUALES = {"evaluacion": ("ejecutivo", "supervisor"), "estabilizado": ("supervisor",), "escalado": ("supervisor",)}
DE_PROPUESTA = {"borrador": "plan", "propuesta": "plan", "devuelta": "plan", "pendiente_revision": "revision",
                "aprobada": "seguimiento", "ejecutada": "seguimiento", "en_seguimiento": "seguimiento"}


def historiales(conexion) -> dict[str, list[dict]]:
    salida: dict[str, list[dict]] = {}
    for f in db.filas(conexion, "SELECT * FROM historial ORDER BY n_cuota"):
        salida.setdefault(f["id_contrato"], []).append(f)
    return salida


def evaluar(conexion, caso: dict, cfg: dict, corte: str, historial: list[dict]) -> dict:
    """Señales observadas, urgencia, próximo vencimiento y calidad de la información de un contrato."""
    dias = cfg["reglas"]["umbral_evento_dias"]
    s = eventos.situacion(historial, corte, dias) if historial else None
    deterioro = bool(caso.get("caida_sostenida")) or bool(s and s["racha"] >= cfg["protect"]["cuotas_seguidas"])
    hoy = reloj.hoy(conexion)
    vence = dominio.fecha_de(bandeja.vence_desde(caso, hoy))
    faltan = (vence - hoy).days if vence else None

    senales = []
    if s:
        if s["racha"] >= cfg["protect"]["cuotas_seguidas"]:
            senales.append(f"{s['racha']} cuotas seguidas con {dias} días o más de atraso")
        if s["cuotas_abiertas"]:
            senales.append(f"{s['cuotas_abiertas']} cuota(s) sin completar al corte; la más antigua llevaba "
                           f"{s['dias_abierta_max']} días")
        if s["refinanciadas"]:
            senales.append(f"{s['refinanciadas']} cuota(s) refinanciadas en el historial")
    elif caso.get("caida_sostenida"):
        senales.append("El cuaderno marca caída sostenida (sin historial importado para detallarla)")
    trabajo = ficha.trabajo(conexion, caso["id_contrato"], corte, cfg["ficha"]["semanas_visibles"])
    cambio_km = trabajo["cambio_pct"]["km"] if trabajo else None
    if cambio_km is not None and cambio_km < 0:
        senales.append("Su última semana con señal registra menos kilómetros que su promedio")

    reglas = cfg["protect"]
    if not deterioro:
        urgencia, porque = None, None
    elif faltan is not None and faltan <= reglas["inmediata_si_vence_en_dias"]:
        urgencia = "Inmediata"
        porque = f"vence una cuota en {reglas['inmediata_si_vence_en_dias']} días o menos"
    elif s and s["dias_abierta_max"] >= reglas["inmediata_si_dias_sin_completar"]:
        urgencia, porque = "Inmediata", f"tenía una cuota sin completar hace {s['dias_abierta_max']} días"
    elif s is None or s["cuotas_abiertas"]:
        urgencia, porque = "Alta", "tiene cuotas sin completar" if s else "sin historial para descartarlo"
    else:
        urgencia, porque = "Seguimiento", "no tenía cuotas abiertas al corte"

    calidad = trabajo["calidad"] if trabajo else None
    return {
        "deterioro": deterioro, "urgencia": urgencia, "porque": porque, "senales": senales,
        "proximo_vencimiento": dominio.dia_corto(vence) if vence else None, "dias_para_vencer": faltan,
        "situacion": s, "cambio_km_pct": cambio_km,
        "calidad": {
            "historial": f"{s['cuotas_vistas']} cuotas observadas" if s else "Sin historial de pagos",
            "gps": ("Sin GPS" if not calidad else
                    f"{calidad['con_km']} de {calidad['semanas']} semanas con kilómetros; "
                    f"{calidad['sin_senal']} sin señal"),
            "completa": bool(s) and bool(calidad) and not calidad["sin_senal"],
        },
    }


def _etapas(conexion) -> dict[str, dict]:
    return {f["id_contrato"]: f for f in db.filas(
        conexion, "SELECT * FROM casos_continuidad WHERE contexto = ?", (reloj.contexto(conexion),))}


def etapa(guardada: dict | None, propuesta: dict | None) -> str:
    """La propuesta de continuidad abierta manda; si no hay, vale lo que fijó una persona."""
    if propuesta and propuesta["accion"] == "plan_continuidad":
        return DE_PROPUESTA[propuesta["estado"]]
    return guardada["estado"] if guardada else "detectado"


def listar(conexion, cfg: dict, ids: set[str] | None) -> list[dict]:
    from app import asignacion, auth as acceso, gestiones, propuestas

    corte = db.leer_meta(conexion)["fecha_corte"]
    todo = historiales(conexion)
    registradas = gestiones.por_contrato(conexion)
    abiertas = propuestas.abiertas_por_contrato(conexion)
    guardadas = _etapas(conexion)
    responsables = asignacion.de_contratos(conexion)
    hoy = reloj.hoy(conexion)
    gracia = cfg["mora"]["dias_gracia_promesa"]
    nombres = {f[0]: f[1] for f in conexion.execute("SELECT id, nombre FROM usuarios")}
    casos = []
    for caso in bandeja.casos(conexion, ids).values():
        if caso["grupo_piloto"] == "control":  # el protocolo es parte de PULSE
            continue
        identificador = caso["id_contrato"]
        e = evaluar(conexion, caso, cfg, corte, todo.get(identificador, []))
        if not e["deterioro"]:
            continue
        propias = registradas.get(identificador, [])
        propuesta = abiertas.get(identificador)
        guardada = guardadas.get(identificador)
        estados = gestiones.estados_de_promesas(propias, hoy, gracia)
        seguimiento = ficha.seguimiento(conexion, identificador, cfg)
        s = e.pop("situacion")
        responsable = responsables.get(identificador)
        casos.append({
            **e, "ref": caso["ref"], "id": identificador, "nivel": dominio.nivel(caso["riesgo"], cfg["reglas"]["niveles"]),
            "_riesgo": caso["riesgo"], "etapa": etapa(guardada, propuesta),
            "etapa_nombre": ETAPAS[etapa(guardada, propuesta)],
            "cuotas_pendientes": s and s["cuotas_abiertas"], "atrasos_consecutivos": s and s["racha"],
            "promesas_pendientes": sum(v in ("vigente", "vencida") for v in estados.values()),
            "gestiones": len(propias),
            "ultima_gestion": dominio.texto_cuota(propias[-1]["creado"][:10]) if propias else None,
            "responsable": responsable and nombres.get(responsable["ejecutivo_id"]),
            "accion": propuestas.politica(cfg, "plan_continuidad")["nombre"], "requiere_supervisor": True,
            "propuesta": propuesta and {"id": propuesta["id"], "estado": propuesta["estado"],
                                        "nombre": propuestas.ESTADOS[propuesta["estado"]]},
            "revision": (seguimiento or {}).get("revisar") or dominio.texto_cuota(guardada and guardada["revision"]),
            "gestionado": gestiones.estado_de_gestion(propias, corte, hoy, gracia) == "gestionado",
        })
    casos.sort(key=lambda c: (URGENCIAS.index(c["urgencia"]), -c["_riesgo"], c["id"]))
    for c in casos:
        del c["_riesgo"]
    return casos


@rutas.get("/continuidad")
def continuidad(conexion=Depends(base), cfg=Depends(configuracion),
                quien: Identidad = Depends(requiere("continuidad.gestionar"))):
    casos = listar(conexion, cfg, quien.contratos("continuidad.gestionar"))
    return {"nota": NOTA, "total": len(casos), "etapas": ETAPAS,
            "por_urgencia": {u: sum(c["urgencia"] == u for c in casos) for u in URGENCIAS},
            "por_etapa": {k: sum(c["etapa"] == k for c in casos) for k in ETAPAS}, "casos": casos}


@rutas.get("/continuidad/{ref}")
def detalle(ref: int, conexion=Depends(base), cfg=Depends(configuracion),
            quien: Identidad = Depends(requiere("continuidad.gestionar"))):
    caso = ficha.buscar_caso(conexion, ref, quien.contratos("continuidad.gestionar"))
    nombres = {f[0]: f[1] for f in conexion.execute("SELECT id, nombre FROM usuarios")}
    historia = db.filas(
        conexion, "SELECT * FROM continuidad_eventos WHERE contexto = ? AND id_contrato = ? ORDER BY id",
        (reloj.contexto(conexion), caso["id_contrato"]))
    propio = next((c for c in listar(conexion, cfg, {caso["id_contrato"]})), None)
    return {"nota": NOTA, "caso": propio, "evolucion": [
        {"etapa": ETAPAS[h["estado"]], "responsable": nombres.get(h["usuario_id"], "Sin dato"),
         "fecha": dominio.texto_cuota(h["creado"][:10]), "nota": h["nota"]} for h in historia]}


class Cambio(BaseModel):
    etapa: str = Field(max_length=20)
    nota: str = Field(min_length=3, max_length=280)
    revision: str | None = Field(default=None, max_length=10)


@rutas.post("/continuidad/{ref}")
def cambiar(ref: int, datos: Cambio, conexion=Depends(base), cfg=Depends(configuracion),
            quien: Identidad = Depends(requiere("continuidad.gestionar"))):
    from app import gestiones, propuestas

    caso = ficha.buscar_caso(conexion, ref, quien.contratos("continuidad.gestionar"))
    actual = next((c for c in listar(conexion, cfg, {caso["id_contrato"]})), None)
    if actual is None:
        raise HTTPException(409, "Este contrato no tiene deterioro sostenido.")
    if datos.etapa not in MANUALES:
        raise HTTPException(422, "Esa etapa la determina la propuesta de continuidad, no se fija a mano.")
    if quien["rol"] not in MANUALES[datos.etapa]:
        raise HTTPException(403, "Solo supervisión puede dar un caso por estabilizado o escalarlo.")
    if actual["etapa"] in ("plan", "revision"):
        raise HTTPException(409, "Primero resuelve la propuesta de continuidad abierta.")
    nota = propuestas._texto_valido(cfg, datos.nota, 280)
    try:
        gestiones.NuevaGestion.sin_datos_personales(nota)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    revision = None
    if datos.revision:
        revision = dominio.fecha_de(datos.revision)
        if revision is None:
            raise HTTPException(422, "La fecha de revisión no es válida.")
        gestiones.programar_seguimiento(conexion, caso["id_contrato"], revision, "Revisión de continuidad",
                                        quien.usuario)
    contexto, ahora = reloj.contexto(conexion), reloj.ahora(conexion)
    abierta = propuestas.abiertas_por_contrato(conexion).get(caso["id_contrato"])
    if datos.etapa in ("estabilizado", "escalado") and abierta and abierta["accion"] == "plan_continuidad":
        if abierta["estado"] not in ("ejecutada", "en_seguimiento"):
            raise HTTPException(409, "La propuesta de continuidad aún no se ejecutó.")
        conexion.execute("UPDATE propuestas SET estado = 'cerrada', resultado_posterior = ? WHERE id = ?",
                         ("cumplida" if datos.etapa == "estabilizado" else "escalada", abierta["id"]))
        propuestas._anotar(conexion, abierta["id"], "cerrada", quien.usuario, nota)
    conexion.execute(
        "INSERT OR REPLACE INTO casos_continuidad (contexto, id_contrato, estado, revision, actualizado) "
        "VALUES (?,?,?,?,?)", (contexto, caso["id_contrato"], datos.etapa,
                               revision.isoformat() if revision else None, ahora))
    conexion.execute(
        "INSERT INTO continuidad_eventos (contexto, id_contrato, estado, usuario_id, creado, nota) "
        "VALUES (?,?,?,?,?,?)", (contexto, caso["id_contrato"], datos.etapa, quien["id"], ahora, nota))
    auth.registrar_evento(conexion, quien.usuario, f"continuidad.{datos.etapa}", f"ref {ref}")
    return detalle(ref, conexion, cfg, quien)
