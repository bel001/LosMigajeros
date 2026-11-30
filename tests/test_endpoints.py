import pytest
from fastapi.testclient import TestClient

from conftest import SUPERVISOR, entrar
from app import db, ruta_base
from app.api import crear_app
from app.importar import importar


def test_sin_datos_hay_un_mensaje_claro(cfg):
    r = TestClient(crear_app(cfg)).get("/api/sesion")
    assert r.status_code == 503 and "importar" in r.json()["detail"]


def test_sesion_y_cabeceras(cliente):
    r = cliente.get("/api/sesion")
    assert r.json()["demo"] and r.json()["reloj"] == {
        "modo": "demo", "nombre": "Demostración sintética", "fecha": "2026-11-02", "simulada": True}
    assert r.headers["cache-control"] == "no-store" and r.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in r.headers["content-security-policy"]


def test_rechaza_hosts_ajenos_y_escrituras_de_otras_paginas(cliente):
    assert cliente.get("/api/sesion", headers={"host": "ejemplo.invalid"}).status_code == 400
    assert cliente.post("/api/x", content="a=1", headers={"content-type": "text/plain"}).status_code == 403
    assert cliente.post("/api/x", json={}, headers={"origin": "https://ejemplo.invalid"}).status_code == 403


def test_bandeja_tiene_dos_pestanas_sin_porcentajes(cliente):
    atrasados = cliente.get("/api/bandeja?pestana=atrasados").json()
    sorpresas = cliente.get("/api/bandeja?pestana=sorpresas").json()
    # 99 alertas oficiales (77 atrasadas y 22 al día) + 20 preventivas, siempre fuera del top 20 %.
    assert atrasados["conteos"] == {"atrasados": 77, "sorpresas": 42}
    assert atrasados["total"] == 77 and sorpresas["total"] == 42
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
    assert cliente.get("/api/bandeja?orden=importe").status_code == 200
    assert cliente.get("/api/bandeja?nivel=Altisimo").status_code == 422


def _primer_caso(cliente, pestana="atrasados"):
    return cliente.get("/api/bandeja", params={"pestana": pestana}).json()["casos"][0]


def test_ficha_con_escalera_historial_y_guion(cliente):
    caso = _primer_caso(cliente)
    f = cliente.get(f"/api/clientes/{caso['ref']}").json()
    assert f["id"] == caso["id"]
    assert [p["paso"] for p in f["escenario"]["pasos"]][0] == "Sin cambios"
    assert [p["es_meta"] for p in f["escenario"]["pasos"]].count(True) == 1
    assert len(f["historial"]) == 9 and f["trabajo"]["semanas"]
    assert "{" not in f["guion"]["whatsapp"] and f["guion"]["llamada"]
    assert cliente.get("/api/clientes/999999").status_code == 404


def test_ninguna_ficha_muestra_certeza(cliente):
    for pestana in ("atrasados", "sorpresas"):
        for caso in cliente.get("/api/bandeja", params={"pestana": pestana}).json()["casos"]:
            respuesta = cliente.get(f"/api/clientes/{caso['ref']}")
            assert respuesta.status_code == 200
            assert "100 %" not in respuesta.text and "100%" not in respuesta.text


def test_ficha_sin_excel_ni_gps(cfg, copia, sin_restricciones):
    (copia / "demo_cuotas_pagos.xlsx").unlink()
    (copia / "gps_semanal_resumen.csv").unlink()
    importar(cfg, copia)
    cliente = entrar(cfg, SUPERVISOR)
    f = cliente.get(f"/api/clientes/{_primer_caso(cliente)['ref']}").json()
    assert f["historial"] is None and f["trabajo"] is None and f["escenario"]


def test_pagar_antes_de_vencer_no_es_atraso_negativo(cliente, cargada):
    caso = _primer_caso(cliente)
    with db.conectar(ruta_base(cargada)) as c:
        c.execute("UPDATE historial SET dias_atraso = -3, fecha_completada = fecha_esperada WHERE id_contrato = ?",
                  (caso["id"],))
    historial = cliente.get(f"/api/clientes/{caso['ref']}").json()["historial"]
    assert {(h["dias"], h["adelanto"]) for h in historial} == {(0, 3)}


def test_la_jornada_ordena_la_cola_y_avanza_al_registrar(cliente):
    h = cliente.get("/api/jornada").json()
    assert h["fecha"] == "lun 2 nov" and h["total"] == h["hechos"] + h["pendientes"] == len(h["lista"]) > 0
    assert len(h["cola"]) == h["pendientes"] and h["siguiente"] == h["cola"][0]
    pendientes = [c for c in h["lista"] if not c["hecho"]]
    vencidas = [c["tipo"] == "promesa_vencida" for c in pendientes]
    assert vencidas == sorted(vencidas, reverse=True)
    assert [c["hecho"] for c in h["lista"]] == sorted(c["hecho"] for c in h["lista"])
    primero = h["cola"][0]
    cliente.post(f"/api/clientes/{primero}/gestiones", json={"canal": "llamada", "resultado": "contactado"})
    despues = cliente.get("/api/jornada").json()
    assert despues["hechos"] == h["hechos"] + 1 and primero not in despues["cola"]
    assert despues["cupo_restante"] <= h["cupo_restante"]


def test_la_conexion_sirve_aunque_cambie_de_hilo(cargada):
    """FastAPI abre, usa y cierra la conexión de una petición en hilos que pueden ser distintos."""
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(1) as otro, db.conectar(ruta_base(cargada)) as conexion:
        assert otro.submit(db.leer_meta, conexion).result()["origen"] == "demo"
