"""Registro de gestiones, promesas, seguimientos, confirmación de pagos y exportación.

Cada gestión guarda además la foto previa del caso (riesgo, cuota, política) para poder evaluar estrategias en el
futuro. No se entrena ni se cambia ningún modelo.
"""
from __future__ import annotations

import csv
import datetime as dt
import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from app import auth, bandeja, carpeta_local, db, dominio, ficha, reloj
from app.dependencias import Identidad, base, configuracion, requiere

rutas = APIRouter(prefix="/api")

CANALES = {"llamada": "Llamada", "whatsapp": "WhatsApp", "visita": "Visita", "otro": "Otro canal"}
RESULTADOS = {
    "no_contesta": "No contesta", "contactado": "Contactado", "promesa": "Promesa de pago", "pago": "Pagó",
    "reprogramar": "Pidió reprogramar", "numero_equivocado": "Número equivocado",
}
SEGUNDOS_DUPLICADO = 120


class NuevaGestion(BaseModel):
    canal: Literal["llamada", "whatsapp", "visita"]
    resultado: Literal["no_contesta", "contactado", "promesa", "pago", "reprogramar", "numero_equivocado"]
    promesa_fecha: dt.date | None = None
    monto: float | None = Field(default=None, gt=0, le=1_000_000, allow_inf_nan=False)
    nota: str | None = Field(default=None, max_length=280)
    duracion_min: float | None = Field(default=None, gt=0, le=480, allow_inf_nan=False)  # tiempo medido, opcional
    seguimiento: dt.date | None = None  # próxima revisión acordada (una promesa la crea sola)

    @field_validator("nota")
    @classmethod
    def sin_datos_personales(cls, nota):
        nota = (nota or "").strip()
        if re.search(r"(?:\d[\s\-.]?){7,}", nota) or "@" in nota:
            raise ValueError("No escribas teléfonos, documentos ni correos en la nota")
        return nota or None

    @model_validator(mode="after")
    def coherencia(self):
        if self.resultado == "promesa":
            if not self.promesa_fecha or not self.monto:
                raise ValueError("Una promesa de pago necesita fecha y monto")
        else:
            self.promesa_fecha = None
            if self.resultado != "pago":
                self.monto = None
        return self


def estados_de_promesas(gestiones: list[dict], hoy: dt.date, gracia: int) -> dict[int, str]:
    """id de cada promesa -> cumplida | vigente | vencida | reemplazada. `gestiones` en orden de registro."""
    estados = {}
    for i, g in enumerate(gestiones):
        if g["resultado"] != "promesa":
            continue
        limite = dt.date.fromisoformat(g["promesa_fecha"]) + dt.timedelta(days=gracia)
        a_tiempo = [h for h in gestiones[i + 1:] if dt.date.fromisoformat(h["creado"][:10]) <= limite]
        if any(h["resultado"] == "pago" for h in a_tiempo):
            estados[g["id"]] = "cumplida"
        elif any(h["resultado"] == "promesa" for h in a_tiempo):
            estados[g["id"]] = "reemplazada"
        else:
            estados[g["id"]] = "vencida" if hoy > limite else "vigente"
    return estados


def semana_de(corte: str, hoy: dt.date) -> str:
    """Desde cuándo cuenta una gestión como «de esta semana»: el lunes de la fecha operativa."""
    lunes = hoy - dt.timedelta(days=hoy.weekday())
    return max(lunes, dt.date.fromisoformat(corte) + dt.timedelta(days=1)).isoformat()


def estado_de_gestion(gestiones: list[dict], corte: str, hoy: dt.date, gracia: int) -> str:
    """pendiente | gestionado | promesa_vencida. Una promesa vencida pesa más que lo demás."""
    estados = estados_de_promesas(gestiones, hoy, gracia)
    if estados:
        ultima = max(estados)
        pagada_despues = any(g["resultado"] == "pago" and g["id"] > ultima for g in gestiones)
        if estados[ultima] == "vencida" and not pagada_despues:
            return "promesa_vencida"
    desde = semana_de(corte, hoy)
    return "gestionado" if any(g["creado"][:10] >= desde for g in gestiones) else "pendiente"


def por_contrato(conexion) -> dict[str, list[dict]]:
    """Gestiones del modo actual (real, simulación o demo), hasta la fecha operativa."""
    salida: dict[str, list[dict]] = {}
    for g in db.filas(conexion, "SELECT * FROM gestiones WHERE contexto = ? AND substr(creado, 1, 10) <= ? "
                                "ORDER BY creado, id", (reloj.contexto(conexion), reloj.hoy(conexion).isoformat())):
        salida.setdefault(g["id_contrato"], []).append(g)
    return salida


def de_contrato(conexion, identificador: str) -> list[dict]:
    return db.filas(
        conexion, "SELECT * FROM gestiones WHERE id_contrato = ? AND contexto = ? AND substr(creado, 1, 10) <= ? "
                  "ORDER BY creado, id", (identificador, reloj.contexto(conexion), reloj.hoy(conexion).isoformat()))


def linea_de_tiempo(conexion, identificador: str, cfg: dict) -> list[dict]:
    propias = de_contrato(conexion, identificador)
    estados = estados_de_promesas(propias, reloj.hoy(conexion), cfg["mora"]["dias_gracia_promesa"])
    return [
        {
            "cuando": f"{dominio.texto_cuota(g['creado'][:10])}, {g['creado'][11:16]}",
            "canal": CANALES[g["canal"]], "resultado": RESULTADOS[g["resultado"]],
            "promesa_fecha": dominio.texto_cuota(g["promesa_fecha"]), "monto": g["monto"], "nota": g["nota"],
            "estado_promesa": estados.get(g["id"]), "ejemplo": bool(g["es_ejemplo"]),
            "desde_erp": g["fuente"] == "erp", "id": g["id"], "duracion_min": g["duracion_min"],
            "es_pago": g["resultado"] == "pago", "confirmado": bool(g["confirmado"]),
            "monto_confirmado": g["monto_confirmado"], "confirmado_por": g["confirmado_por"],
            "registrado_por": g["registrado_por"],
        }
        for g in reversed(propias)
    ]


def programar_seguimiento(conexion, identificador: str, fecha: dt.date, motivo: str, usuario: dict,
                          propuesta: int | None = None) -> int:
    if fecha < reloj.hoy(conexion):
        raise HTTPException(422, "El seguimiento no puede quedar en una fecha pasada.")
    conexion.execute(  # un solo seguimiento pendiente por contrato y fecha
        "DELETE FROM seguimientos WHERE contexto = ? AND id_contrato = ? AND fecha = ? AND hecho_en IS NULL",
        (reloj.contexto(conexion), identificador, fecha.isoformat()))
    return conexion.execute(
        "INSERT INTO seguimientos (contexto, id_contrato, fecha, motivo, propuesta_id, creado_por, creado) "
        "VALUES (?,?,?,?,?,?,?)",
        (reloj.contexto(conexion), identificador, fecha.isoformat(), motivo[:200], propuesta, usuario.get("id"),
         reloj.ahora(conexion))).lastrowid


def insertar(conexion, cfg: dict, caso: dict, datos: NuevaGestion, usuario: dict, propuesta: dict | None = None) -> int:
    hoy, contexto, momento = reloj.hoy(conexion), reloj.contexto(conexion), reloj.ahora(conexion)
    if datos.promesa_fecha and datos.promesa_fecha < hoy:
        raise HTTPException(422, "La fecha de la promesa no puede ser pasada.")
    identificador = caso["id_contrato"]
    desde = (dt.datetime.fromisoformat(momento) - dt.timedelta(seconds=SEGUNDOS_DUPLICADO)).isoformat(
        timespec="seconds")
    repetida = conexion.execute(
        "SELECT 1 FROM gestiones WHERE id_contrato = ? AND contexto = ? AND canal = ? AND resultado = ? "
        "AND IFNULL(monto, -1) = ? AND IFNULL(promesa_fecha, '') = ? AND usuario_id IS ? AND creado >= ? "
        "AND creado <= ?",
        (identificador, contexto, datos.canal, datos.resultado, -1 if datos.monto is None else datos.monto,
         datos.promesa_fecha.isoformat() if datos.promesa_fecha else "", usuario.get("id"), desde, momento)).fetchone()
    if repetida:
        raise HTTPException(409, "Esa gestión ya se registró hace un momento.")
    vence = bandeja.vence_desde(caso, hoy)
    cursor = conexion.execute(
        "INSERT INTO gestiones (id_contrato, fecha_corte, creado, canal, resultado, promesa_fecha, monto, nota, "
        "grupo_piloto, duracion_min, registrado_por, contexto, usuario_id, evento_id, propuesta_id, riesgo_previo, "
        "riesgo_cuota_previo, dias_para_vencer, politica) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (identificador, db.leer_meta(conexion)["fecha_corte"], momento, datos.canal, datos.resultado,
         datos.promesa_fecha.isoformat() if datos.promesa_fecha else None, datos.monto, datos.nota,
         caso.get("grupo_piloto"), datos.duracion_min, usuario.get("nombre"), contexto, usuario.get("id"),
         uuid.uuid4().hex, propuesta and propuesta["id"], caso["riesgo"], ficha.proxima_probabilidad(caso),
         None if not vence or not re.fullmatch(r"\d{4}-\d\d-\d\d", str(vence)) else (
             dt.date.fromisoformat(vence) - hoy).days,
         propuesta and propuesta["politica"].split(" · ")[0]))
    # Lo que tocaba revisar hasta hoy queda hecho con esta gestión.
    conexion.execute(
        "UPDATE seguimientos SET hecho_en = ? WHERE contexto = ? AND id_contrato = ? AND hecho_en IS NULL "
        "AND fecha <= ?", (momento, contexto, identificador, hoy.isoformat()))
    if datos.promesa_fecha:
        revisar = datos.promesa_fecha + dt.timedelta(days=cfg["mora"]["dias_gracia_promesa"])
        programar_seguimiento(conexion, identificador, revisar, "Revisar la promesa de pago", usuario,
                              propuesta and propuesta["id"])
    if datos.seguimiento:
        programar_seguimiento(conexion, identificador, datos.seguimiento, "Seguimiento acordado", usuario,
                              propuesta and propuesta["id"])
    return cursor.lastrowid


@rutas.post("/clientes/{ref}/gestiones", status_code=201)
def registrar(ref: int, datos: NuevaGestion, conexion=Depends(base), cfg=Depends(configuracion),
              quien: Identidad = Depends(requiere("gestion.registrar"))):
    caso = ficha.buscar_caso(conexion, ref, quien.contratos("gestion.registrar"))
    insertar(conexion, cfg, caso, datos, quien.usuario)
    return {"gestiones": linea_de_tiempo(conexion, caso["id_contrato"], cfg),
            "seguimiento": ficha.seguimiento(conexion, caso["id_contrato"], cfg)}


class Seguimiento(BaseModel):
    fecha: dt.date
    motivo: str = Field(min_length=3, max_length=200)


@rutas.post("/clientes/{ref}/seguimientos", status_code=201)
def crear_seguimiento(ref: int, datos: Seguimiento, conexion=Depends(base), cfg=Depends(configuracion),
                      quien: Identidad = Depends(requiere("gestion.registrar"))):
    caso = ficha.buscar_caso(conexion, ref, quien.contratos("gestion.registrar"))
    try:
        NuevaGestion.sin_datos_personales(datos.motivo)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    programar_seguimiento(conexion, caso["id_contrato"], datos.fecha, datos.motivo, quien.usuario)
    return {"seguimiento": ficha.seguimiento(conexion, caso["id_contrato"], cfg)}


@rutas.get("/seguimientos")
def listar_seguimientos(conexion=Depends(base), cfg=Depends(configuracion),
                        quien: Identidad = Depends(requiere("cartera.ver"))):
    """Compromisos y revisiones pendientes de la cartera visible, por fecha."""
    casos = bandeja.casos(conexion, quien.contratos("cartera.ver"))
    hoy = reloj.hoy(conexion)
    salida = []
    for f in db.filas(conexion, "SELECT * FROM seguimientos WHERE contexto = ? AND hecho_en IS NULL ORDER BY fecha, id",
                      (reloj.contexto(conexion),)):
        caso = casos.get(f["id_contrato"])
        if caso:
            fecha = dt.date.fromisoformat(f["fecha"])
            salida.append({"ref": caso["ref"], "id": caso["id_contrato"], "fecha": dominio.dia_corto(fecha),
                           "motivo": f["motivo"], "vencido": fecha < hoy, "hoy": fecha == hoy,
                           "nivel": dominio.nivel(caso["riesgo"], cfg["reglas"]["niveles"])})
    return {"seguimientos": salida, "vencidos": sum(s["vencido"] for s in salida)}


class Confirmacion(BaseModel):
    monto: float | None = Field(default=None, gt=0, le=1_000_000, allow_inf_nan=False)  # vacío = monto desconocido


@rutas.post("/gestiones/{gestion}/confirmar-pago")
def confirmar_pago(gestion: int, datos: Confirmacion, conexion=Depends(base), cfg=Depends(configuracion),
                   quien: Identidad = Depends(requiere("pago.confirmar"))):
    """Solo supervisión confirma que un pago reportado existe (con el sistema contable a la vista)."""
    fila = conexion.execute("SELECT * FROM gestiones WHERE id = ? AND contexto = ?",
                            (gestion, reloj.contexto(conexion))).fetchone()
    permitidos = quien.contratos("pago.confirmar")
    if (fila is None or fila["resultado"] != "pago"
            or (permitidos is not None and fila["id_contrato"] not in permitidos)):
        raise HTTPException(404, "No hay un pago reportado con ese número en tu equipo.")
    cambio = conexion.execute(
        "UPDATE gestiones SET confirmado = 1, monto_confirmado = ?, confirmado_por = ?, confirmado_en = ? "
        "WHERE id = ? AND confirmado = 0",
        (datos.monto, quien["nombre"], reloj.ahora(conexion), gestion))
    if cambio.rowcount != 1:
        raise HTTPException(409, "Ese pago ya está confirmado.")
    auth.registrar_evento(conexion, quien.usuario, "pago.confirmacion", f"gestión {gestion}")
    return {"gestiones": linea_de_tiempo(conexion, fila["id_contrato"], cfg)}


def _celda(valor):
    """Evita que una hoja de cálculo ejecute como fórmula un texto escrito por una persona."""
    if isinstance(valor, str) and valor[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + valor
    return valor


@rutas.post("/gestiones/exportar")
def exportar(conexion=Depends(base), cfg=Depends(configuracion),
             quien: Identidad = Depends(requiere("datos.exportar"))):
    permitidos = quien.contratos("datos.exportar")
    casos = bandeja.casos(conexion)
    filas = [g for lista in por_contrato(conexion).values() for g in lista
             if permitidos is None or g["id_contrato"] in permitidos]
    filas.sort(key=lambda g: (g["creado"], g["id"]))
    from app import continuidad

    hoy, gracia = reloj.hoy(conexion), cfg["mora"]["dias_gracia_promesa"]
    por_caso = por_contrato(conexion)
    etapas = {f["id_contrato"]: f["estado"] for f in db.filas(
        conexion, "SELECT * FROM casos_continuidad WHERE contexto = ?", (reloj.contexto(conexion),))}
    for g in filas:  # qué pasó después de cada intervención (registro para el futuro, sin estimar efectos)
        propias = por_caso[g["id_contrato"]]
        g["estado_promesa"] = estados_de_promesas(propias, hoy, gracia).get(g["id"])
        g["pago_confirmado_posterior"] = int(any(
            x["resultado"] == "pago" and x["confirmado"] and x["creado"] >= g["creado"] for x in propias))
        g["etapa_continuidad"] = continuidad.ETAPAS.get(etapas.get(g["id_contrato"]))
    carpeta = carpeta_local(cfg) / "exportaciones"
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"gestiones_{dt.datetime.now():%Y%m%d_%H%M%S}.csv"
    columnas = ["fecha_corte", "id_contrato", "creado", "canal", "resultado", "promesa_fecha", "monto", "nota",
                "grupo_piloto", "es_ejemplo", "pestana", "riesgo", "confirmado", "monto_confirmado", "duracion_min",
                "contexto", "evento_id", "riesgo_previo", "riesgo_cuota_previo", "dias_para_vencer", "politica",
                "propuesta_id", "registrado_por", "estado_promesa", "pago_confirmado_posterior", "etapa_continuidad"]
    with open(destino, "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=columnas, extrasaction="ignore")
        escritor.writeheader()
        for g in filas:
            caso = casos.get(g["id_contrato"], {})
            fila = {**g, "pestana": caso.get("pestana"), "riesgo": caso.get("riesgo")}
            escritor.writerow({c: _celda(fila.get(c)) for c in columnas})
    auth.registrar_evento(conexion, quien.usuario, "datos.exportacion", "gestiones", f"{len(filas)} filas")
    return {"archivo": f"{carpeta.parent.name}/{carpeta.name}/{destino.name}", "filas": len(filas)}
