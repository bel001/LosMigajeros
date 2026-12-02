"""Demostración pública: solo datos ficticios, dominio declarado, HTTPS y límite de peticiones."""
import copy

import pytest
from fastapi.testclient import TestClient

from app.__main__ import configurar_demo_publica, exigir_base_ficticia
from app.api import crear_app
from tests.conftest import CFG


def test_la_demo_publica_exige_dominio_y_activa_https_y_limite():
    with pytest.raises(SystemExit):
        configurar_demo_publica(copy.deepcopy(CFG), {})
    cfg = configurar_demo_publica(copy.deepcopy(CFG), {"RENDER_EXTERNAL_HOSTNAME": "pulseia.onrender.com",
                                                       "PULSE_LIMITE_POR_MINUTO": "30"})
    assert cfg["servidor"]["https"] is True
    assert "pulseia.onrender.com" in cfg["servidor"]["hosts_permitidos"]
    assert cfg["servidor"]["limite_por_minuto"] == 30


def test_la_demo_publica_no_arranca_sin_base_ficticia(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSE_BASE", str(tmp_path / "no_existe.db"))
    with pytest.raises(SystemExit):
        exigir_base_ficticia(copy.deepcopy(CFG))


def test_el_limite_por_minuto_responde_429():
    cfg = copy.deepcopy(CFG)
    cfg["servidor"]["limite_por_minuto"] = 3
    cliente = TestClient(crear_app(cfg))
    codigos = [cliente.get("/manifest.json").status_code for _ in range(5)]
    assert codigos[:3] == [200, 200, 200] and codigos[3:] == [429, 429]


def test_sin_limite_configurado_no_se_bloquea():
    cliente = TestClient(crear_app(copy.deepcopy(CFG)))
    assert all(cliente.get("/manifest.json").status_code == 200 for _ in range(10))
