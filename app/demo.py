"""Datos FICTICIOS con el mismo esquema que los reales. Ningún valor viene de Millennium."""
from __future__ import annotations

import csv
import datetime as dt
import random
from pathlib import Path

from openpyxl import Workbook

from app.dominio import NIVELES, nivel

N_CONTRATOS, N_ALERTAS, N_SORPRESAS, N_SEMANAS = 492, 99, 20, 9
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


def _historial(azar: random.Random, p: float, atrasado: bool, corte: dt.date) -> list[dict]:
    """Nueve cuotas semanales anteriores al corte, coherentes con la situación del contrato."""
    filas = []
    pendientes = azar.choice([1, 2]) if atrasado else 0
    for i in range(N_SEMANAS):
        esperada = corte - dt.timedelta(weeks=N_SEMANAS - i)
        reciente = i / N_SEMANAS
        maximo_dias = (corte - esperada).days
        if i >= N_SEMANAS - pendientes:
            sin_pago = azar.random() < 0.6
            filas.append(
                {"n": i + 1, "esperada": esperada, "pagos": 0 if sin_pago else 1,
                 "primero": None if sin_pago else min(esperada + dt.timedelta(days=2), corte - dt.timedelta(days=1)),
                 "completa": None, "atraso": None}
            )
            continue
        atraso = azar.randint(1, 12) if azar.random() < p * (0.4 + 0.6 * reciente) else 0
        atraso = min(atraso, maximo_dias - 1)
        primero = esperada + dt.timedelta(days=azar.randint(0, atraso) if atraso else 0)
        filas.append(
            {"n": i + 1, "esperada": esperada, "pagos": 1 + (azar.random() < p) + (atraso > 5), "primero": primero,
             "completa": esperada + dt.timedelta(days=atraso), "atraso": atraso}
        )
    return filas


def generar(carpeta: Path, cfg: dict, hoy: dt.date | None = None) -> Path:
    """Escribe en `carpeta` todos los archivos del contrato de datos con valores inventados."""
    azar = random.Random(cfg["datos"]["semilla_demo"])
    corte = lunes_de(hoy or dt.date.today())
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / ".ficticio").write_text("Datos generados por app.demo. No son reales.\n", encoding="utf-8")

    ids = [f"CLI{i:04d}" for i in range(1, N_CONTRATOS + 1)]
    unidades = {c: f"API{i:04d}" for i, c in enumerate(ids, start=1)}
    prob = {c: round(min(azar.betavariate(0.9, 2.2), 0.985), 4) for c in ids}
    for c in azar.sample(ids, 3):
        prob[c] = round(azar.uniform(0.96, 0.995), 4)  # casos extremos para probar el tope visual
    alertas = sorted(ids, key=lambda c: (-prob[c], c))[:N_ALERTAS]
    al_dia = set(azar.sample(alertas[5:], 32))
    atrasados = [c for c in alertas if c not in al_dia]
    fuera = [c for c in ids if c not in alertas and prob[c] >= 0.30]
    sorpresas = azar.sample(sorted(al_dia), 12) + azar.sample(fuera, N_SORPRESAS - 12)
    proxima = {c: corte + dt.timedelta(days=azar.randint(1, 6)) for c in ids}

    _csv(carpeta / "entrega.csv",
         [{"codigo_cliente": c, "fecha_corte": corte.isoformat(), "probabilidad": prob[c]} for c in ids])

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
        bandeja.append({
            "id_contrato": c, "riesgo_contrato": p, "nivel": nivel(p, cfg["niveles"]),
            "grupo": "Ya atrasado" if atrasado else "Al día (sorpresa)", "proxima_cuota": proxima[c].isoformat(),
            "riesgo_proxima": round(min(p * azar.uniform(0.85, 1.05), 0.99), 4),
            "motivo_principal": motivos[0], "otros_motivos": " · ".join(motivos[1:]),
            "meta_de_rescate": meta[0], "riesgo_con_meta": round(meta[1], 4),
            "ruta_de_rescate": " → ".join(f"{t}: {min(round(100 * r), 99)}%" for t, r in pasos),
            "accion": azar.choice(ACCIONES_ATRASADO if atrasado else ACCIONES_AL_DIA),
            "caida_sostenida": "Sí" if len(bandeja) % 9 == 4 else "No",
        })
    _csv(carpeta / "bandeja_cobranzas.csv", bandeja)

    filas = []
    for c in sorted(sorpresas, key=lambda c: -prob[c]):
        senales = azar.sample(MOTIVOS_AL_DIA, 3)
        filas.append({"id_contrato": c, "riesgo_contrato": prob[c], "nivel": nivel(prob[c], cfg["niveles"]),
                      "proxima_cuota": proxima[c].isoformat(), "senal_principal": senales[0],
                      "otras_senales": " · ".join(senales[1:]), "accion": azar.choice(ACCIONES_AL_DIA)})
    _csv(carpeta / "sorpresas.csv", filas)

    _csv(carpeta / "prediccion_por_cuota.csv", [
        {"cli": c, "n_cuota": N_SEMANAS + 1 + k, "vence": (proxima[c] + dt.timedelta(weeks=k)).isoformat(),
         "p": round(min(prob[c] * azar.uniform(0.8, 1.1), 0.99), 4)}
        for c in ids for k in range(2)
    ])

    backtest, bt_sorpresas = [], []
    for i in range(6, 0, -1):
        fecha = (corte - dt.timedelta(weeks=i + 1)).isoformat()
        moras = azar.randint(62, 82)
        base = azar.uniform(-0.04, 0.04)
        for modelo, recall in (("Regla simple", 0.40), ("Solo pagos", 0.52), ("Pagos + GPS", 0.58)):
            r = round(recall + base + azar.uniform(-0.025, 0.025), 4)
            backtest.append({"corte": fecha, "modelo": modelo, "recall_top20": r,
                             "pr_auc": round(r * 0.9, 4), "brier": round(azar.uniform(0.09, 0.14), 4), "moras": moras})
        moras_s = azar.randint(20, 30)
        pagos = round(moras_s * azar.uniform(0.30, 0.42))
        gps = round(moras_s * azar.uniform(0.34, 0.50))
        bt_sorpresas.append({"corte": fecha, "contratos_al_dia": azar.randint(400, 430), "moras": moras_s,
                             "azar": round(moras_s * 0.2, 1), "modelo_principal": gps,
                             "Solo pagos": pagos, "Pagos + GPS": gps})
    _csv(carpeta / "backtest.csv", backtest)
    _csv(carpeta / "backtest_sorpresas.csv", bt_sorpresas)

    calibracion = []
    for etiqueta in NIVELES:
        grupo = [prob[c] for c in ids if nivel(prob[c], cfg["niveles"]) == etiqueta]
        media = sum(grupo) / len(grupo)
        calibracion.append({"nivel": etiqueta, "contratos": len(grupo), "riesgo_predicho": round(media, 4),
                            "mora_real": round(min(media * azar.uniform(0.88, 1.08), 0.99), 4)})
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
        atrasado = c in atrasados
        for h in _historial(azar, prob[c], atrasado, corte):
            hoja.append([
                c, unidades[c], h["n"], _fecha_pe(h["esperada"]), h["pagos"],
                _fecha_pe(h["primero"]) if h["primero"] else sin_pagos,
                _fecha_pe(h["completa"]) if h["completa"] else (sin_pagos if not h["primero"] else None),
                (h["primero"] - h["esperada"]).days if h["primero"] else None, h["atraso"], None,
            ])
        km_base, horas_base = azar.uniform(700, 1100), azar.uniform(50, 70)
        for i in range(N_SEMANAS):
            factor = 1 - (prob[c] * 0.5 * max(0, i - 5) / 3) + azar.uniform(-0.08, 0.08)
            semanas_gps.append({"unidad": unidades[c], "semana": (corte - dt.timedelta(weeks=N_SEMANAS - i)).isoformat(),
                                "km": round(km_base * factor), "horas": round(horas_base * factor, 1)})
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
        elif i % 4 == 1:    # promesa que vence pronto o ya venció, según el día
            insertar(c, inicio, "promesa", inicio + dt.timedelta(days=azar.choice([1, 2, 9])), 150.0)
        else:
            insertar(c, inicio + dt.timedelta(days=azar.randint(0, 3)),
                     azar.choice(["contactado", "no_contesta", "reprogramar"]))
