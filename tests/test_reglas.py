"""Pruebas de reglas de negocio centralizadas en config.yaml (solo datos ficticios)."""
import copy
import datetime as dt
import json
import shutil
import time
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from app import RAIZ, cargar_config, demo, eventos, piloto, reglas
from app.api import crear_app
from app.importar import importar


def _cuota(n, vence, completada=None, atraso=None, refinanciada=False):
    return {
        "n_cuota": n,
        "fecha_esperada": vence,
        "fecha_completada": completada,
        "fecha_primer_pago": completada,
        "dias_atraso": atraso,
        "refinanciada": refinanciada,
    }


def test_valores_por_defecto_reproducen_comportamiento_actual(cargada):
    r = reglas.obtener(cargada)
    assert r["atraso"]["dias_mora"] == 1
    assert r["evento_nuevo_atraso"]["umbral_dias_atraso"] == 7
    assert r["ventanas"]["prediccion_dias"] == 14
    assert r["ventanas"]["piloto_dias"] == 14
    assert r["alertas"]["porcentaje_alertas"] == 0.20
    assert r["alertas"]["contratos_esperados"] == 492
    assert r["niveles_riesgo"] == {"muy_alto": 0.85, "alto": 0.60, "medio": 0.30}

    cliente = TestClient(crear_app(cargada))
    atrasados = cliente.get("/api/bandeja?pestana=atrasados").json()
    sorpresas = cliente.get("/api/bandeja?pestana=sorpresas").json()
    assert atrasados["conteos"] == {"atrasados": 77, "sorpresas": 42}
    assert atrasados["total"] == 77 and sorpresas["total"] == 42


def test_cambiar_umbral_atraso_cambia_evento_situacion_y_piloto(cfg):
    corte = "2026-11-01"
    cuota_5_dias = _cuota(1, "2026-10-12", completada="2026-10-17")  # 5 días de atraso
    cuota_6_dias = _cuota(2, "2026-10-19", completada="2026-10-25")  # 6 días de atraso

    assert eventos.evento_cuota(cuota_5_dias, corte, cfg=cfg) is False
    assert eventos.situacion([cuota_5_dias, cuota_6_dias], corte, cfg=cfg)["racha"] == 0

    cfg_bajo = copy.deepcopy(cfg)
    cfg_bajo["reglas"]["evento_nuevo_atraso"]["umbral_dias_atraso"] = 5
    assert eventos.evento_cuota(cuota_5_dias, corte, cfg=cfg_bajo) is True
    assert eventos.situacion([cuota_5_dias, cuota_6_dias], corte, cfg=cfg_bajo)["racha"] == 2

    # Piloto: con umbral 7 no hay evento; con umbral 5 sí hay evento en la ventana
    historial_piloto = [_cuota(1, "2026-11-02", completada="2026-11-07")]
    assert piloto.evento_en_ventana(historial_piloto, "2026-11-01", "2026-11-23", cfg) == ("evaluado", False)
    assert piloto.evento_en_ventana(historial_piloto, "2026-11-01", "2026-11-23", cfg_bajo) == ("evaluado", True)


def test_cambiar_forma_del_evento_nuevo_atraso(cfg):
    corte = "2026-11-01"
    exacta = _cuota(1, "2026-10-12", completada="2026-10-19")  # 7 días exactos
    abierta = _cuota(2, "2026-10-19")                           # sin completar
    refinanciada = _cuota(3, "2026-10-12", refinanciada=True)

    # Por defecto: >= 7, abiertas=True, excluir_refinanciadas=True
    assert eventos.evento_cuota(exacta, corte, cfg=cfg) is True
    assert eventos.evento_cuota(abierta, corte, cfg=cfg) is True
    assert eventos.evento_cuota(refinanciada, corte, cfg=cfg) is False
    assert eventos.evento_contrato([True, False], cfg) is True

    # Cambiar forma: comparador ">", no contar abiertas, incluir refinanciadas y exigir 2 cuotas
    mod = copy.deepcopy(cfg)
    ev = mod["reglas"]["evento_nuevo_atraso"]
    ev["comparador"] = ">"
    ev["contar_cuotas_abiertas"] = False
    ev["excluir_refinanciadas"] = False
    ev["regla_contrato"] = "minimo_cuotas"
    ev["minimo_cuotas_con_evento"] = 2

    # exacta: 7 días exactos con comparador ">" → no cumple (7 > 7 es False)
    assert eventos.evento_cuota(exacta, corte, cfg=mod) is False
    # abierta: sin completar y contar_cuotas_abiertas=False → False
    assert eventos.evento_cuota(abierta, corte, cfg=mod) is False
    # refinanciada con completada y atraso > 7: con excluir_refinanciadas=False, se evalúa normalmente
    ref_completada = _cuota(3, "2026-10-12", completada="2026-10-20", atraso=8, refinanciada=True)
    assert eventos.evento_cuota(ref_completada, corte, cfg=mod) is True
    assert eventos.evento_contrato([True, False], mod) is False
    assert eventos.evento_contrato([True, True], mod) is True


def test_cambiar_ventana_en_dias_cambia_bandeja_piloto_y_demo(cargada, cfg, tmp_path):
    # 1) En base ya importada (con 2 cuotas en 14 días), bajar prediccion_dias a 7 filtra las cuotas en bandeja/ficha
    cliente_14 = TestClient(crear_app(cargada))
    ref = cliente_14.get("/api/bandeja").json()["casos"][0]["ref"]
    cuotas_14 = len(cliente_14.get(f"/api/clientes/{ref}").json()["importe"]["cuotas"])
    assert cuotas_14 == 2

    cfg_7 = copy.deepcopy(cargada)
    cfg_7["reglas"]["ventanas"]["prediccion_dias"] = 7
    cliente_7 = TestClient(crear_app(cfg_7))
    cuotas_7 = len(cliente_7.get(f"/api/clientes/{ref}").json()["importe"]["cuotas"])
    assert cuotas_7 <= 1

    # 2) En piloto, bajar piloto_dias de 14 a 7 hace que la ventana madure antes
    impaga = [_cuota(1, "2026-11-02")]
    assert piloto.evento_en_ventana(impaga, "2026-11-01", "2026-11-15", cfg) == ("en_seguimiento", None)
    cfg_piloto_7 = copy.deepcopy(cfg)
    cfg_piloto_7["reglas"]["ventanas"]["piloto_dias"] = 7
    assert piloto.evento_en_ventana(impaga, "2026-11-01", "2026-11-15", cfg_piloto_7) == ("evaluado", True)

    # 3) Demo + importador con ventana de 7 días genera 1 cuota por contrato y pasa auditoría
    cfg_piloto_7["reglas"]["ventanas"]["prediccion_dias"] = 7
    carpeta_7 = demo.generar(tmp_path / "demo_7d_pred", cfg_piloto_7, hoy=dt.date(2026, 11, 25))
    res = importar(cfg_piloto_7, carpeta_7)
    assert res["cuotas_predichas"] == 492
    assert all(v["ok"] for v in res["modelo"]["verificaciones"])


def test_cambiar_porcentaje_alertas_cambia_demo_importar_y_bandeja(cfg, tmp_path):
    cfg_10 = copy.deepcopy(cfg)
    cfg_10["reglas"]["alertas"]["porcentaje_alertas"] = 0.10
    carpeta = demo.generar(tmp_path / "demo_10pct", cfg_10, hoy=dt.date(2026, 11, 25))
    res = importar(cfg_10, carpeta)
    assert res["alertas"] == 50  # ceil(0.10 * 492)
    assert all(v["ok"] for v in res["modelo"]["verificaciones"])

    cliente = TestClient(crear_app(cfg_10))
    conteos = cliente.get("/api/bandeja").json()["conteos"]
    assert conteos["atrasados"] + conteos["sorpresas"] == 50 + 20


def test_cambiar_niveles_riesgo_y_recarga_en_caliente(tmp_path, base_demo, monkeypatch):
    db_copia = tmp_path / "pulse.db"
    shutil.copy(base_demo, db_copia)
    cfg_archivo = tmp_path / "config.yaml"
    datos_yaml = yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf-8"))
    datos_yaml["datos"]["base"] = str(db_copia)
    datos_yaml["datos"]["negocio"] = str(tmp_path / "sin_negocio.yaml")
    cfg_archivo.write_text(yaml.safe_dump(datos_yaml, sort_keys=False), encoding="utf-8")

    monkeypatch.setenv("PULSE_CONFIG", str(cfg_archivo))
    cliente = TestClient(crear_app())
    ref = cliente.get("/api/bandeja").json()["casos"][0]["ref"]
    ficha_antes = cliente.get(f"/api/clientes/{ref}").json()
    assert ficha_antes["riesgo"]["nivel"] == "Muy alto"
    assert len(ficha_antes["importe"]["cuotas"]) == 2

    # Editar config.yaml en disco sin reiniciar la app ni tocar código
    time.sleep(0.02)
    datos_yaml["reglas"]["niveles_riesgo"] = {"muy_alto": 0.999, "alto": 0.995, "medio": 0.99}
    datos_yaml["reglas"]["ventanas"]["prediccion_dias"] = 7
    cfg_archivo.write_text(yaml.safe_dump(datos_yaml, sort_keys=False), encoding="utf-8")

    ficha_despues = cliente.get(f"/api/clientes/{ref}").json()
    assert ficha_despues["riesgo"]["nivel"] == "Bajo"
    assert len(ficha_despues["importe"]["cuotas"]) <= 1


def test_cli_reglas_mostrar_y_validacion(tmp_path, capsys):
    assert reglas.main(["--mostrar"]) == 0
    salida = capsys.readouterr().out
    assert "Evento 'nuevo atraso'" in salida and "umbral_dias_atraso: 7" in salida

    invalido = tmp_path / "bad.yaml"
    datos_yaml = yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf-8"))
    datos_yaml["reglas"]["alertas"]["porcentaje_alertas"] = 1.5
    invalido.write_text(yaml.safe_dump(datos_yaml), encoding="utf-8")
    assert reglas.main(["--mostrar", "--config", str(invalido)]) == 1
