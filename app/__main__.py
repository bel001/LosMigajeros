"""Levanta la app completa:  python -m app"""
import argparse
import os

import uvicorn

from app import cargar_config, reglas, ruta_base
from app.api import crear_app

HOST = "127.0.0.1"  # fijo a propósito: sin HTTPS no se expone en red (docs/DESPLIEGUE.md)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="otra base SQLite (p. ej. datos_locales/ficticio/pulse.db)")
    parser.add_argument("--puerto", type=int, help="otro puerto (p. ej. para la demo junto a la app real)")
    parser.add_argument("--regla", help="preset de reglas/ que se aplica sobre config.yaml")
    args = parser.parse_args()
    if args.base:
        os.environ["PULSE_BASE"] = args.base
    cfg = cargar_config()
    if args.regla:
        cfg = reglas.con_preset(cfg, args.regla)
    puerto = args.puerto or cfg["servidor"]["puerto"]
    if not ruta_base(cfg).exists():
        print("Aún no hay datos. Para probar:  python -m app.importar --demo")
    print(f"PULSE AI en http://{HOST}:{puerto}  (Ctrl+C para detener)")
    uvicorn.run(crear_app(cfg), host=HOST, port=puerto, log_level="warning")


if __name__ == "__main__":
    main()
