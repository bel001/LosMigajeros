"""Copilot, aprobaciones, Protect y Optimizer. Datos ficticios; el LLM es un servidor SIMULADO."""
import copy
import datetime as dt
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import cargar_config, db, dominio, ruta_base
from app.agente import herramientas, llm, orquestador
from app.api import crear_app
from app.plan import programar

CFG = cargar_config()
JEFE, ANA, BETO = ({"X-Usuario": u} for u in ("supervisor", "ejecutivo-a", "ejecutivo-b"))


@pytest.fixture(autouse=True)
def _sin_llm(monkeypatch, tmp_path):
    for clave in ("PROVEEDOR", "MODELO", "URL", "CLAVE", "ESPERA"):
        monkeypatch.delenv(f"PULSE_LLM_{clave}", raising=False)
    monkeypatch.setattr(llm, "RAIZ", tmp_path)  # no leer el .env real


@pytest.fixture
def cliente(cargada):
    return TestClient(crear_app(cargada))


def _casos(cliente):
    return [c for p in ("atrasados", "sorpresas") for c in cliente.get(f"/api/bandeja?pestana={p}").json()["casos"]]


def _sin_gestiones(cliente, **filtros):
    return next(c for c in _casos(cliente) if c["estado"] == "pendiente"
                and all(c[k] == v for k, v in filtros.items()))


def _analizar(cliente, ref, quien=ANA):
    r = cliente.post(f"/api/clientes/{ref}/analizar", json={}, headers=quien)
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- herramientas y modo sin LLM
def test_sin_llm_consulta_herramientas_reales_y_propone(cliente, cargada):
    caso = _sin_gestiones(cliente, caida_sostenida=True)
    r = _analizar(cliente, caso["ref"])
    assert r["modo"] == "sin_llm" and r["propuesta"]["accion"] == "plan_continuidad"
    assert r["propuesta"]["requiere_supervisor"] and r["propuesta"]["estado"] == "propuesta"
    nombres = [p["herramienta"] for p in r["pasos"]]
    assert nombres[-1] == "proponer_accion" and "acciones_permitidas" in nombres
    assert r["propuesta"]["evidencia"] == nombres[:-1]
    assert caso["id"] not in json.dumps(r["pasos"])  # las herramientas no devuelven códigos de cliente
    permitidas = next(p for p in r["pasos"] if p["herramienta"] == "acciones_permitidas")["resultado"]["acciones"]
    assert r["propuesta"]["accion"] in [a["accion"] for a in permitidas]
    assert not orquestador.cifras_inventadas(r["propuesta"]["razon"], r["pasos"])


def test_la_accion_depende_de_los_resultados(cliente):
    al_dia = _sin_gestiones(cliente, pestana="sorpresas", caida_sostenida=False)
    atrasado = _sin_gestiones(cliente, pestana="atrasados", caida_sostenida=False)
    uno, otro = (_analizar(cliente, c["ref"])["propuesta"]["accion"] for c in (al_dia, atrasado))
    assert uno in ("contacto_preventivo", "revision_gps") and otro == "acordar_pago"


def test_todas_las_herramientas_responden(cargada, cliente):
    ref = _sin_gestiones(cliente)["ref"]
    with db.conectar(ruta_base(cargada)) as c:
        ctx = herramientas.Contexto(c, cargada, cargada["usuarios"][0], ref)
        for nombre, (_, _, parametros) in herramientas.HERRAMIENTAS.items():
            if nombre != "proponer_accion":
                herramientas.ejecutar(ctx, nombre, {"ref": ref} if parametros else {})
        assert all(p["ok"] for p in ctx.pasos), [p for p in ctx.pasos if not p["ok"]]
        assert "error" in herramientas.ejecutar(ctx, "bloquear_vehiculo", {})
        assert "error" in herramientas.ejecutar(ctx, "riesgo_contrato", {"ref": ref + 1})
        assert "error" in herramientas.ejecutar(ctx, "proponer_accion",
                                                {"ref": ref, "accion": "sancionar", "razon": "x"})
        assert c.execute("SELECT COUNT(*) FROM propuestas").fetchone()[0] == 0


def test_el_agente_no_modifica_probabilidades_ni_contratos(cliente, cargada):
    def foto():
        with db.conectar(ruta_base(cargada)) as c:
            return [[tuple(f) for f in c.execute(f"SELECT * FROM {t}")] for t in db.TABLAS_MODELO]
    antes = foto()
    for caso in _casos(cliente)[:5]:
        _analizar(cliente, caso["ref"])
    assert foto() == antes


# ---------------------------------------------------------------- aprobación obligatoria
def _propuesta(cliente, **filtros):
    caso = _sin_gestiones(cliente, **filtros)
    return caso, _analizar(cliente, caso["ref"])["propuesta"]


def _paso(cliente, p, accion, quien, **cuerpo):
    return cliente.post(f"/api/propuestas/{p['id']}/{accion}", json=cuerpo, headers=quien)


GESTION = {"canal": "llamada", "resultado": "contactado"}


def test_nada_se_ejecuta_sin_aprobacion(cliente):
    _, p = _propuesta(cliente, pestana="atrasados", caida_sostenida=False)
    assert _paso(cliente, p, "ejecutar", ANA, **GESTION).status_code == 409
    assert _paso(cliente, p, "aprobar", JEFE).status_code == 409          # todavía no se envió
    assert _paso(cliente, p, "enviar", ANA).status_code == 200
    assert _paso(cliente, p, "ejecutar", ANA, **GESTION).status_code == 409
    assert _paso(cliente, p, "aprobar", ANA).status_code == 200           # acción normal: decide el ejecutivo
    hecho = _paso(cliente, p, "ejecutar", ANA, **GESTION)
    assert hecho.status_code == 200 and hecho.json()["estado"] == "ejecutada"
    assert hecho.json()["gestiones"][0]["registrado_por"] == "Ejecutivo A (demo)"
    assert [h["estado"] for h in hecho.json()["historia"]] == [
        "Propuesta", "Pendiente de aprobación", "Aprobada", "Ejecutada"]
    assert all(h["responsable"] and h["fecha"] for h in hecho.json()["historia"])
    assert hecho.json()["politica"].startswith("POL-02")
    assert _paso(cliente, p, "ejecutar", ANA, **GESTION).status_code == 409  # no se repite


def test_las_acciones_especiales_exigen_otro_supervisor(cliente):
    _, p = _propuesta(cliente, caida_sostenida=True)
    _paso(cliente, p, "enviar", ANA)
    assert _paso(cliente, p, "aprobar", ANA).status_code == 403
    assert _paso(cliente, p, "aprobar", BETO).status_code == 403
    assert _paso(cliente, p, "rechazar", JEFE).status_code == 422        # sin motivo
    assert _paso(cliente, p, "rechazar", JEFE, comentario="Primero confirmar el pago").json()["estado"] == "rechazada"
    assert _paso(cliente, p, "ejecutar", ANA, **GESTION).status_code == 409


def test_quien_envia_una_especial_no_la_aprueba(cliente):
    _, p = _propuesta(cliente, caida_sostenida=True)
    _paso(cliente, p, "enviar", JEFE)
    assert _paso(cliente, p, "aprobar", JEFE).status_code == 403


def test_una_propuesta_de_otro_corte_no_se_ejecuta(cliente, cargada):
    _, p = _propuesta(cliente, pestana="atrasados", caida_sostenida=False)
    _paso(cliente, p, "enviar", ANA)
    _paso(cliente, p, "aprobar", ANA)
    with db.conectar(ruta_base(cargada)) as c:
        c.execute("UPDATE propuestas SET fecha_corte = '2020-01-01'")
    assert _paso(cliente, p, "ejecutar", ANA, **GESTION).status_code == 409


def test_propuesta_manual_pasa_por_las_mismas_politicas(cliente):
    caso = _sin_gestiones(cliente, pestana="sorpresas", caida_sostenida=False)
    url = f"/api/clientes/{caso['ref']}/propuestas"
    texto = {"razon": "Quiere conversar sobre su cuota"}
    assert cliente.post(url, json={"accion": "plan_continuidad", **texto}).status_code == 422
    assert cliente.post(url, json={"accion": "bloquear", **texto}).status_code == 422
    assert cliente.post(url, json={"accion": "contacto_preventivo", "razon": "bloqueo del vehículo"}).status_code == 422
    assert cliente.post(url, json={"accion": "contacto_preventivo", **texto}).status_code == 201
    assert cliente.post(url, json={"accion": "contacto_preventivo", **texto}).status_code == 409


def test_el_grupo_de_control_no_recibe_propuestas(cliente):
    cliente.post("/api/piloto/iniciar", json={})
    control = next(c for c in _casos(cliente) if c["grupo_piloto"] == "control")
    r = _analizar(cliente, control["ref"])
    assert r["propuesta"] is None and "control" in r["nota"]
    assert cliente.get(f"/api/clientes/{control['ref']}/copiloto").json()["control"]
    assert control["ref"] not in [c["ref"] for c in cliente.get("/api/continuidad").json()["casos"]]


# ---------------------------------------------------------------- LLM simulado
def _simulado(guion):
    """Transporte falso con el formato de Ollama: cada elemento es la lista de llamadas de un turno."""
    turnos, enviado = iter(guion), []

    def transporte(url, cuerpo, cabeceras, espera):
        enviado.append(json.dumps(cuerpo, ensure_ascii=False))
        llamadas = next(turnos, [])
        return {"message": {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": n, "arguments": a}} for n, a in llamadas]}}

    return transporte, enviado


def _con_llm(monkeypatch, cargada, ref, guion):
    monkeypatch.setenv("PULSE_LLM_PROVEEDOR", "ollama")
    monkeypatch.setenv("PULSE_LLM_MODELO", "modelo-simulado")
    transporte, enviado = _simulado(guion)
    with db.conectar(ruta_base(cargada)) as c:
        return orquestador.analizar(c, cargada, ref, cargada["usuarios"][0], transporte), enviado


def test_llm_usa_funciones_y_solo_propone_lo_permitido(cliente, cargada, monkeypatch):
    caso = _sin_gestiones(cliente, pestana="atrasados", caida_sostenida=False)
    ref = caso["ref"]
    r, enviado = _con_llm(monkeypatch, cargada, ref, [
        [("evidencia_financiera", {"ref": ref})],
        [("proponer_accion", {"ref": ref, "accion": "plan_continuidad", "razon": "No corresponde"})],
        [("proponer_accion", {"ref": ref, "accion": "acordar_pago", "razon": "Debe 987654 soles"})],
        [("acciones_permitidas", {"ref": ref})],
        [("proponer_accion", {"ref": ref, "accion": "acordar_pago", "razon": "Tiene cuotas sin completar."})],
    ])
    assert r["modo"] == "llm" and r["propuesta"]["accion"] == "acordar_pago"
    assert r["propuesta"]["origen"] == "Copilot con LLM (modelo-simulado)"
    assert [p["ok"] for p in r["pasos"]] == [True, False, False, True, True]
    assert "cifras" in r["pasos"][2]["resultado"]["error"]
    assert not any(caso["id"] in cuerpo for cuerpo in enviado)


@pytest.mark.parametrize("guion", [[], [[("borrar_contrato", {})]]])
def test_si_el_llm_no_propone_se_usan_las_reglas(cliente, cargada, monkeypatch, guion):
    ref = _sin_gestiones(cliente)["ref"]
    r, _ = _con_llm(monkeypatch, cargada, ref, guion)
    assert r["modo"] == "sin_llm" and "reglas" in r["nota"] and r["propuesta"]["origen"].endswith("(respaldo)")


def test_si_el_llm_falla_se_usan_las_reglas(cliente, cargada, monkeypatch):
    monkeypatch.setenv("PULSE_LLM_PROVEEDOR", "ollama")
    monkeypatch.setenv("PULSE_LLM_MODELO", "x")

    def caido(*_):
        raise OSError("sin servidor")

    with db.conectar(ruta_base(cargada)) as c:
        r = orquestador.analizar(c, cargada, _sin_gestiones(cliente)["ref"], cargada["usuarios"][0], caido)
    assert r["modo"] == "sin_llm" and r["propuesta"] and "No se pudo usar el modelo" in r["nota"]


def test_con_datos_reales_el_llm_queda_desactivado(cliente, cargada, monkeypatch):
    ref = _sin_gestiones(cliente)["ref"]
    with db.conectar(ruta_base(cargada)) as c:
        db.guardar_meta(c, origen="real")

    def prohibido(*_):
        raise AssertionError("no debe haber ninguna conexión")

    monkeypatch.setenv("PULSE_LLM_PROVEEDOR", "api")
    monkeypatch.setenv("PULSE_LLM_MODELO", "x")
    monkeypatch.setenv("PULSE_LLM_URL", "https://ejemplo.invalid/v1")
    monkeypatch.setenv("PULSE_LLM_CLAVE", "clave-ficticia")
    with db.conectar(ruta_base(cargada)) as c:
        r = orquestador.analizar(c, cargada, ref, cargada["usuarios"][0], prohibido)
    assert r["modo"] == "sin_llm" and "datos reales" in r["nota"]
    estado = cliente.get("/api/agente/estado").text
    assert "clave-ficticia" not in estado


@pytest.mark.parametrize("entorno", [
    {"PROVEEDOR": "ollama", "MODELO": "m", "URL": "http://otro-equipo:11434"},
    {"PROVEEDOR": "api", "MODELO": "m", "URL": "http://ejemplo.invalid/v1", "CLAVE": "k"},
    {"PROVEEDOR": "api", "MODELO": "m", "URL": "https://ejemplo.invalid/v1"},
])
def test_configuracion_insegura_del_llm(monkeypatch, entorno):
    for clave, valor in entorno.items():
        monkeypatch.setenv(f"PULSE_LLM_{clave}", valor)
    with pytest.raises(llm.ErrorLLM):
        llm.configuracion()


def test_formato_de_una_api_compatible():
    def transporte(url, cuerpo, cabeceras, espera):
        assert url == "https://x.invalid/v1/chat/completions" and cabeceras["Authorization"] == "Bearer k"
        return {"choices": [{"message": {"tool_calls": [
            {"id": "a1", "function": {"name": "riesgo_cartera", "arguments": "{}"}}]}}]}

    c = llm.Cliente({"proveedor": "api", "modelo": "m", "url": "https://x.invalid/v1", "clave": "k", "espera": 1},
                    transporte)
    _, llamadas = c.chat([], [])
    assert llamadas == [{"id": "a1", "nombre": "riesgo_cartera", "argumentos": {}}]
    assert c.respuesta_de_herramienta(llamadas[0], {"a": 1})["tool_call_id"] == "a1"


# ---------------------------------------------------------------- Protect
def test_protect_no_presenta_probabilidades(cliente):
    r = cliente.get("/api/continuidad")
    d = r.json()
    assert d["total"] > 0 and "No es una probabilidad" in d["nota"] and "%" not in r.text
    orden = [("Inmediata", "Alta", "Seguimiento").index(c["urgencia"]) for c in d["casos"]]
    assert orden == sorted(orden)
    assert all(c["senales"] and c["calidad"]["historial"] and c["requiere_supervisor"] for c in d["casos"])


# ---------------------------------------------------------------- Optimizer
def _caso(i, pestana="atrasados", vence=None, **extra):
    return {"id_contrato": f"C{i:03d}", "ref": i, "pestana": pestana, "proxima_cuota": vence, "riesgo": 1 - i / 1000,
            "grupo_piloto": None, **extra}


def test_la_capacidad_es_acumulada_y_hay_reserva_para_prevencion():
    lunes = dt.date(2026, 11, 2)
    dias = [lunes, lunes + dt.timedelta(days=1)]
    casos = [_caso(i) for i in range(100)] + [_caso(200 + i, "sorpresas", "2026-11-04") for i in range(5)]
    agenda, fuera = programar(casos, dias, 40, CFG, {lunes: 15}, 0.2)
    assert [len(agenda[d]) for d in dias] == [25, 40] and len(fuera) == 40
    assert sum(c["tipo"] == "preventivo" for c in agenda[lunes]) == 5  # ventana abierta: usa la reserva
    llenos, _ = programar(casos, dias, 40, CFG, {lunes: 45}, 0.2)
    assert llenos[lunes] == []
    sin_preventivos, _ = programar(casos[:100], dias, 40, CFG, None, 0.2)
    assert len(sin_preventivos[lunes]) == 40  # la reserva sin usar se libera


def test_promesas_primero_y_no_antes_de_su_fecha():
    lunes = dt.date(2026, 11, 2)
    dias = [lunes + dt.timedelta(days=i) for i in range(5)]
    casos = [_caso(1), _caso(2, seguimiento=lunes + dt.timedelta(days=3)),
             _caso(3, seguimiento=lunes - dt.timedelta(days=4), vencida=True), _caso(4, caida_sostenida=True)]
    agenda, _ = programar(casos, dias, 10, CFG)
    assert [c["ref"] for c in agenda[lunes]] == [3, 4, 1] and [c["ref"] for c in agenda[dias[3]]] == [2]
    assert agenda[lunes][0]["tarde"]


def test_no_se_programa_trabajo_nuevo_en_dias_pasados():
    lunes = dt.date(2026, 11, 2)
    dias = [lunes + dt.timedelta(days=i) for i in range(5)]
    agenda, _ = programar([_caso(1)], dias, 10, CFG, desde_hoy=dias[2])
    assert agenda[lunes] == [] and [c["ref"] for c in agenda[dias[2]]] == [1]


def test_nadie_supera_40_por_dia(cliente):
    plan = cliente.get("/api/plan?gestores=2").json()
    assert all(len(e["casos"]) <= 40 for d in plan["dias"] for e in d["ejecutivos"])
    antes = [c["ref"] for c in _casos(cliente)]
    assert antes == [c["ref"] for c in _casos(cliente)]  # el plan no altera el ranking


def test_ninguna_salida_del_copiloto_propone_sanciones(cliente, cargada):
    textos = [cliente.get("/api/continuidad").text, cliente.get("/api/agente/estado").text]
    for caso in _casos(cliente)[:8]:
        textos.append(json.dumps(_analizar(cliente, caso["ref"]), ensure_ascii=False))
    with db.conectar(ruta_base(cargada)) as c:
        ctx = herramientas.Contexto(c, cargada, cargada["usuarios"][0])
        textos.append(json.dumps(herramientas.ejecutar(ctx, "politicas_cobranza", {}), ensure_ascii=False))
    assert not [t for x in textos for t in dominio.terminos_en(x, CFG["terminos_prohibidos"])]


def test_analisis_simultaneos_dejan_una_sola_propuesta(cliente, cargada):
    ref = _sin_gestiones(cliente)["ref"]
    with ThreadPoolExecutor(8) as hilos:
        respuestas = list(hilos.map(
            lambda _: cliente.post(f"/api/clientes/{ref}/analizar", json={}).status_code, range(16)))
    assert set(respuestas) <= {200, 409}
    with db.conectar(ruta_base(cargada)) as c:
        assert c.execute("SELECT COUNT(*) FROM propuestas").fetchone()[0] == 1
