"""Guardianes del repositorio: ningún dato puede entrar a git (Ley 29733)."""
import shutil
import subprocess
from pathlib import Path

import pytest

import cleanup

RAIZ = Path(__file__).resolve().parent.parent
PROHIBIDAS = (".csv", ".tsv", ".xlsx", ".xls", ".db", ".sqlite", ".sqlite3", ".db-wal", ".db-journal", ".ipynb")


def test_git_no_versiona_datos():
    if shutil.which("git") is None or not (RAIZ / ".git").exists():
        pytest.skip("no es un repositorio git")
    archivos = subprocess.run(["git", "ls-files", "-z"], cwd=RAIZ, capture_output=True, check=True)
    nombres = archivos.stdout.decode("utf-8").split("\0")
    malos = [n for n in nombres if n.lower().endswith(PROHIBIDAS) or n.startswith("datos_locales/")
             or Path(n).name == ".env"]
    assert not malos, f"Archivos de datos versionados: {malos}"


def test_limpieza_borra_datos_locales_y_respeta_el_codigo(tmp_path):
    for nombre in ["datos_locales/demo/entrega.csv", "datos_locales/pulse.db", "datos_locales/nota.txt",
                   "suelto.xlsx", "app/modulo.py", ".venv/lib/paquete.csv"]:
        archivo = tmp_path / nombre
        archivo.parent.mkdir(parents=True, exist_ok=True)
        archivo.write_text("x")
    borrar, externas = cleanup.objetivos(tmp_path, tmp_path / "datos_locales")
    relativos = {c.relative_to(tmp_path.resolve()).as_posix() for c in borrar}
    assert relativos == {"datos_locales", "suelto.xlsx"}
    assert externas == []
