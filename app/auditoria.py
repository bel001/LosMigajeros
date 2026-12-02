"""Verifica que las salidas importadas sean de una misma corrida del cuaderno (v18.x).

Con auditoria_final.json que declare v18, cualquier incoherencia detiene la importación.
Sin ese archivo (salidas anteriores) se importa, pero la versión queda como "no declarada".
De oof_validacion.csv solo se guardan agregados por corte: nunca resultados por cliente.
"""
from __future__ import annotations

import ast
import json
import math
from pathlib import Path

from app import eventos, reglas
from app.esquema import ErrorDeDatos

AUDITORIA = "auditoria_final.json"
REDONDEO = 0.0006          # la bandeja trae el riesgo con 3 decimales
CRITICA_OPCIONAL = "plantilla"


def leer(carpeta: Path) -> dict | None:
    ruta = next((p for p in carpeta.iterdir() if p.is_file() and p.name.lower() == AUDITORIA), None)
    if ruta is None:
        return None
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
        assert isinstance(datos, dict) and isinstance(datos.get("pruebas", {}), dict)
    except (UnicodeDecodeError, ValueError, AssertionError) as error:
        raise ErrorDeDatos(f"{AUDITORIA}: no es un JSON válido con el formato esperado.") from error
    return datos


def _columnas_modelo(modelo: str | None) -> tuple[str, str]:
    """('p_pagos_gps', 'top20_pagos_gps') según el modelo activo declarado."""
    sufijo = "solo_pagos" if str(modelo).startswith("M1") else "pagos_gps"
    return f"p_{sufijo}", f"top20_{sufijo}"


def _peso(f: dict) -> float:
    """Cuánto cuenta el contrato en el recall: su peso si la regla pondera los eventos; si no, 1 por evento."""
    return f["y"] * (f["peso"] if f.get("peso") is not None else 1)


def signal_delta(oof: list[dict]) -> list[dict]:
    """Eventos que el GPS suma y resta entre las alertas, agregados por corte."""
    salida = []
    for corte in sorted({f["corte"] for f in oof}):
        filas = [f for f in oof if f["corte"] == corte]
        moras = sum(f["y"] for f in filas)
        peso = sum(_peso(f) for f in filas)
        if not moras or not peso or any(f.get("top20_pagos_gps") is None for f in filas):
            continue
        captadas = lambda columna: sum(_peso(f) for f in filas if f[columna])
        ganadas = sum(1 for f in filas if f["y"] and f["top20_pagos_gps"] and not f["top20_solo_pagos"])
        perdidas = sum(1 for f in filas if f["y"] and f["top20_solo_pagos"] and not f["top20_pagos_gps"])
        salida.append({
            "corte": corte, "contratos": len(filas), "moras": moras, "ganadas": ganadas, "perdidas": perdidas,
            "neto": ganadas - perdidas, "recall_solo_pagos": captadas("top20_solo_pagos") / peso,
            "recall_pagos_gps": captadas("top20_pagos_gps") / peso, "peso_total": peso,
        })
    return salida


def incertidumbre(filas: list[dict]) -> dict | None:
    valores = {f[""]: f["valor"] for f in filas}
    try:
        bajo, alto = ast.literal_eval(valores["IC95_bootstrap_contratos"])
        return {"delta_recall": float(valores["delta_recall"]), "ic_bajo": float(bajo), "ic_alto": float(alto),
                "fraccion_positiva": float(valores["fraccion_bootstrap_positiva"])}
    except (KeyError, ValueError, SyntaxError, TypeError):
        return None


class Revision:
    """Acumula verificaciones; cada una con nombre, resultado y un detalle sin datos de clientes."""

    def __init__(self):
        self.lista: list[dict] = []

    def anotar(self, nombre: str, fallas: int | bool, detalle: str = "", critica: bool = True):
        self.lista.append({"nombre": nombre, "ok": not fallas, "critica": critica,
                           "detalle": detalle if fallas else ""})

    def falladas(self, solo_criticas: bool = True) -> list[dict]:
        return [v for v in self.lista if not v["ok"] and (v["critica"] or not solo_criticas)]


def revisar(auditoria: dict | None, tablas: dict, corte: str, contratos: list[dict], cfg: dict) -> Revision:
    r = Revision()
    probabilidad = {f["id_contrato"]: f["probabilidad"] for f in contratos}
    k = max(reglas.alertas(len(probabilidad), cfg), 1)
    umbral = sorted(probabilidad.values(), reverse=True)[k - 1]

    por_contrato: dict[str, list[dict]] = {}
    for f in tablas["prediccion_por_cuota.csv"]:
        por_contrato.setdefault(f["cli"], []).append(f)
    # Sin un número fijado en la regla, se espera un contrato por cada uno con cuotas predichas.
    fijados = cfg["reglas"]["contratos_esperados"]
    esperados = fijados or len(por_contrato)
    r.anotar(f"{esperados} contratos con una probabilidad cada uno", len(probabilidad) != esperados,
             f"hay {len(probabilidad)}")
    r.anotar("Una sola fecha de corte", len(tablas["entrega.csv"]) != len(contratos), "entrega.csv mezcla cortes")

    bandeja = tablas.get("bandeja_cobranzas.csv", [])
    sorpresas = tablas.get("sorpresas.csv", [])
    en_bandeja = {f["id_contrato"] for f in bandeja}
    if bandeja:
        fuera = sum(probabilidad[c] < umbral - 1e-12 for c in en_bandeja)
        r.anotar(f"La bandeja es el top {k} del ranking oficial", fuera or len(bandeja) != k,
                 f"{len(bandeja)} filas, {fuera} fuera del top")
        distintos = sum(abs(f["riesgo_contrato"] - probabilidad[f["id_contrato"]]) > REDONDEO for f in bandeja)
        r.anotar("El riesgo de la bandeja coincide con entrega.csv", distintos, f"{distintos} filas distintas")
    if sorpresas:
        repetidas = sum(f["id_contrato"] in en_bandeja for f in sorpresas)
        arriba = sum(probabilidad[f["id_contrato"]] > umbral + 1e-12 for f in sorpresas)
        r.anotar("Alertas preventivas separadas de las oficiales", repetidas or arriba,
                 f"{repetidas} repetidas, {arriba} por encima del top")
    mal_tipo = sum(not str(f.get("tipo_alerta") or "Oficial").startswith("Oficial") for f in bandeja)
    mal_tipo += sum(not str(f.get("tipo_alerta") or "Preventiva").startswith("Preventiva") for f in sorpresas)
    r.anotar("Tipo de alerta correcto en cada lista", mal_tipo, f"{mal_tipo} filas")

    base, factor = cfg["reglas"]["transformacion"]
    sin_cuotas = sum(c not in por_contrato for c in probabilidad)
    r.anotar("Todos los contratos tienen probabilidad por cuota", sin_cuotas, f"{sin_cuotas} sin cuotas")
    incoherentes = sum(
        abs(base + factor * reglas.agregar([f["p"] for f in por_contrato[c]], cfg) - p) > 1e-4
        for c, p in probabilidad.items() if c in por_contrato)
    r.anotar("La probabilidad del contrato sale de sus cuotas", incoherentes, f"{incoherentes} contratos")
    desde = eventos.limite(corte)
    horizonte = cfg["reglas"]["horizonte_dias"]
    lejanas = sum(not 0 <= (_fecha(f["vence"]) - desde).days < horizonte
                  for c, filas in por_contrato.items() if c in probabilidad for f in filas)
    r.anotar(f"Las cuotas predichas vencen en los {horizonte} días siguientes al corte", lejanas, f"{lejanas} fuera")
    exigidas = cfg["reglas"]["cuotas_por_contrato"]
    if exigidas is not None:
        # Con un filtro de elegibilidad un contrato puede quedar con menos cuotas, nunca con más.
        filtrado = bool(cfg["reglas"]["filtro_elegibilidad"])
        otras = sum(not (0 < len(por_contrato.get(c, [])) <= exigidas) if filtrado
                    else len(por_contrato.get(c, [])) != exigidas for c in probabilidad)
        r.anotar(f"{'Hasta ' if filtrado else ''}{exigidas} cuotas posteriores al corte por contrato", otras,
                 f"{otras} contratos")
    mal_proxima = 0
    for f in bandeja:
        propias = por_contrato.get(f["id_contrato"])
        if not propias or f.get("riesgo_proxima") is None:
            continue
        primera = min(propias, key=lambda x: x["vence"])
        mal_proxima += abs(primera["p"] - f["riesgo_proxima"]) > REDONDEO
    r.anotar("El riesgo de la próxima cuota coincide con su predicción", mal_proxima, f"{mal_proxima} filas")

    if auditoria is None:
        return r
    version = str(auditoria.get("version"))
    esperada = cfg["reglas"]["version_modelo"]
    r.anotar(f"Versión del modelo compatible con la regla ({esperada})", version != esperada, f"declara {version}")
    falsas = [n for n, ok in auditoria.get("pruebas", {}).items() if not ok and CRITICA_OPCIONAL not in n]
    r.anotar("Pruebas estructurales del cuaderno aprobadas", len(falsas), "; ".join(falsas)[:200])
    fuga = tablas.get("pruebas_fuga.csv", [])
    if fuga:
        fallan = sum(f["pasan"] != f["cortes"] for f in fuga)
        r.anotar("Pruebas de fuga de información aprobadas", fallan, f"{fallan} fallan")
    else:
        r.anotar("Pruebas de fuga de información presentes", True, "falta pruebas_fuga.csv", critica=False)

    oof = tablas.get("oof_validacion.csv", [])
    if not oof:
        r.anotar("Validación fuera de muestra presente", True, "falta oof_validacion.csv", critica=False)
        return r
    modelo = auditoria.get("modelo")
    _, marca = _columnas_modelo(modelo)
    activo = {f["corte"]: f for f in tablas["backtest.csv"] if f["modelo"] == modelo}
    r.anotar("El backtest contiene el modelo activo", not activo, f"no aparece {modelo}")
    captadas = moras = distintos = 0
    for corte_v in sorted({f["corte"] for f in oof}):
        filas = [f for f in oof if f["corte"] == corte_v]
        total = sum(_peso(f) for f in filas)
        propias = sum(_peso(f) for f in filas if f.get(marca))
        captadas, moras = captadas + propias, moras + total
        en_backtest = next((v for c, v in activo.items() if c[:10] == corte_v), None)
        distintos += not (en_backtest and total and abs(propias / total - en_backtest["recall_top20"]) <= 1e-4)
    r.anotar("El backtest coincide con las predicciones fuera de muestra", distintos, f"{distintos} cortes")
    declarado = auditoria.get("recall_consolidado")
    if declarado is not None and moras:
        r.anotar("El recall declarado coincide", abs(captadas / moras - float(declarado)) > 1e-3,
                 f"declarado {declarado}, calculado {captadas / moras:.4f}")
    medida = incertidumbre(tablas.get("incertidumbre_gps.csv", []))
    delta = signal_delta(oof)
    if medida and delta:
        total = sum(d["peso_total"] for d in delta)
        calculado = sum((d["recall_pagos_gps"] - d["recall_solo_pagos"]) * d["peso_total"] for d in delta) / total
        r.anotar("La incertidumbre del GPS corresponde a esta validación",
                 abs(calculado - medida["delta_recall"]) > 1e-3,
                 f"declarado {medida['delta_recall']}, calculado {calculado:.4f}")
    return r


def _fecha(texto: str):
    import datetime as dt

    return dt.date.fromisoformat(texto)


def contrastar_eventos(oof: list[dict], historial: list[dict], corte: str, cfg: dict) -> dict | None:
    """¿La app llega al mismo resultado que el modelo en cada contrato y corte? Devuelve conteos."""
    dias, horizonte = cfg["reglas"]["umbral_evento_dias"], cfg["reglas"]["horizonte_dias"]
    por_cliente: dict[str, list[dict]] = {}
    for f in historial:
        por_cliente.setdefault(f["cliente"], []).append(f)
    comparados = distintos = 0
    for fila in oof:
        inicio = _fecha(fila["corte"])
        propias = [{**f, "codigo_cliente": f["cliente"], "vence": f["fecha_esperada"]}
                   for f in por_cliente.get(fila["cli"], []) if f["fecha_esperada"]]
        ventana = reglas.elegibles(
            [f for f in propias if 0 <= (_fecha(f["vence"]) - inicio).days < horizonte],
            [f for f in propias if _fecha(f["vence"]) < inicio], cfg)
        opciones = reglas.opciones_evento(cfg, inicio)
        resultados = [eventos.evento_cuota(f, corte, dias, **opciones) for f in ventana]
        resultados = [x for x in resultados if x is not None]
        if resultados:
            comparados += 1
            distintos += reglas.evento_contrato(resultados, cfg) != bool(fila["y"])
    return {"comparados": comparados, "distintos": distintos} if comparados else None


def resumen_modelo(auditoria: dict | None, revision: Revision) -> dict:
    """Lo que la interfaz necesita saber del modelo activo y sus límites."""
    a = auditoria or {}
    return {
        "declarado": auditoria is not None, "version": a.get("version"), "estado": a.get("estado"),
        "modelo": a.get("modelo"), "gps_origen": a.get("gps_origen"),
        "gps_certificado": a.get("gps_origen") == "raw_reprocesado" and not a.get("horas_excluidas_por_cache"),
        "plantilla_verificada": a.get("plantilla_verificada"), "recall_consolidado": a.get("recall_consolidado"),
        "cambio_regla": a.get("cambio_regla"), "verificaciones": revision.lista,
    }
