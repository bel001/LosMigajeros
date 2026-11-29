from collections import Counter

import pytest
from fastapi.testclient import TestClient

from app import db, ruta_base
from app.api import crear_app
from app.importar import importar
from app.piloto import diferencia_proporciones, evento_observado, iniciar, recuperado, repartir

CASOS = [{"id_contrato": f"C{i:03d}", "estrato": ["a", "b", "c"][i % 3]} for i in range(101)]


@pytest.fixture
def cliente(cargada):
    return TestClient(crear_app(cargada))


def test_asignacion_reproducible_y_equilibrada():
    uno = repartir(CASOS, 7)
    assert uno == repartir(list(reversed(CASOS)), 7)
    assert uno != repartir(CASOS, 8)
    totales = Counter(uno.values())
    assert abs(totales["pulse"] - totales["control"]) <= 1
    for estrato in "abc":
        propios = Counter(uno[c["id_contrato"]] for c in CASOS if c["estrato"] == estrato)
        assert abs(propios["pulse"] - propios["control"]) <= 1


def test_la_misma_semilla_reparte_igual_en_la_base(cargada):
    repartos = []
    for _ in range(2):
        with db.conectar(ruta_base(cargada)) as c:
            c.execute("DELETE FROM piloto_asignacion")
            c.execute("DELETE FROM piloto")
            iniciar(c, cargada, semilla=123)
            repartos.append({f[0]: f[1] for f in c.execute("SELECT id_contrato, grupo FROM piloto_asignacion")})
    assert repartos[0] == repartos[1] and len(repartos[0]) == 119


def test_el_control_no_ve_meta_ni_guion_y_no_cambia_al_reimportar(cliente, cargada, carpeta_demo):
    assert cliente.post("/api/piloto/iniciar", json={}).status_code == 201
    assert cliente.post("/api/piloto/iniciar", json={}).status_code == 409
    casos = cliente.get("/api/bandeja").json()["casos"]
    control = next(c for c in casos if c["grupo_piloto"] == "control")
    pulse = next(c for c in casos if c["grupo_piloto"] == "pulse")
    assert control["meta"] is None and pulse["meta"]
    f = cliente.get(f"/api/clientes/{control['ref']}").json()
    assert f["guion"] is None and f["ruta"] is None and f["meta"] is None and f["riesgo_con_meta"] is None
    assert cliente.get(f"/api/clientes/{pulse['ref']}").json()["guion"]
    importar(cargada, carpeta_demo)
    despues = {c["ref"]: c["grupo_piloto"] for c in cliente.get("/api/bandeja").json()["casos"]}
    assert despues == {c["ref"]: c["grupo_piloto"] for c in casos}


def test_resultados_preliminares_y_terminar(cliente):
    cliente.post("/api/piloto/iniciar", json={})
    r = cliente.get("/api/piloto").json()
    assert r["preliminar"] and sum(g["casos"] for g in r["grupos"]) == 119
    assert all(g["soles"] is None for g in r["grupos"])
    assert cliente.post("/api/piloto/terminar", json={}).json() == {"activo": False}
    assert cliente.get("/api/bandeja").json()["casos"][0]["grupo_piloto"] is None


def test_evento_solo_con_cuotas_posteriores_y_vencidas():
    def cuota(fecha, dias, completa="x"):
        return {"fecha_esperada": fecha, "dias_atraso": dias, "fecha_completada": completa}

    desde, corte = "2026-11-23", "2026-12-07"
    assert evento_observado([cuota("2026-11-16", 30)], desde, corte, 7) is None      # anterior al piloto
    assert evento_observado([cuota("2026-12-05", None, None)], desde, corte, 7) is None  # aún no se puede juzgar
    assert evento_observado([cuota("2026-11-24", 2)], desde, corte, 7) is False
    assert evento_observado([cuota("2026-11-24", 9)], desde, corte, 7) is True
    assert evento_observado([cuota("2026-11-24", None, None)], desde, corte, 7) is True


def test_intervalo_de_la_diferencia():
    d = diferencia_proporciones(2, 10, 5, 10)
    assert d["diferencia"] == pytest.approx(-0.3) and d["bajo"] < -0.3 < d["alto"] and d["alto"] > 0
    assert diferencia_proporciones(0, 0, 1, 2) is None


def test_soles_recuperados_usan_el_monto_prometido_si_el_pago_no_trae_monto():
    promesa = {"id": 1, "resultado": "promesa", "monto": 200}
    assert recuperado([promesa, {"id": 2, "resultado": "pago", "monto": 150}], {1: "cumplida"}) == 150
    assert recuperado([promesa, {"id": 2, "resultado": "pago", "monto": None}], {1: "cumplida"}) == 200
    assert recuperado([promesa], {1: "vencida"}) == 0
