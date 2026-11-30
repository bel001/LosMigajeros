"""Las reglas del reto son parámetros de config.yaml → reglas, la misma fuente para el modelo y la app."""
import copy
import re
from pathlib import Path

import pytest

from app import RAIZ, cargar_config, eventos, reglas

CFG = cargar_config()


def con(**cambios) -> dict:
    cfg = copy.deepcopy(CFG)
    for clave, valor in cambios.items():
        if clave == "evento":
            cfg["reglas"]["evento"].update(valor)
        else:
            cfg["reglas"][clave] = valor
    return cfg


def test_la_regla_vigente_trae_todos_los_parametros_y_no_exige_un_numero_de_contratos():
    r = reglas.validar(CFG)
    assert r["contratos_esperados"] is None and r["filtro_elegibilidad"] == []
    assert r["evento"] == {"agregacion": "alguna", "k": 1, "refinanciada_es_evento": False,
                           "fraccionada_se_mide_hasta": "ultimo_pago", "ponderacion": None}
    assert r["niveles"] == {"muy_alto": 0.85, "alto": 0.60, "medio": 0.30} and "niveles" not in CFG
    assert r["cortes_validacion"] == 3 and r["top_preventivos"] == 20


@pytest.mark.parametrize("cambios", [
    {"evento": {"agregacion": "ninguna"}}, {"evento": {"agregacion": "al_menos_k", "k": 0}},
    {"evento": {"refinanciada_es_evento": "no"}}, {"evento": {"fraccionada_se_mide_hasta": "nunca"}},
    {"evento": {"ponderacion": "peso"}}, {"niveles": {"muy_alto": 0.5, "alto": 0.6, "medio": 0.3}},
    {"filtro_elegibilidad": [{"columna": "atraso", "op": ">", "valor": 1}]},       # dato posterior al corte
    {"filtro_elegibilidad": [{"columna": "n_cuota", "op": "~", "valor": 1}]},
    {"filtro_elegibilidad": [{"columna": "n_cuota", "op": "en", "valor": 3}]},     # «en» necesita una lista
    {"filtro_elegibilidad": [{"columna": "n_cuota", "op": ">=", "valor": "__import__('os')"}]},
    {"filtro_elegibilidad": [{"columna": "n_cuota", "op": ">=", "valor": 1, "ambito": "todo"}]},
    {"filtro_elegibilidad": {"columna": "n_cuota"}}, {"fecha_limite_observacion": "2026-10-01"},
])
def test_una_regla_mal_escrita_no_pasa(cambios):
    with pytest.raises(reglas.ReglasInvalidas):
        reglas.validar(con(**cambios))


@pytest.mark.parametrize("op,valor,esperado", [
    ("==", 10, True), ("!=", 10, False), (">", 9, True), (">", 10, False), (">=", 10, True), ("<", 11, True),
    ("<=", 9, False), ("en", [1, 10], True), ("no_en", [1, 10], False)])
def test_operadores_sobre_numeros(op, valor, esperado):
    assert reglas.cumple({"columna": "n_cuota", "op": op, "valor": valor}, {"n_cuota": 10}) is esperado


def test_operadores_sobre_texto_y_fechas_sin_distinguir_mayusculas():
    fila = {"comentario": "Refinanciada", "vence": "2026-11-05", "unidad": "API0001"}
    prueba = lambda columna, op, valor: reglas.cumple({"columna": columna, "op": op, "valor": valor}, fila)
    assert prueba("comentario", "contiene", "refinanc") and not prueba("comentario", "no_contiene", "REFINANCIADA")
    assert prueba("vence", "<=", "2026-11-05") and not prueba("vence", ">", "2026-11-05")
    assert prueba("unidad", "en", ["API0001"])
    assert reglas.cumple({"columna": "comentario", "op": "no_contiene", "valor": "x"}, {"comentario": None})


def test_elegibles_separa_condiciones_de_la_ventana_y_del_historial():
    historial = [{"n_cuota": 9, "comentario": "Refinanciada"}]
    ventana = [{"n_cuota": 10, "comentario": None}, {"n_cuota": 11, "comentario": None}]
    cfg = con(filtro_elegibilidad=[{"columna": "n_cuota", "op": ">=", "valor": 11}])
    assert [f["n_cuota"] for f in reglas.elegibles(ventana, historial, cfg)] == [11]
    cfg = con(filtro_elegibilidad=[{"columna": "comentario", "op": "no_contiene", "valor": "Refinanciada",
                                    "ambito": "historial"}])
    assert reglas.elegibles(ventana, historial, cfg) == []
    assert len(reglas.elegibles(ventana, [], cfg)) == 2


@pytest.mark.parametrize("agregacion,k,probabilidad,evento", [
    ("alguna", 1, 1 - 0.8 * 0.5 * 0.9, True), ("todas", 1, 0.2 * 0.5 * 0.1, False),
    ("al_menos_k", 2, 0.2 * 0.5 * 0.9 + 0.2 * 0.5 * 0.1 + 0.8 * 0.5 * 0.1 + 0.2 * 0.5 * 0.1, True),
    ("al_menos_k", 4, 0.0, False)])
def test_agregacion_de_cuotas_en_el_contrato(agregacion, k, probabilidad, evento):
    cfg = con(evento={"agregacion": agregacion, "k": k})
    assert reglas.agregar([0.2, 0.5, 0.1], cfg) == pytest.approx(probabilidad)
    assert reglas.evento_contrato([True, True, False], cfg) is evento


def _cuota(vence="2026-10-05", completada=None, primero=None, pagos=0, refinanciada=0):
    return {"fecha_esperada": vence, "fecha_completada": completada, "fecha_primer_pago": primero, "n_pagos": pagos,
            "dias_atraso": None, "refinanciada": refinanciada}


def test_refinanciada_como_evento():
    cuota = _cuota(refinanciada=1)
    assert eventos.evento_cuota(cuota, "2026-11-01", 7) is False
    assert eventos.evento_cuota(cuota, "2026-11-01", 7, **reglas.opciones_evento(
        con(evento={"refinanciada_es_evento": True}))) is True


def test_la_cuota_en_partes_se_puede_medir_hasta_el_primer_pago():
    cuota = _cuota(completada="2026-10-20", primero="2026-10-06", pagos=3)
    assert eventos.evento_cuota(cuota, "2026-11-01", 7) is True
    opciones = reglas.opciones_evento(con(evento={"fraccionada_se_mide_hasta": "primer_pago"}))
    assert eventos.evento_cuota(cuota, "2026-11-01", 7, **opciones) is False
    parcial = _cuota(primero="2026-10-07", pagos=1)                       # pagó una parte y sigue sin completar
    assert eventos.evento_cuota(parcial, "2026-11-01", 7, **opciones) is False
    assert eventos.evento_cuota(parcial, "2026-11-01", 7) is True


def test_la_fecha_limite_de_observacion_corta_lo_observado():
    """El evento es «N días de atraso, o impaga a la fecha límite»."""
    tarde = _cuota(vence="2026-11-02", completada="2026-11-20", pagos=1)
    juzgar = lambda cuota, dias, limite: eventos.evento_cuota(cuota, "2026-12-15", dias, limite_observacion=limite)
    assert juzgar(tarde, 7, "2026-11-30") is True
    assert juzgar(tarde, 25, "2026-11-30") is False        # terminó antes del límite, con menos de 25 días
    assert juzgar(tarde, 25, "2026-11-10") is True         # seguía impaga al cerrar la observación
    assert juzgar(_cuota(vence="2026-11-02", completada="2026-11-03", pagos=1), 25, "2026-11-10") is False
    assert juzgar(tarde, 7, "2026-11-01") is None          # aún no vencía cuando se cerró


def test_los_textos_salen_de_los_parametros():
    t = reglas.textos(CFG)
    assert t["evento_corto"] == "7+ días de atraso" and t["alertas"] == "20 % de mayor riesgo"
    cfg = con(umbral_evento_dias=10, fraccion_alertas=0.1, evento={"agregacion": "todas", "ponderacion": "dias_atraso"})
    t = reglas.textos(cfg)
    assert t["evento_corto"] == "10+ días de atraso" and t["alertas"] == "10 % de mayor riesgo"
    assert "todas las cuotas" in t["evento"] and "10 o más días" in t["evento"] and "días de atraso" in t["metrica"]
    assert reglas.publicas(cfg)["textos"] == t and reglas.publicas(cfg)["niveles"]


def test_ninguna_pantalla_ni_modulo_escribe_a_mano_la_regla():
    """«top 20 %», «7+ días» o fechas del reto no se escriben en el código: salen de config.yaml."""
    prohibido = re.compile(r"(?<![_\w])top ?20(?![_\w])|20 ?% (de|del|superior)|\b7\+|\b7 (o más )?d[ií]as|14 d[ií]as|2026-\d\d-\d\d")
    hallazgos = []
    for carpeta, patron in (("app", "*.py"), ("modelo", "*.py"), ("frontend", "*.js"), ("frontend", "*.html")):
        for ruta in sorted(Path(RAIZ, carpeta).rglob(patron)):
            for numero, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), start=1):
                if prohibido.search(linea):
                    hallazgos.append(f"{ruta.relative_to(RAIZ).as_posix()}:{numero}")
    assert hallazgos == []


def test_la_ficha_y_el_copiloto_toman_el_silencio_del_gps_de_la_configuracion():
    from app.agente import politicas

    h = {"cuotas_abiertas": 0, "promesa": None, "deterioro": False, "semanas_sin_senal": 2}
    assert "revision_gps" in [p["accion"] for p in politicas.permitidas(CFG, h)]
    cfg = copy.deepcopy(CFG)
    cfg["protect"]["semanas_sin_senal"] = 3
    assert "revision_gps" not in [p["accion"] for p in politicas.permitidas(cfg, h)]
    assert politicas.elegir(h, ["revision_gps", "contacto_preventivo"], cfg)[0] == "contacto_preventivo"


# ---------------------------------------------------------------- el modelo aplica los mismos parámetros
pd = pytest.importorskip("pandas", reason="instala modelo/requirements.txt")


def _tabla(filas):
    df = pd.DataFrame(filas, columns=["cli", "n_cuota", "vence", "n_pagos", "f_primer", "f_completa", "coment"])
    for c in ("vence", "f_primer", "f_completa"):
        df[c] = pd.to_datetime(df[c])
    return df


def _regla(cfg):
    from modelo.pulse.reglas import leer

    return leer(cfg)


def test_etiqueta_con_refinanciadas_primer_pago_y_fecha_limite():
    from modelo.pulse.etiqueta import etiqueta

    df = _tabla([("a", 1, "2026-10-05", 0, None, None, "Refinanciada"),
                 ("b", 1, "2026-10-05", 3, "2026-10-06", "2026-10-20", None),
                 ("c", 1, "2026-10-19", 1, "2026-10-30", "2026-10-30", None)])
    assert list(etiqueta(df, _regla(CFG))) == [0, 1, 1]
    otra = con(evento={"refinanciada_es_evento": True, "fraccionada_se_mide_hasta": "primer_pago"})
    assert list(etiqueta(df, _regla(otra))) == [1, 0, 1]


def test_el_modelo_usa_la_fecha_limite_en_las_cuotas_que_no_alcanzan_a_cumplir_el_umbral():
    from modelo.pulse.etiqueta import etiqueta_ventana

    # Horizonte de 7 días, umbral 10 y observación hasta 10 días después de cada corte.
    t = pd.Timestamp("2026-10-05")                                   # corte de validación observable
    df = _tabla([("a", 1, "2026-10-05", 1, "2026-10-12", "2026-10-12", None),   # 7 días: no llega a 10
                 ("b", 1, "2026-10-11", 0, None, None, None),                   # impaga al límite: cuenta
                 ("c", 1, "2026-10-11", 1, "2026-10-12", "2026-10-12", None)])  # pagó antes del límite
    regla = _regla(con(fecha_corte="2026-11-01", horizonte_dias=7, umbral_evento_dias=10,
                       fecha_limite_observacion="2026-11-11"))
    df["y"] = [0.0, float("nan"), float("nan")]
    assert list(etiqueta_ventana(df, t, regla)) == [0, 1, 0]


def test_la_ponderacion_por_monto_avisa_si_no_hay_montos():
    from app.esquema import ErrorDeDatos
    from modelo.pulse.etiqueta import pesos

    df = _tabla([("a", 1, "2026-10-05", 0, None, None, None)])
    df["y"] = 1.0
    with pytest.raises(ErrorDeDatos, match="monto"):
        pesos(df, _regla(con(evento={"ponderacion": "monto"})))
    df["monto"] = 250.0
    assert list(pesos(df, _regla(con(evento={"ponderacion": "monto"})))) == [250.0]
    assert pesos(df, _regla(con(evento={"ponderacion": "dias_atraso"}))).iloc[0] >= 7


def test_el_recall_ponderado_y_el_contrato_segun_la_agregacion():
    from modelo.pulse import entrenar as ml

    cuotas = pd.DataFrame({"cli": list("aabbccdd"), "corte": "t", "p": [.9, .9, .5, .4, .3, .2, .1, .1],
                           "y": [1, 0, 1, 1, 0, 0, 0, 0], "peso": [30, 0, 7, 8, 0, 0, 0, 0]})
    mitad = con(fraccion_alertas=0.25, evento={"ponderacion": "dias_atraso"})
    contratos = ml.a_contrato(cuotas, _regla(mitad))
    assert list(contratos.y) == [1, 1, 0, 0] and list(contratos.peso) == [30, 8, 0, 0]
    assert ml.recall_top(contratos, _regla(mitad)) == pytest.approx(30 / 38)
    todas = ml.a_contrato(cuotas.drop(columns="peso"), _regla(con(evento={"agregacion": "todas"})))
    assert list(todas.y) == [0, 1, 0, 0] and todas.p.iloc[0] == pytest.approx(.81)
