"""API local y servidor de la interfaz. Escucha solo en 127.0.0.1 (ver app/__main__.py).

Todo /api exige sesión, salvo la lista PUBLICAS. Las escrituras exigen además JSON, mismo origen y token CSRF.
"""
from __future__ import annotations

import hmac
import mimetypes
import os
import time
from collections import defaultdict, deque
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import FRONTEND, auth, cargar_config, db, reglas, ruta_base
from app import administracion, ajustes, bandeja, continuidad, erp, ficha, gestiones, impacto, inicio, operaciones
from app import modelo_api, panel, piloto, plan, propuestas, regla_simulador, reto, sesion
from app.agente import rutas as copiloto

COOKIE = "pulse_sesion"
PUBLICAS = {("GET", "/api/sesion"), ("POST", "/api/entrar"), ("POST", "/api/demo/entrar")}
SEGURAS = ("GET", "HEAD", "OPTIONS")
SERVICIO_ERP = {"id": None, "nombre": "Conector ERP", "rol": "supervisor", "equipo": None, "servicio": True}

# Algunos Windows registran .js como texto plano y el navegador rechaza los módulos.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("application/manifest+json", ".json")


def _error(codigo: int, detalle: str) -> JSONResponse:
    return JSONResponse({"detail": detalle}, status_code=codigo)


def _identificar(cfg: dict, peticion: Request) -> tuple[JSONResponse | None, dict | None]:
    """(respuesta de error, usuario). Denegación por defecto para todo /api."""
    ruta = peticion.url.path
    publica = (peticion.method, ruta) in PUBLICAS
    base = ruta_base(cfg)
    if not base.exists():
        return _error(503, "Aún no hay datos. Ejecuta: python -m app.importar --demo"), None
    token_erp = os.environ.get("PULSE_ERP_TOKEN")
    cabecera = peticion.headers.get("authorization", "")
    if token_erp and ruta.startswith("/api/erp/") and cabecera.startswith("Bearer "):
        if hmac.compare_digest(cabecera[7:], token_erp):
            return None, dict(SERVICIO_ERP)
        return _error(401, "Credencial del conector no válida."), None
    with db.conectar(base) as conexion:
        actual = auth.sesion(conexion, cfg, peticion.cookies.get(COOKIE))
    if actual is None:
        return (None, None) if publica else (_error(401, "Inicia sesión para continuar."), None)
    usuario, csrf = actual
    if peticion.method not in SEGURAS and not publica and not auth.csrf_correcto(csrf, peticion.headers.get("x-csrf")):
        return _error(403, "Solicitud no verificada. Recarga la página."), None
    peticion.state.csrf = csrf
    return None, usuario


def crear_app(cfg: dict | None = None) -> FastAPI:
    cfg = cfg or cargar_config()
    reglas.validar(cfg)
    hosts = cfg["servidor"]["hosts_permitidos"]
    # Sin /docs: esa página carga recursos de internet y aquí todo queda en local.
    app = FastAPI(title="PULSE AI", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.cfg = cfg
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.exception_handler(RequestValidationError)
    async def entrada_invalida(_peticion, error: RequestValidationError):
        # Sin devolver lo enviado: podría contener una contraseña o un dato personal.
        return JSONResponse({"detail": [{"loc": e["loc"], "msg": e["msg"]} for e in error.errors()]}, status_code=422)

    limite = cfg["servidor"].get("limite_por_minuto")
    visitas: dict[str, deque] = defaultdict(deque)

    def origen_de(peticion: Request) -> str:
        # Detrás del proxy de Render, el visitante real es la primera IP de X-Forwarded-For.
        if cfg["servidor"].get("detras_de_proxy"):
            reenviado = peticion.headers.get("x-forwarded-for", "").split(",")[0].strip()
            if reenviado:
                return reenviado
        return peticion.client.host if peticion.client else "?"

    def excede_limite(peticion: Request) -> bool:
        # Solo en la demo pública y solo para /api: los archivos de la interfaz no cuentan.
        # Ventana de 60 s por origen, en memoria. Las peticiones rechazadas no se suman.
        if not limite or not peticion.url.path.startswith("/api"):
            return False
        ahora, cola = time.monotonic(), visitas[origen_de(peticion)]
        while cola and ahora - cola[0] > 60:
            cola.popleft()
        if len(cola) >= limite:
            return True
        cola.append(ahora)
        return False

    @app.middleware("http")
    async def seguridad(peticion: Request, siguiente):
        respuesta = _error(429, "Demasiadas peticiones. Espera un minuto.") if excede_limite(peticion) else None
        if respuesta is None and peticion.method not in SEGURAS:
            # Evita que otra página abierta en el navegador escriba en la app local.
            origen = peticion.headers.get("origin")
            ajeno = origen and urlsplit(origen).hostname not in hosts
            if ajeno or not peticion.headers.get("content-type", "").startswith("application/json"):
                respuesta = _error(403, "Solicitud no permitida")
        if respuesta is None and peticion.url.path.startswith("/api"):
            respuesta, usuario = _identificar(cfg, peticion)
            peticion.state.usuario = usuario
        if respuesta is None:
            try:
                respuesta = await siguiente(peticion)
            except Exception:  # nunca se devuelve el detalle interno (podría incluir datos)
                import logging

                logging.getLogger("pulse").exception("Error al atender %s", peticion.url.path.split("/")[:3])
                respuesta = _error(500, "Algo falló en PULSE. Inténtalo de nuevo.")
        respuesta.headers["Cache-Control"] = "no-store" if peticion.url.path.startswith("/api") else "no-cache"
        respuesta.headers["X-Content-Type-Options"] = "nosniff"
        respuesta.headers["X-Frame-Options"] = "DENY"
        respuesta.headers["Referrer-Policy"] = "no-referrer"
        respuesta.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; "
                                                        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        return respuesta

    for modulo in (sesion, bandeja, ficha, inicio, gestiones, ajustes, panel, impacto, piloto, plan, erp, propuestas,
                   continuidad, operaciones, administracion, copiloto, modelo_api, regla_simulador, reto):
        app.include_router(modulo.rutas)

    if FRONTEND.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="interfaz")
    return app
