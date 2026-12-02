"""Panel del gerente: indicadores de la semana, evidencia del modelo y calculadora de retorno."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends

from app import ajustes, bandeja, db, dominio, gestiones, piloto, reglas, reloj
from app.dependencias import Identidad, base, configuracion, requiere

rutas = APIRouter(prefix="/api")


def indicadores(conexion, cfg: dict, ids: set[str] | None = None) -> dict:
    casos = bandeja.casos(conexion, ids)
    corte = db.leer_meta(conexion)["fecha_corte"]
    gracia = cfg["mora"]["dias_gracia_promesa"]
    gestionadas = promesas = cumplidas = pagos = confirmados = 0
    hoy = reloj.hoy(conexion)
    desde = gestiones.semana_de(corte, hoy)
    for identificador, propias in gestiones.por_contrato(conexion).items():
        if ids is not None and identificador not in ids:
            continue
        estados = gestiones.estados_de_promesas(propias, hoy, gracia)
        de_la_semana = [g for g in propias if g["creado"][:10] >= desde]
        gestionadas += bool(de_la_semana) and identificador in casos
        pagos += sum(g["resultado"] == "pago" for g in de_la_semana)
        confirmados += sum(g["resultado"] == "pago" and bool(g["confirmado"]) for g in de_la_semana)
        promesas += sum(g["resultado"] == "promesa" for g in de_la_semana)
        cumplidas += sum(estados.get(g["id"]) == "cumplida" for g in de_la_semana)
    valores = ajustes.leer(conexion, cfg)
    cuota = valores["cuota_semanal_promedio"]
    cuotas_ventana = sum(len(c["cuotas"]) for c in casos.values())
    esperado = programado = None
    if cuota is not None and cuotas_ventana:
        esperado = round(sum(bandeja.importe(c, cuota) or 0 for c in casos.values()))
        programado = round(cuota * cuotas_ventana)
    del_modelo = sum(c["oficial"] for c in casos.values())
    return {
        "capacidad": dominio.resumen_capacidad(del_modelo, valores["llamadas_por_dia"]),
        "cuotas_ventana": cuotas_ventana,
        "alertas": len(casos), "gestionadas": gestionadas,
        "pct_gestionadas": round(100 * gestionadas / len(casos)) if casos else 0,
        "promesas": promesas, "promesas_cumplidas": cumplidas, "pagos": pagos, "pagos_confirmados": confirmados,
        "importe_esperado": esperado, "importe_programado": programado,
    }


# ---------------------------------------------------------------- evidencia del modelo
def roles_de_modelos(nombres: list[str], sorpresas: list[dict], cfg: dict,
                     activo: str | None = None) -> dict[str, str | None]:
    """Qué modelo de backtest.csv es la regla simple, solo pagos, pagos + GPS y el principal.

    Si la auditoría declara el modelo activo, manda: las demás variantes nunca se presentan como el modelo.
    """
    n = {nombre: dominio.normalizar(nombre) for nombre in nombres}
    buscar = lambda condicion: next((nombre for nombre in nombres if condicion(n[nombre])), None)
    configurado = cfg["evidencia"]
    roles = {
        "regla_simple": buscar(lambda t: any(p in t for p in ("regla", "rule", "heur", "baseline"))),
        "pagos_gps": buscar(lambda t: "gps" in t and ("pago" in t or "+" in t)) or buscar(
            lambda t: "gps" in t and "solo" not in t),
        "solo_pagos": buscar(lambda t: "pago" in t and "gps" not in t and "regla" not in t),
    }
    roles = {k: configurado.get(k) if configurado.get(k) in nombres else v for k, v in roles.items()}
    if activo in nombres:
        algoritmo = activo.partition("·")[2]
        pareja = lambda prefijo: next((m for m in nombres if m == f"{prefijo}·{algoritmo}"), None)
        solo = pareja("M1_pagos") or roles["solo_pagos"]
        con_gps = activo if activo.startswith("M3") else pareja("M3_pagos_gps")
        return {**roles, "solo_pagos": solo, "pagos_gps": con_gps, "principal": activo}
    declarados = {str(f.get("modelo_principal")) for f in sorpresas}
    principal = next((m for m in [configurado.get("modelo_principal"), *sorted(declarados),
                                  buscar(lambda t: "principal" in t), roles["pagos_gps"]] if m in nombres), None)
    return {**roles, "principal": principal}


def _alertas_por_corte(conexion, cfg: dict) -> int:
    fijo = cfg["evidencia"]["alertas_por_corte"]
    if fijo:
        return fijo
    total = conexion.execute("SELECT COUNT(*) FROM contratos").fetchone()[0]
    return reglas.alertas(total, cfg)


def _resumen_alertas(por_modelo: dict, roles: dict, alertas: int, ponderada: bool = False) -> dict:
    principal = por_modelo.get(roles["principal"])
    if ponderada:       # el recall ponderado no se convierte en conteos de eventos
        return {"de_cada_100": None, "extra_vs_regla": None, "alertas_por_corte": alertas}
    if not principal or not alertas:
        return {"de_cada_100": None, "extra_vs_regla": None, "alertas_por_corte": alertas}
    captadas = {corte: f["recall_top20"] * f["moras"] for corte, f in principal.items()}
    de_cada_100 = 100 * sum(captadas.values()) / (alertas * len(captadas))
    regla = por_modelo.get(roles["regla_simple"]) or {}
    comunes = [c for c in captadas if c in regla]
    extra = sum(captadas[c] - regla[c]["recall_top20"] * regla[c]["moras"] for c in comunes)
    return {
        # Si sale más de 100, el supuesto de alertas por corte no corresponde a estos datos.
        "de_cada_100": min(round(de_cada_100), 95) if de_cada_100 <= 100.5 else None,
        "extra_vs_regla": round(extra) if comunes else None, "cortes_comparados": len(comunes),
        "extra_por_semana": round(extra / len(comunes), 1) if comunes else None, "alertas_por_corte": alertas,
    }


def _sorpresas(filas: list[dict], principal: str | None) -> dict | None:
    def valor(f):
        try:
            return float(str(f.get("modelo_principal")).replace(",", "."))
        except ValueError:
            return f.get(str(f.get("modelo_principal"))) if f.get("modelo_principal") else f.get(principal)

    utiles = [(f["corte"], valor(f), f["azar"]) for f in filas]
    utiles = [(c, m, a) for c, m, a in utiles if m is not None and a is not None]
    if not utiles:
        return None
    son_tasas = all(m <= 1 and a <= 1 for _, m, a in utiles)
    divisor = len(utiles) if son_tasas else 1
    modelo, azar = sum(m for _, m, _ in utiles) / divisor, sum(a for _, _, a in utiles) / divisor
    return {
        "son_tasas": son_tasas, "cortes": [c for c, _, _ in utiles],
        "modelo": [m for _, m, _ in utiles], "azar": [a for _, _, a in utiles],
        "total_modelo": round(modelo, 3), "total_azar": round(azar, 3),
        "veces": round(modelo / azar, 1) if azar else None,
    }


def _porciento(v: float | None) -> str:
    """Para métricas del modelo (no riesgo de clientes): nunca muestra certeza."""
    if v is None:
        return "sin dato"
    return "más de 99 %" if v >= 0.995 else f"{round(100 * v)} %"


def _decimal(v: float | None) -> str:
    return "sin dato" if v is None else f"{min(v, 0.99):.2f}".replace(".", ",")


def ia_que_incluya(tablas: dict, cfg: dict) -> dict | None:
    """Mensajes de equidad calculados con equidad.csv y equidad_noche.csv (nada fijo en el código)."""
    edad, noche = tablas.get("equidad"), tablas.get("equidad_noche")
    if not edad and not noche:
        return None
    mensajes = []
    puntos = lambda b: f"{round(100 * b)} {'punto' if round(100 * b) == 1 else 'puntos'}"
    if noche:
        completas = [f for f in noche if f["riesgo_medio"] is not None and f["mora_real"] is not None]
        brecha = max((abs(f["riesgo_medio"] - f["mora_real"]) for f in completas), default=None)
        if brecha is not None:
            coincide = brecha <= cfg["equidad"]["tolerancia_riesgo_vs_mora"]
            mensajes.append({"alerta": not coincide, "texto": (
                "Manejar de noche no se castiga: en cada grupo, el riesgo que asigna el modelo coincide con la "
                f"mora real (diferencia máxima de {puntos(brecha)})." if coincide else
                "Revisar: según cuánto se maneja de noche, el riesgo del modelo se aparta de la mora real hasta "
                f"{puntos(brecha)}.")})
    nuevos = next((f for f in edad or [] if dominio.normalizar(f["grupo"]).startswith("nuevo")), None)
    if nuevos and nuevos["recall"] is not None:
        otros = [f["recall"] for f in edad if f is not nuevos and f["recall"] is not None]
        menos = bool(otros) and nuevos["recall"] < min(otros)
        cifras = f"recall {_decimal(nuevos['recall'])}, precisión {_porciento(nuevos['precision'])}"
        mensajes.append({"alerta": menos, "texto": (
            f"Los contratos nuevos tienen menos cobertura: se detecta una parte menor de su mora ({cifras}). "
            "Conviene acompañarlos aunque no aparezcan como alerta." if menos else
            f"Contratos nuevos: {cifras}.")})
    return {
        "mensajes": mensajes,
        "por_antiguedad": [
            {"grupo": f["grupo"], "contratos": f["n"], "mora_real": _porciento(f["mora_real"]),
             "alertados": _porciento(f["alertados"]), "recall": _decimal(f["recall"]),
             "precision": _porciento(f["precision"])} for f in edad or []],
        "por_noche": [
            {"grupo": f["pct_noche_ult"], "mora_real": _porciento(f["mora_real"]),
             "riesgo_medio": _porciento(f["riesgo_medio"]), "alertados": _porciento(f["alertados"])}
            for f in noche or []],
    }


def evidencia(conexion, cfg: dict) -> dict:
    tablas = {f["nombre"]: json.loads(f["filas"]) for f in conexion.execute("SELECT * FROM evidencia")}
    backtest = tablas.get("backtest", [])
    por_modelo: dict[str, dict] = {}
    for f in backtest:
        por_modelo.setdefault(f["modelo"], {})[f["corte"]] = f
    sorpresas = tablas.get("backtest_sorpresas", [])
    modelo = db.modelo_activo(conexion)
    roles = roles_de_modelos(list(por_modelo), sorpresas, cfg, modelo.get("modelo"))
    cortes = sorted({f["corte"] for f in backtest})
    # En el gráfico: principal, solo pagos y regla (y pagos + GPS si no es el principal). Máximo tres.
    elegidos = [roles[k] for k in ("principal", "pagos_gps", "solo_pagos", "regla_simple") if roles[k]]
    elegidos = list(dict.fromkeys(elegidos))[:3] or list(por_modelo)[:3]

    def promedio(modelo, campo):
        valores = [f[campo] for f in por_modelo[modelo].values() if f.get(campo) is not None]
        return sum(valores) / len(valores) if valores else None

    calibracion = sorted(
        tablas.get("calibracion", []),
        key=lambda f: next((i for i, n in enumerate(dominio.NIVELES)
                            if dominio.normalizar(n) == dominio.normalizar(f["nivel"])), 9))
    importancia = sorted(tablas.get("importancia", []), key=lambda f: -f["importancia"])[:8]
    maximo = max((abs(f["importancia"]) for f in importancia), default=0) or 1
    return {
        "modelo": modelo, "signal_delta": tablas.get("signal_delta", []),
        "incertidumbre_gps": tablas.get("incertidumbre_gps"),
        "roles": roles,
        "resumen": _resumen_alertas(por_modelo, roles, _alertas_por_corte(conexion, cfg),
                                   cfg["reglas"]["evento"]["ponderacion"] is not None),
        "recall": {
            "cortes": cortes,
            "series": [{"modelo": m, "valores": [
                dominio.barra(por_modelo[m][c]["recall_top20"]) if c in por_modelo[m] else None for c in cortes]}
                for m in elegidos],
        },
        "modelos": [
            {"modelo": m, "recall": dominio.porcentaje(promedio(m, "recall_top20")),
             "pr_auc": promedio(m, "pr_auc"), "brier": promedio(m, "brier"), "cortes": len(por_modelo[m])}
            for m in sorted(por_modelo, key=lambda m: -(promedio(m, "recall_top20") or 0))
        ],
        "calibracion": [
            {"nivel": f["nivel"], "contratos": f["contratos"],
             "predicho": dominio.barra(f["riesgo_predicho"]), "real": dominio.barra(f["mora_real"]),
             "predicho_texto": dominio.porcentaje(f["riesgo_predicho"]),
             "real_texto": dominio.porcentaje(f["mora_real"])}
            for f in calibracion
        ],
        "sorpresas": _sorpresas(sorpresas, roles["principal"]),
        "inclusion": ia_que_incluya(tablas, cfg),
        "importancia": [{"variable": f["variable"].replace("_", " "), "peso": abs(f["importancia"]) / maximo}
                        for f in importancia],
    }


@rutas.get("/panel")
def panel(conexion=Depends(base), cfg=Depends(configuracion), quien: Identidad = Depends(requiere("impacto.ver"))):
    # Gerencia ve el agregado de toda la cartera; supervisión, el de su equipo.
    ids = None if quien["rol"] == "gerente" else quien.contratos("impacto.ver")
    return {"indicadores": indicadores(conexion, cfg, ids), "evidencia": evidencia(conexion, cfg),
            "piloto": piloto.resultados(conexion, cfg)}
