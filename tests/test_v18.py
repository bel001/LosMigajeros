"""Integración con las salidas v18.1: coherencia, ranking, eventos, GPS y privacidad. Datos ficticios."""
import csv
import json
import math

import pytest
from fastapi.testclient import TestClient

from conftest import SUPERVISOR, entrar
from app import db, eventos, ruta_base
from app.api import crear_app
from app.esquema import ErrorDeDatos
from app.importar import importar

CORTE = "2026-11-01"


def _editar(ruta, cambio):
    with open(ruta, encoding="utf-8", newline="") as f:
        filas = list(csv.reader(f))
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(cambio(filas))


def _columna(filas, nombre, fila, valor):
    filas[fila][filas[0].index(nombre)] = valor
    return filas


def test_la_demo_cumple_todas_las_verificaciones(cfg, carpeta_demo):
    r = importar(cfg, carpeta_demo)
    m = r["modelo"]
    assert m["version"] == "v18.1" and m["estado"] == "CANDIDATA_NO_CERTIFICADA" and not m["gps_certificado"]
    assert all(v["ok"] for v in m["verificaciones"]) and len(m["verificaciones"]) >= 17
    assert any("eventos" in v["nombre"] for v in m["verificaciones"])


def test_el_ranking_oficial_y_las_preventivas_coinciden(cargada):
    with db.conectar(ruta_base(cargada)) as c:
        orden = [f[0] for f in c.execute("SELECT id_contrato FROM contratos ORDER BY probabilidad DESC, id_contrato")]
        alertas = {f[0] for f in c.execute("SELECT id_contrato FROM alertas")}
        sorpresas = {f[0] for f in c.execute("SELECT id_contrato FROM sorpresas")}
    assert alertas == set(orden[: math.ceil(0.2 * 492)]) and len(sorpresas) == 20 and not sorpresas & alertas


@pytest.mark.parametrize("archivo, cambio, mensaje", [
    ("entrega.csv", lambda f: f[:-1], "492 contratos"),
    ("bandeja_cobranzas.csv", lambda f: _columna(f, "id_contrato", 1, "__ultimo__"), "top 99"),
    ("bandeja_cobranzas.csv", lambda f: _columna(f, "riesgo_proxima", 1, "0.001"), "próxima cuota"),
    ("sorpresas.csv", lambda f: _columna(f, "tipo_alerta", 1, "Oficial · top 20 %"), "Tipo de alerta"),
    ("prediccion_por_cuota.csv", lambda f: _columna(f, "p", 1, "0.999999"), "sale de sus cuotas"),
    ("backtest.csv", lambda f: _columna(f, "recall_top20", 3, "0.01"), "fuera de muestra"),
    ("pruebas_fuga.csv", lambda f: _columna(f, "pasan", 1, "3"), "fuga"),
    ("incertidumbre_gps.csv", lambda f: _columna(f, "valor", 1, "0.4"), "incertidumbre"),
])
def test_archivos_incoherentes_no_se_importan(cfg, copia, archivo, cambio, mensaje):
    if archivo == "bandeja_cobranzas.csv" and mensaje == "top 99":
        with open(copia / "entrega.csv", encoding="utf-8") as f:
            filas = list(csv.DictReader(f))
        peor = min(filas, key=lambda x: float(x["probabilidad"]))["codigo_cliente"]
        original = cambio
        cambio = lambda f: [[peor if c == "__ultimo__" else c for c in fila] for fila in original(f)]
    _editar(copia / archivo, cambio)
    with pytest.raises(ErrorDeDatos, match=mensaje):
        importar(cfg, copia)


def test_sin_auditoria_se_importa_como_version_no_declarada(cfg, copia, sin_restricciones):
    for nombre in ("auditoria_final.json", "oof_validacion.csv", "incertidumbre_gps.csv", "pruebas_fuga.csv"):
        (copia / nombre).unlink()
    r = importar(cfg, copia)
    assert r["modelo"]["declarado"] is False and any("no declarada" in a for a in r["avisos"])
    ev = entrar(cfg, SUPERVISOR).get("/api/panel").json()["evidencia"]
    assert ev["signal_delta"] == [] and ev["incertidumbre_gps"] is None


def test_reimportar_no_deja_metricas_de_la_version_anterior(cfg, copia):
    importar(cfg, copia)
    for nombre in ("auditoria_final.json", "oof_validacion.csv", "incertidumbre_gps.csv", "pruebas_fuga.csv"):
        (copia / nombre).unlink()
    importar(cfg, copia)
    with db.conectar(ruta_base(cfg)) as c:
        nombres = {f[0] for f in c.execute("SELECT nombre FROM evidencia")}
        assert not nombres & {"signal_delta", "incertidumbre_gps"} and db.modelo_activo(c)["version"] is None


def test_el_panel_muestra_el_modelo_activo(cargada, sin_restricciones):
    ev = entrar(cargada, SUPERVISOR).get("/api/panel").json()["evidencia"]
    assert ev["roles"] == {"regla_simple": "regla_simple", "pagos_gps": "M3_pagos_gps·logistica",
                           "solo_pagos": "M1_pagos·logistica", "principal": "M3_pagos_gps·logistica"}
    assert ev["incertidumbre_gps"]["ic_bajo"] < ev["incertidumbre_gps"]["delta_recall"]
    assert all(d["neto"] == d["ganadas"] - d["perdidas"] for d in ev["signal_delta"]) and len(ev["signal_delta"]) == 3


def test_la_subcarpeta_del_zip_se_reconoce(cfg, copia, tmp_path):
    padre = tmp_path / "descarga"
    padre.mkdir()
    copia.rename(padre / "pulse_v18_1")
    assert importar(cfg, padre)["origen"] == "demo"


# ---------------------------------------------------------------- reglas de eventos
def _cuota(n, vence, completada=None, primer=None, refinanciada=False):
    return {"n_cuota": n, "fecha_esperada": vence, "fecha_completada": completada, "fecha_primer_pago": primer,
            "dias_atraso": None, "refinanciada": refinanciada}


@pytest.mark.parametrize("cuota, esperado", [
    (_cuota(1, "2026-10-26"), True),                                  # vence + 7 = día siguiente al corte
    (_cuota(1, "2026-10-27"), None),                                  # aún no observable
    (_cuota(1, "2026-10-12", completada="2026-10-19"), True),         # 7 días
    (_cuota(1, "2026-10-12", completada="2026-10-18"), False),        # 6 días
    (_cuota(1, "2026-10-12", refinanciada=True), False),              # refinanciada no es impaga
])
def test_evento_como_en_el_cuaderno(cuota, esperado):
    assert eventos.evento_cuota(cuota, CORTE, 7) is esperado


def test_refinanciada_inferida_solo_si_ya_se_pago_la_siguiente():
    filas = [_cuota(1, "2026-10-12"), _cuota(2, "2026-10-19", primer="2026-10-20"), _cuota(3, "2026-10-26")]
    assert eventos.inferir_refinanciadas(filas, CORTE) == [1]
    filas[1]["fecha_primer_pago"] = "2026-11-05"  # pago posterior al corte: todavía no se sabe
    assert eventos.inferir_refinanciadas(filas, CORTE) == []


def test_caida_sostenida_cuenta_cuotas_seguidas_y_salta_las_refinanciadas():
    filas = [_cuota(1, "2026-10-05", completada="2026-10-15"), _cuota(2, "2026-10-12", refinanciada=True),
             _cuota(3, "2026-10-19"), _cuota(4, "2026-10-30")]
    s = eventos.situacion(filas, CORTE, 7)
    assert s["racha"] == 2 and s["cuotas_abiertas"] == 2 and s["dias_abierta_max"] == 14


def test_del_comentario_solo_se_guarda_si_es_refinanciada(cargada):
    with db.conectar(ruta_base(cargada)) as c:
        columnas = [f[1] for f in c.execute("PRAGMA table_info(historial)")]
        marcadas = c.execute("SELECT COUNT(*) FROM historial WHERE refinanciada = 1").fetchone()[0]
        volcado = "\n".join(c.iterdump())
    assert "comentario" not in columnas and marcadas > 0 and "Refinanciada" not in volcado


# ---------------------------------------------------------------- privacidad y GPS
def test_no_se_guardan_resultados_de_validacion_por_cliente(cargada):
    with db.conectar(ruta_base(cargada)) as c:
        guardado = json.dumps([tuple(f) for f in c.execute("SELECT * FROM evidencia")], ensure_ascii=False)
    assert "CLI0" not in guardado and "signal_delta" in guardado


def test_horas_sin_certificar_no_se_presentan_como_evidencia(cargada, sin_restricciones):
    cliente = entrar(cargada, SUPERVISOR)
    casos = cliente.get("/api/bandeja").json()["casos"]
    trabajos = [cliente.get(f"/api/clientes/{c['ref']}").json()["trabajo"] for c in casos]
    assert all(s["horas"] is None for t in trabajos for s in t["semanas"])
    assert all(t["cambio_pct"]["horas"] is None and not t["calidad"]["horas_certificadas"] for t in trabajos)
    assert any("caché" in x for x in trabajos[0]["calidad"]["limitaciones"])
    assert all(s["km"] is None for t in trabajos for s in t["semanas"] if s["sin_senal"])


def test_el_escenario_parte_de_la_proxima_cuota_y_no_del_contrato(cargada, sin_restricciones):
    cliente = entrar(cargada, SUPERVISOR)
    vistos = 0
    for caso in cliente.get("/api/bandeja").json()["casos"]:
        f = cliente.get(f"/api/clientes/{caso['ref']}").json()
        if not f["escenario"]:
            continue
        base = f["escenario"]["pasos"][0]
        assert base["texto"] == f["riesgo_proxima"]["texto"] and base["paso"] == "Sin cambios"
        assert all(p["barra"] <= base["barra"] + 1e-9 for p in f["escenario"]["pasos"])
        assert "No demuestra" in f["escenario"]["nota"]
        vistos += base["texto"] != f["riesgo"]["texto"]
    assert vistos > 0  # contrato y próxima cuota son riesgos distintos
