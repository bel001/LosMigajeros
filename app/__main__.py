"""Levanta la app completa:  python -m app

Por defecto escucha solo en 127.0.0.1. La demostración pública (docs/DESPLIEGUE.md) se activa con
PULSE_DEMO_PUBLICA=1 y exige una base de datos ficticios: con datos reales se niega a arrancar.
"""
import argparse
import os
import sys

import uvicorn

from app import cargar_config, db, reglas, ruta_base
from app.api import crear_app

HOST = "127.0.0.1"  # fijo a propósito: sin HTTPS no se expone en red (docs/DESPLIEGUE.md)


def configurar_demo_publica(cfg: dict, entorno: dict) -> dict:
    """Ajustes de la demo pública: HTTPS (cookie Secure), dominio permitido y límite de peticiones."""
    servidor = cfg["servidor"]
    servidor["https"] = True
    extra = [h.strip() for h in entorno.get("PULSE_HOSTS", "").split(",") if h.strip()]
    if entorno.get("RENDER_EXTERNAL_HOSTNAME"):
        extra.append(entorno["RENDER_EXTERNAL_HOSTNAME"])
    if not extra:
        raise SystemExit("Demo pública: define PULSE_HOSTS con el dominio público.")
    servidor["hosts_permitidos"] = list(dict.fromkeys([*servidor["hosts_permitidos"], *extra]))
    servidor["limite_por_minuto"] = int(entorno.get("PULSE_LIMITE_POR_MINUTO", "300"))
    servidor["detras_de_proxy"] = True
    return cfg


def exigir_base_ficticia(cfg: dict) -> None:
    base = ruta_base(cfg)
    if not base.exists():
        raise SystemExit("Demo pública: primero genera la base ficticia con python -m app.importar --demo.")
    with db.conectar(base) as conexion:
        if db.leer_meta(conexion).get("origen") != "demo":
            raise SystemExit("Demo pública: la base no es de datos ficticios. Nunca se publican datos reales.")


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
    host, puerto = HOST, args.puerto or cfg["servidor"]["puerto"]
    if os.environ.get("PULSE_DEMO_PUBLICA") == "1":
        cfg = configurar_demo_publica(cfg, dict(os.environ))
        exigir_base_ficticia(cfg)
        host, puerto = "0.0.0.0", int(os.environ.get("PORT", puerto))
        print("Demostración pública con DATOS FICTICIOS.", file=sys.stderr)
    elif not ruta_base(cfg).exists():
        print("Aún no hay datos. Para probar:  python -m app.importar --demo")
    print(f"PULSE AI en http://{host}:{puerto}  (Ctrl+C para detener)")
    uvicorn.run(crear_app(cfg), host=host, port=puerto, log_level="warning",
                proxy_headers=bool(cfg["servidor"].get("detras_de_proxy")), forwarded_allow_ips="*")


if __name__ == "__main__":
    main()
