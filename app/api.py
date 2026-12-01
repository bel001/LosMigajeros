"""API local y servidor de la interfaz. Escucha solo en 127.0.0.1 (ver app/__main__.py)."""
from __future__ import annotations

import json
import mimetypes
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import FRONTEND, cargar_config, ruta_base, ruta_config
from app import ajustes, bandeja, continuidad, db, erp, ficha, gestiones, inicio, panel, piloto, plan
from app import propuestas, usuarios
from app.agente import orquestador
from app.agente import rutas as copiloto
from app.dependencias import base


# Algunos Windows registran .js como texto plano y el navegador rechaza los módulos.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("application/manifest+json", ".json")


def crear_app(cfg: dict | None = None) -> FastAPI:
    cfg_fija = cfg is not None
    ruta = None if cfg_fija else ruta_config()
    cfg = cfg or cargar_config(ruta)
    hosts = cfg["servidor"]["hosts_permitidos"]
    # Sin /docs: esa página carga recursos de internet y aquí todo queda en local.
    app = FastAPI(title="PULSE AI", docs_url=None, redoc_url=None)
    app.state.cfg = cfg
    app.state.cfg_fija = cfg_fija
    app.state.cfg_ruta = ruta
    app.state.cfg_mtime = ruta.stat().st_mtime if ruta and ruta.is_file() else None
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
            # Un modelo de lenguaje solo puede usarse con datos ficticios.
            "llm": {"en_uso": orquestador.estado(conexion)["modo"] == "llm",
                    "permitido_con_estos_datos": meta["origen"] == "demo"},
            "modelo": db.modelo_activo(conexion),
        }

    app.include_router(bandeja.rutas)
    app.include_router(ficha.rutas)
    for modulo in (inicio, gestiones, ajustes, panel, piloto, plan, erp, usuarios, propuestas, continuidad,
                   copiloto):
        app.include_router(modulo.rutas)

    if FRONTEND.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="interfaz")
    return app
