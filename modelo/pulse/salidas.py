"""Archivos de salida: los mismos del cuaderno más `entrega.csv`, que llena la plantilla oficial sin alterar su formato.

La probabilidad se escribe con toda su precisión (como la entrega del cuaderno sin plantilla); no se redondea.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
from pathlib import Path

import pandas as pd

from app import entrega as formato
from app.esquema import ErrorDeDatos

ID = "codigo_cliente"
COLUMNAS = formato.COLUMNAS
FECHAS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d %H:%M:%S")
DEMO = ".ficticio"


def _fecha(texto: str) -> dt.date | None:
    for patron in FECHAS:
        try:
            return dt.datetime.strptime(texto.strip(), patron).date()
        except ValueError:
            continue
    return None


def entrega(prediccion: pd.Series, regla, plantilla: Path | None) -> tuple[bytes, pd.Series]:
    """(contenido de entrega.csv, probabilidad por contrato en el orden del archivo). `prediccion` por código."""
    if plantilla is None:
        tabla = prediccion.rename("probabilidad").rename_axis(ID).reset_index()
        tabla.insert(1, "fecha_corte", regla.corte.date().isoformat())
        return tabla.to_csv(index=False, lineterminator="\n").encode("utf-8"), tabla.set_index(ID).probabilidad
    contenido = formato.leer_plantilla(Path(plantilla))
    texto = contenido.decode("utf-8-sig", errors="replace")
    separador = max(";,\t|", key=texto.split("\n", 1)[0].count)
    filas = [f for f in csv.reader(io.StringIO(texto), delimiter=separador) if any(c.strip() for c in f)]
    encabezado = [c.strip().lower() for c in filas[0]] if filas else []
    if sorted(encabezado) != sorted(COLUMNAS):
        raise ErrorDeDatos(f"La plantilla debe tener las columnas {', '.join(COLUMNAS)}.")
    posicion = {c: encabezado.index(c) for c in COLUMNAS}
    codigos = [f[posicion[ID]].strip() for f in filas[1:]]
    fechas = {_fecha(f[posicion["fecha_corte"]]) for f in filas[1:]}
    if fechas != {regla.corte.date()}:
        raise ErrorDeDatos(f"La plantilla no usa la fecha de corte de la regla ({regla.corte.date()}) en todas sus filas.")
    elegibles = set(prediccion.index)
    repetidos = len(codigos) - len(set(codigos))
    faltan, sobran = len(elegibles - set(codigos)), len(set(codigos) - elegibles)
    if repetidos or faltan or sobran:
        raise ErrorDeDatos(f"La plantilla no coincide con los contratos elegibles de la regla: {len(codigos)} filas, "
                           f"{len(elegibles)} elegibles; faltan {faltan}, sobran {sobran}, repetidas {repetidos}. Si la "
                           "regla cambió quiénes entran, usa la plantilla nueva o --sin-plantilla.")
    textos = {c: repr(float(prediccion[c])) for c in codigos}
    salida, revision = formato.llenar(contenido, textos)
    if not (revision["codigos_coinciden"] and revision["celdas_vacias"] == 0):
        raise ErrorDeDatos("No se pudo llenar la plantilla sin alterar su formato.")
    return salida, prediccion.reindex(codigos)


def escribir_csv(tabla: pd.DataFrame, destino: Path, indice: bool = False) -> None:
    tabla.to_csv(destino, index=indice, lineterminator="\n")


def copiar_datos_ficticios(carpeta: Path, excel: Path, gps: pd.DataFrame) -> None:
    """Con datos ficticios la salida es autocontenida para la importación (y queda rotulada como ficticia)."""
    (carpeta / DEMO).write_text("Salidas del modelo sobre datos ficticios. No son reales.\n", encoding="utf-8")
    (carpeta / "demo_cuotas_pagos.xlsx").write_bytes(Path(excel).read_bytes())
    if not gps.empty:
        escribir_csv(gps[["unidad", "semana", "km", "horas", "puntos"]].assign(
            semana=gps.semana.dt.strftime("%Y-%m-%d")), carpeta / "gps_semanal_resumen.csv")


def escribir_auditoria(carpeta: Path, regla, origen: str, con_plantilla: bool, pruebas: dict, modelo: str,
                       recall: float) -> None:
    estado = {"version": regla.cfg["reglas"]["version_modelo"], "gps_origen": origen,
              "plantilla_verificada": con_plantilla, "pruebas": {k: bool(v) for k, v in pruebas.items()},
              "cambio_regla": "verificar anuncio oficial antes de enviar", "estado": "CANDIDATA_NO_CERTIFICADA",
              "horas_excluidas_por_cache": origen == "cache_legacy_no_certificada", "modelo": modelo,
              "recall_consolidado": float(recall), "regla": regla.id}
    (carpeta / "auditoria_final.json").write_text(json.dumps(estado, ensure_ascii=False, indent=2), encoding="utf-8")
