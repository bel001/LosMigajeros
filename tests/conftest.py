"""Todas las pruebas usan datos FICTICIOS generados en carpetas temporales."""
import copy
import datetime as dt
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from app import cargar_config, demo
from app.importar import importar

HOY = dt.date(2026, 11, 25)  # miércoles; el corte ficticio es el lunes 23


@pytest.fixture(autouse=True)
def _sin_variable_de_entorno(monkeypatch):
    monkeypatch.delenv("PULSE_BASE", raising=False)


@pytest.fixture(scope="session")
def carpeta_demo(tmp_path_factory):
    carpeta = tmp_path_factory.mktemp("origen") / "demo"
    return demo.generar(carpeta, cargar_config(), hoy=HOY)


@pytest.fixture
def cfg(tmp_path):
    c = copy.deepcopy(cargar_config())
    c["datos"]["base"] = str(tmp_path / "datos_locales" / "pulse.db")
    c["datos"]["negocio"] = str(tmp_path / "sin_negocio.yaml")  # las pruebas no dependen del archivo local
    return c


@pytest.fixture
def copia(carpeta_demo, tmp_path):
    """Copia editable de los archivos ficticios."""
    destino = tmp_path / "archivos"
    shutil.copytree(carpeta_demo, destino)
    return destino


@pytest.fixture(scope="session")
def base_demo(carpeta_demo, tmp_path_factory):
    """Se importa una sola vez; cada prueba trabaja sobre su propia copia."""
    c = copy.deepcopy(cargar_config())
    c["datos"]["base"] = str(tmp_path_factory.mktemp("base") / "pulse.db")
    importar(c, carpeta_demo)
    return Path(c["datos"]["base"])


@pytest.fixture
def cargada(cfg, base_demo):
    destino = Path(cfg["datos"]["base"])
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(base_demo, destino)
    return cfg
