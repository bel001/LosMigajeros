"""Intercambio de gestiones y promesas con el ERP de Millennium (CSV y REST local). Ver docs/ERP.md.

Formato: codigo_cliente, fecha, canal, resultado, monto_prometido, fecha_promesa, nota
y, opcional, evento_id (identificador propio del ERP para no duplicar).
No hay un ERP real conectado: es la integración preparada para cuando exista una API documentada.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import math
import re
import sys
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app import auth, cargar_config, carpeta_local, db, dominio, gestiones, reloj, ruta_base
from app.dependencias import Identidad, base, configuracion, requiere
from app.esquema import vacio

rutas = APIRouter(prefix="/api/erp")
COLUMNAS = ["codigo_cliente", "fecha", "canal", "resultado", "monto_prometido", "fecha_promesa", "nota"]
EXTRA = ["evento_id", "confirmado", "monto_confirmado"]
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
    evento = str(fila.get("evento_id") or "").strip() or None
    if evento and not re.fullmatch(r"[A-Za-z0-9_.:\-]{1,64}", evento):
        raise ValueError("evento_id solo admite letras, números y . _ : - (máximo 64)")
    return {"id_contrato": codigo, "creado": creado, "canal": canal, "resultado": resultado,
            "monto": monto, "promesa_fecha": promesa, "nota": nota, "evento_id": evento}, omitida


def _huella(g: dict) -> tuple:
    # Con hora real se compara al segundo; las filas sin hora llegan como mediodía.
    return (g["id_contrato"], g["creado"], g["canal"], g["resultado"], g["promesa_fecha"], g["monto"], g["nota"])


def importar_filas(conexion, filas: list[dict], permitidos: set[str] | None = None,
                   usuario: str | None = None) -> dict:
    """Idempotente: lo ya registrado no se duplica. Las filas con errores se informan y no entran."""
    corte = db.leer_meta(conexion)["fecha_corte"]
    contexto = reloj.contexto(conexion)
    conocidos = {f[0] for f in conexion.execute("SELECT id_contrato FROM refs")}
    if permitidos is not None:
        conocidos &= permitidos  # un equipo no puede escribir en contratos de otro
    previas = db.filas(conexion, "SELECT * FROM gestiones WHERE contexto = ?", (contexto,))
    existentes = {_huella(g) for g in previas}
    eventos_vistos = {g["evento_id"] for g in previas if g["evento_id"]}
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
        if (g["evento_id"] and g["evento_id"] in eventos_vistos) or _huella(g) in existentes:
            resumen["repetidas"] += 1
            continue
        existentes.add(_huella(g))
        evento = g["evento_id"] or "erp-" + hashlib.sha256(repr(_huella(g)).encode()).hexdigest()[:24]
        eventos_vistos.add(evento)
        conexion.execute(
            "INSERT INTO gestiones (id_contrato, fecha_corte, creado, canal, resultado, promesa_fecha, monto, nota, "
            "grupo_piloto, fuente, confirmado, monto_confirmado, confirmado_por, contexto, evento_id, registrado_por) "
            "VALUES (?,?,?,?,?,?,?,?,?,'erp',?,?,?,?,?,'ERP')",
            (g["id_contrato"], corte, g["creado"], g["canal"], g["resultado"], g["promesa_fecha"], g["monto"],
             g["nota"], grupos.get(g["id_contrato"]),
             # El ERP es el sistema contable: un pago que viene de él se considera confirmado.
             *((1, g["monto"], "ERP") if g["resultado"] == "pago" else (0, None, None)), contexto, evento))
        resumen["nuevas"] += 1
    conexion.execute(
        "INSERT INTO erp_sincronizaciones (contexto, creado, usuario, sentido, recibidas, nuevas, repetidas, "
        "rechazadas, errores) VALUES (?,?,?,'entrada',?,?,?,?,?)",
        (contexto, reloj.ahora(conexion), usuario, resumen["recibidas"], resumen["nuevas"], resumen["repetidas"],
         len(resumen["rechazadas"]), json.dumps(resumen["rechazadas"][:100], ensure_ascii=False)))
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


def para_erp(conexion, desde: str | None = None, permitidos: set[str] | None = None) -> list[dict]:
    filas = db.filas(
        conexion, "SELECT * FROM gestiones WHERE contexto = ? AND substr(creado, 1, 10) >= ? ORDER BY creado, id",
        (reloj.contexto(conexion), desde or ""))
    return [
        {"codigo_cliente": g["id_contrato"], "fecha": g["creado"].replace("T", " "), "canal": g["canal"],
         "resultado": g["resultado"], "monto_prometido": g["monto"], "fecha_promesa": g["promesa_fecha"],
         "nota": g["nota"], "evento_id": g["evento_id"] or f"pulse-{g['id']}", "confirmado": g["confirmado"],
         "monto_confirmado": g["monto_confirmado"]}
        for g in filas if permitidos is None or g["id_contrato"] in permitidos
    ]


def aprobaciones_para_erp(conexion, permitidos: set[str] | None) -> list[dict]:
    filas = db.filas(conexion, "SELECT * FROM propuestas WHERE contexto = ? ORDER BY id", (reloj.contexto(conexion),))
    return [{"propuesta_id": p["id"], "codigo_cliente": p["id_contrato"], "accion": p["accion"],
             "politica": p["politica"].split(" · ")[0], "estado": p["estado"], "creado": p["creado"],
             "decidido_en": p["decidido_en"], "resultado": p["resultado_posterior"],
             "version_modelo": p["version_modelo"]}
            for p in filas if permitidos is None or p["id_contrato"] in permitidos]


def seguimientos_para_erp(conexion, permitidos: set[str] | None) -> list[dict]:
    filas = db.filas(conexion, "SELECT * FROM seguimientos WHERE contexto = ? ORDER BY fecha, id",
                     (reloj.contexto(conexion),))
    return [{"seguimiento_id": s["id"], "codigo_cliente": s["id_contrato"], "fecha": s["fecha"],
             "motivo": s["motivo"], "hecho_en": s["hecho_en"]}
            for s in filas if permitidos is None or s["id_contrato"] in permitidos]


# ---------------------------------------------------------------- REST para el ERP
class Lote(BaseModel):
    gestiones: list[dict] = Field(max_length=MAXIMO)


def _permiso(conexion, quien: Identidad) -> set[str] | None:
    return quien.contratos("erp.sincronizar")


@rutas.get("/gestiones")
def leer(desde: dt.date | None = Query(None), conexion=Depends(base),
         quien: Identidad = Depends(requiere("erp.sincronizar"))):
    filas = para_erp(conexion, desde.isoformat() if desde else None, _permiso(conexion, quien))
    auth.registrar_evento(conexion, quien.usuario, "erp.lectura", "gestiones", f"{len(filas)} filas")
    return {"total": len(filas), "gestiones": filas}


@rutas.post("/gestiones")
def recibir(lote: Lote, conexion=Depends(base), quien: Identidad = Depends(requiere("erp.sincronizar"))):
    resumen = importar_filas(conexion, lote.gestiones, _permiso(conexion, quien), quien["nombre"])
    auth.registrar_evento(conexion, quien.usuario, "erp.importacion", "rest", f"{resumen['nuevas']} nuevas")
    return resumen


# ---------------------------------------------------------------- CSV desde la pantalla de integración
class Archivo(BaseModel):
    contenido: str = Field(max_length=3_000_000)


@rutas.post("/importar")
def importar_csv(archivo: Archivo, conexion=Depends(base),
                 quien: Identidad = Depends(requiere("erp.sincronizar"))):
    try:
        filas = leer_csv_erp(archivo.contenido)
    except (ValueError, csv.Error) as error:
        raise HTTPException(422, str(error)) from error
    if len(filas) > MAXIMO:
        raise HTTPException(422, f"El archivo supera {MAXIMO} filas.")
    resumen = importar_filas(conexion, filas, _permiso(conexion, quien), quien["nombre"])
    auth.registrar_evento(conexion, quien.usuario, "erp.importacion", "csv", f"{resumen['nuevas']} nuevas")
    return resumen


def _escribir(carpeta: Path, nombre: str, columnas: list[str], filas: list[dict]) -> None:
    with open(carpeta / nombre, "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=columnas)
        escritor.writeheader()
        escritor.writerows({k: gestiones._celda(fila.get(k)) for k in columnas} for fila in filas)


@rutas.post("/exportar")
def exportar_csv(conexion=Depends(base), cfg=Depends(configuracion),
                 quien: Identidad = Depends(requiere("erp.sincronizar"))):
    permitidos = _permiso(conexion, quien)
    filas = para_erp(conexion, permitidos=permitidos)
    aprobaciones = aprobaciones_para_erp(conexion, permitidos)
    seguimientos = seguimientos_para_erp(conexion, permitidos)
    carpeta = carpeta_local(cfg) / "exportaciones"
    carpeta.mkdir(parents=True, exist_ok=True)
    marca = f"{dt.datetime.now():%Y%m%d_%H%M%S}"
    _escribir(carpeta, f"erp_gestiones_{marca}.csv", [*COLUMNAS, *EXTRA], filas)
    _escribir(carpeta, f"erp_aprobaciones_{marca}.csv",
              ["propuesta_id", "codigo_cliente", "accion", "politica", "estado", "creado", "decidido_en", "resultado",
               "version_modelo"], aprobaciones)
    _escribir(carpeta, f"erp_seguimientos_{marca}.csv",
              ["seguimiento_id", "codigo_cliente", "fecha", "motivo", "hecho_en"], seguimientos)
    conexion.execute(
        "INSERT INTO erp_sincronizaciones (contexto, creado, usuario, sentido, recibidas, nuevas, repetidas, "
        "rechazadas, errores) VALUES (?,?,?,'salida',0,?,0,0,'[]')",
        (reloj.contexto(conexion), reloj.ahora(conexion), quien["nombre"], len(filas)))
    auth.registrar_evento(conexion, quien.usuario, "erp.exportacion", "csv", f"{len(filas)} gestiones")
    return {"archivo": f"{carpeta.parent.name}/{carpeta.name}/erp_gestiones_{marca}.csv", "filas": len(filas),
            "aprobaciones": len(aprobaciones), "seguimientos": len(seguimientos)}


@rutas.get("/estado")
def estado(conexion=Depends(base), quien: Identidad = Depends(requiere("erp.sincronizar"))):
    filas = db.filas(conexion, "SELECT * FROM erp_sincronizaciones WHERE contexto = ? ORDER BY id DESC LIMIT 20",
                     (reloj.contexto(conexion),))
    return {"conectado": False, "nota": "Integración preparada. No hay un ERP real conectado.",
            "sincronizaciones": [{**f, "errores": json.loads(f["errores"] or "[]")} for f in filas]}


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
