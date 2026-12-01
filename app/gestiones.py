"""Registro de gestiones, estado de las promesas y exportación (cierra el ciclo)."""
from __future__ import annotations

import csv
import datetime as dt
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from app import bandeja, carpeta_local, db, dominio, ficha, reglas, usuarios
from app.dependencias import base, configuracion

rutas = APIRouter(prefix="/api")

CANALES = {"llamada": "Llamada", "whatsapp": "WhatsApp", "visita": "Visita", "otro": "Otro canal"}
RESULTADOS = {
    "no_contesta": "No contesta", "contactado": "Contactado", "promesa": "Promesa de pago", "pago": "Pagó",
    "reprogramar": "Pidió reprogramar", "numero_equivocado": "Número equivocado",
}


class NuevaGestion(BaseModel):
    canal: Literal["llamada", "whatsapp", "visita"]
    resultado: Literal["no_contesta", "contactado", "promesa", "pago", "reprogramar", "numero_equivocado"]
    promesa_fecha: dt.date | None = None
    monto: float | None = Field(default=None, gt=0, le=1_000_000, allow_inf_nan=False)
    nota: str | None = Field(default=None, max_length=280)
    duracion_min: float | None = Field(default=None, gt=0, le=480, allow_inf_nan=False)  # tiempo medido, opcional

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
            if self.promesa_fecha < dt.date.today():
                raise ValueError("La fecha de la promesa no puede ser pasada")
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


def estado_de_gestion(gestiones: list[dict], corte: str, hoy: dt.date, gracia: int) -> str:
    """pendiente | gestionado | promesa_vencida. Una promesa vencida pesa más que lo demás."""
    estados = estados_de_promesas(gestiones, hoy, gracia)
    if estados:
        ultima = max(estados)
        pagada_despues = any(g["resultado"] == "pago" and g["id"] > ultima for g in gestiones)
        if estados[ultima] == "vencida" and not pagada_despues:
            return "promesa_vencida"
    return "gestionado" if any(g["fecha_corte"] == corte for g in gestiones) else "pendiente"


def por_contrato(conexion) -> dict[str, list[dict]]:
    salida: dict[str, list[dict]] = {}
    for g in db.filas(conexion, "SELECT * FROM gestiones ORDER BY creado, id"):
        salida.setdefault(g["id_contrato"], []).append(g)
    return salida


def linea_de_tiempo(conexion, identificador: str, cfg: dict) -> list[dict]:
    propias = db.filas(conexion, "SELECT * FROM gestiones WHERE id_contrato = ? ORDER BY creado, id",
                       (identificador,))
    estados = estados_de_promesas(propias, dt.date.today(), reglas.obtener(cfg)["atraso"]["dias_gracia_promesa"])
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


def insertar(conexion, caso: dict, datos: NuevaGestion, usuario: dict) -> int:
    return conexion.execute(
        "INSERT INTO gestiones (id_contrato, fecha_corte, creado, canal, resultado, promesa_fecha, monto, nota, "
        "grupo_piloto, duracion_min, registrado_por) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (caso["id_contrato"], db.leer_meta(conexion)["fecha_corte"], dt.datetime.now().isoformat(timespec="seconds"),
         datos.canal, datos.resultado, datos.promesa_fecha.isoformat() if datos.promesa_fecha else None,
         datos.monto, datos.nota, caso.get("grupo_piloto"), datos.duracion_min, usuario["nombre"]),
    ).lastrowid


@rutas.post("/clientes/{ref}/gestiones", status_code=201)
def registrar(ref: int, datos: NuevaGestion, conexion=Depends(base), cfg=Depends(configuracion),
              usuario=Depends(usuarios.actual)):
    caso = ficha.buscar_caso(conexion, ref, cfg)
    insertar(conexion, caso, datos, usuario)
    return {"gestiones": linea_de_tiempo(conexion, caso["id_contrato"], cfg)}


class Confirmacion(BaseModel):
    monto: float | None = Field(default=None, gt=0, le=1_000_000, allow_inf_nan=False)  # vacío = monto desconocido


@rutas.post("/gestiones/{gestion}/confirmar-pago")
def confirmar_pago(gestion: int, datos: Confirmacion, conexion=Depends(base), cfg=Depends(configuracion),
                   usuario=Depends(usuarios.actual)):
    """Solo supervisión confirma que un pago reportado existe (con el sistema contable a la vista)."""
    usuarios.exigir_supervisor(usuario)
    fila = conexion.execute("SELECT * FROM gestiones WHERE id = ?", (gestion,)).fetchone()
    if fila is None or fila["resultado"] != "pago":
        raise HTTPException(404, "No hay un pago reportado con ese número.")
    if fila["confirmado"]:
        raise HTTPException(409, "Ese pago ya está confirmado.")
    cambio = conexion.execute(
        "UPDATE gestiones SET confirmado = 1, monto_confirmado = ?, confirmado_por = ?, confirmado_en = ? "
        "WHERE id = ? AND confirmado = 0",
        (datos.monto, usuario["nombre"], dt.datetime.now().isoformat(timespec="seconds"), gestion))
    if cambio.rowcount != 1:
        raise HTTPException(409, "Ese pago ya está confirmado.")
    return {"gestiones": linea_de_tiempo(conexion, fila["id_contrato"], cfg)}


def _celda(valor):
    """Evita que una hoja de cálculo ejecute como fórmula un texto escrito por una persona."""
    if isinstance(valor, str) and valor[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + valor
    return valor


@rutas.post("/gestiones/exportar")
def exportar(conexion=Depends(base), cfg=Depends(configuracion)):
    casos = bandeja.casos(conexion, cfg)
    filas = db.filas(conexion, "SELECT * FROM gestiones ORDER BY creado, id")
    carpeta = carpeta_local(cfg) / "exportaciones"
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"gestiones_{dt.datetime.now():%Y%m%d_%H%M%S}.csv"
    columnas = ["fecha_corte", "id_contrato", "creado", "canal", "resultado", "promesa_fecha", "monto", "nota",
                "grupo_piloto", "es_ejemplo", "pestana", "riesgo",
                "confirmado", "monto_confirmado", "duracion_min"]
    with open(destino, "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=columnas, extrasaction="ignore")
        escritor.writeheader()
        for g in filas:
            caso = casos.get(g["id_contrato"], {})
            fila = {**g, "pestana": caso.get("pestana"), "riesgo": caso.get("riesgo")}
            escritor.writerow({c: _celda(fila.get(c)) for c in columnas})
    return {"archivo": f"{carpeta.parent.name}/{carpeta.name}/{destino.name}", "filas": len(filas)}
