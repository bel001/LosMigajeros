"""Prueba del Copilot con el modelo configurado:  python -m app.agente --base <demo.db> --casos 5

Solo funciona con datos ficticios. No deja propuestas guardadas: todo se revierte al terminar.
"""
from __future__ import annotations

import argparse
import os
import sys

from app import bandeja, cargar_config, db, ruta_base
from app.agente import orquestador


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", help="base SQLite de la demo")
    parser.add_argument("--casos", type=int, default=5)
    args = parser.parse_args(argumentos)
    if args.base:
        os.environ["PULSE_BASE"] = args.base
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    cfg = cargar_config()
    ruta = ruta_base(cfg)
    if not ruta.exists():
        print("No existe la base. Ejecuta primero la importación de la demo.")
        return 1

    with db.conectar(ruta) as conexion:
        situacion = orquestador.estado(conexion)
        if situacion["modo"] != "llm":
            print(f"No se puede probar el modelo: {situacion['nota']}")
            return 1
        conexion.execute("SAVEPOINT prueba")
        conexion.execute("DELETE FROM propuestas")  # solo dentro de la prueba: se revierte
        casos = sorted(bandeja.casos(conexion, cfg).values(), key=lambda c: -c["riesgo"])
        casos = [c for c in casos if c["grupo_piloto"] != "control"][:max(args.casos, 1)]
        con_modelo = 0
        for caso in casos:
            r = orquestador.analizar(conexion, cfg, caso["ref"], cfg["usuarios"][0])
            con_modelo += r["modo"] == "llm"
            pasos = ", ".join(f"{p['herramienta']}{'' if p['ok'] else ' (rechazada)'}" for p in r["pasos"])
            accion = r["propuesta"]["accion"] if r["propuesta"] else "ninguna"
            print(f"ref {caso['ref']}: modo {r['modo']} · acción {accion}\n  herramientas: {pasos}")
            if r["nota"]:
                print(f"  nota: {r['nota']}")
        conexion.execute("ROLLBACK TO prueba")
        conexion.execute("RELEASE prueba")
    print(f"El modelo {situacion['modelo']} resolvió {con_modelo} de {len(casos)} casos.")
    return 0 if con_modelo == len(casos) else 1


if __name__ == "__main__":
    sys.exit(main())
