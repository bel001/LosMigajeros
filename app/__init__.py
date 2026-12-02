"""PULSE AI: producto de cobranzas preventivas sobre los resultados del modelo."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
FRONTEND = RAIZ / "frontend"


def cargar_config(archivo: str | Path | None = None) -> dict:
    camino = Path(archivo) if archivo else RAIZ / "config.yaml"
    with open(camino, encoding="utf-8") as f:
        return yaml.safe_load(f)


def ruta_base(cfg: dict) -> Path:
    """Ruta de la base SQLite. La variable PULSE_BASE permite usar otra (pruebas)."""
    camino = Path(os.environ.get("PULSE_BASE") or cfg["datos"]["base"])
    return camino if camino.is_absolute() else RAIZ / camino


def carpeta_local(cfg: dict) -> Path:
    """Carpeta de datos confidenciales (excluida de git)."""
    return ruta_base(cfg).parent
