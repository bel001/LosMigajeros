"""Excel opcional de Millennium, hoja "Cuotas y pagos".

De la columna Comentario solo se guarda si dice exactamente «Refinanciada» (sí/no); el texto nunca se almacena.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from openpyxl import load_workbook

from app.dominio import normalizar
from app.esquema import ErrorDeDatos, citar, fecha_iso, vacio

HOJA = "cuotas y pagos"
# nombre interno: inicio del encabezado normalizado (sin tildes ni símbolos)
COLUMNAS = {
    "cliente": "codigo de cliente", "unidad": "codigo de unidad", "n_cuota": "n de cuota",
    "fecha_esperada": "fecha esperada de pago", "n_pagos": "n de pagos",
    "fecha_primer_pago": "fecha del primer pago", "fecha_completada": "fecha en que se completo",
    "dias_primer_pago": "dias hasta el primer pago", "dias_atraso": "dias de atraso",
}
# Formas posibles de construir id_contrato a partir de (cliente, unidad).
CLAVES = {
    "cliente": lambda c, u: c, "unidad": lambda c, u: u,
    "cliente-unidad": lambda c, u: f"{c}-{u}", "cliente_unidad": lambda c, u: f"{c}_{u}",
    "cliente|unidad": lambda c, u: f"{c}|{u}", "unidad-cliente": lambda c, u: f"{u}-{c}",
    "unidad_cliente": lambda c, u: f"{u}_{c}",
}


def _encabezado(valor) -> str:
    return " ".join(re.sub(r"[°º.#]", " ", normalizar(valor or "")).split())


def _fecha(valor) -> str | None:
    """Fecha ISO, o None si la celda trae un texto como 'Sin pagos al 1 nov'."""
    if isinstance(valor, (dt.datetime, dt.date)):
        return valor.strftime("%Y-%m-%d")
    if vacio(valor):
        return None
    try:
        return fecha_iso(str(valor))
    except ValueError:
        return None


def _entero(valor) -> int | None:
    try:
        return None if vacio(valor) else int(float(str(valor).replace(",", ".")))
    except (ValueError, OverflowError):
        return None


def _codigo(valor) -> str:
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return "" if vacio(valor) else str(valor).strip()


def buscar_excel(carpeta: Path) -> Path | None:
    """El Excel de cuotas y pagos de una carpeta. Con más de uno no se elige ninguno: hay que indicarlo."""
    candidatos = sorted(p for p in carpeta.glob("*.xlsx")
                        if "cuotas" in p.name.lower() and "pagos" in p.name.lower() and not p.name.startswith("~$"))
    if len(candidatos) > 1:
        nombres = ", ".join(p.name for p in candidatos)
        raise ErrorDeDatos(f"Hay varios Excel de cuotas y pagos en {carpeta.name}/: {nombres}. Indica cuál con "
                           "--excel o deja solo uno.")
    return candidatos[0] if candidatos else None


def leer_excel(ruta: Path, con_comentario: bool = False) -> list[dict]:
    """`con_comentario`: devuelve además el texto del comentario, solo para evaluar un filtro en memoria."""
    try:
        libro = load_workbook(ruta, read_only=True, data_only=True)
    except Exception as error:  # openpyxl lanza varios tipos según el daño del archivo
        raise ErrorDeDatos(f"{ruta.name}: no se pudo abrir como Excel .xlsx ({type(error).__name__}).") from error
    try:
        hoja = next((libro[n] for n in libro.sheetnames if normalizar(n) == HOJA), None)
        if hoja is None:
            raise ErrorDeDatos(f"{ruta.name}: no tiene la hoja 'Cuotas y pagos'. Hojas: {citar(libro.sheetnames)}")
        filas = hoja.iter_rows(values_only=True)
        posicion = None
        for _, fila in zip(range(10), filas):
            titulos = [_encabezado(c) for c in fila]
            if any(t.startswith(COLUMNAS["cliente"]) for t in titulos):
                posicion = {
                    interno: next((i for i, t in enumerate(titulos) if t.startswith(inicio)), None)
                    for interno, inicio in COLUMNAS.items()
                }
                break
        if posicion is None:
            raise ErrorDeDatos(f"{ruta.name}: no se encontró la fila de encabezados con 'Código de cliente'.")
        comentario = next((i for i, t in enumerate(titulos) if t.startswith("comentario")), None)
        faltan = [COLUMNAS[k] for k, v in posicion.items() if v is None]
        if faltan:
            raise ErrorDeDatos(f"{ruta.name}: faltan columnas que empiecen con {faltan}.")

        salida = []
        for fila in filas:
            celda = lambda k: fila[posicion[k]] if posicion[k] < len(fila) else None
            cliente, unidad, n_cuota = _codigo(celda("cliente")), _codigo(celda("unidad")), _entero(celda("n_cuota"))
            if not cliente or n_cuota is None:
                continue
            textos = " ".join(str(celda(k)) for k in ("fecha_primer_pago", "fecha_completada", "dias_atraso"))
            texto = fila[comentario] if comentario is not None and comentario < len(fila) else None
            salida.append(
                {
                    **({"comentario": None if texto is None else str(texto)} if con_comentario else {}),
                    "cliente": cliente, "unidad": unidad, "n_cuota": n_cuota,
                    "fecha_esperada": _fecha(celda("fecha_esperada")), "n_pagos": _entero(celda("n_pagos")),
                    "fecha_primer_pago": _fecha(celda("fecha_primer_pago")),
                    "fecha_completada": _fecha(celda("fecha_completada")),
                    "dias_primer_pago": _entero(celda("dias_primer_pago")),
                    "dias_atraso": _entero(celda("dias_atraso")),
                    "sin_pagos": int("sin pago" in normalizar(textos)),
                    "refinanciada": None if comentario is None else int(
                        comentario < len(fila) and normalizar(fila[comentario] or "") == "refinanciada"),
                }
            )
        return salida
    finally:
        libro.close()


def unir_con_contratos(filas: list[dict], ids: set[str]) -> tuple[str | None, list[dict]]:
    """Elige la forma de clave que más contratos reconoce y asigna id_contrato a cada fila."""
    puntajes = {
        nombre: len({clave(f["cliente"], f["unidad"]) for f in filas} & ids) for nombre, clave in CLAVES.items()
    }
    mejor = max(puntajes, key=puntajes.get)
    if puntajes[mejor] == 0:
        return None, []
    unidas = []
    for f in filas:
        identificador = CLAVES[mejor](f["cliente"], f["unidad"])
        if identificador in ids:
            unidas.append({**f, "id_contrato": identificador})
    return mejor, unidas
