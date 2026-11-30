"""La regla activa: `config.yaml → reglas` (única fuente, la misma que usa la app) más los ajustes de `modelo`."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app import dominio
from app import reglas as reglas_app


@dataclass(frozen=True)
class Regla:
    cfg: dict
    corte: pd.Timestamp                # fecha_corte del CSV
    limite_informacion: pd.Timestamp   # el día siguiente a las 00:00: el corte incluye todo ese día
    horizonte: int
    umbral: int
    fraccion: float
    cortes_validacion: int
    top_preventivos: int
    base: float
    factor: float

    @property
    def id(self) -> str:
        return self.cfg["reglas"]["id"]

    @property
    def tecnico(self) -> dict:
        return self.cfg["modelo"]

    @property
    def porcentaje_alertas(self) -> str:
        return f"{100 * self.fraccion:g}"

    def k(self, contratos: int) -> int:
        """Número de alertas oficiales para un ranking de `contratos` filas."""
        return reglas_app.alertas(contratos, self.cfg)

    def ajustar(self, p):
        return self.base + self.factor * np.asarray(p, float)

    def nivel(self, p: float) -> str:
        return dominio.nivel(p, self.cfg["niveles"])


def leer(cfg: dict) -> Regla:
    r = reglas_app.validar(cfg)
    corte = pd.Timestamp(r["fecha_corte"])
    base, factor = r["transformacion"]
    return Regla(cfg=cfg, corte=corte, limite_informacion=corte + pd.Timedelta(days=1), horizonte=r["horizonte_dias"],
                 umbral=r["umbral_evento_dias"], fraccion=r["fraccion_alertas"],
                 cortes_validacion=r["cortes_validacion"], top_preventivos=r["top_preventivos"], base=base,
                 factor=factor)
