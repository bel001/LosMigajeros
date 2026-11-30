import pytest
from fastapi.testclient import TestClient

from app import cargar_config
from app.api import crear_app
from app.impacto import Simulacion, simular
from app.panel import roles_de_modelos


def test_sin_cuota_configurada_no_hay_soles(cliente):
    assert cliente.get("/api/ajustes").json()["cuota_semanal_promedio"] is None
    assert all(c["importe_mora"] is None for c in cliente.get("/api/bandeja").json()["casos"])
    assert cliente.get("/api/panel").json()["indicadores"]["importe_esperado"] is None
    importes = cliente.get("/api/gerencia").json()["importes"]
    assert not importes["con_montos"] and importes["programado"] is None and importes["pagos_confirmados"] is None
    assert cliente.get("/api/simulador").json()["cuota_semanal"] is None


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


def _simulacion(**cambios):
    return Simulacion(**{"cuota_semanal": 100, "contratos": 100, "ejecutivos": 1, "capacidad_diaria": 40, **cambios})


def test_el_simulador_separa_programado_de_hipotesis():
    r = simular(_simulacion(), cargar_config())
    assert r["importe_programado"] == 100 * 2 * 100 and r["capacidad_del_horizonte"] == 400
    assert r["recuperacion_hipotetica"] is None and r["costo_hipotetico"] is None
    assert r["terminaciones_hipoteticas"] is None and any("no es dinero recuperado" in a for a in r["avisos"])
    con = simular(_simulacion(recuperacion_adicional=0.1, costo_por_intervencion=2, terminaciones_evitadas=3), cargar_config())
    assert con["recuperacion_hipotetica"] == 2000 and con["costo_hipotetico"] == 200
    assert con["terminaciones_hipoteticas"] is None  # sin el valor que ponga quien simula, no se calcula
    poca = simular(_simulacion(capacidad_diaria=1, recuperacion_adicional=0.1), cargar_config())
    assert poca["contratos_atendibles"] == 10 and poca["recuperacion_hipotetica"] == 200


def test_simulador_rechaza_valores_imposibles(cliente):
    base = {"cuota_semanal": 100, "contratos": 10, "ejecutivos": 1, "capacidad_diaria": 40}
    assert cliente.post("/api/simulador", json=base).status_code == 200
    for cambio in ({"cuota_semanal": -1}, {"recuperacion_adicional": 2}, {"contratos": 0}, {"extra": 1}):
        assert cliente.post("/api/simulador", json={**base, **cambio}).status_code == 422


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
