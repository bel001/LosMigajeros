import pytest

from app import cargar_config, dominio

CORTES = cargar_config()["niveles"]


@pytest.mark.parametrize("p, esperado", [
    (1.0, "Muy alto"), (0.85, "Muy alto"), (0.8499, "Alto"), (0.60, "Alto"), (0.5999, "Medio"),
    (0.30, "Medio"), (0.2999, "Bajo"), (0.0, "Bajo"),
])
def test_mapeo_de_niveles(p, esperado):
    assert dominio.nivel(p, CORTES) == esperado


def test_nunca_se_muestra_certeza():
    assert dominio.porcentaje(1.0) == dominio.porcentaje(0.96) == "más de 95 %"
    assert dominio.porcentaje(0.95) == "95 %" and dominio.porcentaje(0.0) == "menos de 1 %"
    assert dominio.barra(1.0) == 0.95
    assert "100" not in dominio.tope_porcentajes("completó 100% de sus cuotas tarde")


def test_parser_de_la_ruta_de_rescate():
    texto = ("pagar 1 cuota vencida: 74% → ponerse al día: 61% → "
             "ponerse al día y adelantar la próxima cuota: 46%")
    pasos = dominio.parsear_ruta(texto)
    assert [p["paso"] for p in pasos] == [
        "pagar 1 cuota vencida", "ponerse al día", "ponerse al día y adelantar la próxima cuota"]
    assert [p["riesgo"] for p in pasos] == pytest.approx([0.74, 0.61, 0.46])
    assert dominio.parsear_ruta("paso: 12,5 % -> otro: <1%")[0]["riesgo"] == pytest.approx(0.125)


@pytest.mark.parametrize("texto", [None, "", "sin formato", "paso: alto", "a: 50% → b", "a: 150%"])
def test_ruta_ilegible_devuelve_none(texto):
    assert dominio.parsear_ruta(texto) is None


@pytest.mark.parametrize("entrada, salida", [
    ("ponerse al día: 61%", "ponerse al día"),
    ("ponerse al día (riesgo 61 %)", "ponerse al día"),
    ("Pagó tarde el 75 % de sus cuotas", "Pagó tarde parte de sus cuotas"),
    ("Sin cambios", "Sin cambios"),
])
def test_las_tarjetas_no_muestran_porcentajes(entrada, salida):
    assert dominio.sin_porcentajes(entrada) == salida


def test_perdida_esperada():
    assert dominio.perdida_esperada(0.5, 200, 2) == 200
    for faltante in [(None, 200, 2), (0.5, None, 2), (0.5, 200, 0), (0.5, 200, None)]:
        assert dominio.perdida_esperada(*faltante) is None


def test_las_plantillas_respetan_al_cliente():
    cfg = cargar_config()
    for guion in cfg["guiones"]:
        texto = " ".join([guion["whatsapp"], *guion["llamada"]])
        assert not dominio.terminos_en(texto, cfg["terminos_prohibidos"]), guion["id"]


@pytest.mark.parametrize("texto", ["uno · dos, con coma", "uno; dos, con coma", "uno | dos, con coma"])
def test_separa_los_motivos_secundarios(texto):
    assert dominio.separar_lista(texto) == ["uno", "dos, con coma"]
