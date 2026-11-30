"""Reloj operativo, plan persistente, reasignaciones, continuidad, seguimientos y cambio de regla."""
import datetime as dt

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from conftest import EJECUTIVO, GERENCIA, SUPERVISOR, entrar
from app import db, entrega, reglas, reloj, ruta_base
from app.api import crear_app
from app.esquema import ErrorDeDatos
from app.importar import importar
from app.plan import semana

CONTACTO = {"canal": "llamada", "resultado": "contactado"}


def _casos(cliente):
    return [c for p in ("atrasados", "sorpresas") for c in cliente.get(f"/api/bandeja?pestana={p}").json()["casos"]]


def _sql(cfg, consulta, *valores):
    with db.conectar(ruta_base(cfg)) as c:
        return [tuple(f) for f in c.execute(consulta, valores)]


def _reloj(cfg, fecha, modo="demo"):
    with db.conectar(ruta_base(cfg)) as c:
        reloj.fijar(c, modo, fecha)


# ---------------------------------------------------------------- reloj
def test_el_reloj_manda_en_la_fecha_y_solo_admite_fechas_validas(cargada):
    jefe = entrar(cargada, GERENCIA)
    assert jefe.get("/api/sesion").json()["reloj"]["fecha"] == "2026-11-02"
    assert jefe.put("/api/reloj", json={"modo": "demo", "fecha": "2026-11-05"}).json()["fecha"] == "2026-11-05"
    for cuerpo in ({"modo": "demo", "fecha": "2026-10-01"}, {"modo": "demo", "fecha": "2027-05-01"},
                   {"modo": "real"}, {"modo": "otro"}):
        assert jefe.put("/api/reloj", json=cuerpo).status_code == 422, cuerpo
    e = entrar(cargada, EJECUTIVO)
    assert e.get("/api/jornada").json()["fecha"] == "jue 5 nov"


def test_lo_registrado_en_simulacion_no_aparece_en_la_operacion_real(cfg, copia, monkeypatch):
    (copia / ".ficticio").unlink()
    importar(cfg, copia)
    monkeypatch.setattr(reloj, "_hoy_real", lambda: dt.date(2026, 11, 3))
    with db.conectar(ruta_base(cfg)) as c:
        assert reloj.estado(c)["modo"] == "real"
        with pytest.raises(ValueError, match="ficticios"):
            reloj.fijar(c, "demo")
        assert reloj.fijar(c, "simulacion")["fecha"] == "2026-11-02"
        c.execute("INSERT INTO gestiones (id_contrato, creado, canal, resultado, contexto) VALUES "
                  "('CLI0001', '2026-11-02T10:00:00', 'llamada', 'contactado', 'simulacion')")
        from app import gestiones

        assert gestiones.por_contrato(c)
        reloj.fijar(c, "real")
        assert reloj.estado(c)["fecha"] == "2026-11-03" and not gestiones.por_contrato(c)


def test_no_se_asigna_trabajo_en_fechas_pasadas(cargada):
    corte, hoy = "2026-11-01", dt.date(2026, 11, 4)
    assert semana(corte, cargada, hoy, 5) == [dt.date(2026, 11, d) for d in (4, 5, 6)]
    assert semana(corte, cargada, dt.date(2026, 11, 8), 5)[0] == dt.date(2026, 11, 9)
    assert semana(corte, cargada, dt.date(2026, 11, 14), 5) == []   # sábado: no queda día hábil en el horizonte
    assert semana(corte, cargada, dt.date(2026, 11, 29), 5) == []
    _reloj(cargada, "2026-11-29")
    s = entrar(cargada, SUPERVISOR)
    plan = s.get("/api/plan").json()
    assert plan["terminado"] and plan["dias"] == [] and not _sql(cargada, "SELECT 1 FROM plan_dia")
    jornada = entrar(cargada, EJECUTIVO).get("/api/jornada").json()
    assert jornada["plan_terminado"] and jornada["lista"] == []


# ---------------------------------------------------------------- plan persistente
def test_el_plan_se_guarda_respeta_cupos_y_no_crece_al_regenerar(cargada):
    cargada["calculadora"]["llamadas_por_dia"] = 5
    s = entrar(cargada, SUPERVISOR)
    primero = s.get("/api/plan").json()
    guardado = _sql(cargada, "SELECT fecha, id_contrato, ejecutivo_id FROM plan_dia ORDER BY id")
    assert guardado and primero["sin_cupo"] > 0
    assert s.get("/api/plan").json() == primero
    assert _sql(cargada, "SELECT fecha, id_contrato, ejecutivo_id FROM plan_dia ORDER BY id") == guardado
    maximo = _sql(cargada, "SELECT MAX(n) FROM (SELECT COUNT(*) n FROM plan_dia GROUP BY fecha, ejecutivo_id)")
    assert maximo == [(5,)]
    repetidos = _sql(cargada, "SELECT id_contrato FROM plan_dia WHERE tipo <> 'seguimiento' "
                              "GROUP BY id_contrato HAVING COUNT(*) > 1")
    assert repetidos == []


def test_lo_ya_atendido_consume_cupo_y_no_se_reasigna(cargada):
    cargada["calculadora"]["llamadas_por_dia"] = 5
    s = entrar(cargada, SUPERVISOR)
    plan = s.get("/api/plan").json()
    grupo = plan["dias"][0]["ejecutivos"][0]
    caso = next(c for c in grupo["casos"] if c["estado"] == "pendiente")
    otro = next(e["id"] for e in plan["ejecutivos"] if e["equipo"] == "Norte" and e["id"] != grupo["ejecutivo_id"])
    assert s.post(f"/api/clientes/{caso['ref']}/gestiones", json=CONTACTO).status_code == 201
    r = s.post("/api/asignaciones", json={"ref": caso["ref"], "ejecutivo_id": otro, "motivo": "carga"})
    assert r.status_code == 409 and "atendido" in r.json()["detail"]
    despues = s.get("/api/plan").json()["dias"][0]["ejecutivos"]
    assert all(len(g["casos"]) <= 5 for g in despues)


def test_reasignar_exige_cupo_motivo_y_queda_auditado(cargada):
    cargada["calculadora"]["llamadas_por_dia"] = 5
    s = entrar(cargada, SUPERVISOR)
    plan = s.get("/api/plan").json()
    dia = plan["dias"][0]["ejecutivos"]
    origen, destino = [g for g in dia][:2]
    caso = next(c for c in origen["casos"] if c["estado"] == "pendiente")
    url, cuerpo = "/api/asignaciones", {"ref": caso["ref"], "ejecutivo_id": destino["ejecutivo_id"]}
    assert s.post(url, json=cuerpo).status_code == 422
    assert s.post(url, json={**cuerpo, "motivo": "equilibrar"}).status_code == 409  # el destino está lleno
    cargada["calculadora"]["llamadas_por_dia"] = 6
    assert s.post(url, json={**cuerpo, "motivo": "equilibrar"}).status_code == 200
    duenio = _sql(cargada, "SELECT a.ejecutivo_id FROM asignaciones a JOIN refs r USING (id_contrato) "
                           "WHERE r.ref = ?", caso["ref"])
    assert duenio == [(destino["ejecutivo_id"],)]
    assert _sql(cargada, "SELECT COUNT(*) FROM auditoria WHERE accion = 'cartera.reasignacion'") == [(1,)]


def test_una_gestion_repetida_se_rechaza(cargada):
    e = entrar(cargada, EJECUTIVO)
    ref = _casos(e)[0]["ref"]
    url = f"/api/clientes/{ref}/gestiones"
    assert e.post(url, json=CONTACTO).status_code == 201
    assert e.post(url, json=CONTACTO).status_code == 409
    assert e.post(url, json={**CONTACTO, "canal": "visita"}).status_code == 201


def test_promesas_crean_seguimientos_que_aparecen_en_su_fecha(cargada):
    e = entrar(cargada, EJECUTIVO)
    ref = next(c["ref"] for c in _casos(e) if c["estado"] == "pendiente")
    r = e.post(f"/api/clientes/{ref}/gestiones",
               json={"canal": "llamada", "resultado": "promesa", "promesa_fecha": "2026-11-04", "monto": 50})
    assert r.json()["seguimiento"]["revisar"] == "jue 5 nov"
    lista = e.get("/api/seguimientos").json()["seguimientos"]
    assert any(s["ref"] == ref and s["fecha"] == "jue 5 nov" for s in lista)
    _reloj(cargada, "2026-11-06")
    jefe = entrar(cargada, EJECUTIVO)
    assert jefe.get("/api/seguimientos").json()["vencidos"] >= 1
    caso = next(c for c in _casos(jefe) if c["ref"] == ref)
    assert caso["estado"] == "promesa_vencida"
    assert jefe.post(f"/api/clientes/{ref}/seguimientos",
                     json={"fecha": "2026-11-01", "motivo": "tarde"}).status_code == 422


# ---------------------------------------------------------------- continuidad
def test_flujo_de_continuidad_de_detectado_a_estabilizado(cargada):
    jefe = entrar(cargada, SUPERVISOR)
    casos = jefe.get("/api/continuidad").json()["casos"]
    caso = next(c for c in casos if c["etapa"] == "detectado" and not c["propuesta"] and not c["promesas_pendientes"])
    ref, ejecutivo = caso["ref"], None
    for correo in (EJECUTIVO, "ejecutivo2@demo.pulse"):
        x = entrar(cargada, correo)
        if x.get(f"/api/continuidad/{ref}").status_code == 200:
            ejecutivo = x
    url = f"/api/continuidad/{ref}"
    assert ejecutivo.post(url, json={"etapa": "estabilizado", "nota": "listo ya"}).status_code == 403
    assert ejecutivo.post(url, json={"etapa": "revision", "nota": "a mano"}).status_code == 422
    r = ejecutivo.post(url, json={"etapa": "evaluacion", "nota": "Se conversará sobre la semana",
                                  "revision": "2026-11-05"})
    assert r.status_code == 200 and r.json()["caso"]["etapa"] == "evaluacion"
    p = ejecutivo.post(f"/api/clientes/{ref}/analizar", json={}).json()["propuesta"]
    assert p["accion"] == "plan_continuidad" and ejecutivo.get(url).json()["caso"]["etapa"] == "plan"
    ejecutivo.post(f"/api/propuestas/{p['id']}/enviar", json={})
    assert jefe.get(url).json()["caso"]["etapa"] == "revision"
    assert jefe.post(url, json={"etapa": "estabilizado", "nota": "aún no"}).status_code == 409
    assert jefe.post(f"/api/propuestas/{p['id']}/aprobar", json={}).status_code == 200
    assert ejecutivo.post(f"/api/propuestas/{p['id']}/ejecutar", json=CONTACTO).status_code == 200
    assert jefe.get(url).json()["caso"]["etapa"] == "seguimiento"
    final = jefe.post(url, json={"etapa": "estabilizado", "nota": "Volvió a pagar según lo acordado"}).json()
    assert final["caso"]["etapa"] == "estabilizado" and final["caso"]["propuesta"] is None
    assert [h["etapa"] for h in final["evolucion"]] == ["En evaluación", "Estabilizado"]


# ---------------------------------------------------------------- cambio de regla
def test_las_reglas_mal_escritas_detienen_el_arranque(cargada):
    for cambio in ({"fraccion_alertas": 2}, {"redondeo_top": "al azar"}, {"transformacion": [0.5, 0.9]},
                   {"fecha_corte": "ayer"}, {"umbral_evento_dias": 0}):
        malo = {**cargada, "reglas": {**cargada["reglas"], **cambio}}
        with pytest.raises(reglas.ReglasInvalidas):
            crear_app(malo)


@pytest.mark.parametrize("redondeo, esperado", [("arriba", 99), ("abajo", 98), ("cercano", 98)])
def test_el_redondeo_del_top_sale_de_la_regla(cargada, redondeo, esperado):
    cargada["reglas"]["redondeo_top"] = redondeo
    assert reglas.alertas(492, cargada) == esperado


@pytest.mark.parametrize("cambio, mensaje", [
    ({"fraccion_alertas": 0.10}, "top 50"), ({"transformacion": [0.01, 0.96]}, "sale de sus cuotas"),
    ({"horizonte_dias": 7}, "7 días siguientes"), ({"version_modelo": "v19"}, "compatible"),
    ({"contratos_esperados": 500}, "500 contratos"), ({"cuotas_por_contrato": 3}, "3 cuotas"),
])
def test_una_regla_distinta_rechaza_salidas_antiguas(cfg, carpeta_demo, cambio, mensaje):
    cfg["reglas"].update(cambio)
    with pytest.raises(ErrorDeDatos, match=mensaje):
        importar(cfg, carpeta_demo)


def test_el_umbral_nuevo_llega_a_las_pantallas_y_al_piloto(cargada):
    cargada["reglas"].update(umbral_evento_dias=5, id="regla-de-prueba")
    g = entrar(cargada, GERENCIA)
    assert g.get("/api/sesion").json()["reglas"]["umbral_evento_dias"] == 5
    assert g.get("/api/gerencia").json()["observado_al_corte"]["dias"] == 5
    assert "5 días" in g.get("/api/piloto").json()["definicion"]["ventana"]
    assert g.get("/api/modelo").json()["regla_coincide"] is False  # los datos se importaron con otra regla


# ---------------------------------------------------------------- entrega contra el Excel
def _excel(ruta, filas):
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Cuotas y pagos"
    hoja.append(["Código de cliente", "Código de unidad (API)", "N° de cuota", "Fecha esperada de pago", "N° de pagos",
                 "Fecha del primer pago", "Fecha en que se completó", "Días hasta el primer pago",
                 "Días de atraso (hasta completar)", "Comentario"])
    for cliente, n, fecha in filas:
        hoja.append([cliente, "U", n, fecha, 0, None, None, None, None, None])
    libro.save(ruta)


def test_la_entrega_se_genera_sin_plantilla_y_contrasta_con_el_excel(tmp_path, capsys):
    origen = tmp_path / "entrega.csv"
    origen.write_text("codigo_cliente,fecha_corte,probabilidad\nB2,2026-11-01,0.123456789012\n"
                      "A1,2026-11-01,0.5\n", encoding="utf-8")
    excel = tmp_path / "cuotas_pagos.xlsx"
    _excel(excel, [("A1", 1, "08/11/2026"), ("A1", 2, "15/11/2026"), ("B2", 1, "02/11/2026"),
                   ("B2", 2, "09/11/2026"), ("C3", 1, "25/10/2026")])  # C3 no es elegible
    salida = tmp_path / "final.csv"
    argumentos = ["--entrega", str(origen), "--excel", str(excel), "--salida", str(salida), "--filas", "2"]
    assert entrega.main(argumentos) == 0
    assert salida.read_bytes() == (b"codigo_cliente,fecha_corte,probabilidad\nA1,2026-11-01,0.5\n"
                                   b"B2,2026-11-01,0.123456789012\n")
    informe = (tmp_path / "informe_entrega.md").read_text(encoding="utf-8")
    assert "Validación estructural" in informe and "no lo certifica" in informe and "A1" not in informe
    assert "A1" not in capsys.readouterr().out and origen.read_text(encoding="utf-8").startswith("codigo_cliente")


@pytest.mark.parametrize("filas, mensaje", [
    ("A1,2026-11-01,0.5\n", "filas"), ("A1,2026-11-01,0.5\nA1,2026-11-01,0.5\n", "duplicados"),
    ("A1,2026-11-01,0.5\nB2,2026-11-02,0.5\n", "fecha_corte"), ("A1,2026-11-01,\nB2,2026-11-01,0.5\n", "vacíos"),
    ("A1,2026-11-01,\"0,5\"\nB2,2026-11-01,0.5\n", "punto decimal"), ("A1,2026-11-01,nan\nB2,2026-11-01,0.5\n", "0 y 1"),
    ("A1,2026-11-01,1.2\nB2,2026-11-01,0.5\n", "0 y 1"), ("A1,2026-11-01,0.5\nZ9,2026-11-01,0.5\n", "elegibles"),
])
def test_la_entrega_rechaza_archivos_incorrectos(tmp_path, capsys, filas, mensaje):
    origen = tmp_path / "entrega.csv"
    origen.write_text("codigo_cliente,fecha_corte,probabilidad\n" + filas, encoding="utf-8")
    excel = tmp_path / "cuotas_pagos.xlsx"
    _excel(excel, [(c, n, f) for c in ("A1", "B2") for n, f in ((1, "02/11/2026"), (2, "09/11/2026"))])
    salida = tmp_path / "final.csv"
    assert entrega.main(["--entrega", str(origen), "--excel", str(excel), "--salida", str(salida), "--filas", "2"]) == 1
    texto = capsys.readouterr().out
    assert not salida.exists() and any(l.startswith("NO") and mensaje in l for l in texto.splitlines())


def test_el_cliente_sin_sesion_no_obtiene_el_reloj(cargada):
    assert "reloj" not in TestClient(crear_app(cargada)).get("/api/sesion").json()
