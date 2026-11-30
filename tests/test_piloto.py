import datetime as dt
from collections import Counter

import pytest
from fastapi.testclient import TestClient

from app import cargar_config, db, ruta_base
from app.api import crear_app
from app.importar import importar
from app.piloto import diferencia_proporciones, dinero, evento_en_ventana, iniciar, repartir, ventana

CASOS = [{"id_contrato": f"C{i:03d}", "estrato": ["a", "b", "c"][i % 3]} for i in range(101)]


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
    assert f["guion"] is None and f["escenario"] is None and f["meta"] is None and f["riesgo_con_meta"] is None
    assert cliente.get(f"/api/clientes/{pulse['ref']}").json()["guion"]
    importar(cargada, carpeta_demo)
    despues = {c["ref"]: c["grupo_piloto"] for c in cliente.get("/api/bandeja").json()["casos"]}
    assert despues == {c["ref"]: c["grupo_piloto"] for c in casos}


def test_resultados_preliminares_y_terminar(cliente):
    cliente.post("/api/piloto/iniciar", json={})
    r = cliente.get("/api/piloto").json()
    assert r["preliminar"] and sum(g["casos"] for g in r["grupos"]) == 119
    assert all(g["soles_confirmados"] is None and g["monto_prometido"] is None for g in r["grupos"])
    assert cliente.post("/api/piloto/terminar", json={}).json() == {"activo": False}
    assert cliente.get("/api/bandeja").json()["casos"][0]["grupo_piloto"] is None


def _cuota(fecha, completada=None):
    return {"fecha_esperada": fecha, "fecha_completada": completada, "dias_atraso": None, "refinanciada": 0}


def test_cada_contrato_se_juzga_solo_cuando_su_ventana_madura():
    cfg = cargar_config()
    asignado = "2026-11-01"
    assert ventana(asignado, cfg) == (dt.date(2026, 11, 2), dt.date(2026, 11, 15), dt.date(2026, 11, 22))
    impaga = [_cuota("2026-11-02")]
    # Aunque la primera cuota ya cumplió 7 días, no se cuenta antes de que toda la ventana pueda juzgarse.
    assert evento_en_ventana(impaga, asignado, "2026-11-15", cfg) == ("en_seguimiento", None)
    assert evento_en_ventana(impaga, asignado, "2026-11-21", cfg) == ("evaluado", True)
    a_tiempo = [_cuota("2026-11-09", "2026-11-10"), _cuota("2026-11-22")]  # la segunda cae fuera de la ventana
    assert evento_en_ventana(a_tiempo, asignado, "2026-12-30", cfg) == ("evaluado", False)
    assert evento_en_ventana([_cuota("2026-10-26")], asignado, "2026-12-30", cfg) == ("sin_datos", None)


def test_intervalo_de_la_diferencia():
    d = diferencia_proporciones(2, 10, 5, 10)
    assert d["diferencia"] == pytest.approx(-0.3) and d["bajo"] < -0.3 < d["alto"] and d["alto"] > 0
    assert diferencia_proporciones(0, 0, 1, 2) is None


def _gestion(n, resultado, monto=None, confirmado=0, monto_confirmado=None, creado="2026-11-03", fecha=None):
    return {"id": n, "resultado": resultado, "monto": monto, "confirmado": confirmado,
            "monto_confirmado": monto_confirmado, "creado": creado + "T10:00:00", "promesa_fecha": fecha}


def test_una_promesa_nunca_es_dinero_recuperado():
    hoy = dt.date(2026, 11, 20)
    solo_promesa = dinero([_gestion(1, "promesa", 200, fecha="2026-11-05")], hoy, 1)
    assert solo_promesa["soles_confirmados"] == 0 and solo_promesa["monto_prometido"] == 200
    assert solo_promesa["promesas_resueltas"] == 1 and solo_promesa["promesas_cumplidas"] == 0


def test_separa_confirmados_desconocidos_y_por_confirmar():
    hoy = dt.date(2026, 11, 20)
    propias = [
        _gestion(1, "promesa", 200, fecha="2026-11-05"),
        _gestion(2, "pago", 200, creado="2026-11-04"),                                   # reportado, sin confirmar
        _gestion(3, "pago", 80, confirmado=1, monto_confirmado=75, creado="2026-11-10"),  # confirmado
        _gestion(4, "pago", 90, confirmado=1, monto_confirmado=None, creado="2026-11-11"),  # monto desconocido
    ]
    d = dinero(propias, hoy, 1)
    assert (d["soles_confirmados"], d["pagos_confirmados"], d["pagos_confirmados_sin_monto"]) == (75, 1, 1)
    assert (d["pagos_sin_confirmar"], d["monto_sin_confirmar"]) == (1, 200)
    assert d["promesas_por_confirmar"] == 1 and d["promesas_resueltas"] == 0 and d["promesas_cumplidas"] == 0


def test_los_pagos_confirmados_entran_al_piloto(cliente):
    cliente.put("/api/ajustes", json={"cuota_semanal_promedio": 100})
    cliente.post("/api/piloto/iniciar", json={})
    ref = next(c["ref"] for c in cliente.get("/api/bandeja").json()["casos"] if c["grupo_piloto"] == "pulse")
    r = cliente.post(f"/api/clientes/{ref}/gestiones",
                     json={"canal": "llamada", "resultado": "pago", "monto": 120, "duracion_min": 6})
    pago = r.json()["gestiones"][0]
    grupo = lambda: cliente.get("/api/piloto").json()["grupos"][0]
    antes = grupo()
    assert antes["pagos_sin_confirmar"] >= 1 and antes["gestiones_medidas"] == 1 and antes["horas_medidas"] == 0.1
    url = f"/api/gestiones/{pago['id']}/confirmar-pago"
    assert cliente.post(url, json={"monto": 120}).status_code == 200
    assert cliente.post(url, json={"monto": 120}).status_code == 409
    assert grupo()["soles_confirmados"] == antes["soles_confirmados"] + 120
    assert cliente.get("/api/piloto").json()["continuidad"]["medida"] is False


def test_con_una_cuota_sin_datos_no_se_declara_sin_mora():
    cfg = cargar_config()
    pagada = [_cuota("2026-11-02", "2026-11-03")]
    assert evento_en_ventana(pagada, "2026-11-01", "2026-12-30", cfg, esperadas=2) == ("sin_datos", None)
    assert evento_en_ventana([_cuota("2026-11-02")], "2026-11-01", "2026-12-30", cfg, 2) == ("evaluado", True)
    completas = [*pagada, _cuota("2026-11-09", "2026-11-10")]
    assert evento_en_ventana(completas, "2026-11-01", "2026-12-30", cfg, 2) == ("evaluado", False)
