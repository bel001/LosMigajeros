"""Cuentas desde la consola (para el primer administrador y los usuarios del entorno privado).

    python -m app.usuarios crear --correo persona@empresa.pe --nombre "Nombre" --rol admin
    python -m app.usuarios listar

La contraseña se escribe en la consola y no se muestra. Nunca se pasa como argumento.
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys

from app import asignacion, auth, cargar_config, db, permisos, ruta_base


def main(argumentos: list[str] | None = None, pedir_clave=getpass.getpass) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", help="otra base SQLite")
    ordenes = parser.add_subparsers(dest="orden", required=True)
    crear = ordenes.add_parser("crear")
    crear.add_argument("--correo", required=True)
    crear.add_argument("--nombre", required=True)
    crear.add_argument("--rol", required=True, choices=sorted(permisos.ROLES))
    crear.add_argument("--equipo", help="obligatorio para ejecutivos y supervisores")
    ordenes.add_parser("listar")
    args = parser.parse_args(argumentos)
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    if args.base:
        os.environ["PULSE_BASE"] = args.base
    cfg = cargar_config()
    ruta = ruta_base(cfg)
    if not ruta.exists():
        print("Aún no hay datos: importa primero (python -m app.importar).", file=sys.stderr)
        return 1
    with db.conectar(ruta) as conexion:
        if args.orden == "listar":
            for u in db.filas(conexion, "SELECT correo, rol, equipo, activo FROM usuarios ORDER BY id"):
                print(f"{u['correo']} · {u['rol']} · {u['equipo'] or '-'} · {'activo' if u['activo'] else 'inactivo'}")
            return 0
        if db.leer_meta(conexion).get("origen") == "demo":
            print("Esta base es de demostración: sus cuentas se crean solas al importar.", file=sys.stderr)
            return 1
        clave = pedir_clave(f"Contraseña (mínimo {auth.LARGO_MINIMO} caracteres): ")
        if clave != pedir_clave("Repite la contraseña: "):
            print("Las contraseñas no coinciden.", file=sys.stderr)
            return 1
        try:
            numero = auth.crear_usuario(conexion, args.correo, args.nombre, args.rol, args.equipo, clave)
        except auth.ErrorDeAcceso as error:
            print(str(error), file=sys.stderr)
            return 1
        auth.registrar_evento(conexion, None, "usuarios.alta", f"usuario {numero}", f"consola, rol {args.rol}")
        repartidos = asignacion.repartir(conexion) if args.rol == "ejecutivo" else 0
        print(f"Usuario creado ({args.rol})." + (f" {repartidos} casos asignados." if repartidos else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
