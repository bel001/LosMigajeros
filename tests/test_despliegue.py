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


def test_el_limite_por_minuto_responde_429_solo_en_la_api(cfg):
    cfg = copy.deepcopy(cfg)
    cfg["servidor"]["limite_por_minuto"] = 3
    cliente = TestClient(crear_app(cfg))
    assert all(cliente.get("/manifest.json").status_code == 200 for _ in range(10))  # la interfaz no cuenta
    codigos = [cliente.get("/api/sesion").status_code for _ in range(5)]
    assert 429 not in codigos[:3] and codigos[3:] == [429, 429]


def test_detras_del_proxy_cada_visitante_tiene_su_propio_limite(cfg):
    cfg = copy.deepcopy(cfg)
    cfg["servidor"].update(limite_por_minuto=2, detras_de_proxy=True)
    cliente = TestClient(crear_app(cfg))
    a = [cliente.get("/api/sesion", headers={"x-forwarded-for": "1.1.1.1"}).status_code for _ in range(3)]
    b = cliente.get("/api/sesion", headers={"x-forwarded-for": "2.2.2.2"}).status_code
    assert a[2] == 429 and b != 429


def test_sin_limite_configurado_no_se_bloquea():
    cliente = TestClient(crear_app(copy.deepcopy(CFG)))
    assert all(cliente.get("/manifest.json").status_code == 200 for _ in range(10))
