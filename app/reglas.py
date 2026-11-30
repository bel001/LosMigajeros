"""Reglas de negocio centralizadas (sección `reglas` de config.yaml).

Cuando Millennium anuncie el cambio de regla, se edita ESA sección y se vuelve a importar la salida del cuaderno
generada con la misma regla. Ningún módulo repite estos valores.
"""
from __future__ import annotations

import copy
import datetime as dt
import math
from pathlib import Path

import yaml

REDONDEOS = {"arriba": lambda x: math.ceil(x - 1e-9), "abajo": lambda x: math.floor(x + 1e-9),
             "cercano": lambda x: math.floor(x + 0.5)}


class ReglasInvalidas(ValueError):
    pass


def validar(cfg: dict) -> dict:
    """Comprueba tipos y rangos al arrancar: una regla mal escrita no debe pasar en silencio."""
    r = cfg.get("reglas")
    if not isinstance(r, dict):
        raise ReglasInvalidas("config.yaml no tiene la sección 'reglas'.")
    problemas = []
    try:
        dt.date.fromisoformat(r["fecha_corte"])
        dt.date.fromisoformat(r["fecha_limite_observacion"])
    except (KeyError, TypeError, ValueError):
        problemas.append("fecha_corte y fecha_limite_observacion deben ser fechas AAAA-MM-DD")
    for clave in ("horizonte_dias", "umbral_evento_dias", "mora_operativa_desde_dia", "cortes_validacion",
                  "top_preventivos"):
        if not isinstance(r.get(clave), int) or r[clave] < 1:
            problemas.append(f"{clave} debe ser un entero positivo")
    esperados = r.get("contratos_esperados")
    if esperados is not None and (not isinstance(esperados, int) or esperados < 1):
        problemas.append("contratos_esperados debe ser un entero positivo o null")
    if not 0 < r.get("fraccion_alertas", 0) <= 1:
        problemas.append("fraccion_alertas debe estar entre 0 y 1")
    if r.get("redondeo_top") not in REDONDEOS:
        problemas.append(f"redondeo_top debe ser uno de {sorted(REDONDEOS)}")
    cuotas = r.get("cuotas_por_contrato")
    if cuotas is not None and (not isinstance(cuotas, int) or cuotas < 1):
        problemas.append("cuotas_por_contrato debe ser un entero positivo o null")
    t = r.get("transformacion")
    if not (isinstance(t, list) and len(t) == 2 and all(isinstance(x, (int, float)) for x in t)
            and 0 <= t[0] and t[1] > 0 and t[0] + t[1] <= 1):
        problemas.append("transformacion debe ser [base, factor] con base + factor <= 1")
    if not r.get("id") or not r.get("version_modelo"):
        problemas.append("faltan id o version_modelo")
    if problemas:
        raise ReglasInvalidas("Reglas inválidas en config.yaml: " + "; ".join(problemas))
    return r


def _fundir(base: dict, cambios: dict, donde: str) -> dict:
    """Sobrescribe solo claves que ya existen: un nombre mal escrito en un preset no debe pasar en silencio."""
    desconocidas = sorted(set(cambios) - set(base))
    if desconocidas:
        raise ReglasInvalidas(f"{donde}: parámetros desconocidos {desconocidas}.")
    for clave, valor in cambios.items():
        if isinstance(base[clave], dict) and isinstance(valor, dict):
            base[clave] = _fundir(base[clave], valor, donde)
        else:
            base[clave] = valor
    return base


def con_preset(cfg: dict, ruta: str | Path) -> dict:
    """Copia de la configuración con las reglas de un preset de reglas/ encima de las de config.yaml."""
    ruta = Path(ruta)
    try:
        preset = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise ReglasInvalidas(f"No se pudo leer el preset {ruta.name} ({type(error).__name__}).") from error
    if not isinstance(preset, dict) or set(preset) != {"reglas"} or not isinstance(preset["reglas"], dict):
        raise ReglasInvalidas(f"{ruta.name}: un preset tiene una única sección 'reglas'.")
    nueva = copy.deepcopy(cfg)
    nueva["reglas"] = _fundir(nueva["reglas"], preset["reglas"], ruta.name)
    validar(nueva)
    return nueva


def alertas(total: int, cfg: dict) -> int:
    """Número de alertas oficiales: la fracción del ranking, con el redondeo de la regla vigente."""
    r = cfg["reglas"]
    return REDONDEOS[r["redondeo_top"]](r["fraccion_alertas"] * total)


def publicas(cfg: dict) -> dict:
    """Lo que la interfaz y el agente necesitan saber de la regla vigente."""
    r = cfg["reglas"]
    return {k: r[k] for k in (
        "id", "descripcion", "cambio_anunciado_incorporado", "fecha_corte", "horizonte_dias",
        "fecha_limite_observacion", "umbral_evento_dias", "mora_operativa_desde_dia", "fraccion_alertas",
        "redondeo_top", "cuotas_por_contrato", "contratos_esperados", "transformacion", "cortes_validacion",
        "top_preventivos", "version_modelo")}
