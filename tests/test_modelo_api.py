"""El modelo como API local: solo administración, con auditoría y sin mezclar datos reales y ficticios."""
import base64
import copy
import re

import pytest

pytest.importorskip("sklearn", reason="instala modelo/requirements.txt para probar el modelo")

from app import db, modelo_api, ruta_base
from conftest import ADMIN, EJECUTIVO, GERENCIA, SUPERVISOR, entrar
from modelo import sintetico

CONTRATOS = 50
RUTAS = [("GET", "/api/modelo/ultima"), ("GET", "/api/modelo/entrega"), ("POST", "/api/modelo/ejecutar")]


@pytest.fixture
def api(cargada):
    cargada["demo"]["contratos_modelo"] = CONTRATOS
    cargada["modelo"]["repeticiones_bootstrap"] = 20
    return cargada


def _marcar_real(cfg):
    with db.conectar(ruta_base(cfg)) as conexion:
        db.guardar_meta(conexion, origen="real")


def _subida(ruta):
    return {"contenido_base64": base64.b64encode(ruta.read_bytes()).decode()}


def test_sin_sesion_o_con_otro_rol_no_se_puede(api):
    from fastapi.testclient import TestClient

    from app.api import crear_app

    anonimo = TestClient(crear_app(api))
    assert all(anonimo.request(m, u, json={} if m == "POST" else None).status_code == 401 for m, u in RUTAS)
    for correo in (EJECUTIVO, SUPERVISOR, GERENCIA):
        cliente = entrar(api, correo)
        for metodo, url in RUTAS:
            r = cliente.request(metodo, url, json={} if metodo == "POST" else None)
            assert r.status_code == 403, (correo, url)


def test_administracion_ejecuta_con_datos_ficticios_descarga_y_queda_auditado(api):
    admin = entrar(api, ADMIN)
    assert admin.get("/api/modelo/ultima").json()["ultima"] is None
    assert admin.get("/api/modelo/entrega").status_code == 404
    r = admin.post("/api/modelo/ejecutar", json={"rapido": True})
    assert r.status_code == 200, r.text
    resumen = r.json()
    assert resumen["ficticio"] and resumen["filas"] == CONTRATOS and resumen["pruebas_fuga"]["todas_pasan"]
    assert resumen["origen_archivos"] == "ficticios" and resumen["descarga"] == "/api/modelo/entrega"
    assert not re.search(r"CLI\d", r.text)                       # el resumen no lleva contratos
    assert str(ruta_base(api).parent) not in r.text              # ni rutas completas del equipo
    assert admin.get("/api/modelo/ultima").json()["ultima"]["creado"] == resumen["creado"]
    descarga = admin.get("/api/modelo/entrega")
    lineas = descarga.content.decode("utf-8-sig").splitlines()
    assert descarga.status_code == 200 and "attachment" in descarga.headers["content-disposition"]
    assert lineas[0] == "codigo_cliente,fecha_corte,probabilidad" and len(lineas) == CONTRATOS + 1
    acciones = [e["accion"] for e in admin.get("/api/admin/auditoria").json()["eventos"]]
    assert "modelo.ejecutar" in acciones and "modelo.descargar" in acciones


def test_con_datos_reales_no_se_ofrece_la_corrida_ficticia_ni_se_inventan_archivos(api):
    admin = entrar(api, ADMIN)
    assert admin.post("/api/modelo/ejecutar", json={"rapido": True}).status_code == 200
    _marcar_real(api)
    assert admin.get("/api/modelo/ultima").json()["ultima"] is None
    assert admin.get("/api/modelo/entrega").status_code == 404
    r = admin.post("/api/modelo/ejecutar", json={"rapido": True})
    assert r.status_code == 422 and "Excel" in r.json()["detail"]


def test_archivos_subidos(api, tmp_path):
    _marcar_real(api)
    propias = copy.deepcopy(api)
    propias["reglas"]["contratos_esperados"] = CONTRATOS
    api["reglas"]["contratos_esperados"] = CONTRATOS
    entradas = sintetico.generar(tmp_path / "origen", propias, contratos=CONTRATOS, semilla=3)
    admin = entrar(api, ADMIN)
    cuerpo = {"rapido": True, **{k: _subida(v) for k, v in entradas.items()}}
    r = admin.post("/api/modelo/ejecutar", json=cuerpo)
    assert r.status_code == 200, r.text
    resumen = r.json()
    assert resumen["origen_archivos"] == "subidos" and not resumen["ficticio"] and resumen["plantilla_usada"]
    assert resumen["gps_origen"] == "cache_legacy_no_certificada"
    # Sin Excel no se mezclan archivos subidos con los del equipo.
    assert admin.post("/api/modelo/ejecutar", json={"gps": cuerpo["gps"]}).status_code == 422


@pytest.mark.parametrize("cuerpo", [{"regla": "../config"}, {"regla": "no-existe"}, {"otra": 1},
                                    {"excel": {"contenido_base64": "no es base64!!"}},
                                    {"excel": {"contenido_base64": base64.b64encode(b"hola").decode()}}])
def test_entradas_no_validas(api, cuerpo):
    r = entrar(api, ADMIN).post("/api/modelo/ejecutar", json={"rapido": True, **cuerpo})
    assert r.status_code == 422, r.text


def test_no_se_lanzan_dos_corridas_a_la_vez(api):
    admin = entrar(api, ADMIN)
    assert modelo_api.EN_CURSO.acquire(blocking=False)
    try:
        assert admin.post("/api/modelo/ejecutar", json={"rapido": True}).status_code == 409
        assert admin.get("/api/modelo/ultima").json()["en_curso"]
    finally:
        modelo_api.EN_CURSO.release()
