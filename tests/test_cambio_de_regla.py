"""Cambiar la regla del reto solo con parámetros: pipeline → importación → entrega, sobre datos FICTICIOS."""
import copy
import csv
import datetime as dt
import math

import pytest

pytest.importorskip("sklearn", reason="instala modelo/requirements.txt para probar el modelo")

from app import RAIZ, cargar_config, entrega, excel, reglas
from app.importar import importar
from modelo import predecir, sintetico

CONTRATOS = 80
PRESETS = RAIZ / "reglas"
REGLAS = ["umbral-5-dias", "umbral-10-dias", "horizonte-7-dias", "horizonte-21-dias", "solo-contratos-antiguos",
          "sin-refinanciados", "todas-las-cuotas", "al-menos-2-cuotas", "ponderado-por-atraso", "primer-pago",
          "refinanciada-es-evento", "alertas-10", "alertas-30"]


def leer(ruta):
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def base_de_pruebas(carpeta) -> dict:
    """La configuración del proyecto, con una base temporal: nunca la del equipo."""
    cfg = cargar_config()
    cfg["datos"]["base"] = str(carpeta / "datos_locales" / "pulse.db")
    cfg["datos"]["negocio"] = str(carpeta / "sin_negocio.yaml")
    cfg["modelo"]["repeticiones_bootstrap"] = 10
    return cfg


def esperados_del_excel(ruta, cfg) -> dict[str, list[dict]]:
    """Contratos y cuotas elegibles calculados aparte del modelo, directamente desde el Excel."""
    corte = dt.date.fromisoformat(cfg["reglas"]["fecha_corte"])
    por_cliente = {}
    for f in excel.leer_excel(ruta, con_comentario=True):
        por_cliente.setdefault(f["cliente"], []).append(
            {**f, "codigo_cliente": f["cliente"], "vence": f["fecha_esperada"]})
    salida = {}
    for cliente, filas in por_cliente.items():
        dias = lambda f: (dt.date.fromisoformat(f["vence"]) - corte).days
        cuentan = reglas.elegibles([f for f in filas if 0 < dias(f) <= cfg["reglas"]["horizonte_dias"]],
                                   [f for f in filas if dias(f) <= 0], cfg)
        if cuentan:
            salida[cliente] = cuentan
    return salida


@pytest.fixture(scope="module")
def datos(tmp_path_factory):
    carpeta = tmp_path_factory.mktemp("ficticio")
    return sintetico.generar(carpeta, base_de_pruebas(carpeta), contratos=CONTRATOS, semilla=11)


def test_hay_presets_validos_y_el_original_conserva_la_regla_v181():
    assert (PRESETS / "reto-original.yaml").is_file() and len(list(PRESETS.glob("*.yaml"))) >= 4
    cfg = cargar_config()
    r = reglas.con_preset(cfg, PRESETS / "reto-original.yaml")["reglas"]
    assert (r["umbral_evento_dias"], r["horizonte_dias"], r["fraccion_alertas"], r["transformacion"]) == (
        7, 14, 0.2, [0.03, 0.92])
    assert r["evento"]["agregacion"] == "alguna" and r["filtro_elegibilidad"] == [] and r["version_modelo"] == "v18.1"
    for preset in PRESETS.glob("*.yaml"):
        nueva = reglas.con_preset(cfg, preset)["reglas"]
        assert nueva["id"] == preset.stem
        # Solo el preset de la regla que anuncie Millennium puede marcarse como incorporado.
        assert preset.stem == "regla-anunciada" or not nueva["cambio_anunciado_incorporado"]


def test_un_preset_con_un_parametro_mal_escrito_se_rechaza(tmp_path):
    mal = tmp_path / "mal.yaml"
    mal.write_text("reglas: {umbral_dias: 5}\n", encoding="utf-8")
    with pytest.raises(reglas.ReglasInvalidas, match="umbral_dias"):
        reglas.con_preset(cargar_config(), mal)


@pytest.mark.parametrize("nombre", REGLAS)
def test_cada_regla_recorre_modelo_importacion_y_entrega(nombre, datos, tmp_path, monkeypatch, capsys):
    cfg = reglas.con_preset(base_de_pruebas(tmp_path), PRESETS / f"{nombre}.yaml")
    r = cfg["reglas"]
    salida = tmp_path / "salida"
    resumen = predecir.ejecutar(cfg, excel=datos["excel"], gps=datos["gps"], salida=salida, rapido=True)
    assert resumen["pruebas_fuga"]["todas_pasan"] and resumen["regla"]["id"] == nombre

    # La entrega trae exactamente los contratos elegibles según la regla, calculados aparte desde el Excel.
    esperados = esperados_del_excel(datos["excel"], cfg)
    filas = leer(salida / "entrega.csv")
    probabilidad = {f["codigo_cliente"]: float(f["probabilidad"]) for f in filas}
    assert set(probabilidad) == set(esperados) and len(filas) == len(probabilidad)
    assert all(0 <= p <= 1 for p in probabilidad.values())

    # Alertas: la fracción de la regla.
    alertas = math.ceil(r["fraccion_alertas"] * len(filas) - 1e-9)
    assert resumen["alertas"] == alertas == len(leer(salida / "bandeja_cobranzas.csv"))

    # Cuotas predichas: las elegibles de la ventana; la probabilidad del contrato sale de ellas.
    cuotas = {}
    for f in leer(salida / "prediccion_por_cuota.csv"):
        cuotas.setdefault(f["cli"], []).append(f)
    base, factor = r["transformacion"]
    for cliente, propias in cuotas.items():
        assert sorted(q["vence"] for q in propias) == sorted(q["vence"] for q in esperados[cliente])
        assert probabilidad[cliente] == pytest.approx(
            base + factor * reglas.agregar([q["p"] for q in propias], cfg), abs=1e-9)

    if nombre == "solo-contratos-antiguos":
        assert all(float(q["n_cuota"]) >= 20 for propias in cuotas.values() for q in propias)
        assert len(filas) < CONTRATOS
    if nombre == "sin-refinanciados":
        assert len(filas) < CONTRATOS
    if nombre == "ponderado-por-atraso":
        assert "peso" in leer(salida / "oof_validacion.csv")[0]

    # La app importa la salida: todas sus verificaciones pasan, también la de que calcula los mismos eventos.
    importado = importar(cfg, salida)
    verificaciones = {v["nombre"]: v for v in importado["modelo"]["verificaciones"]}
    assert not [n for n, v in verificaciones.items() if not v["ok"]]
    assert "Los eventos calculados por la app coinciden con los del modelo" in verificaciones
    assert importado["contratos"] == len(filas)

    # Validación estructural de la entrega frente al Excel.
    monkeypatch.setattr(entrega, "cargar_config", lambda: cfg)
    argumentos = ["--entrega", str(salida / "entrega.csv"), "--excel", str(datos["excel"]),
                  "--salida", str(tmp_path / "FINAL.csv")]
    assert entrega.main(argumentos) == 0, capsys.readouterr()


def test_aviso_visible_si_la_regla_simple_iguala_al_modelo_sin_bloquear(datos, tmp_path, monkeypatch):
    from modelo.pulse import validacion

    original = validacion.validar

    def con_regla_simple_ganadora(*a, **k):
        v = original(*a, **k)
        v.resumen.loc["regla_simple", "recall_top20"] = 1.0
        return v

    monkeypatch.setattr(validacion, "validar", con_regla_simple_ganadora)
    resumen = predecir.ejecutar(base_de_pruebas(tmp_path), excel=datos["excel"], gps=datos["gps"],
                                salida=tmp_path / "s", rapido=True)
    assert resumen["regla_simple_gana"] and (tmp_path / "s" / "entrega.csv").is_file()
    texto = predecir.texto_resumen(resumen)
    assert "⚠️ ATENCIÓN" in texto and "regla simple" in texto
    # El aviso se repite al final, donde se mira.
    assert texto.rstrip().splitlines()[-1].startswith("⚠️ ATENCIÓN")


def test_la_plantilla_no_sirve_si_la_regla_cambia_los_elegibles(datos, tmp_path, capsys):
    codigo = predecir.main(["--excel", str(datos["excel"]), "--plantilla", str(datos["plantilla"]), "--rapido",
                            "--regla", str(PRESETS / "solo-contratos-antiguos.yaml"), "--salida", str(tmp_path / "s")])
    error = capsys.readouterr().err
    assert codigo == 1 and "--sin-plantilla" in error


def test_el_mismo_corte_con_la_regla_original_no_cambia_al_aplicar_su_preset(datos, tmp_path):
    ruta = lambda cfg, d: predecir.ejecutar(cfg, excel=datos["excel"], gps=datos["gps"], salida=tmp_path / d,
                                            rapido=True)["entrega"]
    sin = ruta(base_de_pruebas(tmp_path), "a")
    con_preset = ruta(reglas.con_preset(base_de_pruebas(tmp_path), PRESETS / "reto-original.yaml"), "b")
    assert open(sin, "rb").read() == open(con_preset, "rb").read()


def test_la_configuracion_no_se_modifica_al_aplicar_un_preset():
    cfg = cargar_config()
    antes = copy.deepcopy(cfg)
    reglas.con_preset(cfg, PRESETS / "todas-las-cuotas.yaml")
    assert cfg == antes


def test_importar_y_entrega_aceptan_el_preset_sin_editar_config(datos, tmp_path, monkeypatch, capsys):
    from app import importar as modulo_importar

    preset = PRESETS / "alertas-30.yaml"
    salida = tmp_path / "salida"
    assert predecir.main(["--excel", str(datos["excel"]), "--gps", str(datos["gps"]), "--rapido",
                          "--regla", str(preset), "--salida", str(salida)]) == 0
    cfg = base_de_pruebas(tmp_path)
    monkeypatch.setattr(modulo_importar, "cargar_config", lambda: copy.deepcopy(cfg))
    monkeypatch.setattr(entrega, "cargar_config", lambda: copy.deepcopy(cfg))
    # Sin el preset, las salidas no corresponden a la regla vigente y se rechazan.
    assert modulo_importar.main(["--desde", str(salida)]) == 1
    assert modulo_importar.main(["--desde", str(salida), "--regla", str(preset)]) == 0, capsys.readouterr()
    assert entrega.main(["--entrega", str(salida / "entrega.csv"), "--excel", str(datos["excel"]),
                         "--salida", str(tmp_path / "F.csv"), "--regla", str(preset)]) == 0, capsys.readouterr()
