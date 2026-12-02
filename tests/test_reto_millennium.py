"""Regresión de entregables, corte temporal y evidencia no fabricada; datos ficticios."""
from __future__ import annotations

import copy
import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from pipeline import cargar_config, load_db
from pipeline.entregas import preparar
from pipeline.load_kaggle import cargar_data_kaggle, parse_model
from pipeline.reto import (
    etiquetar_cuotas, leer_csv, normalizar, preparar_entrega_2, ranking_contratos,
    recall_oficial_contratos, recall_oficial_cuotas, validar_entrega_1, ventana_gps_nueva,
    verificar_huellas,
)


@pytest.fixture
def cfg():
    c = copy.deepcopy(cargar_config())
    c["reto"]["entregable_1"].update(filas=4, top_k=1)
    c["reto"]["entregable_2"].update(filas=4)
    return c


@pytest.fixture
def contratos():
    return pd.DataFrame({"codigo_cliente": ["C04", "C02", "C01", "C03"],
                         "fecha_corte": ["2026-11-01"] * 4,
                         "probabilidad": ["0.1", "0.8", "0.8", "0.3"]})


@pytest.fixture
def cuotas():
    return pd.DataFrame({"cli": ["C01", "C01", "C02", "C02", "C03"],
                         "n_cuota": ["1", "2", "1", "2", "1"],
                         "vence": ["2026-11-02", "2026-11-09"] * 2 + ["2026-11-02"],
                         "p": ["0.1", "0.2", "0.3", "0.4", "0.9"]})


@pytest.fixture
def plantilla(cuotas):
    t = cuotas.iloc[[3, 0, 2, 1]].rename(columns={"cli": "codigo_cliente", "vence": "fecha_vencimiento", "p": "probabilidad"}).reset_index(drop=True)
    t["probabilidad"] = ""
    return t


def test_entregable_1_formato_y_desempate(cfg, contratos):
    assert validar_entrega_1(contratos, contratos, cfg)["top_k"] == 1
    assert ranking_contratos(contratos, 1)["codigo_cliente"].tolist() == ["C01"]
    assert recall_oficial_contratos(contratos.assign(evento=[0, 0, 1, 0]), cfg) == 1


@pytest.mark.parametrize("valor", ["nan", "inf", "-0.1", "1.1", "", "0,2"])
def test_probabilidades_invalidas(cfg, contratos, valor):
    t = contratos.copy()
    t.loc[0, "probabilidad"] = valor
    with pytest.raises(ValueError):
        validar_entrega_1(t, contratos, cfg)


def test_entregable_1_conjunto_exacto(cfg, contratos):
    t = contratos.copy()
    t.loc[0, "codigo_cliente"] = "OTRO"
    with pytest.raises(ValueError, match="códigos"):
        validar_entrega_1(t, contratos, cfg)


def test_entregable_1_corte_no_se_actualiza(cfg, contratos):
    t = contratos.assign(fecha_corte="2026-11-08")
    with pytest.raises(ValueError, match="fecha_corte"):
        validar_entrega_1(t, contratos, cfg)


def test_entregable_2_conserva_plantilla_y_score_por_cuota(cfg, cuotas, plantilla):
    salida, informe = preparar_entrega_2(cuotas, plantilla, cfg)
    assert list(salida.columns) == list(plantilla.columns)
    assert salida["codigo_cliente"].tolist() == plantilla["codigo_cliente"].tolist()
    assert salida["probabilidad"].tolist() == [0.4, 0.1, 0.3, 0.2]
    assert informe["clientes"] == 2 and informe["ranking_pendiente"]
    assert "pendiente" in informe["evidencia_temporal"]


def test_entregable_2_admite_clave_cliente_vencimiento(cfg, cuotas, plantilla):
    salida, _ = preparar_entrega_2(cuotas, plantilla.drop(columns="n_cuota"), cfg)
    assert salida["probabilidad"].tolist() == [0.4, 0.1, 0.3, 0.2]


def test_entregable_2_rechaza_plantilla_vieja(cfg, cuotas, plantilla):
    with pytest.raises(ValueError, match="cuotas"):
        preparar_entrega_2(cuotas, plantilla.iloc[:3], cfg)


def test_entregable_2_no_rellena_ausentes(cfg, cuotas, plantilla):
    with pytest.raises(ValueError, match="Faltan predicciones"):
        preparar_entrega_2(cuotas.iloc[1:], plantilla, cfg)


def test_entregable_2_no_duplicados(cfg, cuotas, plantilla):
    with pytest.raises(ValueError, match="repetidas"):
        preparar_entrega_2(pd.concat([cuotas, cuotas.iloc[:1]]), plantilla, cfg)


@pytest.mark.parametrize("fecha", ["2026-11-02", "2026-11-08", "2026-11-09"])
def test_cuota_temprana_no_puede_usar_gps_posterior(cfg, cuotas, plantilla, fecha):
    with pytest.raises(ValueError, match="Fuga temporal"):
        preparar_entrega_2(cuotas.assign(fecha_max_datos=fecha), plantilla, cfg)


def test_predicciones_anteriores_siguen_siendo_validas(cfg, cuotas, plantilla):
    _, informe = preparar_entrega_2(cuotas.assign(fecha_max_datos="2026-11-01T23:59:59"), plantilla, cfg)
    assert "compatibles" in informe["evidencia_temporal"]


def test_fecha_corte_posterior_rechazada(cfg, cuotas, plantilla):
    with pytest.raises(ValueError, match="posterior"):
        preparar_entrega_2(cuotas.assign(fecha_corte="2026-11-09"), plantilla, cfg)


def test_no_asumir_cupo_de_702_cuotas(cfg, cuotas):
    with pytest.raises(ValueError, match="confirmar"):
        recall_oficial_cuotas(cuotas, cfg)


def test_etiqueta_distingue_seis_siete_impagas_y_refinanciadas(cfg):
    t = pd.DataFrame({"fecha_vencimiento": ["2026-11-02"] * 6,
                      "fecha_pago_completo": ["2026-11-08", "2026-11-09", "", "", "2026-12-01", "2026-11-09"],
                      "estado": ["Pagada", "Pagada", "Pendiente", "Refinanciada", "Pagada", "Refinanciada"]})
    y = etiquetar_cuotas(t, cfg, "2026-11-30")
    assert y.iloc[[0, 1, 2, 4, 5]].tolist() == [0, 1, 1, 1, 1]
    assert pd.isna(y.iloc[3])
    with pytest.raises(ValueError, match="30/11"):
        etiquetar_cuotas(t, cfg, "2026-11-29")


def test_gps_solo_semana_nueva(cfg):
    assert ventana_gps_nueva(cfg, "2026-11-02", "2026-11-08") == ("2026-11-02", "2026-11-08")
    with pytest.raises(ValueError, match="caché"):
        ventana_gps_nueva(cfg, "2026-09-01", "2026-11-08")


def escribir_resultados(carpeta, contratos):
    carpeta.mkdir()
    contratos.to_csv(carpeta / "entrega.csv", index=False)
    (carpeta / "auditoria_final.json").write_text(json.dumps({"modelo": "M3_pagos_gps·logistica", "version": "ficticia", "gps_origen": "ficticio"}), encoding="utf-8")
    pd.DataFrame({"modelo": ["M3_pagos_gps·logistica", "M1_pagos·logistica", "regla_simple"],
                  "corte": ["2026-10-01"] * 3, "recall_top20": [0.5, 0.5, 0.25],
                  "pr_auc": [0.4, 0.3, 0.2], "moras": [4, 4, 4]}).to_csv(carpeta / "backtest.csv", index=False)


def test_importador_no_fabrica_ubicaciones_historial_evidencia(tmp_path, cfg, contratos):
    carpeta = tmp_path / "resultados"
    escribir_resultados(carpeta, contratos)
    cfg["salidas"]["carpeta"] = str(tmp_path / "salidas")
    tablas, documentos = cargar_data_kaggle(carpeta, cfg)
    assert len(tablas["alertas"]) == 4
    assert tablas["alertas"]["en_top"].sum() == 1
    assert tablas["alertas"][["lat", "lon", "pct_cobertura", "dias_sin_senal"]].isna().all().all()
    assert tablas["historial"].empty and documentos["evidencia"] == []
    assert tablas["metricas_modelos"]["pr_auc_global"].isna().all()
    assert documentos["comparacion"]["ic_bajo_pp"] is None
    assert parse_model("M3_pagos_gps·hgb") == ("pagos_gps", "hgb")


def test_batch_pendiente_no_fabrica_entregable_2(tmp_path, cfg, contratos):
    origen = tmp_path / "resultados"
    escribir_resultados(origen, contratos)
    plantilla = tmp_path / "plantilla.csv"
    contratos.to_csv(plantilla, index=False)
    cfg["reto"]["entregable_1"]["plantilla"] = str(plantilla)
    salida = tmp_path / "salida"
    informe = preparar(cfg, origen, salida, tmp_path / "ausente.csv")
    assert informe["entregable_2"]["estado"] == "pendiente_plantilla"
    assert not (salida / "entregable_2.csv").exists()
    assert len(leer_csv(salida / "entregable_1.csv")) == 4


def test_api_entregas_filtros_y_detalle_sin_historial(tmp_path, cfg, contratos, monkeypatch):
    from backend import main
    carpeta = tmp_path / "resultados"
    escribir_resultados(carpeta, contratos)
    cfg["salidas"]["carpeta"] = str(tmp_path / "salidas")
    cfg["salidas"]["base_datos"] = str(tmp_path / "demo.db")
    tablas, documentos = cargar_data_kaggle(carpeta, cfg)
    load_db.guardar(cfg, tablas, documentos)
    monkeypatch.setattr(main, "cfg", cfg)
    with TestClient(main.app) as client:
        assert client.get("/api/reto").json()["reglas"]["entregable_2"]["filas"] == 4
        assert client.get("/api/entregas/2.csv").status_code == 409
        respuesta = client.get("/api/alertas?riesgo=alto")
        assert respuesta.status_code == 200 and respuesta.json()["total"] == 1
        assert respuesta.headers["cache-control"] == "no-store"
        detalle = client.get("/api/contrato/C01").json()
        assert detalle["historial"] == [] and detalle["alerta"]["lat"] is None
        assert client.get("/api/contrato/NO_EXISTE").status_code == 404


def test_leer_csv_preserva_ceros_a_la_izquierda(tmp_path):
    archivo = tmp_path / "entrada.csv"
    archivo.write_text("codigo_cliente,probabilidad\n0001,0.7\n", encoding="utf-8")
    assert leer_csv(archivo).iloc[0]["codigo_cliente"] == "0001"


def test_huellas_no_permiten_importar_archivos_modificados(tmp_path):
    (tmp_path / "entrega.csv").write_text("contenido modificado", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256"):
        verificar_huellas(tmp_path, {"sha256_archivos": {"entrega.csv": "0" * 64}}, ["entrega.csv"])


def test_batch_exporta_ambas_entregas_y_descarga(tmp_path, cfg, contratos, cuotas, plantilla, monkeypatch):
    from backend import main
    origen = tmp_path / "resultados"
    escribir_resultados(origen, contratos)
    cuotas.to_csv(origen / "prediccion_por_cuota.csv", index=False)
    plantilla1, plantilla2 = tmp_path / "plantilla1.csv", tmp_path / "plantilla2.csv"
    contratos.to_csv(plantilla1, index=False)
    plantilla.to_csv(plantilla2, index=False)
    cfg["reto"]["entregable_1"]["plantilla"] = str(plantilla1)
    cfg["salidas"]["carpeta"] = str(tmp_path)
    salida = tmp_path / "entregas"
    informe = preparar(cfg, origen, salida, plantilla2)
    assert informe["entregable_2"]["estado"] == "preparado_revisar_trazabilidad"
    descargada = leer_csv(salida / "entregable_2.csv")
    assert descargada["codigo_cliente"].tolist() == plantilla["codigo_cliente"].tolist()
    assert pd.to_numeric(descargada["probabilidad"]).tolist() == [0.4, 0.1, 0.3, 0.2]
    monkeypatch.setattr(main, "cfg", cfg)
    with TestClient(main.app) as cliente:
        r = cliente.get("/api/entregas/2.csv")
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        assert "attachment" in r.headers["content-disposition"]


def test_metrica_cuotas_usa_dos_scores_por_cliente(cfg, cuotas, plantilla):
    salida, _ = preparar_entrega_2(cuotas, plantilla, cfg)
    cfg["reto"]["entregable_2"].update(top_k=1, desempate_confirmado=True)
    salida["evento"] = [1, 0, 0, 1]
    assert recall_oficial_cuotas(salida, cfg) == 0.5


def test_cuota_fuera_de_ventana_rechazada(cfg, cuotas, plantilla):
    cuotas.loc[0, "vence"] = "2026-11-16"
    with pytest.raises(ValueError, match="2 al 15"):
        preparar_entrega_2(cuotas, plantilla, cfg)


def test_refinanciada_sin_etiqueta_no_se_evalua_como_impaga(cfg, cuotas, plantilla):
    salida, _ = preparar_entrega_2(cuotas, plantilla, cfg)
    cfg["reto"]["entregable_2"].update(top_k=1, desempate_confirmado=True)
    salida["evento"] = [1, 0, pd.NA, 1]
    with pytest.raises(ValueError):
        recall_oficial_cuotas(salida, cfg)


def test_numero_de_cuota_decimal_coincide_con_entero_y_conserva_ceros():
    tabla = normalizar(pd.DataFrame({"codigo_cliente": ["A", "B", "C"], "n_cuota": ["50.0", "50", "007.0"]}))
    assert list(tabla["n_cuota"]) == ["50", "50", "007"]
