"""Ajustes v17: caída sostenida, equidad, sin sanciones y plantilla oficial. Datos ficticios."""
import copy
import csv
import shutil

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from conftest import SUPERVISOR, entrar
from app import FRONTEND, cargar_config, db, dominio, entrega, ruta_base
from app.api import crear_app
from app.importar import importar
from app.panel import ia_que_incluya

CFG = cargar_config()


def _todos(cliente):
    return [c for p in ("atrasados", "sorpresas") for c in cliente.get(f"/api/bandeja?pestana={p}").json()["casos"]]


def test_las_caidas_sostenidas_van_primero_en_el_plan(cliente):
    marcados = {c["ref"] for c in _todos(cliente) if c["caida_sostenida"] and c["estado"] == "pendiente"}
    plan = cliente.get("/api/plan").json()
    for grupo in plan["dias"][0]["ejecutivos"]:
        nuevos = [c for c in grupo["casos"] if c["tipo"] != "seguimiento"]
        marcas = [c["caida_sostenida"] for c in nuevos]
        assert marcas == sorted(marcas, reverse=True)
    primero = {c["ref"] for g in plan["dias"][0]["ejecutivos"] for c in g["casos"]}
    en_espera = {c["ref"] for c in plan["en_espera"]}
    seguimientos = {c["ref"] for d in plan["dias"] for g in d["ejecutivos"] for c in g["casos"]
                    if c["tipo"] == "seguimiento"}
    assert marcados <= primero | en_espera | seguimientos


def test_caida_sostenida_usa_su_guion_con_supervisor(cliente):
    ref = next(c["ref"] for c in _todos(cliente) if c["caida_sostenida"])
    f = cliente.get(f"/api/clientes/{ref}").json()
    texto = " ".join(f["guion"]["llamada"]).lower()
    assert "supervisor" in texto and "refinanciamiento" in texto and "en partes" in texto
    assert "supervisor" in f["accion_caida"]


def test_el_control_del_piloto_no_recibe_la_prioridad(cliente):
    antes = {c["ref"] for c in _todos(cliente) if c["caida_sostenida"]}
    cliente.post("/api/piloto/iniciar", json={})
    despues = _todos(cliente)
    assert all(not c["caida_sostenida"] for c in despues if c["grupo_piloto"] == "control")
    assert {c["ref"] for c in despues if c["caida_sostenida"]} <= antes


def test_sin_columna_de_caida_la_app_funciona(cfg, copia, sin_restricciones):
    ruta = copia / "bandeja_cobranzas.csv"
    with open(ruta, encoding="utf-8", newline="") as f:
        filas = [fila[:-1] for fila in csv.reader(f)]
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(filas)
    importar(cfg, copia)
    assert not any(c["caida_sostenida"] for c in _todos(entrar(cfg, SUPERVISOR)))


def test_tarjeta_ia_que_incluya(cliente):
    i = cliente.get("/api/panel").json()["evidencia"]["inclusion"]
    noche, nuevos = (m["texto"] for m in i["mensajes"])
    assert noche.startswith("Manejar de noche no se castiga")
    assert "menos cobertura" in nuevos and "recall 0,43" in nuevos and "precisión 81 %" in nuevos
    assert len(i["por_antiguedad"]) == 3 and len(i["por_noche"]) == 3


def test_los_mensajes_de_equidad_no_afirman_lo_que_los_datos_no_muestran():
    tablas = {
        "equidad_noche": [{"pct_noche_ult": "mucha noche", "mora_real": 0.10, "alertados": 0.3, "riesgo_medio": 0.30}],
        "equidad": [{"grupo": "nuevos", "n": 10, "mora_real": 0.2, "alertados": 0.2, "recall": 0.9, "precision": 1.0},
                    {"grupo": "antiguos", "n": 10, "mora_real": 0.2, "alertados": 0.2, "recall": 0.5, "precision": 0.5}],
    }
    textos = " ".join(m["texto"] for m in ia_que_incluya(tablas, CFG)["mensajes"])
    assert "no se castiga" not in textos and "menos cobertura" not in textos
    assert "Revisar" in textos and "100 %" not in textos
    assert ia_que_incluya({}, CFG) is None


def test_ninguna_pantalla_propone_sanciones(cliente):
    cliente.put("/api/ajustes", json={"cuota_semanal_promedio": 100})
    urls = ["/api/panel", "/api/piloto", "/api/plan", "/api/gerencia", "/api/continuidad", "/api/operaciones",
            "/api/jornada"]
    urls += [f"/api/clientes/{c['ref']}" for c in _todos(cliente)]
    for url in urls:
        texto = cliente.get(url).text.replace("no se castiga", "")
        assert not dominio.terminos_en(texto, CFG["terminos_prohibidos"]), url
    for archivo in FRONTEND.rglob("*.js"):
        codigo = "\n".join(l for l in archivo.read_text(encoding="utf-8").splitlines() if not l.strip().startswith(("//", "/**")))
        assert not dominio.terminos_en(codigo, ["inmoviliz", "incaut", "sancion", "embarg", "penaliz", "bloquear el"]), archivo.name


def test_textos_importados_con_sanciones_se_reemplazan(cfg, copia):
    ruta = copia / "bandeja_cobranzas.csv"
    with open(ruta, encoding="utf-8", newline="") as f:
        filas = list(csv.reader(f))
    filas[1][filas[0].index("meta_de_rescate")] = "evitar el bloqueo del vehículo"
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(filas)
    r = importar(cfg, copia)
    assert any("no permitido" in a for a in r["avisos"])
    with db.conectar(ruta_base(cfg)) as c:
        assert not c.execute("SELECT 1 FROM alertas WHERE meta LIKE '%bloqueo%'").fetchone()


def test_usa_el_gps_que_viene_dentro_de_la_carpeta(cfg, copia):
    (copia / "data").mkdir()
    shutil.move(copia / "gps_semanal_resumen.csv", copia / "data" / "gps_semanal_cache.csv")
    assert importar(cfg, copia)["semanas_gps"] == 492 * 9


def test_solo_vale_una_plantilla_con_ese_nombre(tmp_path):
    (tmp_path / "otro.csv").write_text("a,b\n")
    with pytest.raises(ValueError, match="plantilla"):
        entrega.buscar_plantilla(tmp_path)
    libro = Workbook()
    libro.active.append(["codigo_cliente", "fecha_corte", "probabilidad"])
    libro.active.append(["CLI0001", "2026-11-01", None])
    libro.save(tmp_path / "Plantilla_oficial.xlsx")
    ruta = entrega.buscar_plantilla(tmp_path)
    salida, v = entrega.llenar(entrega.leer_plantilla(ruta), {"CLI0001": "0.25"})
    assert salida == b"codigo_cliente,fecha_corte,probabilidad\nCLI0001,2026-11-01,0.25\n" and v["codigos_coinciden"]
