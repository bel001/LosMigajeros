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
    assert all(c["perdida"] is None for c in cliente.get("/api/bandeja").json()["casos"])
    assert cliente.get("/api/panel").json()["indicadores"]["perdida_esperada"] is None
    r = cliente.get("/api/calculadora").json()
    assert r["protegido"] is None and "cuota semanal promedio" in r["faltan"]
    cliente.put("/api/ajustes", json={"costo_por_gestion": 5})
    sin_cuota = cliente.get("/api/calculadora").json()
    assert sin_cuota["costo"] is None and sin_cuota["neto"] is None


def test_con_cuota_aparecen_la_perdida_y_el_orden(cliente):
    assert cliente.put("/api/ajustes", json={"cuota_semanal_promedio": 100}).status_code == 200
    casos = cliente.get("/api/bandeja?orden=perdida").json()["casos"]
    perdidas = [c["perdida"] for c in casos]
    assert perdidas == sorted(perdidas, reverse=True) and perdidas[0] > 0
    f = cliente.get(f"/api/clientes/{casos[0]['ref']}").json()
    assert f["perdida"] == perdidas[0] and f["cuotas_ventana"] == 2
    caso_riesgo = cliente.get(f"/api/clientes/{casos[0]['ref']}").json()["riesgo"]["barra"]
    assert perdidas[0] >= caso_riesgo * 2 * 100 - 1   # probabilidad × 2 cuotas × cuota
    cliente.put("/api/ajustes", json={"cuota_semanal_promedio": None})
    assert cliente.get("/api/bandeja").json()["con_montos"] is False


@pytest.mark.parametrize("cuerpo", [
    {"cuota_semanal_promedio": -1}, {"tasa_recuperacion_gestion": 2}, {"gestores": 0}, {"otro": 1},
])
def test_ajustes_invalidos(cuerpo, cliente):
    assert cliente.put("/api/ajustes", json=cuerpo).status_code == 422


def test_calculadora():
    casos = [{"riesgo": 0.9}, {"riesgo": 0.5}, {"riesgo": 0.1}]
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
