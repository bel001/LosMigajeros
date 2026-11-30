"""Todas las pruebas usan datos FICTICIOS generados en carpetas temporales."""
import copy
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient

import app
from app import reglas

# Las pruebas comprueban el comportamiento con la regla ORIGINAL del reto, aunque config.yaml ya tenga la regla
# anunciada. La regla vigente del equipo se prueba aparte (test_dia_del_cambio.py) con `config_del_equipo`.
_cargar_config = app.cargar_config


def config_del_equipo() -> dict:
    """config.yaml tal como está hoy."""
    return _cargar_config()


def _cargar_para_pruebas(archivo=None) -> dict:
    cfg = _cargar_config(archivo)
    return cfg if archivo else reglas.con_preset(cfg, app.RAIZ / "reglas" / "reto-original.yaml")


app.cargar_config = _cargar_para_pruebas

from app import cargar_config, db, demo, ruta_base
from app.agente import llm
from app.api import crear_app
from app.dependencias import Identidad
from app.importar import importar

CFG = cargar_config()
EJECUTIVO, EJECUTIVO2, EJECUTIVO_SUR = (f"ejecutivo{i}@demo.pulse" for i in (1, 2, 3))
SUPERVISOR, SUPERVISOR_SUR = "supervisor.norte@demo.pulse", "supervisor.sur@demo.pulse"
GERENCIA, ADMIN = "gerencia@demo.pulse", "admin@demo.pulse"


def entrar(cfg: dict, correo: str) -> TestClient:
    """Cliente con sesión real: cookie y token CSRF, como el navegador."""
    cliente = TestClient(crear_app(cfg))
    r = cliente.post("/api/entrar", json={"correo": correo, "clave": cfg["demo"]["clave"]})
    assert r.status_code == 200, r.text
    cliente.headers["X-CSRF"] = r.json()["csrf"]
    return cliente


BASE_REAL = ruta_base(CFG).resolve()
_conectar = db.conectar


@pytest.fixture(autouse=True)
def _la_base_real_no_se_abre(monkeypatch):
    """Ninguna prueba puede leer ni escribir la base del equipo (puede tener datos reales)."""

    def conectar(ruta):
        assert Path(ruta).resolve() != BASE_REAL, "una prueba intentó abrir la base real: usa la fixture cfg"
        return _conectar(ruta)

    monkeypatch.setattr(db, "conectar", conectar)


@pytest.fixture(autouse=True)
def _entorno_aislado(monkeypatch, tmp_path):
    """Sin variables del equipo y sin leer el .env real (podría tener una clave de verdad)."""
    for clave in ("PULSE_BASE", "PULSE_ERP_TOKEN", *(f"PULSE_LLM_{c}" for c in
                                                     ("PROVEEDOR", "MODELO", "URL", "CLAVE", "ESPERA"))):
        monkeypatch.delenv(clave, raising=False)
    monkeypatch.setattr(llm, "RAIZ", tmp_path)


@pytest.fixture
def sin_restricciones(monkeypatch):
    """Para probar el comportamiento de las funciones sin repetir en cada prueba el reparto por equipos.

    Los permisos reales se prueban en test_seguridad.py, que NO usa esta fixture.
    """
    monkeypatch.setattr(Identidad, "exigir", lambda self, accion: None)
    monkeypatch.setattr(Identidad, "puede", lambda self, accion: True)
    monkeypatch.setattr(Identidad, "contratos", lambda self, accion: None)


@pytest.fixture(scope="session")
def carpeta_demo(tmp_path_factory):
    carpeta = tmp_path_factory.mktemp("origen") / "demo"
    return demo.generar(carpeta, cargar_config())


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


@pytest.fixture
def cliente(cargada, sin_restricciones):
    return entrar(cargada, SUPERVISOR)
