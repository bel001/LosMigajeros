"""Reglas confirmadas por Millennium: cuota local, capacidad, contacto anticipado, ERP y privacidad."""
import copy
import datetime as dt

import pytest
from fastapi.testclient import TestClient

from conftest import SUPERVISOR, entrar
from app import ajustes, cargar_config, db, dominio, ruta_base
from app.api import crear_app
from app.erp import COLUMNAS, leer_csv_erp
from app.plan import dias_del_plan, programar

CFG = cargar_config()


def test_la_cuota_por_defecto_sale_del_archivo_local_y_se_puede_editar(cargada, tmp_path, sin_restricciones):
    archivo = tmp_path / "negocio.yaml"
    archivo.write_text("montos:\n  cuota_semanal_promedio: 111\ncuota_rango: [100, 120]\n", encoding="utf-8")
    cargada["datos"]["negocio"] = str(archivo)
    c = entrar(cargada, SUPERVISOR)
    assert c.get("/api/ajustes").json()["cuota_semanal_promedio"] is None  # nunca sobre datos ficticios
    with db.conectar(ruta_base(cargada)) as conexion:
        db.guardar_meta(conexion, origen="real")
    assert c.get("/api/ajustes").json()["cuota_semanal_promedio"] == 111
    assert c.get("/api/ajustes").json()["cuota_rango"] == [100, 120]
    c.put("/api/ajustes", json={"cuota_semanal_promedio": 115})
    assert c.get("/api/ajustes").json()["cuota_semanal_promedio"] == 115


def test_el_importe_no_supone_un_numero_fijo_de_cuotas():
    assert "cuotas_ventana" not in CFG["montos"]
    assert dominio.importe_en_mora([0.5, 0.5, 0.5], 100) == 150


def test_capacidad():
    assert CFG["calculadora"]["llamadas_por_dia"] == 40
    assert dominio.resumen_capacidad(99, 40) == "99 alertas = 2,5 días de un ejecutivo"
    assert dominio.resumen_capacidad(40, 40) == "40 alertas = 1 día de un ejecutivo"


def test_las_sorpresas_se_contactan_2_a_3_dias_antes_y_el_control_un_dia_antes():
    desde, hasta = dominio.ventana_de_contacto("2026-11-13", None, CFG)
    assert (desde, hasta) == (dt.date(2026, 11, 10), dt.date(2026, 11, 11))
    assert dominio.ventana_de_contacto("2026-11-13", "control", CFG) == (dt.date(2026, 11, 12),) * 2
    assert "2 a 3 días antes" in dominio.texto_contacto("sorpresas", "cuota 12", None, CFG)
    assert CFG["reglas"]["mora_operativa_desde_dia"] == 1 and CFG["reglas"]["umbral_evento_dias"] == 7


def _caso(i, pestana, vence=None, riesgo=0.5, grupo=None):
    return {"id_contrato": f"C{i:03d}", "ref": i, "pestana": pestana, "proxima_cuota": vence,
            "riesgo": riesgo, "grupo_piloto": grupo}


def test_plan_empieza_el_lunes_y_respeta_capacidad_y_ventanas():
    dias = dias_del_plan("2026-11-01", 5)   # domingo -> lunes 2
    assert dias[0] == dt.date(2026, 11, 2) and len(dias) == 5
    casos = [_caso(i, "atrasados") for i in range(5)]
    casos += [_caso(10, "sorpresas", "2026-11-06"), _caso(11, "sorpresas", "2026-11-08")]
    agenda, sin_cupo = programar(casos, dias, 3, CFG)
    assert [len(agenda[d]) for d in dias] == [3, 3, 0, 1, 0] and sin_cupo == []
    # Martes: primero los atrasados pendientes y luego la sorpresa que vence el viernes (3 días antes).
    assert [c["id_contrato"] for c in agenda[dias[1]]] == ["C003", "C004", "C010"]
    assert agenda[dias[3]][0]["id_contrato"] == "C011"   # vence domingo: no se llama antes del jueves
    assert not any(c["tarde"] for c in [agenda[dias[1]][2], agenda[dias[3]][0]])
    _, fuera = programar([_caso(i, "atrasados") for i in range(7)], dias[:2], 3, CFG)
    assert len(fuera) == 1


def test_endpoint_del_plan(cliente):
    p = cliente.get("/api/plan").json()
    assert p["capacidad"] == "99 alertas = 2,5 días de un ejecutivo" and p["por_dia"] == 40 and not p["terminado"]
    assert all(len(e["casos"]) <= 40 for d in p["dias"] for e in d["ejecutivos"])
    assert p["dias"][0]["fecha_iso"] == "2026-11-02" and p["casos"] == 119
    refs = {c["ref"] for d in p["dias"] for e in d["ejecutivos"] for c in e["casos"]}
    en_plan_o_aparte = refs | {c["ref"] for c in p["sin_cupo_casos"] + p["en_espera"]}
    gestionados = {c["ref"] for pestana in ("atrasados", "sorpresas")
                   for c in cliente.get(f"/api/bandeja?pestana={pestana}&estado=gestionado").json()["casos"]}
    assert len(en_plan_o_aparte | gestionados) == 119
    assert cliente.get("/api/plan").json()["dias"] == p["dias"]  # regenerar no mueve ni amplía nada


# ---------------------------------------------------------------- ERP
def _fila(cliente_id, **cambios):
    return {"codigo_cliente": cliente_id, "fecha": "2026-11-02", "canal": "Llamada", "resultado": "Promesa de pago",
            "monto_prometido": "120.50", "fecha_promesa": "06/11/2026", "nota": "", **cambios}


def _un_cliente(cliente):
    return cliente.get("/api/bandeja").json()["casos"][-1]


def test_el_erp_envia_y_lee_sin_duplicar(cliente):
    caso = _un_cliente(cliente)
    lote = {"gestiones": [_fila(caso["id"], nota="llamar en la tarde")]}
    primero = cliente.post("/api/erp/gestiones", json=lote).json()
    assert (primero["nuevas"], primero["repetidas"], primero["rechazadas"]) == (1, 0, [])
    assert cliente.post("/api/erp/gestiones", json=lote).json()["repetidas"] == 1
    leidas = cliente.get("/api/erp/gestiones?desde=2026-11-02").json()["gestiones"]
    mia = next(g for g in leidas if g["nota"] == "llamar en la tarde")
    assert list(mia) == [*COLUMNAS, "evento_id", "confirmado", "monto_confirmado"] and mia["resultado"] == "promesa" and mia["fecha_promesa"] == "2026-11-06"
    ficha = cliente.get(f"/api/clientes/{caso['ref']}").json()
    assert any(g["desde_erp"] for g in ficha["gestiones"])


@pytest.mark.parametrize("cambio, motivo", [
    ({"codigo_cliente": "NOEXISTE"}, "codigo_cliente"), ({"canal": "paloma"}, "canal"),
    ({"resultado": "quizá"}, "resultado"), ({"fecha": "ayer"}, "fecha"),
    ({"fecha_promesa": ""}, "fecha_promesa"), ({"monto_prometido": "mucho"}, "monto"),
])
def test_el_erp_informa_las_filas_rechazadas(cambio, motivo, cliente):
    r = cliente.post("/api/erp/gestiones", json={"gestiones": [_fila(_un_cliente(cliente)["id"], **cambio)]}).json()
    assert r["nuevas"] == 0 and motivo in r["rechazadas"][0]["motivo"]


def test_csv_del_erp_ida_y_vuelta_sin_datos_personales(cliente, cargada):
    caso = _un_cliente(cliente)
    csv_erp = ",".join(COLUMNAS) + f"\n{caso['id']},02/11/2026 09:30,whatsapp,contactado,,,su celular 987654321\n"
    r = cliente.post("/api/erp/importar", json={"contenido": csv_erp}).json()
    assert r["nuevas"] == 1 and r["notas_omitidas"] == 1
    salida = cliente.post("/api/erp/exportar", json={}).json()
    archivo = next((ruta_base(cargada).parent / "exportaciones").glob("erp_gestiones_*.csv"))
    texto = archivo.read_text(encoding="utf-8-sig")
    assert salida["filas"] == len(leer_csv_erp(texto)) and "987654321" not in texto
    vuelta = cliente.post("/api/erp/importar", json={"contenido": texto}).json()
    assert vuelta["nuevas"] == 0 and vuelta["repetidas"] == salida["filas"]
    assert cliente.post("/api/erp/importar", json={"contenido": "a,b\n1,2\n"}).status_code == 422


def test_una_base_antigua_se_actualiza_sola(cargada):
    with db.conectar(ruta_base(cargada)) as c:
        c.execute("ALTER TABLE gestiones DROP COLUMN fuente")
        c.execute("PRAGMA user_version = 0")
    with db.conectar(ruta_base(cargada)) as c:
        assert "fuente" in [f[1] for f in c.execute("PRAGMA table_info(gestiones)")]


def test_modo_sin_llm(cliente):
    estado = cliente.get("/api/agente/estado").json()
    assert estado["modo"] == "sin_llm" and estado["ficticios"]
    import app
    # Solo app/agente/llm.py puede abrir conexiones salientes.
    codigo = " ".join(p.read_text(encoding="utf-8") for p in (app.RAIZ / "app").rglob("*.py") if p.name != "llm.py")
    assert not any(t in codigo for t in ("import anthropic", "import openai", "import requests", "import httpx", "urlopen"))


@pytest.mark.parametrize("vence, esperado", [
    ("2026-11-02", "lo antes posible (vence el lun 2 nov)"),   # vence el mismo lunes
    ("2026-11-04", "a más tardar el lun 2 nov"),
    ("2026-11-06", "entre el mar 3 nov y el mié 4 nov"),
])
def test_ventana_ya_abierta_o_cerrada_al_empezar_el_plan(vence, esperado):
    assert dominio.texto_contacto("sorpresas", vence, None, CFG, "2026-11-01") == esperado


def test_una_sorpresa_que_ya_no_llega_a_su_ventana_se_marca():
    dias = dias_del_plan("2026-11-01", 5)
    agenda, _ = programar([_caso(1, "sorpresas", "2026-11-02"), _caso(2, "atrasados")], dias, 5, CFG)
    assert {c["id_contrato"]: c["tarde"] for c in agenda[dias[0]]} == {"C001": True, "C002": False}
