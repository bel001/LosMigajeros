"""Pantalla Reglas: probar un cambio de regla sobre datos FICTICIOS (gerencia o administración)."""
import math
import re

import pytest

pytest.importorskip("sklearn", reason="instala modelo/requirements.txt para probar el modelo")

from app import db, ruta_base
from conftest import ADMIN, EJECUTIVO, GERENCIA, SUPERVISOR, entrar

CONTRATOS = 60


@pytest.fixture
def demo(cargada):
    cargada["demo"]["contratos_modelo"] = CONTRATOS
    cargada["modelo"]["repeticiones_bootstrap"] = 10
    return cargada


def test_solo_gerencia_y_administracion(demo):
    for correo in (EJECUTIVO, SUPERVISOR):
        cliente = entrar(demo, correo)
        assert cliente.get("/api/reglas/presets").status_code == 403
        assert cliente.post("/api/reglas/simular", json={"regla": "alertas-30"}).status_code == 403
    for correo in (GERENCIA, ADMIN):
        lista = entrar(demo, correo).get("/api/reglas/presets").json()["presets"]
        assert {"reto-original", "alertas-30", "umbral-10-dias"} <= {p["id"] for p in lista}
        assert all(p["descripcion"] and p["evento"] and p["alertas"] for p in lista)


def test_muestra_como_cambia_el_ranking_solo_con_cifras_sumadas(demo):
    gerencia = entrar(demo, GERENCIA)
    r = gerencia.post("/api/reglas/simular", json={"regla": "alertas-30"})
    assert r.status_code == 200, r.text
    d = r.json()
    antes, despues = math.ceil(0.2 * CONTRATOS), math.ceil(0.3 * CONTRATOS)
    assert d["ficticio"] and d["base"]["alertas"] == antes and d["nueva"]["alertas"] == despues
    assert d["entran"] == despues - antes and d["salen"] == 0 and d["se_mantienen"] == antes
    assert 0 <= d["base"]["tasa_eventos"] <= 1 and d["nueva"]["filas"] == CONTRATOS
    assert not re.search(r"CLI\d", r.text)
    # El mismo preset que la regla vigente no mueve el ranking, y una regla más exigente baja la tasa de eventos.
    igual = gerencia.post("/api/reglas/simular", json={"regla": "reto-original"}).json()
    assert igual["entran"] == igual["salen"] == 0
    exigente = gerencia.post("/api/reglas/simular", json={"regla": "todas-las-cuotas"}).json()
    assert exigente["nueva"]["tasa_eventos"] < exigente["base"]["tasa_eventos"]
    assert exigente["entran"] == exigente["salen"]


def test_no_toca_la_base_ni_la_regla_vigente(demo):
    admin = entrar(demo, ADMIN)
    def contar():
        with db.conectar(ruta_base(demo)) as conexion:
            return [tuple(f) for f in conexion.execute("SELECT id_contrato, riesgo FROM alertas ORDER BY id_contrato")]

    antes, regla = contar(), dict(demo["reglas"])
    assert admin.post("/api/reglas/simular", json={"regla": "umbral-10-dias"}).status_code == 200
    assert contar() == antes and demo["reglas"] == regla
    assert "reglas.simular" in [e["accion"] for e in admin.get("/api/admin/auditoria").json()["eventos"]]


def test_con_datos_reales_no_esta_disponible_y_las_reglas_no_validas_se_rechazan(demo):
    gerencia = entrar(demo, GERENCIA)
    for cuerpo in ({"regla": "no-existe"}, {"regla": "../config"}, {}):
        assert gerencia.post("/api/reglas/simular", json=cuerpo).status_code == 422
    with db.conectar(ruta_base(demo)) as conexion:
        db.guardar_meta(conexion, origen="real")
    r = gerencia.post("/api/reglas/simular", json={"regla": "alertas-30"})
    assert r.status_code == 409 and "ficticios" in r.json()["detail"]
