"""Levanta la app completa:  python -m app"""
import uvicorn

from app import cargar_config, ruta_base
from app.api import crear_app

HOST = "127.0.0.1"  # fijo a propósito: la app no tiene usuarios ni contraseñas


def main() -> None:
    cfg = cargar_config()
    puerto = cfg["servidor"]["puerto"]
    if not ruta_base(cfg).exists():
        print("Aún no hay datos. Para probar:  python -m app.importar --demo")
    print(f"PULSE AI en http://{HOST}:{puerto}  (Ctrl+C para detener)")
    uvicorn.run(crear_app(cfg), host=HOST, port=puerto, log_level="warning")


if __name__ == "__main__":
    main()
