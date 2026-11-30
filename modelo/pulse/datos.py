"""Lee y valida el Excel de cobranzas (hoja «Cuotas y pagos»): una fila por cuota semanal.

Ningún mensaje de error cita códigos ni valores del archivo.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from app import excel
from app.esquema import ErrorDeDatos

HOJA = "Cuotas y pagos"
COLUMNAS = ["cli", "unidad", "n_cuota", "vence", "n_pagos", "f_primer", "f_completa", "dias_primer", "atraso", "coment"]


def _exigir(condicion, problema: str) -> None:
    if not condicion:
        raise ErrorDeDatos(f"Excel de cuotas y pagos: {problema}.")


def leer_excel(ruta: Path) -> pd.DataFrame:
    ruta = Path(ruta)
    _exigir(ruta.is_file(), f"no existe el archivo {ruta.name}")
    try:
        df = pd.read_excel(ruta, sheet_name=HOJA)
    except ValueError as error:
        raise ErrorDeDatos(f"Excel de cuotas y pagos: no se pudo leer la hoja «{HOJA}».") from error
    # Las columnas se leen por posición; se comprueba que estén las oficiales y en su orden. Se admite además una
    # columna «Monto» al final (solo la usa la ponderación por monto).
    esperadas = [*excel.COLUMNAS.values(), "comentario"]
    titulos = [excel._encabezado(c) for c in df.columns]
    con_monto = len(titulos) == len(esperadas) + 1 and titulos[-1].startswith("monto")
    _exigir(len(titulos) == len(esperadas) + con_monto and all(t.startswith(e) for t, e in zip(titulos, esperadas)),
            f"se esperaban {len(esperadas)} columnas, en este orden: {', '.join(esperadas)}")
    df.columns = COLUMNAS + (["monto"] if con_monto else [])
    if con_monto:
        df["monto"] = pd.to_numeric(df.monto, errors="coerce").astype(float)
    for c in ("vence", "f_primer", "f_completa"):
        df[c] = pd.to_datetime(df[c], dayfirst=True, errors="coerce")   # «Sin pagos…» → NaT
    for c in ("n_cuota", "n_pagos", "dias_primer", "atraso"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    for c in ("cli", "unidad"):
        _exigir(df[c].notna().all(), "hay filas sin identificador")
        df[c] = df[c].astype(str).str.strip()
        _exigir(df[c].ne("").all(), "hay identificadores vacíos")
    _exigir(df.vence.notna().all() and df.n_cuota.notna().all() and df.n_pagos.notna().all(),
            "hay cuotas sin fecha, número o número de pagos")
    _exigir(not df.duplicated(["cli", "n_cuota"]).any(), "hay cuotas duplicadas")
    _exigir((df.n_cuota >= 1).all() and (df.n_pagos >= 0).all(), "hay números de cuota o de pagos no válidos")
    _exigir(df.groupby("cli").unidad.nunique().max() == 1, "hay contratos con más de una unidad: revisar asignaciones")
    _exigir(df.groupby("unidad").cli.nunique().max() == 1, "hay unidades compartidas: revisar asignaciones históricas")
    df["coment"] = df.coment.astype(object)
    return df.sort_values(["cli", "vence"]).reset_index(drop=True)
