"""Reglas de negocio centralizadas en config.yaml: carga, validación y CLI (`python -m app.reglas --mostrar`)."""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

DEFAULTS: dict = {
    "atraso": {
        "dias_mora": 1,
        "dias_gracia_promesa": 1,
        "cuotas_seguidas_deterioro": 2,
    },
    "evento_nuevo_atraso": {
        "umbral_dias_atraso": 7,
        "comparador": ">=",
        "contar_cuotas_abiertas": True,
        "excluir_refinanciadas": True,
        "regla_contrato": "al_menos_una",
        "minimo_cuotas_con_evento": 1,
        "dias_limite_despues_corte": 1,
        "transformacion_contrato": [0.03, 0.92],
    },
    "ventanas": {
        "prediccion_dias": 14,
        "piloto_dias": 14,
        "historial_semanas_visibles": 9,
        "contacto_preventivo_desde_dias": 3,
        "contacto_preventivo_hasta_dias": 2,
        "contacto_control_dias": 1,
        "protect_vence_en_dias": 2,
        "protect_dias_sin_completar": 21,
    },
    "alertas": {
        "porcentaje_alertas": 0.20,
        "alertas_por_corte": None,
        "contratos_esperados": 492,
        "sorpresas_demo": 20,
        "reserva_prevencion": 0.20,
        "piloto_min_casos_por_grupo": 100,
    },
    "filtros": {
        "incluir_cuotas_desde_dias": 1,
        "limitar_cuotas_a_ventana": True,
        "excluir_control_de_pulse": True,
        "semanas_gps_sin_senal_revision": 2,
        "tolerancia_equidad_noche": 0.05,
    },
    "niveles_riesgo": {
        "muy_alto": 0.85,
        "alto": 0.60,
        "medio": 0.30,
    },
    "visualizacion": {
        "tope_porcentaje_visible": 0.95,
        "piso_porcentaje_visible": 0.01,
        "max_series_backtest": 3,
        "max_variables_importancia": 8,
    },
    "validacion_importacion": {
        "tolerancia_riesgo_bandeja": 0.005,
        "tolerancia_redondeo_auditoria": 0.0006,
    },
}

_TITULOS = {
    "atraso": "Atraso y deterioro",
    "evento_nuevo_atraso": "Evento 'nuevo atraso'",
    "ventanas": "Ventanas en días y semanas",
    "alertas": "Alertas, capacidad y piloto",
    "filtros": "Filtros de cuotas y contratos",
    "niveles_riesgo": "Cortes de nivel de riesgo",
    "visualizacion": "Topes de visualización",
    "validacion_importacion": "Tolerancias de importación y auditoría",
}


def _fusionar(base: dict, origen: dict) -> dict:
    resultado = copy.deepcopy(base)
    for clave, valor in (origen or {}).items():
        if isinstance(valor, dict) and isinstance(resultado.get(clave), dict):
            resultado[clave] = _fusionar(resultado[clave], valor)
        else:
            resultado[clave] = copy.deepcopy(valor)
    return resultado


def _desde_legado(cfg: dict) -> dict:
    """Si un YAML antiguo no trae `reglas:`, recoge las secciones heredadas."""
    r = copy.deepcopy(DEFAULTS)
    if "niveles" in cfg:
        r["niveles_riesgo"].update(cfg["niveles"])
    if "mora" in cfg:
        r["atraso"]["dias_mora"] = cfg["mora"].get("dias", r["atraso"]["dias_mora"])
        r["atraso"]["dias_gracia_promesa"] = cfg["mora"].get(
            "dias_gracia_promesa", r["atraso"]["dias_gracia_promesa"]
        )
    if "evento" in cfg:
        r["evento_nuevo_atraso"]["umbral_dias_atraso"] = cfg["evento"].get(
            "dias", r["evento_nuevo_atraso"]["umbral_dias_atraso"]
        )
    if "validacion" in cfg:
        v = cfg["validacion"]
        if "contratos_esperados" in v:
            r["alertas"]["contratos_esperados"] = v["contratos_esperados"]
        if "horizonte_dias" in v:
            r["ventanas"]["prediccion_dias"] = v["horizonte_dias"]
        if "transformacion" in v:
            r["evento_nuevo_atraso"]["transformacion_contrato"] = list(v["transformacion"])
    if "contacto" in cfg:
        c = cfg["contacto"]
        r["ventanas"]["contacto_preventivo_desde_dias"] = c.get(
            "pulse_desde", r["ventanas"]["contacto_preventivo_desde_dias"]
        )
        r["ventanas"]["contacto_preventivo_hasta_dias"] = c.get(
            "pulse_hasta", r["ventanas"]["contacto_preventivo_hasta_dias"]
        )
        r["ventanas"]["contacto_control_dias"] = c.get("actual", r["ventanas"]["contacto_control_dias"])
    if "evidencia" in cfg:
        ev = cfg["evidencia"]
        if "fraccion_alertas" in ev:
            r["alertas"]["porcentaje_alertas"] = ev["fraccion_alertas"]
        if "alertas_por_corte" in ev:
            r["alertas"]["alertas_por_corte"] = ev["alertas_por_corte"]
    if "piloto" in cfg:
        p = cfg["piloto"]
        r["ventanas"]["piloto_dias"] = p.get("ventana_dias", r["ventanas"]["piloto_dias"])
        r["alertas"]["piloto_min_casos_por_grupo"] = p.get(
            "min_casos_por_grupo", r["alertas"]["piloto_min_casos_por_grupo"]
        )
    if "plan" in cfg:
        r["alertas"]["reserva_prevencion"] = cfg["plan"].get("reserva_prevencion", r["alertas"]["reserva_prevencion"])
    if "protect" in cfg:
        pr = cfg["protect"]
        r["atraso"]["cuotas_seguidas_deterioro"] = pr.get("cuotas_seguidas", r["atraso"]["cuotas_seguidas_deterioro"])
        r["ventanas"]["protect_vence_en_dias"] = pr.get(
            "inmediata_si_vence_en_dias", r["ventanas"]["protect_vence_en_dias"]
        )
        r["ventanas"]["protect_dias_sin_completar"] = pr.get(
            "inmediata_si_dias_sin_completar", r["ventanas"]["protect_dias_sin_completar"]
        )
    if "equidad" in cfg and "tolerancia_riesgo_vs_mora" in cfg["equidad"]:
        r["filtros"]["tolerancia_equidad_noche"] = cfg["equidad"]["tolerancia_riesgo_vs_mora"]
    return r


def validar(reglas: dict) -> dict:
    """Valida rangos y coherencia básica de las reglas cargadas desde config.yaml."""
    ev = reglas["evento_nuevo_atraso"]
    if ev["comparador"] not in (">=", ">"):
        raise ValueError("reglas.evento_nuevo_atraso.comparador debe ser '>=' o '>'")
    if ev["regla_contrato"] not in ("al_menos_una", "minimo_cuotas"):
        raise ValueError("reglas.evento_nuevo_atraso.regla_contrato debe ser 'al_menos_una' o 'minimo_cuotas'")
    if ev["umbral_dias_atraso"] < 0:
        raise ValueError("reglas.evento_nuevo_atraso.umbral_dias_atraso debe ser >= 0")
    if ev["minimo_cuotas_con_evento"] < 1:
        raise ValueError("reglas.evento_nuevo_atraso.minimo_cuotas_con_evento debe ser >= 1")
    if len(ev["transformacion_contrato"]) != 2:
        raise ValueError("reglas.evento_nuevo_atraso.transformacion_contrato debe tener 2 elementos [base, factor]")

    al = reglas["alertas"]
    if not 0 < al["porcentaje_alertas"] <= 1:
        raise ValueError("reglas.alertas.porcentaje_alertas debe estar en (0, 1]")
    if not 0 <= al["reserva_prevencion"] <= 1:
        raise ValueError("reglas.alertas.reserva_prevencion debe estar en [0, 1]")
    if al["contratos_esperados"] < 1:
        raise ValueError("reglas.alertas.contratos_esperados debe ser >= 1")

    v = reglas["ventanas"]
    if v["prediccion_dias"] < 1 or v["piloto_dias"] < 1 or v["historial_semanas_visibles"] < 1:
        raise ValueError("Las ventanas de predicción, piloto e historial deben ser >= 1")

    n = reglas["niveles_riesgo"]
    if not (0 <= n["medio"] <= n["alto"] <= n["muy_alto"] <= 1):
        raise ValueError("Los cortes en reglas.niveles_riesgo deben cumplir 0 <= medio <= alto <= muy_alto <= 1")

    vis = reglas["visualizacion"]
    if not (0 < vis["piso_porcentaje_visible"] < vis["tope_porcentaje_visible"] <= 1):
        raise ValueError("En reglas.visualizacion debe cumplirse 0 < piso < tope <= 1")
    return reglas


def proyectar_legado(cfg: dict) -> dict:
    """Mantiene sincronizadas las vistas heredadas de `cfg` a partir de `cfg['reglas']`."""
    r = cfg["reglas"]
    cfg["niveles"] = dict(r["niveles_riesgo"])
    cfg["mora"] = {
        "dias": r["atraso"]["dias_mora"],
        "dias_gracia_promesa": r["atraso"]["dias_gracia_promesa"],
    }
    cfg["evento"] = {"dias": r["evento_nuevo_atraso"]["umbral_dias_atraso"]}
    cfg["validacion"] = {
        "contratos_esperados": r["alertas"]["contratos_esperados"],
        "horizonte_dias": r["ventanas"]["prediccion_dias"],
        "transformacion": list(r["evento_nuevo_atraso"]["transformacion_contrato"]),
    }
    cfg["contacto"] = {
        "pulse_desde": r["ventanas"]["contacto_preventivo_desde_dias"],
        "pulse_hasta": r["ventanas"]["contacto_preventivo_hasta_dias"],
        "actual": r["ventanas"]["contacto_control_dias"],
    }
    cfg.setdefault("evidencia", {})
    cfg["evidencia"]["fraccion_alertas"] = r["alertas"]["porcentaje_alertas"]
    cfg["evidencia"]["alertas_por_corte"] = r["alertas"]["alertas_por_corte"]
    cfg["piloto"] = {
        "min_casos_por_grupo": r["alertas"]["piloto_min_casos_por_grupo"],
        "ventana_dias": r["ventanas"]["piloto_dias"],
    }
    cfg["plan"] = {"reserva_prevencion": r["alertas"]["reserva_prevencion"]}
    cfg["protect"] = {
        "cuotas_seguidas": r["atraso"]["cuotas_seguidas_deterioro"],
        "inmediata_si_vence_en_dias": r["ventanas"]["protect_vence_en_dias"],
        "inmediata_si_dias_sin_completar": r["ventanas"]["protect_dias_sin_completar"],
    }
    cfg.setdefault("equidad", {})
    cfg["equidad"]["tolerancia_riesgo_vs_mora"] = r["filtros"]["tolerancia_equidad_noche"]
    return cfg


def aplicar(cfg: dict) -> dict:
    """Completa, valida y proyecta `reglas` sobre un diccionario de configuración."""
    base = _desde_legado(cfg) if "reglas" not in cfg else DEFAULTS
    cfg["reglas"] = validar(_fusionar(base, cfg.get("reglas") or {}))
    return proyectar_legado(cfg)


def obtener(cfg: dict | None) -> dict:
    """Devuelve el árbol `reglas` completo y validado, incluso si `cfg` es None o parcial."""
    if not cfg:
        return copy.deepcopy(DEFAULTS)
    if "reglas" not in cfg:
        return validar(_desde_legado(cfg))
    return _fusionar(DEFAULTS, cfg["reglas"])


def formatear_resumen(cfg: dict, ruta: Path) -> str:
    """Texto legible en español con todas las reglas vigentes."""
    r = obtener(cfg)
    lineas = [f"Reglas vigentes (desde {ruta}):"]
    for seccion, valores in r.items():
        lineas.append(f"\n[{_TITULOS.get(seccion, seccion)}] (reglas.{seccion})")
        for clave, valor in valores.items():
            etiqueta = "null" if valor is None else valor
            lineas.append(f"  - {clave}: {etiqueta}")
    return "\n".join(lineas)


def main(argumentos: list[str] | None = None) -> int:
    from app import cargar_config, ruta_config

    parser = argparse.ArgumentParser(description="Muestra las reglas de negocio vigentes desde config.yaml.")
    parser.add_argument("--mostrar", action="store_true", help="imprime las reglas vigentes en español")
    parser.add_argument("--json", action="store_true", help="imprime las reglas en formato JSON")
    parser.add_argument("--config", type=Path, help="ruta alternativa a config.yaml")
    args = parser.parse_args(argumentos)
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")

    ruta = ruta_config(args.config)
    try:
        cfg = cargar_config(ruta)
    except (OSError, ValueError) as error:
        print(f"Error al cargar reglas desde {ruta}: {error}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(obtener(cfg), ensure_ascii=False, indent=2))
    else:
        print(formatear_resumen(cfg, ruta))
    return 0


if __name__ == "__main__":
    sys.exit(main())
