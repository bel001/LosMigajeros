"""El día del cambio de regla: la regla vigente puede ser cualquiera, la plantilla puede dejar de servir y en la
carpeta de datos puede haber archivos viejos y nuevos. Datos FICTICIOS."""
import copy
import csv
import shutil

import pytest

pytest.importorskip("sklearn", reason="instala modelo/requirements.txt para probar el modelo")

from app import RAIZ, cargar_config, entrega, importar, reglas
from app.esquema import ErrorDeDatos
from conftest import config_del_equipo
from modelo import predecir, sintetico

CONTRATOS = 60
FILTRO = RAIZ / "reglas" / "solo-contratos-antiguos.yaml"


def configuracion(carpeta, base=None) -> dict:
    """Con la regla original; `base` permite usar otra, como la que tenga config.yaml."""
    cfg = copy.deepcopy(base) if base else cargar_config()
    cfg["datos"]["base"] = str(carpeta / "datos_locales" / "pulse.db")
    cfg["datos"]["negocio"] = str(carpeta / "sin_negocio.yaml")
    cfg["modelo"]["repeticiones_bootstrap"] = 10
    return cfg


def local_con_datos(carpeta, cfg):
    """Una carpeta datos_locales/ como la del equipo (sin marca de ficticio: se trata como real)."""
    e = sintetico.generar(carpeta / "origen", cfg, contratos=CONTRATOS, semilla=9)
    local = carpeta / "datos_locales"
    (local / "gps").mkdir(parents=True)
    rutas = {"excel": local / "millennium-cuotas-y-pagos-1nov.xlsx", "gps": local / "gps" / "gps_semanal_cache.csv",
             "plantilla": local / "plantilla_predicciones.csv"}
    for clave, destino in rutas.items():
        shutil.copy(e[clave], destino)
    return local, rutas


# ---------------------------------------------------------------- A2: la regla que esté en config.yaml
def test_la_regla_que_este_vigente_en_config_yaml_recorre_modelo_importacion_y_entrega(tmp_path, monkeypatch, capsys):
    cfg = configuracion(tmp_path, config_del_equipo())   # config.yaml tal cual, con la regla que tenga hoy
    local, rutas = local_con_datos(tmp_path, cfg)
    salida = local / "salidas" / cfg["reglas"]["id"]
    resumen = predecir.ejecutar(cfg, excel=rutas["excel"], gps=rutas["gps"], salida=salida, rapido=True)
    assert resumen["pruebas_fuga"]["todas_pasan"] and resumen["filas"] > 0
    importado = importar.importar(cfg, salida.resolve())
    assert not [v for v in importado["modelo"]["verificaciones"] if not v["ok"]]
    monkeypatch.setattr(entrega, "cargar_config", lambda: copy.deepcopy(cfg))
    assert entrega.main(["--sin-plantilla"]) == 0, capsys.readouterr()


# ---------------------------------------------------------------- A3: la plantilla ya no sirve
def test_la_entrega_se_genera_sin_plantilla_cuando_la_regla_cambia_los_elegibles(tmp_path, monkeypatch, capsys):
    cfg = configuracion(tmp_path)
    local, rutas = local_con_datos(tmp_path, cfg)      # la plantilla es la de la regla anterior
    nueva = reglas.con_preset(cfg, FILTRO)
    salida = local / "salidas" / "nueva"
    predecir.ejecutar(nueva, excel=rutas["excel"], gps=rutas["gps"], salida=salida, rapido=True)
    importar.importar(nueva, salida.resolve())
    monkeypatch.setattr(entrega, "cargar_config", lambda: copy.deepcopy(nueva))
    assert entrega.main([]) == 1
    error = capsys.readouterr()
    assert "--sin-plantilla" in error.err and "plantilla" in error.out.lower()
    assert not (local / "ENTREGA_FINAL.csv").exists()
    assert entrega.main(["--sin-plantilla"]) == 0, capsys.readouterr()
    with open(local / "ENTREGA_FINAL.csv", encoding="utf-8-sig") as f:
        filas = list(csv.DictReader(f))
    assert 0 < len(filas) < CONTRATOS and "Plantilla: no usada" in (local / "informe_entrega.md").read_text("utf-8")


def test_no_se_puede_pedir_plantilla_y_sin_plantilla_a_la_vez(tmp_path):
    with pytest.raises(SystemExit):
        entrega.main(["--sin-plantilla", "--plantilla", str(tmp_path / "x.csv")])


# ---------------------------------------------------------------- A4: archivos viejos y nuevos juntos
@pytest.fixture
def repetidos(tmp_path):
    cfg = configuracion(tmp_path)
    local, rutas = local_con_datos(tmp_path, cfg)
    otro_excel = local / "millennium-cuotas-y-pagos-8nov.xlsx"
    otra_plantilla = local / "plantilla_predicciones_nueva.csv"
    shutil.copy(rutas["excel"], otro_excel)
    shutil.copy(rutas["plantilla"], otra_plantilla)
    return cfg, local, rutas, otro_excel, otra_plantilla


def test_con_dos_excel_o_dos_plantillas_el_modelo_se_detiene_y_dice_cuales(repetidos):
    cfg, local, rutas, otro_excel, otra_plantilla = repetidos
    with pytest.raises(ErrorDeDatos) as error:
        predecir.entradas_locales(cfg)
    assert rutas["excel"].name in str(error.value) and otro_excel.name in str(error.value) and "--excel" in str(error.value)
    otro_excel.unlink()
    with pytest.raises(ErrorDeDatos) as error:
        predecir.entradas_locales(cfg)
    assert otra_plantilla.name in str(error.value) and "--plantilla" in str(error.value)
    # Si la plantilla no hace falta (se indicó otra o ninguna), no se exige resolver la duda.
    assert predecir.entradas_locales(cfg, necesarias={"excel", "gps"})["excel"] == rutas["excel"]


def test_el_comando_acepta_la_eleccion_explicita_y_muestra_los_archivos_usados(repetidos, monkeypatch, capsys):
    cfg, local, rutas, otro_excel, _ = repetidos
    monkeypatch.setattr(predecir, "cargar_config", lambda ruta=None: copy.deepcopy(cfg))
    assert predecir.main(["--rapido"]) == 1 and "varios" in capsys.readouterr().err.lower()
    assert predecir.main(["--rapido", "--excel", str(otro_excel), "--gps", str(rutas["gps"]), "--sin-plantilla",
                          "--salida", str(local / "s")]) == 0
    texto = capsys.readouterr().out
    assert otro_excel.name in texto and rutas["gps"].name in texto and "plantilla: ninguna" in texto


def test_una_sola_plantilla_y_un_solo_excel_siguen_funcionando_sin_argumentos(tmp_path):
    cfg = configuracion(tmp_path)
    _, rutas = local_con_datos(tmp_path, cfg)
    assert predecir.entradas_locales(cfg) == rutas


def test_importar_y_entregar_tampoco_eligen_un_excel_en_silencio(repetidos, monkeypatch, capsys):
    cfg, local, rutas, otro_excel, otra_plantilla = repetidos
    salida = local / "salidas" / "s"
    predecir.ejecutar(cfg, excel=rutas["excel"], gps=rutas["gps"], salida=salida, rapido=True)
    with pytest.raises(ErrorDeDatos, match="--excel"):
        importar.importar(cfg, salida.resolve())
    assert importar.importar(cfg, salida.resolve(), rutas["excel"])["contratos"] == CONTRATOS
    otra_plantilla.unlink()
    monkeypatch.setattr(entrega, "cargar_config", lambda: copy.deepcopy(cfg))
    assert entrega.main([]) == 1 and "--excel" in capsys.readouterr().err
    assert entrega.main(["--excel", str(rutas["excel"])]) == 0, capsys.readouterr()


# ---------------------------------------------------------------- reglas largas: no todos los cortes tienen datos
def corrida_larga(tmp_path, umbral, horizonte):
    cfg = configuracion(tmp_path)
    cfg["reglas"].update(umbral_evento_dias=umbral, horizonte_dias=horizonte, cuotas_por_contrato=None)
    e = sintetico.generar(tmp_path / "datos_locales" / "origen", cfg, contratos=200, semilla=3)
    salida = tmp_path / "datos_locales" / "salidas" / "larga"
    return cfg, e, salida, predecir.ejecutar(cfg, excel=e["excel"], gps=e["gps"], salida=salida, rapido=True)


@pytest.mark.parametrize("umbral, horizonte", [(15, 14), (10, 21)])
def test_con_reglas_largas_valida_en_los_cortes_que_tienen_datos_y_avisa(tmp_path, umbral, horizonte, monkeypatch,
                                                                          capsys):
    cfg, e, salida, r = corrida_larga(tmp_path, umbral, horizonte)
    assert 1 <= len(r["cortes_validacion"]) < cfg["reglas"]["cortes_validacion"]
    assert any("cortes de validación" in a for a in r["avisos"]) and r["pruebas_fuga"]["todas_pasan"]
    importado = importar.importar(cfg, salida.resolve())
    assert not [v for v in importado["modelo"]["verificaciones"] if not v["ok"]]
    monkeypatch.setattr(entrega, "cargar_config", lambda: copy.deepcopy(cfg))
    argumentos = ["--entrega", str(salida / "entrega.csv"), "--excel", str(e["excel"]),
                  "--salida", str(tmp_path / "F.csv")]
    assert entrega.main(argumentos) == 0, capsys.readouterr()


def test_si_ningun_corte_tiene_datos_se_detiene_y_lo_explica(tmp_path):
    with pytest.raises(ErrorDeDatos, match="historia"):
        corrida_larga(tmp_path, 35, 14)
    assert not (tmp_path / "datos_locales" / "salidas" / "larga" / "entrega.csv").exists()


def test_la_regla_original_valida_en_los_mismos_tres_cortes(tmp_path):
    cfg = configuracion(tmp_path)
    _, rutas = local_con_datos(tmp_path, cfg)
    r = predecir.ejecutar(cfg, excel=rutas["excel"], gps=rutas["gps"], salida=tmp_path / "s", rapido=True)
    assert r["cortes_validacion"] == ["2026-09-28", "2026-10-05", "2026-10-12"]
    assert not any("cortes de validación" in a for a in r["avisos"])
