"""Borra copias de datos, base de datos, modelos y salidas al cierre.

    python cleanup.py --simular   # solo muestra qué borraría
    python cleanup.py             # pide confirmación
    python cleanup.py --si        # borra sin preguntar

Solo borra DENTRO de la carpeta del proyecto. Es un borrado normal (no es borrado seguro de disco).
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from pipeline import RAIZ, cargar_config, ruta

CARPETAS = ["data", "datos", "outputs", "salidas", "modelos", "models", ".pytest_cache"]
PATRONES = ["*.csv", "*.tsv", "*.xlsx", "*.xls", "*.parquet", "*.feather", "*.db", "*.db-journal",
            "*.db-wal", "*.db-shm", "*.sqlite", "*.sqlite3", "*.joblib", "*.pkl", "*.pickle", "*.zip", "*.log"]
INTOCABLES = {".venv", "venv", ".git"}


def _dentro(camino: Path) -> bool:
    camino = camino.resolve()
    return camino != RAIZ and RAIZ in camino.parents


def objetivos(cfg: dict) -> tuple[list[Path], list[Path]]:
    """Devuelve (cosas a borrar, rutas configuradas fuera del proyecto que requieren revisión manual)."""
    configuradas = [ruta(cfg["datos"]["carpeta_sintetica"]), ruta(cfg["datos"]["carpeta_real"]),
                    ruta(cfg["salidas"]["carpeta"]), ruta(cfg["salidas"]["base_datos"])]
    externas = [c for c in configuradas if c.exists() and not _dentro(c)]
    candidatas = [RAIZ / c for c in CARPETAS] + [c for c in configuradas if _dentro(c)]
    candidatas += list(RAIZ.rglob("__pycache__"))
    for patron in PATRONES:
        candidatas += list(RAIZ.rglob(patron))

    finales: list[Path] = []
    for c in sorted({c.resolve() for c in candidatas if c.exists()}, key=lambda p: len(p.parts)):
        if not _dentro(c) or INTOCABLES & set(c.relative_to(RAIZ).parts):
            continue
        if not any(padre == c or padre in c.parents for padre in finales):
            finales.append(c)
    return finales, externas


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--si", action="store_true", help="no pedir confirmación")
    parser.add_argument("--simular", action="store_true", help="solo listar")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    borrar, externas = objetivos(cargar_config(args.config))
    if not borrar:
        print("No hay nada que borrar dentro del proyecto.")
    else:
        print("Se borrará de forma permanente:")
        for c in borrar:
            print("  -", c.relative_to(RAIZ))
        if not args.simular:
            if not args.si and input("Escribe BORRAR para confirmar: ").strip() != "BORRAR":
                print("Cancelado.")
                return
            for c in borrar:
                shutil.rmtree(c) if c.is_dir() else c.unlink(missing_ok=True)
            print(f"Eliminados {len(borrar)} elementos. Detén el servidor antes si algo quedó en uso.")
    if externas:
        print("\nATENCIÓN: estas rutas están FUERA del proyecto y NO se tocan; bórralas manualmente si son copias:")
        for c in externas:
            print("  -", c)
    print("Recuerda vaciar la papelera y revisar copias hechas a mano (descargas, chats, correos).")


if __name__ == "__main__":
    main()
