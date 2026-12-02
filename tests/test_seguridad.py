"""Autenticación, sesiones, CSRF y la matriz de permisos aplicada en el servidor. Datos ficticios.

Estas pruebas usan los permisos REALES (sin la fixture sin_restricciones).
"""
import datetime as dt

import pytest
from fastapi.testclient import TestClient

from conftest import ADMIN, EJECUTIVO, EJECUTIVO2, EJECUTIVO_SUR, GERENCIA, SUPERVISOR, SUPERVISOR_SUR, entrar
from app import auth, db, permisos, ruta_base, usuarios
from app.api import PUBLICAS, crear_app

CONTACTO = {"canal": "llamada", "resultado": "contactado"}


def _casos(cliente):
    return [c for p in ("atrasados", "sorpresas") for c in cliente.get(f"/api/bandeja?pestana={p}").json()["casos"]]


def _sql(cfg, consulta, *valores):
    with db.conectar(ruta_base(cfg)) as c:
        return [tuple(f) for f in c.execute(consulta, valores)]


# ---------------------------------------------------------------- denegación por defecto
def test_toda_ruta_de_la_api_exige_sesion(cargada):
    app = crear_app(cargada)
    anonimo = TestClient(app)
    revisadas = 0
    for camino, metodos in app.openapi()["paths"].items():  # todas las rutas declaradas
        for metodo in (m.upper() for m in metodos):
            if (metodo, camino) in PUBLICAS:
                continue
            url = camino.replace("{ref}", "1").replace("{numero}", "1").replace("{gestion}", "1")
            r = anonimo.request(metodo, url, json={} if metodo != "GET" else None)
            assert r.status_code == 401, (metodo, camino, r.status_code)
            revisadas += 1
    assert revisadas > 35
    assert anonimo.get("/api/cualquier-cosa").status_code == 401


def test_sin_sesion_solo_se_sabe_si_es_la_demo(cargada):
    r = TestClient(crear_app(cargada)).get("/api/sesion").json()
    assert r["autenticado"] is False and r["demo"] and "fecha_corte" not in r and "usuario" not in r


def test_un_usuario_sin_permisos_no_entra_en_ninguna_ruta_protegida(cargada, monkeypatch):
    """Si a un rol no se le concede nada, todo lo que no sea su sesión queda denegado."""
    cliente = entrar(cargada, EJECUTIVO)
    monkeypatch.setattr(permisos, "MATRIZ", {})
    libres = {"/api/sesion", "/api/entrar", "/api/demo/entrar", "/api/salir"}
    for camino, metodos in cliente.app.openapi()["paths"].items():
        for metodo in (m.upper() for m in metodos):
            if camino in libres:
                continue
            url = camino.replace("{ref}", "1").replace("{numero}", "1").replace("{gestion}", "1")
            r = cliente.request(metodo, url, json={} if metodo != "GET" else None)
            # 422 = el cuerpo vacío se rechaza antes de mirar el permiso; nunca debe responder con éxito.
            assert r.status_code in (403, 422), (metodo, camino, r.status_code)


# ---------------------------------------------------------------- contraseñas y sesiones
def test_las_contrasenas_se_guardan_con_argon2id(cargada):
    claves = _sql(cargada, "SELECT clave FROM usuarios")
    assert claves and all(c.startswith("$argon2id$") for (c,) in claves)
    assert cargada["demo"]["clave"] not in str(claves)


def test_cookie_httponly_y_samesite_y_la_base_no_guarda_el_token(cargada):
    cliente = TestClient(crear_app(cargada))
    r = cliente.post("/api/entrar", json={"correo": EJECUTIVO, "clave": cargada["demo"]["clave"]})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" not in cookie
    token = r.cookies["pulse_sesion"]
    assert token not in str(_sql(cargada, "SELECT * FROM sesiones"))
    cargada["servidor"]["https"] = True
    seguro = TestClient(crear_app(cargada)).post("/api/entrar",
                                                 json={"correo": EJECUTIVO, "clave": cargada["demo"]["clave"]})
    assert "secure" in seguro.headers["set-cookie"].lower()


def test_escribir_exige_el_token_csrf(cargada):
    cliente = entrar(cargada, EJECUTIVO)
    ref = _casos(cliente)[0]["ref"]
    url = f"/api/clientes/{ref}/gestiones"
    token = cliente.headers.pop("X-CSRF")
    assert cliente.post(url, json=CONTACTO).status_code == 403
    assert cliente.post(url, json=CONTACTO, headers={"X-CSRF": "otro"}).status_code == 403
    assert cliente.post(url, json=CONTACTO, headers={"X-CSRF": token}).status_code == 201


def test_el_rol_no_se_elige_desde_el_navegador(cargada):
    cliente = entrar(cargada, EJECUTIVO)
    r = cliente.get("/api/admin/usuarios", headers={"X-Usuario": ADMIN, "X-Rol": "admin"})
    assert r.status_code == 403


def test_cerrar_sesion_la_revoca(cargada):
    cliente = entrar(cargada, EJECUTIVO)
    token = cliente.cookies["pulse_sesion"]
    assert cliente.post("/api/salir", json={}).status_code == 200
    cliente.cookies.set("pulse_sesion", token)
    assert cliente.get("/api/jornada").status_code == 401


@pytest.mark.parametrize("campo, antiguedad", [("expira", 1), ("visto", 31 * 60)])
def test_la_sesion_expira_por_tiempo_o_inactividad(cargada, campo, antiguedad):
    cliente = entrar(cargada, EJECUTIVO)
    pasado = (dt.datetime.now() - dt.timedelta(seconds=antiguedad)).isoformat(timespec="seconds")
    _sql(cargada, f"UPDATE sesiones SET {campo} = ?", pasado)
    assert cliente.get("/api/jornada").status_code == 401


def test_limita_los_intentos_y_no_revela_si_el_correo_existe(cargada):
    cliente = TestClient(crear_app(cargada))
    malo = lambda correo: cliente.post("/api/entrar", json={"correo": correo, "clave": "mala-clave-larga"})
    respuestas = [malo(EJECUTIVO) for _ in range(5)]
    assert {r.status_code for r in respuestas} == {401}
    assert malo("nadie@demo.pulse").json()["detail"] == respuestas[0].json()["detail"]
    bloqueado = cliente.post("/api/entrar", json={"correo": EJECUTIVO, "clave": cargada["demo"]["clave"]})
    assert bloqueado.status_code == 429


def test_el_error_de_validacion_no_devuelve_la_contrasena(cargada):
    r = TestClient(crear_app(cargada)).post("/api/entrar", json={"correo": "x" * 200, "clave": "secreta-visible"})
    assert r.status_code == 422 and "secreta-visible" not in r.text


def test_el_acceso_rapido_solo_existe_con_datos_ficticios(cargada):
    cliente = TestClient(crear_app(cargada))
    assert cliente.post("/api/demo/entrar", json={"correo": GERENCIA}).status_code == 200
    assert cliente.post("/api/demo/entrar", json={"correo": EJECUTIVO2}).status_code == 404  # no es acceso rápido
    with db.conectar(ruta_base(cargada)) as c:
        db.guardar_meta(c, origen="real")
    otro = TestClient(crear_app(cargada))
    assert otro.post("/api/demo/entrar", json={"correo": GERENCIA}).status_code == 404
    assert "accesos" not in otro.get("/api/sesion").json()


def test_pasar_a_datos_reales_borra_las_cuentas_ficticias(cfg, carpeta_demo, copia):
    from app.importar import importar

    importar(cfg, carpeta_demo)
    (copia / ".ficticio").unlink()
    importar(cfg, copia)
    assert _sql(cfg, "SELECT COUNT(*) FROM usuarios") == [(0,)]
    assert TestClient(crear_app(cfg)).get("/api/sesion").json()["sin_cuentas"]


def test_el_primer_usuario_se_crea_por_consola(cfg, copia, monkeypatch, capsys):
    from app.importar import importar

    (copia / ".ficticio").unlink()
    importar(cfg, copia)
    monkeypatch.setattr(usuarios, "cargar_config", lambda: cfg)
    argumentos = ["crear", "--correo", "Persona@Ejemplo.pe", "--nombre", "Persona", "--rol", "ejecutivo",
                  "--equipo", "Uno"]
    assert usuarios.main(argumentos, pedir_clave=lambda _: "corta") == 1
    assert usuarios.main(argumentos, pedir_clave=lambda _: "una-clave-bien-larga") == 0
    assert _sql(cfg, "SELECT correo, rol, demo FROM usuarios") == [("persona@ejemplo.pe", "ejecutivo", 0)]
    assert _sql(cfg, "SELECT COUNT(*) FROM asignaciones")[0][0] > 0
    assert "una-clave-bien-larga" not in capsys.readouterr().out


# ---------------------------------------------------------------- alcance por recurso
def test_cada_ejecutivo_solo_ve_sus_contratos(cargada):
    uno, dos, sur = (entrar(cargada, c) for c in (EJECUTIVO, EJECUTIVO2, EJECUTIVO_SUR))
    carteras = [{c["ref"] for c in _casos(x)} for x in (uno, dos, sur)]
    assert all(carteras) and sum(map(len, carteras)) == len(set().union(*carteras)) == 119
    ajeno = next(iter(carteras[1]))
    for metodo, url, cuerpo in [
        ("GET", f"/api/clientes/{ajeno}", None), ("GET", f"/api/clientes/{ajeno}/copiloto", None),
        ("POST", f"/api/clientes/{ajeno}/gestiones", CONTACTO), ("POST", f"/api/clientes/{ajeno}/analizar", {}),
        ("POST", f"/api/clientes/{ajeno}/seguimientos", {"fecha": "2026-11-05", "motivo": "revisar"}),
        ("POST", "/api/agente/consulta", {"pregunta": "¿Por qué está en riesgo?", "ref": ajeno}),
        ("GET", f"/api/continuidad/{ajeno}", None),
    ]:
        assert uno.request(metodo, url, json=cuerpo).status_code == 404, url
    ids_ajenos = {c["id"] for c in _casos(dos)}
    for url in ("/api/jornada", "/api/plan", "/api/continuidad", "/api/seguimientos", "/api/propuestas"):
        texto = uno.get(url).text
        assert not any(i in texto for i in ids_ajenos), url


def test_no_se_accede_a_la_propuesta_de_otra_persona_cambiando_el_numero(cargada):
    uno, dos = entrar(cargada, EJECUTIVO), entrar(cargada, EJECUTIVO2)
    ref = next(c["ref"] for c in _casos(dos) if c["estado"] == "pendiente")
    p = dos.post(f"/api/clientes/{ref}/analizar", json={}).json()["propuesta"]
    for accion in ("enviar", "aprobar", "rechazar", "devolver"):
        assert uno.post(f"/api/propuestas/{p['id']}/{accion}", json={}).status_code == 404
    assert uno.post(f"/api/propuestas/{p['id']}/ejecutar", json=CONTACTO).status_code == 404
    assert uno.put(f"/api/propuestas/{p['id']}", json={"accion": "acordar_pago", "razon": "cambio"}).status_code == 404


def test_cada_supervisor_solo_ve_su_equipo(cargada):
    norte, sur = entrar(cargada, SUPERVISOR), entrar(cargada, SUPERVISOR_SUR)
    a, b = ({c["ref"] for c in _casos(x)} for x in (norte, sur))
    assert a and b and not a & b
    assert norte.get(f"/api/clientes/{next(iter(b))}").status_code == 404
    nombres = [e["nombre"] for e in sur.get("/api/operaciones").json()["equipo"]]
    assert nombres == ["Ejecutivo 3 (demo)"]
    destino = sur.get("/api/operaciones").json()["equipo"][0]["id"]
    r = norte.post("/api/asignaciones", json={"ref": next(iter(a)), "ejecutivo_id": destino, "motivo": "carga"})
    assert r.status_code == 404  # no puede pasar un contrato a otro equipo


def test_gerencia_ve_agregados_pero_ningun_contrato(cargada):
    g = entrar(cargada, GERENCIA)
    for url in ("/api/bandeja", "/api/jornada", "/api/plan", "/api/clientes/1", "/api/continuidad",
                "/api/operaciones", "/api/propuestas", "/api/admin/usuarios", "/api/admin/auditoria",
                "/api/erp/gestiones"):
        assert g.get(url).status_code == 403, url
    for url in ("/api/gerencia", "/api/panel", "/api/piloto", "/api/aprendizaje", "/api/simulador", "/api/modelo"):
        r = g.get(url)
        assert r.status_code == 200 and "CLI0" not in r.text, url
    assert g.post("/api/gestiones/exportar", json={}).status_code == 403
    assert g.post("/api/admin/usuarios", json={}).status_code == 403


def test_administracion_no_ve_datos_financieros(cargada):
    a = entrar(cargada, ADMIN)
    for url in ("/api/bandeja", "/api/gerencia", "/api/panel", "/api/piloto", "/api/ajustes", "/api/simulador",
                "/api/clientes/1", "/api/propuestas", "/api/agente/estado", "/api/erp/gestiones"):
        assert a.get(url).status_code == 403, url
    for url in ("/api/admin/usuarios", "/api/admin/permisos", "/api/admin/auditoria", "/api/admin/sistema",
                "/api/modelo"):
        r = a.get(url)
        assert r.status_code == 200 and "CLI0" not in r.text and "S/" not in r.text, url


def test_un_ejecutivo_no_cambia_politicas_modelo_ni_operacion(cargada):
    e = entrar(cargada, EJECUTIVO)
    assert e.put("/api/ajustes", json={"cuota_semanal_promedio": 1}).status_code == 403
    assert e.put("/api/reloj", json={"modo": "demo", "fecha": "2026-11-05"}).status_code == 403
    for metodo, url in [("GET", "/api/operaciones"), ("GET", "/api/gerencia"), ("GET", "/api/modelo"),
                        ("POST", "/api/piloto/iniciar"), ("POST", "/api/gestiones/exportar"),
                        ("POST", "/api/erp/exportar"), ("POST", "/api/asignaciones")]:
        cuerpo = {"ref": 1, "ejecutivo_id": 1, "motivo": "xxx"} if "asignaciones" in url else {}
        assert e.request(metodo, url, json=cuerpo if metodo != "GET" else None).status_code == 403, url
    pago = e.post(f"/api/clientes/{_casos(e)[0]['ref']}/gestiones",
                  json={"canal": "llamada", "resultado": "pago", "monto": 10}).json()["gestiones"][0]
    assert e.post(f"/api/gestiones/{pago['id']}/confirmar-pago", json={}).status_code == 403
    assert entrar(cargada, SUPERVISOR_SUR).post(f"/api/gestiones/{pago['id']}/confirmar-pago",
                                                json={}).status_code in (200, 404)


def test_reto_solo_para_supervision_gerencia_y_admin_y_la_demo_no_filtra_datos_reales(cargada):
    assert entrar(cargada, EJECUTIVO).get("/api/reto/estado").status_code == 403
    for rol in (ADMIN, SUPERVISOR_SUR):
        r = entrar(cargada, rol).get("/api/reto/estado")
        assert r.status_code == 200 and r.json() == {"demo": True}, rol


def test_la_matriz_de_permisos_es_la_declarada():
    assert set(permisos.de_rol("admin")) == {"modelo.ver", "modelo.ejecutar", "reglas.simular", "reloj.cambiar",
                                             "usuarios.administrar", "auditoria.ver", "sistema.ver", "reto.ver"}
    gerente = permisos.de_rol("gerente")
    assert set(gerente.values()) <= {"agregado", "sistema"} and "ficha.ver" not in gerente
    ejecutivo = permisos.de_rol("ejecutivo")
    assert set(ejecutivo.values()) == {"propios"} and "pago.confirmar" not in ejecutivo
    assert permisos.alcance("intruso", "ficha.ver") is None and permisos.alcance("admin", "no.existe") is None


# ---------------------------------------------------------------- administración y auditoría
def test_cambiar_un_usuario_revoca_sus_sesiones_y_queda_auditado(cargada):
    admin, ejecutivo = entrar(cargada, ADMIN), entrar(cargada, EJECUTIVO2)
    numero = next(u["id"] for u in admin.get("/api/admin/usuarios").json()["usuarios"] if u["correo"] == EJECUTIVO2)
    assert admin.put(f"/api/admin/usuarios/{numero}", json={"activo": False}).status_code == 200
    assert ejecutivo.get("/api/jornada").status_code == 401
    assert not _sql(cargada, "SELECT 1 FROM asignaciones WHERE ejecutivo_id = ?", numero)
    eventos = admin.get("/api/admin/auditoria").json()["eventos"]
    assert any(e["accion"] == "usuarios.cambio" and e["nombre"] == "Administración (demo)" for e in eventos)
    yo = next(u["id"] for u in admin.get("/api/admin/usuarios").json()["usuarios"] if u["correo"] == ADMIN)
    assert admin.put(f"/api/admin/usuarios/{yo}", json={"activo": False}).status_code == 409


def test_alta_de_usuario_valida_y_sin_clave_en_la_auditoria(cargada):
    admin = entrar(cargada, ADMIN)
    alta = {"correo": "nuevo@demo.pulse", "nombre": "Nuevo", "rol": "supervisor", "equipo": "Norte",
            "clave": "clave-larga-ficticia"}
    assert admin.post("/api/admin/usuarios", json={**alta, "clave": "corta"}).status_code == 422
    assert admin.post("/api/admin/usuarios", json={**alta, "rol": "dueño"}).status_code == 422
    assert admin.post("/api/admin/usuarios", json={**alta, "equipo": None}).status_code == 422
    assert admin.post("/api/admin/usuarios", json=alta).status_code == 201
    assert admin.post("/api/admin/usuarios", json=alta).status_code == 409
    assert "clave-larga-ficticia" not in str(_sql(cargada, "SELECT * FROM auditoria"))
    assert str(_sql(cargada, "SELECT clave FROM usuarios WHERE correo = 'nuevo@demo.pulse'")).count("$argon2id$") == 1


def test_la_exportacion_se_limita_al_equipo_y_queda_auditada(cargada):
    sur_ejecutivo, norte = entrar(cargada, EJECUTIVO_SUR), entrar(cargada, SUPERVISOR)
    caso = _casos(sur_ejecutivo)[0]
    sur_ejecutivo.post(f"/api/clientes/{caso['ref']}/gestiones",
                       json={**CONTACTO, "nota": "solo del equipo sur"})
    r = norte.post("/api/gestiones/exportar", json={}).json()
    texto = next((ruta_base(cargada).parent / "exportaciones").glob("gestiones_*.csv")).read_text(encoding="utf-8-sig")
    assert r["filas"] > 0 and "solo del equipo sur" not in texto and caso["id"] not in texto
    assert _sql(cargada, "SELECT COUNT(*) FROM auditoria WHERE accion = 'datos.exportacion'")[0][0] == 1


def test_el_conector_erp_usa_su_credencial_y_nada_mas(cargada, monkeypatch):
    monkeypatch.setenv("PULSE_ERP_TOKEN", "token-ficticio-del-conector")
    c = TestClient(crear_app(cargada))
    buena = {"Authorization": "Bearer token-ficticio-del-conector"}
    assert c.get("/api/erp/gestiones", headers=buena).status_code == 200
    assert c.get("/api/erp/gestiones", headers={"Authorization": "Bearer otro"}).status_code == 401
    assert c.get("/api/bandeja", headers=buena).status_code == 401
    assert c.get("/api/admin/usuarios", headers=buena).status_code == 401


def test_las_consultas_resisten_intentos_de_inyeccion(cargada):
    cliente = TestClient(crear_app(cargada))
    r = cliente.post("/api/entrar", json={"correo": "' OR 1=1 --", "clave": "' OR '1'='1"})
    assert r.status_code == 401
    e = entrar(cargada, EJECUTIVO)
    assert e.get("/api/clientes/1 OR 1=1").status_code == 422
    assert _sql(cargada, "SELECT COUNT(*) FROM usuarios")[0][0] == len(cargada["demo"]["cuentas"])


def test_un_error_interno_no_filtra_detalles(cargada, monkeypatch):
    from app import inicio, plan

    monkeypatch.setattr(plan, "armar", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("CLI0001 secreto")))
    cliente = entrar(cargada, EJECUTIVO)
    r = cliente.get("/api/jornada")
    assert r.status_code == 500 and "secreto" not in r.text and "CLI0001" not in r.text


def test_la_pwa_no_guarda_respuestas_de_la_api(cargada):
    r = entrar(cargada, EJECUTIVO).get("/api/jornada")
    assert r.headers["cache-control"] == "no-store"
    assert auth.LARGO_MINIMO >= 10
