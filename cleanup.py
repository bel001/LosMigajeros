"""Borra los datos del reto al cierre (Ley 29733).

    python cleanup.py --simular   # solo muestra qué borraría
    python cleanup.py             # pide confirmación
    python cleanup.py --si        # borra sin preguntar

Elimina datos_locales/ completo y cachés. Solo borra DENTRO del proyecto; es un borrado normal.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from app import RAIZ, cargar_config, carpeta_local

CARPETAS = ["datos_locales", "data", "datos", "outputs", "salidas", "modelos", "models", ".pytest_cache"]
PATRONES = ["*.csv", "*.tsv", "*.xlsx", "*.xls", "*.parquet", "*.db", "*.db-journal", "*.db-wal", "*.db-shm",
            "*.sqlite", "*.sqlite3", "*.joblib", "*.pkl", "*.zip", "*.log"]
INTOCABLES = {".venv", "venv", ".git"}


def objetivos(raiz: Path, local: Path) -> tuple[list[Path], list[Path]]:
    """(cosas a borrar dentro del proyecto, rutas de datos fuera del proyecto para revisar a mano)."""
    raiz = raiz.resolve()
    dentro = lambda c: raiz in c.parents
    candidatas = [raiz / c for c in CARPETAS] + [local.resolve()]
    candidatas += list(raiz.rglob("__pycache__"))
    for patron in PATRONES:
        candidatas += list(raiz.rglob(patron))
    externas = [c for c in [local.resolve()] if c.exists() and not dentro(c)]
    finales: list[Path] = []
    for c in sorted({c.resolve() for c in candidatas if c.exists()}, key=lambda p: len(p.parts)):
        if not dentro(c) or INTOCABLES & set(c.relative_to(raiz).parts):
            continue
        if not any(padre in c.parents for padre in finales):
            finales.append(c)
    return finales, externas


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--si", action="store_true", help="no pedir confirmación")
    parser.add_argument("--simular", action="store_true", help="solo listar")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    borrar, externas = objetivos(RAIZ, carpeta_local(cargar_config()))
    if not borrar:
        print("No hay nada que borrar dentro del proyecto.")
    else:
        print("Se borrará de forma permanente:")
        for c in borrar:
            print("  -", c.relative_to(RAIZ.resolve()))
        if not args.simular:
            if not args.si and input("Escribe BORRAR para confirmar: ").strip() != "BORRAR":
                print("Cancelado.")
                return
            for c in borrar:
                shutil.rmtree(c) if c.is_dir() else c.unlink(missing_ok=True)
            print(f"Eliminados {len(borrar)} elementos.")
    if externas:
        print("\nATENCIÓN: estas rutas están FUERA del proyecto y NO se tocan; bórralas a mano:")
        for c in externas:
            print("  -", c)
    print("Revisa además: la carpeta descargada de Kaggle y el Excel original (Descargas), la papelera, "
          "correos, chats y el portapapeles.")


if __name__ == "__main__":
    main()
