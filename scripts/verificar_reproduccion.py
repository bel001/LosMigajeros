"""SOLO EN LOCAL, con los datos reales:  python scripts/verificar_reproduccion.py

Corre el paquete del modelo sobre datos_locales/ y lo compara con la entrega v18.1 generada en Kaggle: la diferencia
máxima por contrato debe ser menor que 1e-9 y las alertas (parte alta del ranking) las mismas. Si no coincide,
termina con error: no se ajusta nada para forzar la igualdad.

Imprime solo conteos y diferencias, nunca códigos ni datos de clientes.
"""
from __future__ import annotations

import argparse
import sys
import warnings
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import pandas as pd  # noqa: E402

from app import cargar_config, carpeta_local, reglas  # noqa: E402
from app.esquema import ErrorDeDatos  # noqa: E402
from modelo import predecir  # noqa: E402

TOLERANCIA = 1e-9
COMPLEMENTARIOS = ("prediccion_por_cuota", "bandeja_cobranzas", "sorpresas", "importancia", "calibracion",
                   "equidad", "equidad_noche", "oof_validacion", "pruebas_fuga", "incertidumbre_gps",
                   "backtest", "backtest_sorpresas", "ajuste_probabilidades")


def comparar_entregas(referencia: Path, nueva: Path, alertas: int) -> dict:
    leer = lambda r: pd.read_csv(r, dtype={"codigo_cliente": str}).set_index("codigo_cliente").probabilidad
    a, b = leer(referencia), leer(nueva)
    mismos = set(a.index) == set(b.index) and a.index.is_unique and b.index.is_unique
    maxima = float((a - b.reindex(a.index)).abs().max()) if mismos else float("inf")
    top = lambda s: set(s.nlargest(alertas).index)
    return {"filas_referencia": len(a), "filas_nuevas": len(b), "mismos_codigos": mismos, "diferencia_maxima": maxima,
            "mismo_top": mismos and top(a) == top(b), "alertas": alertas,
            "coincide": mismos and maxima < TOLERANCIA and top(a) == top(b)}


def _comparar_tablas(referencia: Path, nueva: Path) -> list[str]:
    """Informativo: qué otros archivos difieren y en cuánto (sin mostrar valores de clientes)."""
    avisos = []
    for nombre in COMPLEMENTARIOS:
        ra, rb = referencia / f"{nombre}.csv", nueva / f"{nombre}.csv"
        if not ra.is_file() or not rb.is_file():
            avisos.append(f"{nombre}: falta en {'la referencia' if not ra.is_file() else 'la corrida nueva'}")
            continue
        a, b = pd.read_csv(ra), pd.read_csv(rb)
        if nombre == "backtest":
            claves = ["corte", "modelo"]
            comunes = a.merge(b[claves], on=claves)
            if len(comunes) < len(a):
                avisos.append(f"backtest: {len(a) - len(comunes)} filas solo en la referencia (algoritmos no instalados)")
            a = comunes.sort_values(claves).reset_index(drop=True)
            b = b.sort_values(claves).reset_index(drop=True)
        if a.shape != b.shape or list(a.columns) != list(b.columns):
            avisos.append(f"{nombre}: forma distinta {a.shape} frente a {b.shape}")
            continue
        numericas = a.select_dtypes("number").columns
        maxima = float((a[numericas] - b[numericas]).abs().max().max()) if len(numericas) else 0.0
        texto = sum(not a[c].astype(str).equals(b[c].astype(str)) for c in a.columns if c not in numericas)
        if maxima >= TOLERANCIA or texto:
            donde = ""
            if nombre == "backtest":
                peores = (a[numericas] - b[numericas]).abs().max(axis=1) >= TOLERANCIA
                donde = f" (modelos: {', '.join(sorted(set(a.modelo[peores])))})"
            avisos.append(f"{nombre}: diferencia numérica máxima {maxima:.2g}, columnas de texto distintas {texto}{donde}")
    return avisos


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--referencia", type=Path, help="carpeta con las salidas v18.1 de Kaggle")
    args = parser.parse_args(argumentos)
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    warnings.filterwarnings("ignore")
    cfg = cargar_config()
    preset = RAIZ / "reglas" / "reto-original.yaml"
    if preset.is_file():
        cfg = reglas.con_preset(cfg, preset)
    local = carpeta_local(cfg)
    referencia = args.referencia or local / "kaggle_v18_1" / "pulse_v18_1"
    try:
        entradas = predecir.entradas_locales(cfg)
    except ErrorDeDatos as error:
        print(f"No se puede verificar. {error}", file=sys.stderr)
        return 2
    faltan = [n for n, r in {**entradas, "entrega de Kaggle": referencia / "entrega.csv"}.items()
              if r is None or not Path(r).is_file()]
    if faltan:
        print(f"No se puede verificar: faltan en datos_locales/: {', '.join(faltan)}.", file=sys.stderr)
        return 2
    salida = local / "salidas" / "_reproduccion"
    resumen = predecir.ejecutar(cfg, salida=salida, avisar=print, **entradas)
    r = comparar_entregas(referencia / "entrega.csv", salida / "entrega.csv", resumen["alertas"])
    print(f"\nFilas: Kaggle {r['filas_referencia']} · paquete {r['filas_nuevas']} · mismos códigos: {r['mismos_codigos']}")
    print(f"Diferencia máxima de probabilidad: {r['diferencia_maxima']:.3g} (se exige < {TOLERANCIA:g})")
    print(f"Mismas {r['alertas']} alertas del ranking: {r['mismo_top']}")
    print(f"Tiempo de la corrida: {resumen['segundos']} s")
    for aviso in [*resumen["avisos"], *_comparar_tablas(referencia, salida)]:
        print(f"  nota: {aviso}")
    if not r["coincide"]:
        print("\nNO COINCIDE con Kaggle v18.1. No uses esta entrega sin revisar la causa.", file=sys.stderr)
        return 1
    print("\nCOINCIDE con la entrega v18.1 de Kaggle.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
