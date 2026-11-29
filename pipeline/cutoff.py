"""CORTE TEMPORAL CENTRAL. Toda feature recibe sus datos de aquí y de ningún otro lado.

Regla: para un contrato y un corte, solo es visible la información ESTRICTAMENTE ANTERIOR a

    limite = min(fecha_corte, fecha_vencimiento de la cuota que se quiere anticipar)

Las fechas son días completos: un registro del día D es visible solo si D < limite.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from pipeline.cleaning import DatosLimpios

COLUMNAS_TIEMPO = {"diario": "fecha", "zonas": "fecha", "estados": "fecha_medicion"}


def generar_cortes(estados: pd.DataFrame, cfg: dict) -> list[pd.Timestamp]:
    """Un corte semanal (día configurable). El último es el corte "actual", aún sin resultado."""
    dia = cfg["cortes"]["dia_semana"]
    primero = estados["fecha_medicion"].min() + pd.Timedelta(days=1)
    ultimo = estados["fecha_medicion"].max() + pd.Timedelta(days=1)
    primero += pd.Timedelta(days=(dia - primero.day_of_week) % 7)
    ultimo += pd.Timedelta(days=(dia - ultimo.day_of_week) % 7)
    return list(pd.date_range(primero, ultimo, freq="7D"))


def calcular_limites(estados: pd.DataFrame, contratos_id: pd.Series, fecha_corte: pd.Timestamp) -> pd.Series:
    """Límite de información por contrato: min(corte, vencimiento de la próxima cuota medida).

    La próxima cuota es la de la primera medición en o después del corte. De ella solo se
    mira la fecha de vencimiento (calendario conocido de antemano), nunca su resultado.
    Si no existe esa medición o no hay columna de vencimiento, el límite es el corte.
    """
    fecha_corte = pd.Timestamp(fecha_corte).normalize()
    proximas = (
        estados.loc[estados["fecha_medicion"] >= fecha_corte, ["contrato_id", "fecha_medicion", "fecha_vencimiento"]]
        .sort_values("fecha_medicion")
        .drop_duplicates("contrato_id")
        .set_index("contrato_id")["fecha_vencimiento"]
    )
    vencimientos = proximas.reindex(contratos_id.astype(str).values)
    limites = vencimientos.where(vencimientos < fecha_corte, fecha_corte).fillna(fecha_corte)
    limites.index.name = "contrato_id"
    return limites.rename("limite")


def cortar(tabla: pd.DataFrame, columna_tiempo: str, limites: pd.Series) -> pd.DataFrame:
    """Devuelve solo las filas de cada contrato con tiempo estrictamente anterior a su límite."""
    limite_fila = tabla["contrato_id"].map(limites)
    return tabla.loc[tabla[columna_tiempo] < limite_fila].copy()


@dataclass(frozen=True)
class DatosCortados:
    """Única entrada permitida para las features. Se autoverifica al construirse."""

    limites: pd.Series          # índice contrato_id -> limite
    contratos: pd.DataFrame
    estados: pd.DataFrame
    diario: pd.DataFrame
    zonas: pd.DataFrame
    inicio_gps: pd.Timestamp    # primer día con datos GPS visibles (para contar días esperados)

    def __post_init__(self):
        for nombre, columna in COLUMNAS_TIEMPO.items():
            tabla = getattr(self, nombre)
            if tabla.empty:
                continue
            limite_fila = tabla["contrato_id"].map(self.limites)
            if limite_fila.isna().any() or (tabla[columna] >= limite_fila).any():
                raise AssertionError(f"FUGA TEMPORAL: '{nombre}' contiene filas en o después del límite de corte")
        if (self.contratos["fecha_inicio"] >= self.contratos["contrato_id"].map(self.limites)).any():
            raise AssertionError("FUGA TEMPORAL: hay contratos que aún no habían iniciado al corte")


def exigir_corte(datos) -> None:
    if not isinstance(datos, DatosCortados):
        raise TypeError("Las features solo aceptan DatosCortados (usa cutoff.vista_al_corte)")


def vista_al_corte(datos: DatosLimpios, contratos_id, fecha_corte: pd.Timestamp) -> DatosCortados:
    """Construye la vista de los datos disponible para esos contratos en esa fecha de corte."""
    ids = pd.Series(list(contratos_id), dtype=str)
    limites = calcular_limites(datos.estados, ids, fecha_corte)
    contratos = datos.contratos[datos.contratos["contrato_id"].isin(limites.index)]
    contratos = contratos[contratos["fecha_inicio"] < contratos["contrato_id"].map(limites)]
    limites = limites.loc[contratos["contrato_id"].values]
    propios = lambda t: t[t["contrato_id"].isin(limites.index)]
    diario = cortar(propios(datos.diario), "fecha", limites)
    # Primer día observado en TODA la base antes del corte (no depende del futuro).
    anteriores = datos.diario.loc[
        (datos.diario["fecha"] < pd.Timestamp(fecha_corte)) & ~datos.diario["sin_senal"], "fecha"
    ]
    return DatosCortados(
        limites=limites,
        contratos=contratos.reset_index(drop=True),
        estados=cortar(propios(datos.estados), "fecha_medicion", limites),
        diario=diario,
        zonas=cortar(propios(datos.zonas), "fecha", limites),
        inicio_gps=anteriores.min() if len(anteriores) else pd.Timestamp(fecha_corte),
    )
