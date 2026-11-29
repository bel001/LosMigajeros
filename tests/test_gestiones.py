import csv
import datetime as dt

import pytest
from fastapi.testclient import TestClient

from app import ruta_base
from app.api import crear_app
from app.gestiones import estado_de_gestion, estados_de_promesas

HOY = dt.date.today()


@pytest.fixture
def cliente(cargada):
    return TestClient(crear_app(cargada))


def _g(i, resultado, dia, promesa=None, corte="2026-11-23"):
    return {"id": i, "resultado": resultado, "creado": f"{dia}T10:00:00", "promesa_fecha": promesa, "fecha_corte": corte}


@pytest.mark.parametrize("gestiones, hoy, esperado", [
    ([_g(1, "promesa", "2026-11-23", "2026-11-25")], "2026-11-25", {1: "vigente"}),
    ([_g(1, "promesa", "2026-11-23", "2026-11-25")], "2026-11-26", {1: "vigente"}),   # día de gracia
    ([_g(1, "promesa", "2026-11-23", "2026-11-25")], "2026-11-27", {1: "vencida"}),
    ([_g(1, "promesa", "2026-11-23", "2026-11-25"), _g(2, "pago", "2026-11-25")], "2026-11-30", {1: "cumplida"}),
    ([_g(1, "promesa", "2026-11-23", "2026-11-25"), _g(2, "pago", "2026-11-29")], "2026-11-30", {1: "vencida"}),
    ([_g(1, "promesa", "2026-11-23", "2026-11-25"), _g(2, "promesa", "2026-11-24", "2026-12-02")],
     "2026-11-28", {1: "reemplazada", 2: "vigente"}),
])
def test_estado_de_las_promesas(gestiones, hoy, esperado):
    assert estados_de_promesas(gestiones, dt.date.fromisoformat(hoy), 1) == esperado


def test_estado_de_gestion():
    vencida = [_g(1, "promesa", "2026-11-23", "2026-11-24")]
    dia = dt.date(2026, 11, 30)
    assert estado_de_gestion([], "2026-11-23", dia, 1) == "pendiente"
    assert estado_de_gestion(vencida, "2026-11-23", dia, 1) == "promesa_vencida"
    assert estado_de_gestion([*vencida, _g(2, "pago", "2026-11-29")], "2026-11-23", dia, 1) == "gestionado"
    assert estado_de_gestion([_g(1, "contactado", "2026-11-16", corte="2026-11-16")], "2026-11-23", dia, 1) == "pendiente"


def _pendiente(cliente):
    return cliente.get("/api/bandeja", params={"estado": "pendiente"}).json()["casos"][0]


def test_registrar_y_ver_en_la_bandeja(cliente):
    caso = _pendiente(cliente)
    manana = (HOY + dt.timedelta(days=1)).isoformat()
    r = cliente.post(f"/api/clientes/{caso['ref']}/gestiones",
                     json={"canal": "llamada", "resultado": "promesa", "promesa_fecha": manana, "monto": 100})
    assert r.status_code == 201 and r.json()["gestiones"][0]["estado_promesa"] == "vigente"
    gestionados = cliente.get("/api/bandeja", params={"estado": "gestionado"}).json()["casos"]
    assert caso["ref"] in [c["ref"] for c in gestionados]


@pytest.mark.parametrize("cuerpo", [
    {"canal": "paloma", "resultado": "contactado"},
    {"canal": "llamada", "resultado": "promesa"},
    {"canal": "llamada", "resultado": "promesa", "promesa_fecha": "2000-01-01", "monto": 50},
    {"canal": "llamada", "resultado": "pago", "monto": -5},
    {"canal": "llamada", "resultado": "contactado", "nota": "su número es 987 654 321"},
])
def test_rechaza_gestiones_invalidas(cuerpo, cliente):
    ref = _pendiente(cliente)["ref"]
    assert cliente.post(f"/api/clientes/{ref}/gestiones", json=cuerpo).status_code == 422


def test_exporta_a_la_carpeta_local_sin_formulas(cliente, cargada):
    ref = _pendiente(cliente)["ref"]
    cliente.post(f"/api/clientes/{ref}/gestiones",
                 json={"canal": "visita", "resultado": "contactado", "nota": "=1+1"})
    r = cliente.post("/api/gestiones/exportar", json={}).json()
    archivos = list((ruta_base(cargada).parent / "exportaciones").glob("*.csv"))
    assert len(archivos) == 1 and r["archivo"].endswith(archivos[0].name)
    with open(archivos[0], encoding="utf-8-sig", newline="") as f:
        filas = list(csv.DictReader(f))
    assert len(filas) == r["filas"] and "'=1+1" in [f["nota"] for f in filas]
