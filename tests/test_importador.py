import csv
import json
import shutil

import pytest

from app import db, esquema, ruta_base
from app.esquema import ErrorDeDatos
from app.importar import importar


def _conteos(cfg):
    with db.conectar(ruta_base(cfg)) as c:
        return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in [*db.TABLAS_MODELO, "refs"]}


def _editar(ruta, cambio):
    with open(ruta, encoding="utf-8", newline="") as f:
        filas = list(csv.reader(f))
    filas = cambio(filas)
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(filas)


def test_esquema_correcto(cfg, carpeta_demo):
    r = importar(cfg, carpeta_demo)
    assert r["origen"] == "demo" and r["fecha_corte"] == "2026-11-23"
    assert (r["contratos"], r["alertas"], r["sorpresas"]) == (492, 99, 20)
    assert r["cuotas_historial"] == 492 * 9 and r["semanas_gps"] == 492 * 9
    assert r["faltantes"] == []


def test_idempotente_y_conserva_gestiones(cfg, carpeta_demo):
    importar(cfg, carpeta_demo)
    with db.conectar(ruta_base(cfg)) as c:
        c.execute("INSERT INTO gestiones (id_contrato, creado, canal, resultado) VALUES ('CLI0001','x','llamada','contactado')")
        refs = c.execute("SELECT ref, id_contrato FROM refs ORDER BY ref LIMIT 5").fetchall()
        refs = [tuple(f) for f in refs]
    antes = _conteos(cfg)
    importar(cfg, carpeta_demo)
    assert _conteos(cfg) == antes
    with db.conectar(ruta_base(cfg)) as c:
        assert c.execute("SELECT COUNT(*) FROM gestiones WHERE es_ejemplo = 0").fetchone()[0] == 1
        assert [tuple(f) for f in c.execute("SELECT ref, id_contrato FROM refs ORDER BY ref LIMIT 5")] == refs


@pytest.mark.parametrize("archivo, cambio, mensaje", [
    ("entrega.csv", lambda f: [["codigo_cliente", "fecha_corte", "prob"], *f[1:]], "faltan las columnas.*probabilidad"),
    ("entrega.csv", lambda f: [["codigo", "fecha_corte", "probabilidad"], *f[1:]], "codigo_cliente"),
    ("entrega.csv", lambda f: [f[0], [f[1][0], f[1][1], "1.7"], *f[2:]], "fila 2.*probabilidad"),
    ("entrega.csv", lambda f: [f[0], [f[1][0], "ayer", f[1][2]], *f[2:]], "fecha"),
    ("entrega.csv", lambda f: [*f, f[1]], "repetida"),
    ("bandeja_cobranzas.csv", lambda f: [f[0], [*f[1][:4], "Moroso", *f[1][5:]], *f[2:]], "grupo"),
    ("sorpresas.csv", lambda f: [f[0], ["NOEXISTE", *f[1][1:]], *f[2:]], "no están en entrega.csv"),
    ("backtest.csv", lambda f: [f[0], [*f[1][:5], "muchas"], *f[2:]], "moras"),
    ("prediccion_por_cuota.csv", lambda f: [f[0], *[["X" + r[0], *r[1:]] for r in f[1:]]], "ningún valor de 'cli'"),
    ("entrega.csv", lambda f: [[*f[0], "latitud"], *[[*r, "0"] for r in f[1:]]], "ubicar o identificar"),
])
def test_esquema_roto_no_toca_la_base(archivo, cambio, mensaje, cfg, carpeta_demo, copia):
    importar(cfg, carpeta_demo)
    antes = _conteos(cfg)
    _editar(copia / archivo, cambio)
    with pytest.raises(ErrorDeDatos, match=mensaje):
        importar(cfg, copia)
    assert _conteos(cfg) == antes


def test_falta_archivo_obligatorio(cfg, copia):
    (copia / "entrega.csv").unlink()
    with pytest.raises(ErrorDeDatos, match="entrega.csv"):
        importar(cfg, copia)


def test_version_vieja_del_notebook_sin_opcionales(cfg, copia):
    for nombre in ("bandeja_cobranzas.csv", "sorpresas.csv", "calibracion.csv", "gps_semanal_resumen.csv",
                   "demo_cuotas_pagos.xlsx"):
        (copia / nombre).unlink()
    r = importar(cfg, copia)
    assert r["alertas"] == 0 and r["cuotas_historial"] == 0
    assert {"bandeja_cobranzas.csv", "sorpresas.csv", "calibracion.csv"} <= set(r["faltantes"])


def test_accion_con_sancion_se_reemplaza(cfg, copia):
    _editar(copia / "sorpresas.csv", lambda f: [f[0], [*f[1][:-1], "Bloquear el vehículo"], *f[2:]])
    r = importar(cfg, copia)
    assert any("no permitido" in a for a in r["avisos"])
    with db.conectar(ruta_base(cfg)) as c:
        assert not c.execute("SELECT 1 FROM sorpresas WHERE accion LIKE '%loquear%'").fetchone()


def test_la_demo_no_pisa_datos_reales(cfg, carpeta_demo, copia):
    (copia / ".ficticio").unlink()
    assert importar(cfg, copia)["origen"] == "real"
    with pytest.raises(ErrorDeDatos, match="REALES"):
        importar(cfg, carpeta_demo)
    assert importar(cfg, carpeta_demo, reiniciar=True)["origen"] == "demo"


def test_el_excel_no_guarda_comentarios(cargada):
    with db.conectar(ruta_base(cargada)) as c:
        columnas = [f[1] for f in c.execute("PRAGMA table_info(historial)")]
        assert "comentario" not in columnas
        assert c.execute("SELECT COUNT(*) FROM historial WHERE sin_pagos = 1").fetchone()[0] > 0


def test_gps_aparte_junto_a_la_carpeta_sin_guardar_columnas_extra(cfg, copia):
    local = ruta_base(cfg).parent
    destino = local / "kaggle"
    shutil.copytree(copia, destino)
    (destino / ".ficticio").unlink()
    (local / "gps").mkdir()
    gps = (destino / "gps_semanal_resumen.csv").rename(local / "gps" / "gps_semanal_cache.csv")
    _editar(gps, lambda f: [[*f[0], "latitud"], *[[*r, "-12.0"] for r in f[1:]]])
    r = importar(cfg, destino)
    assert r["semanas_gps"] == 492 * 9
    assert any("se descartan 1 columna" in a for a in r["avisos"])
    with db.conectar(ruta_base(cfg)) as c:
        assert [f[1] for f in c.execute("PRAGMA table_info(gps)")] == ["id_contrato", "semana", "km", "horas", "puntos"]


def test_la_demo_no_toma_archivos_vecinos(cfg, carpeta_demo):
    local = ruta_base(cfg).parent
    destino = local / "demo"
    shutil.copytree(carpeta_demo, destino)
    (destino / "gps_semanal_resumen.csv").unlink()
    (local / "gps").mkdir()
    (local / "gps" / "gps_semanal_cache.csv").write_text("esto no debe leerse")
    assert importar(cfg, destino)["semanas_gps"] == 0


def test_sin_valores_no_cita_el_contenido(cfg, copia, monkeypatch):
    _editar(copia / "entrega.csv", lambda f: [f[0], [f[1][0], f[1][1], "SECRETO"], *f[2:]])
    monkeypatch.setattr(esquema, "OCULTAR", True)
    with pytest.raises(ErrorDeDatos) as error:
        importar(cfg, copia)
    assert "SECRETO" not in str(error.value) and "probabilidad" in str(error.value)


@pytest.mark.parametrize("encabezado, fila", [
    (["", "0"], lambda v, x, i: [v, x]),                                      # Series.to_csv()
    (["feature", "importance"], lambda v, x, i: [v, x]),
    (["", "Feature Id", "Importances"], lambda v, x, i: [str(i), v, x]),      # CatBoost
])
def test_importancia_con_otros_nombres(encabezado, fila, cfg, copia):
    _editar(copia / "importancia.csv",
            lambda f: [encabezado, *[fila(v, x, i) for i, (v, x) in enumerate(f[1:])]])
    importar(cfg, copia)
    with db.conectar(ruta_base(cfg)) as c:
        filas = json.loads(c.execute("SELECT filas FROM evidencia WHERE nombre = 'importancia'").fetchone()[0])
    assert filas[0]["variable"] == "dias_atraso_ultima_cuota" and filas[0]["importancia"] == pytest.approx(0.28)


def test_los_montos_de_la_demo_no_pasan_a_los_datos_reales(cfg, carpeta_demo, copia):
    importar(cfg, carpeta_demo)
    with db.conectar(ruta_base(cfg)) as c:
        c.execute("INSERT INTO ajustes VALUES ('cuota_semanal_promedio', '999')")
    importar(cfg, carpeta_demo)
    assert _conteo(cfg, "ajustes") == 1          # misma procedencia: se conservan
    (copia / ".ficticio").unlink()
    importar(cfg, copia)
    assert _conteo(cfg, "ajustes") == 0 and _conteo(cfg, "gestiones") == 0


def _conteo(cfg, tabla):
    with db.conectar(ruta_base(cfg)) as c:
        return c.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]


@pytest.mark.parametrize("columna", ["codigo_cliente", "id_contrato"])
def test_entrega_acepta_codigo_cliente_o_id_contrato(columna, cfg, copia):
    _editar(copia / "entrega.csv", lambda f: [[columna, *f[0][1:]], *f[1:]])
    for nombre in ("bandeja_cobranzas.csv", "sorpresas.csv"):
        _editar(copia / nombre, lambda f: [[columna, *f[0][1:]], *f[1:]])
    r = importar(cfg, copia)
    assert (r["contratos"], r["alertas"]) == (492, 99)


def test_manejar_de_noche_no_es_motivo(cfg, copia):
    def con_noche(f):
        i, j = f[0].index("senal_principal"), f[0].index("otras_senales")
        f[1][i], f[1][j] = "Maneja mucho de noche", "Uso nocturno alto · Bajaron sus kilómetros"
        return f
    _editar(copia / "sorpresas.csv", con_noche)
    r = importar(cfg, copia)
    assert any("manejo nocturno" in a for a in r["avisos"])
    with db.conectar(ruta_base(cfg)) as c:
        textos = " ".join(f"{a} {b}" for a, b in c.execute("SELECT senal_principal, otras_senales FROM sorpresas"))
        assert "noche" not in textos.lower() and "noctur" not in textos.lower()
        assert c.execute("SELECT 1 FROM sorpresas WHERE senal_principal = 'Bajaron sus kilómetros'").fetchone()
