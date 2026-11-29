"""Intercambio de gestiones y promesas con el ERP de Millennium (CSV y REST local). Ver docs/ERP.md.

Formato: codigo_cliente, fecha, canal, resultado, monto_prometido, fecha_promesa, nota
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import math
import re
import sys
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app import cargar_config, carpeta_local, db, dominio, gestiones, ruta_base
from app.dependencias import base, configuracion
from app.esquema import vacio

rutas = APIRouter(prefix="/api/erp")
COLUMNAS = ["codigo_cliente", "fecha", "canal", "resultado", "monto_prometido", "fecha_promesa", "nota"]
MAXIMO = 20_000

CANALES = {"llamada": "llamada", "telefono": "llamada", "whatsapp": "whatsapp", "wsp": "whatsapp",
           "visita": "visita", "otro": "otro", "sms": "otro", "correo": "otro", "recordatorio": "otro"}
RESULTADOS = {
    "no_contesta": "no_contesta", "no contesta": "no_contesta", "contactado": "contactado",
    "promesa": "promesa", "promesa de pago": "promesa", "pago": "pago", "pagado": "pago",
    "reprogramar": "reprogramar", "pidio reprogramar": "reprogramar",
    "numero_equivocado": "numero_equivocado", "numero equivocado": "numero_equivocado",
}


def _momento(valor: str) -> str:
    """Fecha o fecha y hora -> 'AAAA-MM-DDTHH:MM:SS'. Sin hora se asume mediodía."""
    valor = valor.strip().replace("T", " ")
    for formato in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M"):
        try:
            return dt.datetime.strptime(valor, formato).isoformat(timespec="seconds")
        except ValueError:
            continue
    fecha = dominio.fecha_de(valor)
    if fecha is None:
        raise ValueError("fecha no válida (AAAA-MM-DD o dd/mm/aaaa)")
    return f"{fecha.isoformat()}T12:00:00"


def _normalizar_fila(fila: dict, conocidos: set[str]) -> tuple[dict, bool]:
    """Valida una fila del ERP. Devuelve (gestión interna, se_omitió_la_nota). Lanza ValueError."""
    dato = {k: "" if vacio(fila.get(k)) else str(fila.get(k)).strip() for k in COLUMNAS}
    codigo = re.sub(r"^(\d+)\.0$", r"\1", dato["codigo_cliente"])
    if codigo not in conocidos:
        raise ValueError("codigo_cliente no está entre los contratos cargados")
    canal = CANALES.get(dominio.normalizar(dato["canal"]))
    resultado = RESULTADOS.get(dominio.normalizar(dato["resultado"]))
    if canal is None:
        raise ValueError(f"canal no reconocido (usa: {', '.join(sorted(set(CANALES.values())))})")
    if resultado is None:
        raise ValueError(f"resultado no reconocido (usa: {', '.join(sorted(set(RESULTADOS.values())))})")
    creado = _momento(dato["fecha"])
    monto = None
    if dato["monto_prometido"]:
        try:
            monto = float(dato["monto_prometido"].replace(",", "."))
        except ValueError:
            raise ValueError("monto_prometido no es un número") from None
        if not math.isfinite(monto) or not 0 <= monto <= 1_000_000:
            raise ValueError("monto_prometido fuera de rango")
        monto = monto or None
    promesa = None
    if resultado == "promesa":
        fecha = dominio.fecha_de(dato["fecha_promesa"])
        if fecha is None:
            raise ValueError("una promesa necesita fecha_promesa válida")
        promesa = fecha.isoformat()
    elif resultado != "pago":
        monto = None
    nota, omitida = dato["nota"][:280] or None, False
    try:
        nota = gestiones.NuevaGestion.sin_datos_personales(nota)
    except ValueError:
        nota, omitida = None, True
    return {"id_contrato": codigo, "creado": creado, "canal": canal, "resultado": resultado,
            "monto": monto, "promesa_fecha": promesa, "nota": nota}, omitida


def _huella(g: dict) -> tuple:
    # Con hora real se compara al segundo; las filas sin hora llegan como mediodía.
    return (g["id_contrato"], g["creado"], g["canal"], g["resultado"], g["promesa_fecha"], g["monto"], g["nota"])


def importar_filas(conexion, filas: list[dict]) -> dict:
    """Idempotente: lo ya registrado no se duplica. Las filas con errores se informan y no entran."""
    corte = db.leer_meta(conexion)["fecha_corte"]
    conocidos = {f[0] for f in conexion.execute("SELECT id_contrato FROM refs")}
    existentes = {_huella(g) for g in db.filas(conexion, "SELECT * FROM gestiones")}
    from app import piloto

    grupos = piloto.grupos(conexion)
    resumen = {"recibidas": len(filas), "nuevas": 0, "repetidas": 0, "notas_omitidas": 0, "rechazadas": []}
    for numero, fila in enumerate(filas, start=1):
        try:
            g, omitida = _normalizar_fila(fila, conocidos)
        except ValueError as error:
            resumen["rechazadas"].append({"fila": numero, "motivo": str(error)})
            continue
        resumen["notas_omitidas"] += omitida
        if _huella(g) in existentes:
            resumen["repetidas"] += 1
            continue
        existentes.add(_huella(g))
        conexion.execute(
            "INSERT INTO gestiones (id_contrato, fecha_corte, creado, canal, resultado, promesa_fecha, monto, nota, "
            "grupo_piloto, fuente, confirmado, monto_confirmado, confirmado_por) "
            "VALUES (?,?,?,?,?,?,?,?,?,'erp',?,?,?)",
            (g["id_contrato"], corte if g["creado"][:10] >= corte else None, g["creado"], g["canal"],
             g["resultado"], g["promesa_fecha"], g["monto"], g["nota"], grupos.get(g["id_contrato"]),
             # El ERP es el sistema contable: un pago que viene de él se considera confirmado.
             *((1, g["monto"], "ERP") if g["resultado"] == "pago" else (0, None, None))))
        resumen["nuevas"] += 1
    return resumen


def leer_csv_erp(contenido: str) -> list[dict]:
    contenido = contenido.lstrip("﻿")
    primera = contenido.split("\n", 1)[0]
    separador = ";" if primera.count(";") > primera.count(",") else ","
    lector = csv.DictReader(io.StringIO(contenido), delimiter=separador)
    encabezados = [dominio.normalizar(c) for c in (lector.fieldnames or [])]
    faltan = [c for c in COLUMNAS if c not in encabezados]
    if faltan:
        raise ValueError(f"Faltan columnas en el CSV: {', '.join(faltan)}")
    lector.fieldnames = encabezados
    # Quita el apóstrofo que protege a las hojas de cálculo (ver exportación).
    return [{k: (v[1:] if v and v[:2] in ("'=", "'+", "'-", "'@") else v) for k, v in f.items() if k} for f in lector]


def para_erp(conexion, desde: str | None = None) -> list[dict]:
    filas = db.filas(conexion, "SELECT * FROM gestiones WHERE substr(creado, 1, 10) >= ? ORDER BY creado, id",
                     (desde or "",))
    return [
        {"codigo_cliente": g["id_contrato"], "fecha": g["creado"].replace("T", " "), "canal": g["canal"],
         "resultado": g["resultado"], "monto_prometido": g["monto"], "fecha_promesa": g["promesa_fecha"],
         "nota": g["nota"]}
        for g in filas
    ]


# ---------------------------------------------------------------- REST para el ERP
class Lote(BaseModel):
    gestiones: list[dict] = Field(max_length=MAXIMO)


@rutas.get("/gestiones")
def leer(desde: dt.date | None = Query(None), conexion=Depends(base)):
    filas = para_erp(conexion, desde.isoformat() if desde else None)
    return {"total": len(filas), "gestiones": filas}


@rutas.post("/gestiones")
def recibir(lote: Lote, conexion=Depends(base)):
    return importar_filas(conexion, lote.gestiones)


# ---------------------------------------------------------------- CSV desde la pantalla "Conectar con ERP"
class Archivo(BaseModel):
    contenido: str = Field(max_length=3_000_000)


@rutas.post("/importar")
def importar_csv(archivo: Archivo, conexion=Depends(base)):
    try:
        filas = leer_csv_erp(archivo.contenido)
    except (ValueError, csv.Error) as error:
        raise HTTPException(422, str(error)) from error
    if len(filas) > MAXIMO:
        raise HTTPException(422, f"El archivo supera {MAXIMO} filas.")
    return importar_filas(conexion, filas)


@rutas.post("/exportar")
def exportar_csv(conexion=Depends(base), cfg=Depends(configuracion)):
    filas = para_erp(conexion)
    carpeta = carpeta_local(cfg) / "exportaciones"
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"erp_gestiones_{dt.datetime.now():%Y%m%d_%H%M%S}.csv"
    with open(destino, "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=COLUMNAS)
        escritor.writeheader()
        escritor.writerows({k: gestiones._celda(v) for k, v in fila.items()} for fila in filas)
    return {"archivo": f"{carpeta.parent.name}/{carpeta.name}/{destino.name}", "filas": len(filas)}


def main() -> int:
    """python -m app.erp --importar <archivo.csv>"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--importar", type=Path, required=True)
    parser.add_argument("--base")
    args = parser.parse_args()
    cfg = cargar_config()
    if args.base:
        cfg["datos"]["base"] = args.base
    with db.conectar(ruta_base(cfg)) as conexion:
        resumen = importar_filas(conexion, leer_csv_erp(args.importar.read_text(encoding="utf-8-sig")))
    print(resumen)
    return 1 if resumen["rechazadas"] else 0


if __name__ == "__main__":
    sys.exit(main())
