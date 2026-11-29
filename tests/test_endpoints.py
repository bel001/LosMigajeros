import pytest
from fastapi.testclient import TestClient

from app.api import crear_app


@pytest.fixture
def cliente(cargada):
    return TestClient(crear_app(cargada))


def test_sin_datos_hay_un_mensaje_claro(cfg):
    r = TestClient(crear_app(cfg)).get("/api/estado")
    assert r.status_code == 503 and "importar" in r.json()["detail"]


def test_estado_y_cabeceras(cliente):
    r = cliente.get("/api/estado")
    assert r.json()["origen"] == "demo"
    assert r.headers["cache-control"] == "no-store"
    assert "default-src 'self'" in r.headers["content-security-policy"]


def test_rechaza_hosts_ajenos_y_escrituras_de_otras_paginas(cliente):
    assert cliente.get("/api/estado", headers={"host": "ejemplo.invalid"}).status_code == 400
    assert cliente.post("/api/x", content="a=1", headers={"content-type": "text/plain"}).status_code == 403
    assert cliente.post("/api/x", json={}, headers={"origin": "https://ejemplo.invalid"}).status_code == 403


def test_bandeja_tiene_dos_pestanas_sin_porcentajes(cliente):
    atrasados = cliente.get("/api/bandeja?pestana=atrasados").json()
    sorpresas = cliente.get("/api/bandeja?pestana=sorpresas").json()
    # 100 alertas (68 atrasadas y 32 al día) + 8 sorpresas que no estaban entre las alertas.
    assert atrasados["conteos"] == {"atrasados": 68, "sorpresas": 40}
    assert atrasados["total"] == 68 and sorpresas["total"] == 40
    texto = cliente.get("/api/bandeja").text + cliente.get("/api/bandeja?pestana=sorpresas").text
    assert "%" not in texto and "riesgo" not in atrasados["casos"][0]
    ids = [c["id"] for c in atrasados["casos"] + sorpresas["casos"]]
    assert len(ids) == len(set(ids))


def test_bandeja_filtra_y_ordena(cliente):
    orden = ["Muy alto", "Alto", "Medio", "Bajo"]
    casos = cliente.get("/api/bandeja").json()["casos"]
    posiciones = [orden.index(c["nivel"]) for c in casos]
    assert posiciones == sorted(posiciones)
    altos = cliente.get("/api/bandeja", params={"nivel": "Alto"}).json()["casos"]
    assert altos and {c["nivel"] for c in altos} == {"Alto"}
    assert cliente.get("/api/bandeja?orden=perdida").status_code == 200
    assert cliente.get("/api/bandeja?nivel=Altisimo").status_code == 422
