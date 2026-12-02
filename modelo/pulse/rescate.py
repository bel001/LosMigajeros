"""Meta de rescate, bandeja de alertas y lista preventiva. Ninguna salida es una sanción: decide una persona.

La meta es una ESTIMACIÓN del modelo (cuánto cambiaría el riesgo si cambia una señal), no una promesa causal.
"""
from __future__ import annotations

import io

import numpy as np
import pandas as pd

from modelo.pulse import entrenar as ml
from modelo.pulse.variables import FEATS_PAGOS, Fuentes

# Variables redundantes con «cuotas abiertas» y con las proporciones de trabajo: se quitan del modelo de rescate para
# que cada palanca actúe por una sola vía y con el signo correcto.
REDUNDANTES = ["dias_abierta_max", "n_parciales", "dias_desde_ult_pago", "km_ult", "km_prom4", "horas_ult"]


def _pagar_una(x):
    x = x.copy()
    x.loc[x.n_abiertas > 0, "n_abiertas"] -= 1
    return x


def _al_dia(x):
    x = x.copy()
    x.loc[x.n_abiertas > 0, "n_abiertas"] = 0
    return x


def _adelantar(x):
    x = x.copy()
    x.loc[x.groupby("cli").vence.transform("min") == x.vence, "pagada_antes"] = 1
    return x


def _trabajo(x):
    """Vuelve a trabajar al menos como su promedio de las semanas anteriores."""
    x = x.copy()
    for c in ("ratio_km", "ratio_horas"):
        if c in x:
            x[c] = x[c].clip(lower=1.0)   # sin dato se mantiene: no se inventa trabajo
    return x


def proxima_cuota(x: pd.DataFrame) -> pd.DataFrame:
    return x[x.groupby("cli").vence.transform("min") == x.vence].set_index("cli")


def escenarios(fuentes: Fuentes, entrenamiento_final: pd.DataFrame, modelo, test: pd.DataFrame) -> tuple:
    """(riesgo de la próxima cuota y de cada paso, próxima cuota por contrato, pasos que se muestran)."""
    regla = fuentes.regla
    ajustes = regla.tecnico["rescate"]
    pasos = {
        "pagar 1 cuota vencida": _pagar_una,
        "ponerse al día": _al_dia,
        "ponerse al día y adelantar la próxima cuota": lambda x: _adelantar(_al_dia(x)),
        "adelantar la próxima cuota": _adelantar,
    }
    if "ratio_km" in fuentes.feats_gps:
        pasos["recuperar su nivel de trabajo"] = _trabajo
    feats = [f for f in FEATS_PAGOS + fuentes.feats_gps if f not in REDUNDANTES]
    rescate = ml.entrenar("logistica", entrenamiento_final, feats, regla)

    def prob_proxima(x, m):
        x = x.copy()
        x["p"] = ml.predecir(m, x)
        return proxima_cuota(x).p

    logit = lambda p: np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6)))
    sigmoide = lambda z: 1 / (1 + np.exp(-z))
    # El riesgo que ve el gestor es el del modelo principal; el de rescate solo dice cuánto CAMBIA con cada paso.
    principal, base = prob_proxima(test, modelo), prob_proxima(test, rescate)
    tabla = pd.DataFrame({"riesgo_proxima": principal})
    for nombre, aplicar in pasos.items():
        tabla[nombre] = sigmoide(logit(principal) + logit(prob_proxima(aplicar(test), rescate)) - logit(base))
    proxima = proxima_cuota(test)
    debe = proxima.n_abiertas > 0
    tabla.loc[~debe, ["pagar 1 cuota vencida", "ponerse al día", "ponerse al día y adelantar la próxima cuota"]] = np.nan
    tabla.loc[debe, "adelantar la próxima cuota"] = np.nan
    tabla.loc[debe & (proxima.n_abiertas <= 1), "ponerse al día"] = np.nan          # igual a «pagar 1»
    for nombre in list(pasos):   # un paso que subiría el riesgo (signo incoherente) no puede ser una meta
        if (tabla[nombre] > tabla.riesgo_proxima + 1e-9).any():
            tabla = tabla.drop(columns=nombre)
            pasos.pop(nombre)
    for nombre in pasos:         # un paso que casi no baja el riesgo no se muestra
        tabla.loc[tabla.riesgo_proxima - tabla[nombre] < ajustes["baja_minima_paso"], nombre] = np.nan
    return tabla, proxima, list(pasos)


def motivos(r, fuentes: Fuentes) -> list[str]:
    u, e = fuentes.regla.umbral, fuentes.regla.tecnico["explicaciones"]
    m = []
    if r.n_abiertas >= 1:
        m.append(f"Tiene {int(r.n_abiertas)} cuota(s) vencida(s) sin completar (la más antigua, "
                 f"{int(r.dias_abierta_max)} días)")
    if r.n_parciales >= 1:
        m.append("Está pagando en partes: aún le falta saldo")
    if pd.notna(r.pct_mora7) and r.pct_mora7 >= e["fraccion_cuotas_con_evento"]:
        m.append(f"{r.pct_mora7:.0%} de sus cuotas recientes llegaron a {u}+ días de atraso")
    if pd.notna(r.atr_ult2_prom) and r.atr_ult2_prom >= e["atraso_reciente_dias"]:
        m.append(f"Sus últimas 2 cuotas se pagaron con {r.atr_ult2_prom:.0f} días de atraso en promedio")
    if "ratio_km" in r and pd.notna(r.ratio_km) and r.ratio_km < e["trabajo_casi_nulo"]:
        m.append("Esta semana el vehículo casi no se movió (con señal GPS activa)")
    elif "ratio_km" in r and pd.notna(r.ratio_km) and r.ratio_km < e["trabajo_bajo"]:
        m.append(f"Esta semana el vehículo trabajó {1 - r.ratio_km:.0%} menos que su promedio")
    if "semanas_sin_datos4" in r and r.semanas_sin_datos4 >= e["semanas_sin_gps"]:
        m.append(f"El GPS no reporta hace {e['semanas_sin_gps']}+ semanas (revisar rastreador)")
    if pd.notna(r.tendencia_atr) and r.tendencia_atr >= e["tendencia_atraso_dias"]:
        m.append("Sus atrasos vienen aumentando")
    return m or ["Combinación de señales moderadas"]


def accion(meta: str | None, mot: list[str], contacto: dict) -> str:
    meta = meta or ""
    if "GPS no reporta" in mot[0]:
        return "Revisión técnica del rastreador + llamada (no es sanción)"
    if meta == "recuperar su nivel de trabajo":
        return (f"Llamada {24 * contacto['pulse_hasta']} h antes del vencimiento: ¿falla, taller o menos demanda? "
                "Ofrecer pago parcial o reprogramar")
    if meta == "pagar 1 cuota vencida":
        return "Llamada: acordar el pago de la cuota vencida más antigua esta semana (puede ser en partes)"
    if meta.startswith("ponerse al día"):
        return ("Llamada: plan para ponerse al día antes del próximo vencimiento"
                + (" y adelantar la cuota" if "adelantar" in meta else ""))
    if meta == "adelantar la próxima cuota":
        return f"WhatsApp {contacto['pulse_hasta']} días antes del vencimiento con link de pago y recordatorio amable"
    return "Llamada prioritaria: plan de pagos con revisión de un supervisor"


def bandeja(fuentes: Fuentes, riesgo: pd.Series, escenario: pd.DataFrame, proxima: pd.DataFrame,
            pasos: list[str]) -> pd.DataFrame:
    """Las alertas oficiales: la parte alta del ranking, con motivo, meta y acción sugerida."""
    regla = fuentes.regla
    objetivo, minima = regla.tecnico["rescate"]["riesgo_objetivo"], regla.tecnico["rescate"]["baja_minima_meta"]
    salida = []
    for cli in riesgo.nlargest(regla.k(len(riesgo))).index:
        r = escenario.loc[cli]
        base = r.riesgo_proxima
        disponibles = r.drop("riesgo_proxima").dropna()
        orden = [p for p in pasos if p in disponibles.index]
        meta = next((p for p in orden if disponibles[p] < objetivo), None)
        if meta is None and len(disponibles):
            meta = disponibles.idxmin()
        con_meta = disponibles.get(meta, np.nan) if meta else np.nan
        if meta and base - con_meta >= minima:
            texto = f"Si logra {meta}, el modelo simula que el riesgo de su próxima cuota pasa de {base:.0%} a {con_meta:.0%}"
            if con_meta >= objetivo:
                texto += " (sigue alto: plan de pagos con prioridad)"
        else:
            texto = "Ningún paso simple baja el riesgo de forma clara: plan de pagos con prioridad"
        mot = motivos(proxima.loc[cli], fuentes)
        salida.append({
            "id_contrato": cli, "riesgo_contrato": round(riesgo[cli], 3), "nivel": regla.nivel(riesgo[cli]),
            "tipo_alerta": f"Oficial · top {regla.porcentaje_alertas} %",
            "grupo": "Ya atrasado" if proxima.loc[cli, "n_abiertas"] > 0 else "Al día",
            "proxima_cuota": proxima.loc[cli, "vence"].date(), "riesgo_proxima": round(base, 3),
            "motivo_principal": mot[0], "otros_motivos": " · ".join(mot[1:]), "meta_de_rescate": texto,
            "riesgo_con_meta": round(con_meta, 3) if pd.notna(con_meta) else None,
            "ruta_de_rescate": " → ".join(f"{p}: {disponibles[p]:.0%}" for p in orden),
            "accion": accion(meta, mot, regla.cfg["contacto"])})
    return pd.DataFrame(salida)


def primero_la_caida(alertas: pd.DataFrame, caida: pd.Series, regla) -> pd.DataFrame:
    """Los contratos con caída sostenida van primero y su acción pide revisión de supervisión."""
    cuotas = regla.cfg["protect"]["cuotas_seguidas"]
    b = pd.read_csv(io.StringIO(alertas.to_csv(index=False)), dtype={"id_contrato": str})
    b["caida_sostenida"] = b.id_contrato.map(caida).fillna(False).map({True: "Sí", False: "No"})
    b["_o"] = (b.caida_sostenida == "No").astype(int)
    b = b.sort_values(["_o", "riesgo_contrato"], ascending=[True, False], kind="stable").drop(columns="_o")
    b.loc[b.caida_sostenida == "Sí", "accion"] = (
        f"Prioridad 1 · Caída sostenida ({cuotas}+ cuotas seguidas en {regla.umbral}+): llamada con plan de pago o "
        "reprogramación, revisada por un supervisor. Evitar la terminación anticipada. ") + b.accion.astype(str)
    return b


def senales(r, fuentes: Fuentes) -> list[str]:
    u, e = fuentes.regla.umbral, fuentes.regla.tecnico["explicaciones"]
    m = []
    if pd.notna(r.dpp_tend) and r.dpp_tend >= e["sorpresa_tendencia_dias"]:
        m.append(f"Viene pagando cada vez más tarde (+{r.dpp_tend:.0f} días frente a sus semanas anteriores)")
    if pd.notna(r.adelanto_perdido) and r.adelanto_perdido >= e["sorpresa_adelanto_perdido"]:
        m.append("Antes pagaba por adelantado y dejó de hacerlo")
    if pd.notna(r.atr_max_ult4) and r.atr_max_ult4 >= e["sorpresa_atraso_dias"]:
        m.append(f"En el último mes tuvo una cuota con {r.atr_max_ult4:.0f} días de atraso")
    if pd.notna(r.frac_ult4) and r.frac_ult4 >= e["sorpresa_fraccion_en_partes"]:
        m.append("Empezó a pagar sus cuotas en partes")
    if "ratio_km" in r and pd.notna(r.ratio_km) and r.ratio_km < e["trabajo_bajo"]:
        m.append("Esta semana el vehículo casi no se movió" if r.ratio_km < e["trabajo_casi_nulo"]
                 else f"Esta semana el vehículo trabajó {1 - r.ratio_km:.0%} menos que su promedio")
    if "semanas_sin_datos4" in r and pd.notna(r.semanas_sin_datos4) and r.semanas_sin_datos4 >= e["semanas_sin_gps"]:
        m.append(f"El GPS no reporta hace {e['semanas_sin_gps']}+ semanas (revisar rastreador)")
    if pd.notna(r.pct_mora7) and r.pct_mora7 >= e["fraccion_cuotas_con_evento"]:
        m.append(f"Al día hoy, pero {r.pct_mora7:.0%} de sus cuotas recientes llegaron a {u}+ días")
    return m or ["Su patrón de pagos y trabajo se parece al de clientes que luego se atrasaron"]


def preventivos(fuentes: Fuentes, test: pd.DataFrame, deriva: pd.DataFrame, riesgo: pd.Series,
                alertas: pd.DataFrame) -> pd.DataFrame:
    """sorpresas.csv: al día hoy y fuera de la bandeja, para un contacto amable antes del vencimiento."""
    regla, contacto = fuentes.regla, fuentes.regla.cfg["contacto"]
    al_dia = test[test.n_abiertas.fillna(0) == 0].join(deriva, on="cli")
    candidatos = riesgo.reindex(al_dia.cli.unique()).dropna()
    candidatos = candidatos.drop(index=list(set(candidatos.index) & set(alertas.id_contrato)))
    proxima = proxima_cuota(al_dia)
    salida = []
    for cli in candidatos.nlargest(regla.top_preventivos).index:
        r = proxima.loc[cli]
        s = senales(r, fuentes)
        salida.append({
            "id_contrato": cli, "tipo_alerta": f"Preventiva · al día, fuera del top {regla.porcentaje_alertas} %",
            "riesgo_contrato": round(candidatos[cli], 3), "nivel": regla.nivel(candidatos[cli]),
            "proxima_cuota": r.vence.date(), "senal_principal": s[0], "otras_senales": " · ".join(s[1:]),
            "accion": f"Contacto preventivo amable {contacto['pulse_hasta']}–{contacto['pulse_desde']} días antes del "
                      "vencimiento: recordar la fecha, enviar link de pago y preguntar si necesita reprogramar "
                      "(sin tono de cobranza)"})
    columnas = ["id_contrato", "tipo_alerta", "riesgo_contrato", "nivel", "proxima_cuota", "senal_principal",
                "otras_senales", "accion"]
    return pd.DataFrame(salida, columns=columnas)
