"""API local y servidor de la interfaz. Escucha solo en 127.0.0.1 (ver app/__main__.py)."""
from __future__ import annotations

import json
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import FRONTEND, cargar_config, ruta_base
from app import db


def crear_app(cfg: dict | None = None) -> FastAPI:
    cfg = cfg or cargar_config()
    hosts = cfg["servidor"]["hosts_permitidos"]
    # Sin /docs: esa página carga recursos de internet y aquí todo queda en local.
    app = FastAPI(title="PULSE AI", docs_url=None, redoc_url=None)
    app.state.cfg = cfg
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware("http")
    async def seguridad(peticion: Request, siguiente):
        if peticion.method not in ("GET", "HEAD", "OPTIONS"):
            # Evita que otra página abierta en el navegador escriba en la app local.
            origen = peticion.headers.get("origin")
            ajeno = origen and urlsplit(origen).hostname not in hosts
            if ajeno or not peticion.headers.get("content-type", "").startswith("application/json"):
                return JSONResponse({"detail": "Solicitud no permitida"}, status_code=403)
        respuesta = await siguiente(peticion)
        respuesta.headers["Cache-Control"] = "no-store" if peticion.url.path.startswith("/api") else "no-cache"
        respuesta.headers["X-Content-Type-Options"] = "nosniff"
        respuesta.headers["Referrer-Policy"] = "no-referrer"
        respuesta.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'"
        return respuesta

    @app.get("/api/estado")
    def estado(conexion=Depends(base)):
        meta = db.leer_meta(conexion)
        return {
            "origen": meta["origen"], "fecha_corte": meta["fecha_corte"], "importado_en": meta["importado_en"],
            "avisos": json.loads(meta["avisos"]), "faltantes": json.loads(meta["faltantes"]),
        }

    if FRONTEND.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="interfaz")
    return app


def base(peticion: Request):
    """Dependencia: conexión transaccional a la base; 503 claro si aún no se importó nada."""
    ruta = ruta_base(peticion.app.state.cfg)
    sin_datos = HTTPException(503, "Aún no hay datos. Ejecuta: python -m app.importar --demo")
    if not ruta.exists():
        raise sin_datos
    with db.conectar(ruta) as conexion:
        if "fecha_corte" not in db.leer_meta(conexion):
            raise sin_datos
        yield conexion
