import pytest
from fastapi.testclient import TestClient

from app import cargar_config
from app.api import crear_app
from app.panel import calcular_retorno, roles_de_modelos


@pytest.fixture
def cliente(cargada):
    return TestClient(crear_app(cargada))


def test_sin_cuota_configurada_no_hay_soles(cliente):
    assert cliente.get("/api/ajustes").json()["cuota_semanal_promedio"] is None
    assert all(c["importe_mora"] is None for c in cliente.get("/api/bandeja").json()["casos"])
    assert cliente.get("/api/panel").json()["indicadores"]["importe_esperado"] is None
    r = cliente.get("/api/calculadora").json()
    assert r["protegido"] is None and "cuota semanal promedio" in r["faltan"]
    cliente.put("/api/ajustes", json={"costo_por_gestion": 5})
    sin_cuota = cliente.get("/api/calculadora").json()
    assert sin_cuota["costo"] is None and sin_cuota["neto"] is None


def test_con_cuota_aparece_el_importe_calculado_cuota_por_cuota(cliente):
    assert cliente.put("/api/ajustes", json={"cuota_semanal_promedio": 100}).status_code == 200
    casos = cliente.get("/api/bandeja?orden=importe").json()["casos"]
    importes = [c["importe_mora"] for c in casos]
    assert importes == sorted(importes, reverse=True) and importes[0] > 0
    f = cliente.get(f"/api/clientes/{casos[0]['ref']}").json()
    detalle = f["importe"]
    assert detalle["esperado"] == importes[0] and detalle["programado"] == 100 * len(detalle["cuotas"]) == 200
    assert detalle["esperado"] == pytest.approx(sum(q["monto_esperado"] for q in detalle["cuotas"]), abs=0.02)
    assert "No es una pérdida definitiva" in detalle["nota"]
    ind = cliente.get("/api/panel").json()["indicadores"]
    assert 0 < ind["importe_esperado"] <= ind["importe_programado"]
    cliente.put("/api/ajustes", json={"cuota_semanal_promedio": None})
    assert cliente.get("/api/bandeja").json()["con_montos"] is False


@pytest.mark.parametrize("cuerpo", [
    {"cuota_semanal_promedio": -1}, {"tasa_recuperacion_gestion": 2}, {"gestores": 0}, {"otro": 1},
])
def test_ajustes_invalidos(cuerpo, cliente):
    assert cliente.put("/api/ajustes", json=cuerpo).status_code == 422


def test_calculadora():
    casos = [{"cuotas": [{"p": p}, {"p": 0.0}]} for p in (0.9, 0.5, 0.1)]
    valores = {"gestores": 1, "llamadas_por_dia": 2, "dias_por_semana": 1, "cuota_semanal_promedio": 100,
               "tasa_recuperacion_gestion": 0.5, "costo_por_gestion": 5, "costo_sistema": 600}
    r = calcular_retorno(casos, valores)
    assert (r["atendidos"], r["protegido"], r["costo"], r["neto"]) == (2, 70, 10, 60)
    assert r["semanas_para_pagar"] == 10 and r["faltan"] == []
    assert calcular_retorno(casos, {**valores, "costo_por_gestion": 100})["semanas_para_pagar"] is None


def test_panel_con_evidencia(cliente):
    p = cliente.get("/api/panel").json()
    e = p["evidencia"]
    assert e["roles"] == {"regla_simple": "regla_simple", "pagos_gps": "M3_pagos_gps·logistica",
                          "solo_pagos": "M1_pagos·logistica", "principal": "M3_pagos_gps·logistica"}
    assert 0 < e["resumen"]["de_cada_100"] <= 95 and e["resumen"]["extra_vs_regla"] > 0
    assert [f["nivel"] for f in e["calibracion"]] == ["Muy alto", "Alto", "Medio", "Bajo"]
    assert len(e["recall"]["series"]) == 3 and e["sorpresas"]["veces"] > 1 and e["importancia"]
    assert p["indicadores"]["promesas"] > 0 and "100 %" not in cliente.get("/api/panel").text


def test_roles_se_pueden_fijar_en_la_configuracion():
    cfg = cargar_config()
    cfg["evidencia"]["modelo_principal"] = "B"
    assert roles_de_modelos(["A", "B"], [], cfg)["principal"] == "B"
