"""Datos FICTICIOS con el mismo esquema que los reales. Ningún valor viene de Millennium."""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import random
from pathlib import Path

from openpyxl import Workbook

from app import eventos, reglas
from app.dominio import NIVELES, nivel

N_CONTRATOS, N_ALERTAS, N_SORPRESAS, N_SEMANAS = 492, 99, 20, 9
BASE, FACTOR = 0.03, 0.92  # misma transformación que el cuaderno
MODELO = "M3_pagos_gps·logistica"
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "set", "oct", "nov", "dic"]

MOTIVOS_ATRASADO = [
    "Tiene cuotas vencidas sin completar", "La última cuota se completó con varios días de atraso",
    "Pagó en partes 3 de sus últimas 4 cuotas", "Los atrasos vienen creciendo semana a semana",
    "Trabajó menos horas en las últimas 2 semanas", "Su primer pago de la semana llega cada vez más tarde",
]
MOTIVOS_AL_DIA = [
    "Está al día, pero sus pagos llegan cada vez más tarde", "Bajaron sus kilómetros semanales frente a su promedio",
    "Empezó a dividir la cuota en más pagos", "Tuvo un atraso largo hace pocas semanas",
    "Trabajó menos días que de costumbre",
]
ACCIONES_ATRASADO = ["Llamar hoy y acordar un plan para ponerse al día",
                     "Contactar y ofrecer reprogramar la cuota vencida",
                     "Coordinar una visita de acompañamiento"]
ACCIONES_AL_DIA = ["Recordatorio amable con anticipación",
                   "Llamar para saber si hay alguna dificultad con el trabajo esta semana"]


def lunes_de(fecha: dt.date) -> dt.date:
    return fecha - dt.timedelta(days=fecha.weekday())


def _csv(ruta: Path, filas: list[dict]) -> None:
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)


def _fecha_pe(fecha: dt.date) -> str:
    return fecha.strftime("%d/%m/%Y")


def _historial(azar: random.Random, p: float, atrasado: bool, corte: dt.date, n_semanas: int = N_SEMANAS) -> list[dict]:
    """Cuotas semanales anteriores al corte, coherentes con la situación del contrato."""
    filas = []
    pendientes = (2 if azar.random() < 0.25 else 1) if atrasado else 0
    refinanciada = azar.randrange(1, max(2, n_semanas - 3)) if n_semanas > 4 and azar.random() < 0.04 else None
    for i in range(n_semanas):
        esperada = corte - dt.timedelta(weeks=n_semanas - i)
        reciente = i / n_semanas
        maximo_dias = (corte - esperada).days
        if i >= n_semanas - pendientes:
            sin_pago = azar.random() < 0.6
            filas.append(
                {"n": i + 1, "esperada": esperada, "pagos": 0 if sin_pago else 1,
                 "primero": None if sin_pago else min(esperada + dt.timedelta(days=2), corte - dt.timedelta(days=1)),
                 "completa": None, "atraso": None}
            )
            continue
        if i == refinanciada:
            filas.append({"n": i + 1, "esperada": esperada, "pagos": 0, "primero": None, "completa": None,
                          "atraso": None, "refinanciada": True})
            continue
        atraso = azar.randint(1, 12) if azar.random() < p * (0.15 + 0.45 * reciente) else 0
        atraso = min(atraso, maximo_dias - 1)
        primero = esperada + dt.timedelta(days=azar.randint(0, atraso) if atraso else 0)
        filas.append(
            {"n": i + 1, "esperada": esperada, "pagos": 1 + (azar.random() < p) + (atraso > 5), "primero": primero,
             "completa": esperada + dt.timedelta(days=atraso), "atraso": atraso}
        )
    return filas


def _validacion(carpeta: Path, azar: random.Random, corte: dt.date, ids: list[str], historiales: dict,
                como_cuota, dias_evento: int, cfg: dict) -> None:
    """Validación fuera de muestra ficticia y sus resúmenes, coherentes entre sí y con el historial."""
    r = reglas.obtener(cfg)
    fraccion = r["alertas"]["porcentaje_alertas"]
    horizonte = r["ventanas"]["prediccion_dias"]
    k = math.ceil(fraccion * len(ids) - 1e-9)
    oof, backtest, sorpresas = [], [], []
    captadas = {"solo_pagos": 0, "pagos_gps": 0}
    moras_total = 0
    for semanas in (5, 4, 3):
        t = corte - dt.timedelta(weeks=semanas)
        filas = []
        for c in ids:
            ventana = [como_cuota(h) for h in historiales[c] if 0 <= (h["esperada"] - t).days < horizonte]
            resultados = [eventos.evento_cuota(f, corte.isoformat(), dias_evento, cfg=cfg) for f in ventana]
            y = int(eventos.evento_contrato([res for res in resultados if res is not None], cfg))
            comun = azar.random()
            filas.append({"cli": c, "corte": t.isoformat(), "y": y,
                          "p_solo_pagos": round(min(0.25 * y + 0.5 * comun + 0.25 * azar.random(), 1), 6),
                          "p_pagos_gps": round(min(0.25 * y + 0.5 * comun + 0.25 * azar.random(), 1), 6)})
        moras = sum(f["y"] for f in filas)
        moras_total += moras
        for sufijo in captadas:
            top = {f["cli"] for f in sorted(filas, key=lambda f: -f[f"p_{sufijo}"])[:k]}
            for f in filas:
                f[f"top20_{sufijo}"] = int(f["cli"] in top)
        for f in filas:
            f["evento_ganado_gps"] = int(f["y"] and f["top20_pagos_gps"] and not f["top20_solo_pagos"])
            f["evento_perdido_gps"] = int(f["y"] and f["top20_solo_pagos"] and not f["top20_pagos_gps"])
        simple = azar.uniform(0.30, 0.38)
        for modelo, sufijo in (("regla_simple", None), ("M1_pagos·logistica", "solo_pagos"), (MODELO, "pagos_gps")):
            recall = simple if sufijo is None else (
                sum(f["y"] * f[f"top20_{sufijo}"] for f in filas) / moras if moras else 0.0
            )
            if sufijo:
                captadas[sufijo] += sum(f["y"] * f[f"top20_{sufijo}"] for f in filas)
            backtest.append({"corte": t.isoformat(), "modelo": modelo, "recall_top20": round(recall, 6),
                             "pr_auc": round(recall * 0.85, 4),
                             "brier": "" if sufijo is None else round(azar.uniform(0.09, 0.14), 4), "moras": moras})
        moras_s = azar.randint(20, 30)
        sorpresas.append({"corte": t.isoformat(), "contratos_al_dia": azar.randint(300, 360), "moras": moras_s,
                          "azar": round(moras_s * 20 / 330, 2), "modelo_principal": azar.randint(3, 6)})
        oof += filas
    _csv(carpeta / "oof_validacion.csv", oof)
    _csv(carpeta / "backtest.csv", backtest)
    _csv(carpeta / "backtest_sorpresas.csv", sorpresas)
    delta = (captadas["pagos_gps"] - captadas["solo_pagos"]) / moras_total if moras_total else 0.0
    _csv(carpeta / "incertidumbre_gps.csv", [  # el intervalo es inventado
        {"": "delta_recall", "valor": round(delta, 4)},
        {"": "IC95_bootstrap_contratos",  # como en la realidad, un aporte pequeño no queda demostrado
         "valor": str([round(min(delta - 0.025, -0.008), 4), round(max(delta + 0.02, 0.012), 4)])},
        {"": "fraccion_bootstrap_positiva", "valor": 0.68}])
    _csv(carpeta / "pruebas_fuga.csv", [
        {"prueba": p, "pasan": 4, "cortes": 4}
        for p in ("pagos: inyectar futuro no cambia las variables", "el corte validado no entra al entrenamiento")])
    estructurales = ("entrega.csv = un contrato por fila", "probabilidades entre 0 y 1",
                     f"alertas oficiales (top {round(100 * fraccion)} %) y preventivas separadas",
                     "bandeja coincide con ranking")
    (carpeta / "auditoria_final.json").write_text(json.dumps({
        "version": "v18.1", "gps_origen": "cache_legacy_no_certificada", "plantilla_verificada": False,
        "pruebas": {**{p: True for p in estructurales}, "entrega con el formato exacto de la plantilla oficial": False},
        "cambio_regla": "dato ficticio", "estado": "CANDIDATA_NO_CERTIFICADA", "horas_excluidas_por_cache": True,
        "modelo": MODELO, "recall_consolidado": captadas["pagos_gps"] / moras_total if moras_total else 0.0,
    }, ensure_ascii=False, indent=1), encoding="utf-8")


def generar(carpeta: Path, cfg: dict, hoy: dt.date | None = None) -> Path:
    """Escribe en `carpeta` todos los archivos del contrato de datos con valores inventados."""
    r = reglas.obtener(cfg)
    al, ev, vent = r["alertas"], r["evento_nuevo_atraso"], r["ventanas"]
    n_contratos = al["contratos_esperados"]
    n_alertas = math.ceil(al["porcentaje_alertas"] * n_contratos - 1e-9)
    n_sorpresas = min(al["sorpresas_demo"], max(0, n_contratos - n_alertas))
    n_semanas = vent["historial_semanas_visibles"]
    base, factor = ev["transformacion_contrato"]
    horizonte = vent["prediccion_dias"]
    n_cuotas = max(1, math.ceil(horizonte / 7))
    dias_evento = ev["umbral_dias_atraso"]
    cuotas_seguidas = r["atraso"]["cuotas_seguidas_deterioro"]
    cortes = r["niveles_riesgo"]
    pct_etiqueta = round(100 * al["porcentaje_alertas"])

    azar = random.Random(cfg["datos"]["semilla_demo"])
    corte = lunes_de(hoy or dt.date.today())
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / ".ficticio").write_text("Datos generados por app.demo. No son reales.\n", encoding="utf-8")

    ids = [f"CLI{i:04d}" for i in range(1, n_contratos + 1)]
    unidades = {c: f"API{i:04d}" for i, c in enumerate(ids, start=1)}
    cuotas = {}  # probabilidad de cada una de las cuotas semanales de la ventana, sin ajuste
    for c in ids:
        p_base = azar.betavariate(0.6, 2.6)
        cuotas[c] = [round(min(p_base * azar.uniform(0.85, 1.15), 0.985), 6) for _ in range(n_cuotas)]
    for c in azar.sample(ids, min(3, len(ids))):
        cuotas[c] = [round(azar.uniform(0.96, 0.995), 6) for _ in range(n_cuotas)]  # para probar el tope visual
    prob = {c: round(base + factor * (1 - math.prod(1 - p for p in cuotas[c])), 6) for c in ids}
    ranking = sorted(ids, key=lambda c: (-prob[c], c))
    alertas, fuera = ranking[:n_alertas], ranking[n_alertas:]
    n_al_dia = 22 if n_alertas == 99 else round(n_alertas * 22 / 99)
    grupo_muestra = alertas[min(5, len(alertas)):]
    al_dia = set(azar.sample(grupo_muestra, min(n_al_dia, len(grupo_muestra))))
    atrasados = [c for c in alertas if c not in al_dia]
    sorpresas = fuera[:n_sorpresas]
    max_dia = min(6, max(1, horizonte - 7 * (n_cuotas - 1)))
    proxima = {c: corte + dt.timedelta(days=azar.randint(1, max_dia)) for c in ids}
    historiales = {c: _historial(azar, prob[c], c in atrasados, corte, n_semanas) for c in ids}
    como_cuota = lambda h: {
        "n_cuota": h["n"], "fecha_esperada": h["esperada"].isoformat(), "dias_atraso": h["atraso"],
        "fecha_primer_pago": h["primero"].isoformat() if h["primero"] else None,
        "fecha_completada": h["completa"].isoformat() if h["completa"] else None,
        "refinanciada": h.get("refinanciada", False)}

    _csv(carpeta / "entrega.csv",
         [{"codigo_cliente": c, "fecha_corte": corte.isoformat(), "probabilidad": f"{prob[c]:.6f}"} for c in ids])

    bandeja = []
    for c in alertas:
        p, atrasado = prob[c], c not in al_dia
        motivos = azar.sample(MOTIVOS_ATRASADO if atrasado else MOTIVOS_AL_DIA, 3)
        if atrasado:
            pasos = [("pagar 1 cuota vencida", p * 0.86), ("ponerse al día", p * 0.70),
                     ("ponerse al día y adelantar la próxima cuota", p * 0.52)]
            meta = pasos[1]
        else:
            pasos = [("pagar a tiempo la próxima cuota", p * 0.78), ("pagar a tiempo las 2 próximas cuotas", p * 0.60)]
            meta = pasos[0]
        proximo = round(cuotas[c][0], 3)
        pasos = [(t, proximo * r_p / p) for t, r_p in pasos]  # el escenario parte del riesgo de la próxima cuota
        meta = (meta[0], next(r_p for t, r_p in pasos if t == meta[0]))
        caida = eventos.situacion(
            [como_cuota(h) for h in historiales[c]], corte.isoformat(), dias_evento, cfg=cfg
        )["racha"] >= cuotas_seguidas
        bandeja.append({
            "id_contrato": c, "riesgo_contrato": round(p, 3), "nivel": nivel(p, cortes),
            "tipo_alerta": f"Oficial · top {pct_etiqueta} %",
            "grupo": "Ya atrasado" if atrasado else "Al día", "proxima_cuota": proxima[c].isoformat(),
            "riesgo_proxima": proximo,
            "motivo_principal": motivos[0], "otros_motivos": " · ".join(motivos[1:]),
            "meta_de_rescate": meta[0], "riesgo_con_meta": round(meta[1], 4),
            "ruta_de_rescate": " → ".join(f"{t}: {min(round(100 * r_p), 99)}%" for t, r_p in pasos),
            "accion": azar.choice(ACCIONES_ATRASADO if atrasado else ACCIONES_AL_DIA),
            "caida_sostenida": "Sí" if caida else "No",
        })
    _csv(carpeta / "bandeja_cobranzas.csv", bandeja)

    filas = []
    for c in sorted(sorpresas, key=lambda c: -prob[c]):
        senales = azar.sample(MOTIVOS_AL_DIA, 3)
        filas.append({"id_contrato": c, "tipo_alerta": f"Preventiva · al día, fuera del top {pct_etiqueta} %",
                      "riesgo_contrato": round(prob[c], 3), "nivel": nivel(prob[c], cortes),
                      "proxima_cuota": proxima[c].isoformat(), "senal_principal": senales[0],
                      "otras_senales": " · ".join(senales[1:]), "accion": azar.choice(ACCIONES_AL_DIA)})
    _csv(carpeta / "sorpresas.csv", filas)

    _csv(carpeta / "prediccion_por_cuota.csv", [
        {"cli": c, "n_cuota": n_semanas + 1 + k, "vence": (proxima[c] + dt.timedelta(weeks=k)).isoformat(),
         "p": cuotas[c][k]}
        for c in ids for k in range(n_cuotas)
    ])
    _validacion(carpeta, azar, corte, ids, historiales, como_cuota, dias_evento, cfg)

    calibracion = []
    for etiqueta in NIVELES:
        grupo = [prob[c] for c in ids if nivel(prob[c], cortes) == etiqueta]
        media = sum(grupo) / len(grupo) if grupo else None
        calibracion.append({
            "nivel": etiqueta, "contratos": len(grupo),
            "riesgo_predicho": round(media, 4) if media is not None else "",
            "mora_real": round(min(media * azar.uniform(0.88, 1.08), 0.99), 4) if media is not None else "",
        })
    _csv(carpeta / "calibracion.csv", calibracion)
    _csv(carpeta / "equidad.csv", [  # valores inventados
        {"grupo": g, "n": n, "mora_real": m, "alertados": a, "recall": r, "precision": p}
        for g, n, m, a, r, p in (("antiguos (>60)", 210, 0.17, 0.19, 0.74, 0.69),
                                 ("medios (31–60)", 180, 0.21, 0.23, 0.71, 0.66),
                                 ("nuevos (≤30 cuotas)", 102, 0.26, 0.14, 0.43, 0.81))])
    _csv(carpeta / "equidad_noche.csv", [
        {"pct_noche_ult": g, "mora_real": m, "alertados": a, "riesgo_medio": r}
        for g, m, a, r in (("poca noche", 0.19, 0.18, 0.20), ("media", 0.21, 0.20, 0.22),
                           ("mucha noche", 0.20, 0.21, 0.21))])

    variables = ["dias_atraso_ultima_cuota", "cuotas_vencidas", "tendencia_de_atraso", "pagos_por_cuota",
                 "km_semana_vs_promedio", "horas_trabajadas", "dias_sin_trabajar", "antiguedad_contrato"]
    _csv(carpeta / "importancia.csv",
         [{"": v, "importancia": round(0.28 * 0.74 ** i, 4)} for i, v in enumerate(variables)])

    libro = Workbook(write_only=True)
    hoja = libro.create_sheet("Cuotas y pagos")
    hoja.append(["Código de cliente", "Código de unidad (API)", "N° de cuota", "Fecha esperada de pago",
                 "N° de pagos", "Fecha del primer pago", "Fecha en que se completó", "Días hasta el primer pago",
                 "Días de atraso (hasta completar)", "Comentario"])
    sin_pagos = f"Sin pagos al {corte.day} {MESES[corte.month - 1]}"
    semanas_gps = []
    for c in ids:
        sin_senal = {n_semanas - 1, n_semanas - 2} if n_semanas >= 2 and ids.index(c) % 17 == 3 else set()
        for h in historiales[c]:
            hoja.append([
                c, unidades[c], h["n"], _fecha_pe(h["esperada"]), h["pagos"],
                _fecha_pe(h["primero"]) if h["primero"] else sin_pagos,
                _fecha_pe(h["completa"]) if h["completa"] else (sin_pagos if not h["primero"] else None),
                (h["primero"] - h["esperada"]).days if h["primero"] else None, h["atraso"],
                "Refinanciada" if h.get("refinanciada") else None,
            ])
        km_base, horas_base = azar.uniform(700, 1100), azar.uniform(50, 70)
        for i in range(n_semanas):
            factor_gps = 1 - (prob[c] * 0.5 * max(0, i - 5) / 3) + azar.uniform(-0.08, 0.08)
            visto = i not in sin_senal
            semanas_gps.append({"unidad": unidades[c], "semana": (corte - dt.timedelta(weeks=n_semanas - i)).isoformat(),
                                "km": round(km_base * factor_gps) if visto else "",
                                "horas": round(horas_base * factor_gps, 1) if visto else "",
                                "puntos": 1000 if visto else 0})
    libro.save(carpeta / "demo_cuotas_pagos.xlsx")
    _csv(carpeta / "gps_semanal_resumen.csv", semanas_gps)
    return carpeta


def sembrar_gestiones(conexion, corte: str, hoy: dt.date | None = None, cuantas: int = 36) -> None:
    """Gestiones de EJEMPLO (marcadas como tales) para que la demo muestre el ciclo completo."""
    azar = random.Random(7)
    inicio = dt.date.fromisoformat(corte)
    hoy = max(hoy or dt.date.today(), inicio)
    conexion.execute("DELETE FROM gestiones WHERE es_ejemplo = 1")
    ids = [f[0] for f in conexion.execute("SELECT id_contrato FROM alertas ORDER BY riesgo DESC, id_contrato")]

    def insertar(c, dia, resultado, promesa=None, monto=None):
        momento = f"{min(dia, hoy).isoformat()}T{azar.randint(9, 18):02d}:{azar.randint(0, 59):02d}:00"
        conexion.execute(
            "INSERT INTO gestiones (id_contrato, fecha_corte, creado, canal, resultado, promesa_fecha, monto, "
            "es_ejemplo) VALUES (?,?,?,?,?,?,?,1)",
            (c, corte, momento, azar.choice(["llamada", "llamada", "whatsapp", "visita"]), resultado,
             promesa.isoformat() if promesa else None, monto))

    for i, c in enumerate(azar.sample(ids, min(cuantas, len(ids)))):
        if i % 4 == 0:      # promesa cumplida
            insertar(c, inicio, "promesa", inicio + dt.timedelta(days=2), 150.0)
            insertar(c, inicio + dt.timedelta(days=1), "pago", monto=150.0)
            if i % 8 == 0:  # la mitad queda confirmada por supervisión (ficticio)
                conexion.execute(
                    "UPDATE gestiones SET confirmado = 1, monto_confirmado = monto, "
                    "confirmado_por = 'Supervisión (demo)' WHERE id = last_insert_rowid()")
        elif i % 4 == 1:    # promesa que vence pronto o ya venció, según el día
            insertar(c, inicio, "promesa", inicio + dt.timedelta(days=azar.choice([1, 2, 9])), 150.0)
        else:
            insertar(c, inicio + dt.timedelta(days=azar.randint(0, 3)),
                     azar.choice(["contactado", "no_contesta", "reprogramar"]))
