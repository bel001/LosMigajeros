"""El modelo completo (modelo/pulse) sobre datos FICTICIOS con la misma estructura que los reales."""
import csv
import gzip
import json
import re
import time

import pytest
import yaml

pytest.importorskip("sklearn", reason="instala modelo/requirements.txt para probar el modelo")

import openpyxl

from app import cargar_config
from app.importar import importar
from modelo import predecir, sintetico
from modelo.pulse import gps as modulo_gps

CONTRATOS = 70
SALIDAS = {"entrega.csv", "prediccion_por_cuota.csv", "backtest.csv", "backtest_sorpresas.csv",
           "bandeja_cobranzas.csv", "sorpresas.csv", "importancia.csv", "calibracion.csv", "equidad.csv",
           "equidad_noche.csv", "oof_validacion.csv", "incertidumbre_gps.csv", "pruebas_fuga.csv",
           "ajuste_probabilidades.csv", "auditoria_final.json"}


def leer(ruta):
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def corrida(tmp_path_factory):
    raiz = tmp_path_factory.mktemp("modelo")
    cfg = cargar_config()
    cfg["reglas"]["contratos_esperados"] = CONTRATOS
    cfg["modelo"]["repeticiones_bootstrap"] = 100
    entradas = sintetico.generar(raiz / "entradas", cfg, contratos=CONTRATOS, semilla=7)
    inicio = time.perf_counter()
    resumen = predecir.ejecutar(cfg, excel=entradas["excel"], gps=entradas["gps"],
                                plantilla=entradas["plantilla"], salida=raiz / "salida")
    return {"cfg": cfg, "entradas": entradas, "salida": raiz / "salida", "resumen": resumen,
            "segundos": time.perf_counter() - inicio}


def _config(corrida, carpeta):
    ruta = carpeta / "config.yaml"
    ruta.write_text(yaml.safe_dump(corrida["cfg"], allow_unicode=True), encoding="utf-8")
    return ruta


def test_los_datos_ficticios_tienen_la_estructura_real_y_codigos_de_4_digitos(corrida):
    hoja = openpyxl.load_workbook(corrida["entradas"]["excel"], read_only=True)["Cuotas y pagos"]
    filas = list(hoja.iter_rows(values_only=True))
    assert list(filas[0]) == sintetico.ENCABEZADOS_EXCEL
    assert all(re.fullmatch(r"CLI\d{4}", f[0]) for f in filas[1:])
    assert list(leer(corrida["entradas"]["gps"])[0]) == sintetico.COLUMNAS_GPS


def test_corre_completo_en_menos_de_un_minuto_y_escribe_las_salidas_del_cuaderno(corrida):
    assert corrida["segundos"] < 60
    assert SALIDAS <= {p.name for p in corrida["salida"].iterdir()}


def test_la_entrega_llena_la_plantilla_sin_cambiar_su_formato(corrida):
    plantilla = corrida["entradas"]["plantilla"].read_bytes()
    entrega = (corrida["salida"] / "entrega.csv").read_bytes()
    assert entrega.startswith(b"\xef\xbb\xbf") and b"\r\n" not in entrega
    originales = plantilla.decode("utf-8-sig").splitlines()
    escritas = entrega.decode("utf-8-sig").splitlines()
    assert escritas[0] == originales[0] == "codigo_cliente,fecha_corte,probabilidad"
    assert [l.rsplit(",", 1)[0] for l in escritas] == [l.rsplit(",", 1)[0] for l in originales]


def test_una_fila_por_contrato_con_probabilidades_validas(corrida):
    filas = leer(corrida["salida"] / "entrega.csv")
    assert len(filas) == len({f["codigo_cliente"] for f in filas}) == CONTRATOS
    assert all(0 <= float(f["probabilidad"]) <= 1 for f in filas)
    assert {f["fecha_corte"] for f in filas} == {corrida["cfg"]["reglas"]["fecha_corte"]}
    assert len({f["probabilidad"] for f in filas}) > CONTRATOS // 2      # el modelo distingue contratos


def test_las_pruebas_de_fuga_pasan_y_el_control_positivo_detecta(corrida):
    pruebas = {f["prueba"]: f for f in leer(corrida["salida"] / "pruebas_fuga.csv")}
    assert all(p["pasan"] == p["cortes"] and int(p["cortes"]) > 0 for p in pruebas.values())
    assert any(n.startswith("control positivo") for n in pruebas)
    assert corrida["resumen"]["pruebas_fuga"]["todas_pasan"]


def test_resumen_y_auditoria(corrida):
    r = corrida["resumen"]
    cfg = corrida["cfg"]
    assert r["regla"]["id"] == cfg["reglas"]["id"] and r["filas"] == CONTRATOS
    assert r["alertas"] == 14 and 0 <= r["recall_validacion"] <= 1 and r["segundos"] > 0
    auditoria = json.loads((corrida["salida"] / "auditoria_final.json").read_text(encoding="utf-8"))
    assert auditoria["estado"] == "CANDIDATA_NO_CERTIFICADA" and auditoria["plantilla_verificada"]
    assert auditoria["gps_origen"] == "cache_legacy_no_certificada"
    assert auditoria["modelo"] == "M3_pagos_gps·logistica"


def test_la_salida_se_importa_en_la_app_y_queda_marcada_como_ficticia(corrida, cfg):
    cfg["reglas"]["contratos_esperados"] = CONTRATOS
    resumen = importar(cfg, corrida["salida"])
    assert resumen["contratos"] == CONTRATOS and resumen["origen"] == "demo"
    assert not [v for v in resumen["modelo"]["verificaciones"] if v["critica"] and not v["ok"]]


def test_el_comando_imprime_el_resumen_sin_codigos_de_clientes(corrida, tmp_path, capsys):
    argumentos = ["--excel", str(corrida["entradas"]["excel"]), "--gps", str(corrida["entradas"]["gps"]),
                  "--salida", str(tmp_path / "s"), "--rapido", "--config", str(_config(corrida, tmp_path))]
    assert predecir.main(argumentos) == 0
    texto = capsys.readouterr().out
    for parte in ("Regla activa", "Recall de validación", "Filas", "Alertas", "Pruebas de fuga", "Tiempo total"):
        assert parte in texto
    assert not re.search(r"CLI\d", texto)


def test_una_plantilla_que_no_coincide_detiene_la_corrida_sin_entrega(corrida, tmp_path, capsys):
    lineas = corrida["entradas"]["plantilla"].read_text(encoding="utf-8-sig").splitlines()
    mala = tmp_path / "plantilla_predicciones.csv"
    mala.write_text("\n".join(lineas[:-1]) + "\n", encoding="utf-8-sig")
    codigo = predecir.main(["--excel", str(corrida["entradas"]["excel"]), "--plantilla", str(mala),
                            "--salida", str(tmp_path / "s"), "--rapido", "--config", str(_config(corrida, tmp_path))])
    error = capsys.readouterr().err
    assert codigo == 1 and "plantilla" in error.lower() and not re.search(r"CLI\d", error)
    assert not (tmp_path / "s" / "entrega.csv").exists()


def _json_crudo(carpeta, semana, comprimido):
    carpeta.mkdir(parents=True, exist_ok=True)
    posiciones = [{"t": f"{semana} 0{h}:00:00", "s": 30, "lat": -12.0, "lng": -77.0,
                   "sensores": {"Movimiento": "Sí", "Odómetro Total": f"{600 + h} km", "Potencia Señal": "90 %",
                                "Batería Ext": "14.0 v"}} for h in range(6, 9)]
    js = {"code": carpeta.name, "historial": {"items": [{"positions": posiciones}]},
          "eventos": {"items": [{"time": f"{semana}T10:00:00-05:00", "type": "unplugged", "message": "x"}]}}
    if comprimido:
        with gzip.open(carpeta / f"{semana}.json.gz", "wt", encoding="utf-8") as g:
            json.dump(modulo_gps.compactar(js), g)
    else:
        (carpeta / f"{semana}.json").write_text(json.dumps(js), encoding="utf-8")


def test_gps_desde_json_crudos_resume_por_semana_sin_coordenadas(tmp_path):
    cfg = cargar_config()
    _json_crudo(tmp_path / "gps_raw" / "U0001", "2026-10-19", comprimido=True)
    _json_crudo(tmp_path / "gps_raw" / "U0002", "2026-10-19", comprimido=False)
    tabla, origen = modulo_gps.cargar(tmp_path / "gps_raw", cfg, destino=tmp_path / "salida")
    assert origen == "raw_reprocesado" and sorted(tabla.unidad) == ["U0001", "U0002"]
    assert list(tabla.km) == [2.0, 2.0] and list(tabla.n_desconexion) == [1, 1]
    guardada = (tmp_path / "salida" / "gps_semanal_cache_v18_1.csv").read_text(encoding="utf-8")
    assert "lat" not in guardada.splitlines()[0] and "-12.0" not in guardada


def test_no_descarga_nada_sin_pedirlo_y_exige_la_clave_en_el_entorno(corrida, tmp_path, monkeypatch, capsys):
    def prohibido(*a, **k):
        raise AssertionError("no debe abrir conexiones")

    monkeypatch.setattr("urllib.request.urlopen", prohibido)
    monkeypatch.delenv("MILLENNIUM_API_KEY", raising=False)
    codigo = predecir.main(["--excel", str(corrida["entradas"]["excel"]), "--gps", str(tmp_path / "gps_raw"),
                            "--descargar", "--salida", str(tmp_path / "s"), "--rapido",
                            "--config", str(_config(corrida, tmp_path))])
    assert codigo == 1 and "MILLENNIUM_API_KEY" in capsys.readouterr().err


def test_el_rango_de_descarga_sale_de_los_datos(corrida):
    cfg = corrida["cfg"]
    semanas = modulo_gps.semanas_a_descargar(sintetico.leer_cuotas(corrida["entradas"]["excel"]), cfg)
    assert semanas[0][0].weekday() == 0 and len(semanas) >= 9
    assert str(semanas[-1][1].date()) == "2026-11-02"      # corte + 1: nada posterior al límite de información
