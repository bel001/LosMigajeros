"""Estado del reto Millennium para supervisión, gerencia y administración: entregables, GPS nuevo y backtest.

    GET /api/reto/estado

Solo agregados y estados; ningún contrato ni cliente individual. Con la base de demostración no se lee nada de
datos_locales/ ni de outputs/: se responde que es una demostración. El proceso por lotes (`pipeline/`) se configura
en config_reto.yaml.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing

from fastapi import APIRouter, Depends

from app.dependencias import requiere_sin_datos
from app.modelo_api import es_demo
from app.dependencias import configuracion

rutas = APIRouter(prefix="/api/reto")
permiso = requiere_sin_datos("reto.ver")


def _documento(conexion: sqlite3.Connection, clave: str):
    fila = conexion.execute("SELECT valor FROM documentos WHERE clave = ?", (clave,)).fetchone()
    return json.loads(fila[0]) if fila else None


def _backtest(cfg_reto: dict) -> dict | None:
    from pipeline import ruta

    base = ruta(cfg_reto["salidas"]["base_datos"])
    if not base.is_file():
        return None
    try:
        with closing(sqlite3.connect(f"{base.as_uri()}?mode=ro", uri=True, timeout=10)) as conexion:
            conexion.row_factory = sqlite3.Row
            modelos = [dict(f) for f in conexion.execute("SELECT * FROM metricas_modelos ORDER BY algoritmo, recall_media DESC")]
            por_riesgo = {f["nivel_riesgo"]: f["n"] for f in conexion.execute(
                "SELECT nivel_riesgo, COUNT(*) AS n FROM alertas GROUP BY nivel_riesgo")}
            return {"meta": _documento(conexion, "meta"), "modelos": modelos, "comparacion": _documento(conexion, "comparacion"),
                    "por_riesgo": por_riesgo, "calidad_datos": _documento(conexion, "calidad_datos")}
    except sqlite3.Error:
        return None


@rutas.get("/estado")
def estado(cfg: dict = Depends(configuracion), _usuario: dict = Depends(permiso)):
    if es_demo(cfg):
        return {"demo": True}
    from pipeline import cargar_config, ruta
    from pipeline.gps_millennium import estado_descarga

    cfg_reto = cargar_config()
    informe = ruta(cfg_reto["salidas"]["carpeta"]) / "entregas" / "validacion.json"
    entregas = json.loads(informe.read_text(encoding="utf-8")) if informe.is_file() else {
        "entregable_1": {"estado": "sin_preparar"}, "entregable_2": {"estado": "sin_preparar"}, "limites": []}
    try:
        gps = estado_descarga(cfg_reto)
        gps = {"estado": "disponible", "unidades": gps["unidades"], "en_cache": gps["archivos_en_cache"],
               "pendientes": gps["pendientes"], "desde": gps["desde"], "hasta": gps["hasta"]}
    except (OSError, ValueError, KeyError):
        gps = {"estado": "no_disponible"}
    entregas.get("entregable_1", {}).pop("sha256_predicciones", None)
    return {"demo": False, "entregas": entregas, "gps": gps, "backtest": _backtest(cfg_reto)}
