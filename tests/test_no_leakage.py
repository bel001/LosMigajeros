"""Tests anti-fuga del corte temporal y de "sin señal ≠ 0 km". Ejecutar:  python -m pytest -q

La prueba central: se altera TODO lo ocurrido en o después del corte y las features (y los
puntajes) de ese corte no pueden cambiar en nada.
"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd
import pytest

from pipeline import cargar_config, cleaning, cutoff, evaluation, features_gps, features_pagos, labels, modeling
from pipeline import synthetic_data, validar_config


# ----------------------------------------------------------------------------- utilidades
@pytest.fixture(scope="session")
def cfg():
    c = copy.deepcopy(cargar_config())
    c["datos"]["origen"] = "sintetico"
    c["sintetico"].update(n_contratos=40, n_semanas=20, intervalo_reporte_min=60, prob_inicio_episodio=0.04)
    c["validacion"].update(min_positivos_entrenamiento=3, n_cortes_prueba=4, bootstrap_repeticiones=100)
    return c


@pytest.fixture(scope="session")
def tablas(cfg):
    """Tablas crudas con nombres de columna ya internos (como las entrega leer_crudos)."""
    return {
        nombre: cleaning.normalizar_columnas(tabla, cfg["datos"]["columnas"][nombre])
        for nombre, tabla in synthetic_data.generar(cfg).items()
    }


@pytest.fixture(scope="session")
def datos(tablas, cfg):
    return cleaning.limpiar(tablas, cfg)


@pytest.fixture(scope="session")
def corte(datos, cfg):
    return cutoff.generar_cortes(datos.estados, cfg)[12]


@pytest.fixture(scope="session")
def ids(datos, corte):
    return datos.contratos.loc[datos.contratos["fecha_inicio"] < corte, "contrato_id"].tolist()


def _hora_local(gps: pd.DataFrame, cfg: dict) -> pd.Series:
    desfase = gps["modelo_rastreador"].map({m: r["desfase_horas"] for m, r in cfg["rastreadores"].items()})
    return pd.to_datetime(gps["fecha_hora"]) + pd.to_timedelta(desfase.astype(float), unit="h")


def alterar_futuro(tablas: dict, corte: pd.Timestamp, cfg: dict, modo: str) -> dict:
    """Destruye o corrompe toda la información en o después del corte."""
    gps, estados, contratos = (tablas[n].copy() for n in ("gps", "estados", "contratos"))
    futuro_gps = _hora_local(gps, cfg) >= corte
    futuro_est = pd.to_datetime(estados["fecha_medicion"]) >= corte
    assert futuro_gps.any() and futuro_est.any(), "la prueba necesita datos posteriores al corte"

    if modo == "borrar":
        gps, estados = gps[~futuro_gps], estados[~futuro_est]
    else:
        gps.loc[futuro_gps, "velocidad"] = 90.0
        gps.loc[futuro_gps, "distancia"] = 55.0
        gps.loc[futuro_gps, "odometro"] += 5_000_000
        gps.loc[futuro_gps, "zona"] = "Z99"
        gps = pd.concat([gps, gps[futuro_gps].assign(fecha_hora=lambda t: t["fecha_hora"] + pd.Timedelta("7min"))])
        estados.loc[futuro_est, "dias_atraso"] = 99
        contratos = pd.concat(
            [contratos, pd.DataFrame([{"contrato_id": "C9999", "producto": "A",
                                       "fecha_inicio": str((corte + pd.Timedelta(days=3)).date())}])]
        )
    return {"gps": gps, "estados": estados, "contratos": contratos}


def verificar_sin_fuga(funcion, original, alterado, ids, corte, cfg) -> None:
    """Falla (AssertionError) si `funcion` produce valores distintos al cambiar solo el futuro."""
    pd.testing.assert_frame_equal(
        funcion(original, ids, corte, cfg).sort_index(), funcion(alterado, ids, corte, cfg).sort_index()
    )


# ----------------------------------------------------------------------------- función de corte
def test_cortar_nunca_devuelve_filas_en_o_despues_del_limite(datos, ids, corte):
    limites = cutoff.calcular_limites(datos.estados, pd.Series(ids), corte)
    for tabla, columna in ((datos.diario, "fecha"), (datos.zonas, "fecha"), (datos.estados, "fecha_medicion")):
        visible = cutoff.cortar(tabla, columna, limites)
        assert len(visible) and (visible[columna] < visible["contrato_id"].map(limites)).all()
        assert visible[columna].max() < corte


def test_limite_es_el_minimo_entre_corte_y_vencimiento():
    estados = pd.DataFrame(
        {"contrato_id": ["A", "B"], "fecha_medicion": pd.to_datetime(["2026-03-15", "2026-03-15"]),
         "fecha_vencimiento": pd.to_datetime(["2026-03-09", "2026-03-13"]), "dias_atraso": [0, 0]}
    )
    limites = cutoff.calcular_limites(estados, pd.Series(["A", "B", "C"]), pd.Timestamp("2026-03-11"))
    assert limites["A"] == pd.Timestamp("2026-03-09")  # la cuota venció antes del corte
    assert limites["B"] == pd.Timestamp("2026-03-11")  # manda el corte
    assert limites["C"] == pd.Timestamp("2026-03-11")  # sin medición futura: manda el corte


def test_vista_rechaza_datos_sin_cortar(datos, ids, corte):
    vista = cutoff.vista_al_corte(datos, ids, corte)
    with pytest.raises(AssertionError, match="FUGA"):
        cutoff.DatosCortados(
            limites=vista.limites, contratos=vista.contratos, estados=vista.estados,
            diario=datos.diario[datos.diario["contrato_id"].isin(vista.limites.index)],
            zonas=vista.zonas, inicio_gps=vista.inicio_gps,
        )


@pytest.mark.parametrize("modulo", [features_gps, features_pagos])
def test_las_features_solo_aceptan_datos_cortados(modulo, datos, cfg):
    with pytest.raises(TypeError):
        modulo.calcular(datos, cfg)


# ----------------------------------------------------------------------------- anti-fuga de punta a punta
@pytest.mark.parametrize("modo", ["borrar", "corromper"])
def test_features_no_cambian_si_cambia_el_futuro(modo, tablas, datos, ids, corte, cfg):
    alterado = cleaning.limpiar(alterar_futuro(tablas, corte, cfg, modo), cfg)
    verificar_sin_fuga(modeling.calcular_features, datos, alterado, ids, corte, cfg)


def test_la_alteracion_si_se_nota_en_cortes_posteriores(tablas, datos, ids, corte, cfg):
    """Control: la prueba anterior no pasa 'por vacío'."""
    alterado = cleaning.limpiar(alterar_futuro(tablas, corte, cfg, "corromper"), cfg)
    with pytest.raises(AssertionError):
        verificar_sin_fuga(modeling.calcular_features, datos, alterado, ids, corte + pd.Timedelta(weeks=2), cfg)


def _con_fuga_futura(datos, ids, corte, cfg):
    futuro = datos.diario[datos.diario["fecha"] >= corte].groupby("contrato_id")["km"].sum()
    return modeling.calcular_features(datos, ids, corte, cfg).assign(trampa=lambda t: futuro.reindex(t.index))


def _con_fuga_de_un_dia(datos, ids, corte, cfg):
    hasta_hoy = datos.diario[datos.diario["fecha"] <= corte].groupby("contrato_id")["km"].sum()  # <= en vez de <
    return modeling.calcular_features(datos, ids, corte, cfg).assign(trampa=lambda t: hasta_hoy.reindex(t.index))


@pytest.mark.parametrize("tramposa", [_con_fuga_futura, _con_fuga_de_un_dia])
def test_el_detector_atrapa_una_feature_con_fuga(tramposa, tablas, datos, ids, corte, cfg):
    alterado = cleaning.limpiar(alterar_futuro(tablas, corte, cfg, "corromper"), cfg)
    with pytest.raises(AssertionError):
        verificar_sin_fuga(tramposa, datos, alterado, ids, corte, cfg)


def test_dataset_y_puntajes_de_un_corte_ignoran_el_futuro(tablas, datos, cfg):
    original, _ = modeling.construir_dataset(datos, cfg)
    corte_prueba = modeling.cortes_de_prueba(original, cfg)[0]
    alterado_datos = cleaning.limpiar(alterar_futuro(tablas, corte_prueba, cfg, "corromper"), cfg)
    alterado, _ = modeling.construir_dataset(alterado_datos, cfg)

    def hasta_el_corte(d):
        d = d[d["fecha_corte"] <= corte_prueba].sort_values(["fecha_corte", "contrato_id"])
        return d.drop(columns="etiqueta").reset_index(drop=True)

    pd.testing.assert_frame_equal(hasta_el_corte(original), hasta_el_corte(alterado))
    for algoritmo in cfg["modelo"]["algoritmos_comparar"]:
        puntajes = []
        for d in (original, alterado):
            pliegues = modeling.asignar_pliegues(d["contrato_id"], cfg)
            s, _ = modeling.puntuar_corte(d, corte_prueba, "pagos_gps", algoritmo, pliegues, cfg)
            puntajes.append(s.set_axis(d.loc[s.index, "contrato_id"]).sort_index())
        pd.testing.assert_series_equal(*puntajes)


def test_entrenamiento_respeta_tiempo_y_separa_contratos(datos, cfg):
    dataset, _ = modeling.construir_dataset(datos, cfg)
    pliegues = modeling.asignar_pliegues(dataset["contrato_id"], cfg)
    horizonte = pd.Timedelta(weeks=cfg["reglas_negocio"]["horizonte_semanas"])
    for corte_prueba in modeling.cortes_de_prueba(dataset, cfg):
        evaluados = []
        for entrenamiento, prueba in modeling.particiones(dataset, corte_prueba, pliegues, cfg):
            tr, te = dataset.loc[entrenamiento], dataset.loc[prueba]
            assert (tr["fecha_corte"] + horizonte <= corte_prueba).all()  # resultado ya conocido
            assert tr["etiqueta"].notna().all()
            assert not set(tr["contrato_id"]) & set(te["contrato_id"])
            assert (te["fecha_corte"] == corte_prueba).all()
            evaluados += list(prueba)
        assert sorted(evaluados) == sorted(dataset.index[dataset["fecha_corte"] == corte_prueba])


# ----------------------------------------------------------------------------- etiqueta
def _estados(filas: dict) -> pd.DataFrame:
    return pd.DataFrame(
        [{"contrato_id": c, "fecha_medicion": pd.Timestamp("2026-01-04") + pd.Timedelta(weeks=i),
          "fecha_vencimiento": pd.NaT, "dias_atraso": d} for c, serie in filas.items() for i, d in enumerate(serie)]
    )


def test_etiqueta_y_cambio_de_regla(cfg):
    estados = _estados({
        "YA": [0, 0, 0, 0, 0, 9, 16, 0, 0],      # atrasado al corte: fuera del universo
        "PRONTO": [0, 0, 0, 0, 0, 0, 0, 8, 0],   # cae en la 2.ª semana del horizonte
        "TARDE": [0, 0, 0, 0, 0, 0, 0, 0, 8],    # cae en la 3.ª
    })
    corte = pd.Timestamp("2026-02-09")           # visibles las mediciones 0..5
    u = labels.construir_universo(estados, [corte], cfg).set_index("contrato_id")
    assert not u.loc["YA", "elegible"] and u.loc["YA", "exclusion"] == "ya_atrasado"
    assert u.loc["PRONTO", "etiqueta"] == 1 and u.loc["TARDE", "etiqueta"] == 0

    nueva = copy.deepcopy(cfg)
    nueva["reglas_negocio"]["horizonte_semanas"] = 3
    u3 = labels.construir_universo(estados, [corte], nueva).set_index("contrato_id")
    assert u3.loc["TARDE", "etiqueta"] == 1


def test_horizonte_incompleto_queda_sin_etiqueta(cfg):
    estados = _estados({"X": [0, 0, 0, 0, 0, 0, 9]})  # solo transcurrió 1 de las 2 semanas
    u = labels.construir_universo(estados, [pd.Timestamp("2026-02-09")], cfg)
    assert u["elegible"].all() and u["etiqueta"].isna().all()


# ----------------------------------------------------------------------------- sin señal ≠ 0
def _contrato_con_historia(datos, ids, corte, cfg):
    """Un contrato con los 7 días previos válidos y línea base disponible."""
    f = modeling.calcular_features(datos, ids, corte, cfg)
    recientes = datos.diario[(datos.diario["fecha"] < corte) & (datos.diario["fecha"] >= corte - pd.Timedelta(days=7))]
    validos = recientes.groupby("contrato_id")["dia_valido"].sum()
    sanos = f[f["var_km_pct"].notna() & (validos.reindex(f.index) == 7)]
    return sanos.index[0]


@pytest.mark.parametrize("dias_borrados", [7, 4])
def test_sin_senal_no_es_cero_km(dias_borrados, tablas, datos, ids, corte, cfg):
    contrato = _contrato_con_historia(datos, ids, corte, cfg)
    gps = tablas["gps"]
    hora = _hora_local(gps, cfg)
    silencio = (gps["contrato_id"] == contrato) & (hora >= corte - pd.Timedelta(days=dias_borrados)) & (hora < corte)
    mudo = cleaning.limpiar({**tablas, "gps": gps[~silencio]}, cfg)

    dias = mudo.diario[(mudo.diario["contrato_id"] == contrato) & (mudo.diario["fecha"] < corte)
                       & (mudo.diario["fecha"] >= corte - pd.Timedelta(days=dias_borrados))]
    assert len(dias) == dias_borrados
    assert dias["sin_senal"].all() and (dias["estado_senal"] == "sin_senal").all()
    assert dias["km"].isna().all() and not (dias["km"] == 0).any()

    antes = modeling.calcular_features(datos, [contrato], corte, cfg).loc[contrato]
    despues = modeling.calcular_features(mudo, [contrato], corte, cfg).loc[contrato]
    assert despues["dias_sin_senal"] == dias_borrados
    assert despues["pct_cobertura"] < antes["pct_cobertura"]
    if dias_borrados == 7:
        assert despues["pct_cobertura"] == 0
        assert pd.isna(despues["var_km_pct"]) and pd.isna(despues["var_dias_activos"])
    else:  # el promedio sale solo de los 3 días con señal: los 4 mudos no cuentan como 0 km
        con_senal = datos.diario[(datos.diario["contrato_id"] == contrato) & (datos.diario["fecha"] < corte - pd.Timedelta(days=4))
                                 & (datos.diario["fecha"] >= corte - pd.Timedelta(days=7))]
        assert despues["km_dia_reciente"] == pytest.approx(con_senal["km"].mean())


def test_estacionado_con_senal_si_es_cero(cfg):
    gps = pd.DataFrame(
        {"contrato_id": "Q", "fecha_hora": pd.date_range("2026-03-02", periods=24, freq="h").astype(str),
         "velocidad": 0.0, "movimiento": "0", "zona": "Z01", "distancia": 0.0, "odometro": 1000.0,
         "modelo_rastreador": "RT-100"}
    )
    d = _limpiar_minimo(gps, cfg).diario
    assert d.loc[0, "km"] == 0 and not d.loc[0, "sin_senal"] and d.loc[0, "dia_valido"]


def _limpiar_minimo(gps, cfg):
    contratos = pd.DataFrame([{"contrato_id": "Q", "producto": "A", "fecha_inicio": "2026-03-01"}])
    estados = pd.DataFrame([{"contrato_id": "Q", "fecha_medicion": "2026-03-08",
                             "fecha_vencimiento": "2026-03-02", "dias_atraso": 0}])
    return cleaning.limpiar({"gps": gps, "contratos": contratos, "estados": estados}, cfg)


def test_salto_de_odometro_tras_silencio_no_se_atribuye(cfg):
    gps = pd.DataFrame(
        {"contrato_id": "Q", "fecha_hora": ["2026-03-02 08:00:00", "2026-03-02 08:30:00", "2026-03-05 09:00:00"],
         "velocidad": 30.0, "movimiento": "1", "zona": "Z01", "distancia": [1.0, np.nan, np.nan],
         "odometro": [1_000_000, 1_012_000, 1_060_000], "modelo_rastreador": "RT-100"}
    )
    d = _limpiar_minimo(gps, cfg).diario.set_index("fecha")
    assert d.loc["2026-03-02", "km"] == pytest.approx(13.0)  # 1 km + 12 km desde el odómetro (metros)
    assert d.loc["2026-03-03", "sin_senal"] and pd.isna(d.loc["2026-03-03", "km"])
    assert pd.isna(d.loc["2026-03-05", "km"])


# ----------------------------------------------------------------------------- trampas del esquema
def test_dos_rastreadores_quedan_normalizados_y_sin_duplicados(cfg):
    comun = {"contrato_id": "Q", "zona": "Z01", "distancia": 2.0, "odometro": 5000}
    gps = pd.DataFrame([
        {**comun, "fecha_hora": "2026-03-02 08:00:00", "velocidad": 37.04, "movimiento": "1",
         "modelo_rastreador": "RT-100"},
        {**comun, "fecha_hora": "2026-03-02 14:00:00", "velocidad": 20.0, "movimiento": "moving",
         "modelo_rastreador": "RT-200"},  # 09:00 hora local, nudos
    ])
    normal = cleaning.normalizar_rastreadores(pd.concat([gps, gps]), cfg)
    limpio, duplicados = cleaning.deduplicar(normal)
    assert duplicados == 2 and len(limpio) == 2
    assert limpio["movimiento_flag"].all()
    assert limpio["velocidad_kmh"].tolist() == pytest.approx([37.04, 37.04])
    assert limpio["fecha_hora"].dt.hour.tolist() == [8, 9]
    assert limpio["odometro_km"].tolist() == [5.0, 5.0]


def test_columnas_prohibidas_no_se_leen(tablas, cfg):
    leidas = {c for t in tablas.values() for c in t.columns}
    assert not leidas & {"ignition", "totaldistance", "se_cobro_mora"}


def test_acciones_con_lenguaje_de_sancion_se_rechazan(cfg):
    mala = copy.deepcopy(cfg)
    mala["acciones"]["segmentos"][0]["accion"] = "Bloquear el vehículo"
    with pytest.raises(ValueError, match="no permitida"):
        validar_config(mala)


def test_recall_top_y_empates():
    assert evaluation.recall_top([1, 0, 0, 0, 1], [0.9, 0.5, 0.4, 0.3, 0.1], 0.2) == 0.5
    # Todos empatados: equivale a elegir al azar el 20 %.
    assert evaluation.recall_top([1, 0, 0, 0, 0], [1, 1, 1, 1, 1], 0.2) == pytest.approx(0.2)
