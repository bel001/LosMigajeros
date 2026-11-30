"""Datos FICTICIOS con la misma estructura que los reales, para probar y demostrar el modelo:

    python -m modelo.sintetico --carpeta datos_locales/sintetico

Escribe el Excel de cuotas y pagos, el GPS semanal y una plantilla de predicciones. Ningún valor viene de Millennium.
Los códigos tienen 4 dígitos.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import random
import sys
from pathlib import Path

from openpyxl import Workbook

from app import cargar_config, carpeta_local, reglas
from modelo.pulse.datos import HOJA, leer_excel as leer_cuotas  # noqa: F401 (leer_cuotas se usa en las pruebas)

ENCABEZADOS_EXCEL = ["Código de cliente", "Código de unidad (API)", "N° de cuota", "Fecha esperada de pago",
                     "N° de pagos", "Fecha del primer pago", "Fecha en que se completó", "Días hasta el primer pago",
                     "Días de atraso (hasta completar)", "Comentario"]
COLUMNAS_GPS = ["semana", "puntos", "dias_senal", "odo_ini", "odo_fin", "senal", "bat_min", "dias_activos", "horas",
                "n_mov", "n_exceso", "n_noche", "pct_exceso", "pct_noche", "km", "n_desconexion", "n_offline",
                "n_brusco", "n_parado_largo", "unidad"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "set", "oct", "nov", "dic"]
SEMANAS_HISTORIA, SEMANAS_FUTURAS = 9, 4


def _cuotas(azar: random.Random, riesgo: float, inicio: dt.date, corte: dt.date, antiguedad: int) -> list[dict]:
    """Cuotas semanales de un contrato: pagadas, atrasadas, en partes, refinanciadas y futuras."""
    dia = azar.randrange(7)
    filas = []
    for i in range(SEMANAS_HISTORIA + SEMANAS_FUTURAS + 1):
        vence = inicio + dt.timedelta(weeks=i, days=dia)
        if vence > corte + dt.timedelta(weeks=SEMANAS_FUTURAS):
            break
        fila = {"n": antiguedad + i, "vence": vence, "pagos": 0, "primero": None, "completa": None, "coment": None}
        filas.append(fila)
        propio = min(max(riesgo * (1 + 0.5 * i / SEMANAS_HISTORIA) + azar.uniform(-0.08, 0.08), 0.01), 0.97)
        evento = azar.random() < propio
        demora = azar.randint(7, 20) if evento else azar.choice([-2, -1, 0, 0, 0, 0, 1, 2, 3, 4 + (riesgo > 0.4) * 2])
        completa = vence + dt.timedelta(days=demora)
        en_partes = azar.random() < 0.1 + 0.5 * riesgo
        if completa <= corte:
            primero = vence + dt.timedelta(days=azar.randint(0, demora)) if en_partes and demora > 0 else completa
            pagos = azar.randint(2, 3) if primero != completa else 1
            fila.update(pagos=pagos, primero=primero, completa=completa)
            if pagos > 1 and demora >= 7:
                fila["coment"] = "Fraccionada (acuerdo de pago), completada"
        elif en_partes and vence < corte:
            fila.update(pagos=1, primero=vence + dt.timedelta(days=azar.randint(0, (corte - vence).days)))
    # Refinanciadas: sin pago y con la siguiente pagada (como las define el Excel real).
    for actual, siguiente in zip(filas[:-1], filas[1:]):
        if siguiente["primero"] and azar.random() < 0.04:
            actual.update(pagos=0, primero=None, completa=None, coment="Refinanciada")
    return filas


def _gps(azar: random.Random, unidad: str, riesgo: float, inicio: dt.date, corte: dt.date) -> list[dict]:
    filas, odometro = [], azar.uniform(2000, 9000)
    base = azar.uniform(700, 1100)
    semanas = [inicio + dt.timedelta(weeks=i) for i in range(SEMANAS_HISTORIA + 1)]
    semanas = [s for s in semanas if s + dt.timedelta(days=6) <= corte]
    for i, semana in enumerate(semanas):
        fila = dict.fromkeys(COLUMNAS_GPS, "")
        fila.update(unidad=unidad, semana=semana.isoformat())
        factor = max(1 - riesgo * 0.7 * i / max(len(semanas) - 1, 1) + azar.uniform(-0.12, 0.12), 0.02)
        km = round(base * factor, 1)
        if azar.random() < 0.05:        # semana sin señal: desconocida, no 0 km
            odometro += km
            fila["puntos"] = 0
        else:
            horas = round(km / azar.uniform(18, 26), 2)
            movimiento = int(horas * 120)
            nocturnos, excesos = int(movimiento * azar.uniform(0, 0.4)), int(movimiento * azar.uniform(0, 0.03))
            fila.update(puntos=azar.randint(3000, 12000), dias_senal=azar.randint(5, 7), odo_ini=round(odometro, 1),
                        odo_fin=round(odometro + km, 1), senal=round(azar.uniform(60, 100), 1),
                        bat_min=round(azar.uniform(11.5, 14.2), 2), dias_activos=max(1, round(7 * min(factor, 1))),
                        horas=horas, n_mov=movimiento, n_exceso=excesos, n_noche=nocturnos,
                        pct_exceso=round(excesos / max(movimiento, 1), 4),
                        pct_noche=round(nocturnos / max(movimiento, 1), 4), km=km,
                        n_desconexion=int(azar.random() < 0.05), n_offline=azar.randint(0, 3),
                        n_brusco=azar.randint(0, 8), n_parado_largo=azar.randint(0, 5))
            odometro += km
        filas.append(fila)
    return filas


def generar(carpeta: Path, cfg: dict, contratos: int = 120, semilla: int = 7) -> dict[str, Path]:
    """Devuelve las rutas del Excel, el GPS semanal y la plantilla generados en `carpeta`."""
    azar = random.Random(semilla)
    corte = dt.date.fromisoformat(cfg["reglas"]["fecha_corte"])
    primera = corte - dt.timedelta(weeks=SEMANAS_HISTORIA - 1, days=6)
    inicio = primera - dt.timedelta(days=primera.weekday())
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / ".ficticio").write_text("Datos generados por modelo.sintetico. No son reales.\n", encoding="utf-8")
    sin_pagos = f"Sin pagos al {corte.day} {MESES[corte.month - 1]}"

    libro = Workbook(write_only=True)
    hoja = libro.create_sheet(HOJA)
    hoja.append(ENCABEZADOS_EXCEL)
    semanas_gps, codigos = [], []
    limite = corte + dt.timedelta(days=cfg["reglas"]["horizonte_dias"])
    registro = lambda codigo, unidad, q: {"codigo_cliente": codigo, "unidad": unidad, "n_cuota": q["n"],
                                          "vence": q["vence"].isoformat(), "comentario": q["coment"]}
    for i in range(1, contratos + 1):
        codigo, unidad = f"CLI{i:04d}", f"API{i:04d}"
        riesgo = azar.betavariate(1.1, 3.5)
        cuotas = _cuotas(azar, riesgo, inicio, corte, azar.randint(1, 90))
        if reglas.elegibles([registro(codigo, unidad, q) for q in cuotas if corte < q["vence"] <= limite],
                            [registro(codigo, unidad, q) for q in cuotas if q["vence"] <= corte], cfg):
            codigos.append(codigo)
        for q in cuotas:
            vacio = sin_pagos if q["primero"] is None else None
            hoja.append([codigo, unidad, q["n"], q["vence"], q["pagos"], q["primero"] or sin_pagos,
                         q["completa"] or vacio,
                         (q["primero"] - q["vence"]).days if q["primero"] else None,
                         (q["completa"] - q["vence"]).days if q["completa"] else None, q["coment"]])
        semanas_gps += _gps(azar, unidad, riesgo, inicio, corte)

    rutas = {"excel": carpeta / "ficticio_cuotas_pagos.xlsx", "gps": carpeta / "gps_semanal_ficticio.csv",
             "plantilla": carpeta / "plantilla_predicciones.csv"}
    libro.save(rutas["excel"])
    with open(rutas["gps"], "w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=COLUMNAS_GPS, lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(semanas_gps)
    orden = codigos[:]
    azar.shuffle(orden)      # la plantilla trae su propio orden: la entrega debe respetarlo
    texto = "codigo_cliente,fecha_corte,probabilidad\n" + "".join(f"{c},{corte.isoformat()},\n" for c in orden)
    rutas["plantilla"].write_bytes(texto.encode("utf-8-sig"))
    return rutas


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--carpeta", type=Path, help="destino (por defecto datos_locales/sintetico)")
    parser.add_argument("--contratos", type=int, default=120)
    parser.add_argument("--semilla", type=int, default=7)
    parser.add_argument("--regla", type=Path, help="preset de reglas/ (afecta a la plantilla)")
    args = parser.parse_args(argumentos)
    cfg = cargar_config()
    if args.regla:
        cfg = reglas.con_preset(cfg, args.regla)
    rutas = generar(args.carpeta or carpeta_local(cfg) / "sintetico", cfg, args.contratos, args.semilla)
    print("DATOS FICTICIOS generados:")
    for nombre, ruta in rutas.items():
        print(f"  {nombre}: {ruta}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
