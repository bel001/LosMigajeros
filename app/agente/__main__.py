"""Prueba del Copilot con el modelo configurado en .env, sobre datos FICTICIOS:

    python -m app.agente --base datos_locales/ficticio/pulse.db

Ejecuta cinco escenarios (deterioro, al día con riesgo, promesa vencida, falta de GPS y capacidad limitada),
mide tiempos y herramientas y escribe un informe local. Todo lo que crea se revierte al terminar.
Termina con error si algún escenario no lo resolvió el modelo.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

from app import auth, bandeja, cargar_config, carpeta_local, continuidad, db, ficha, gestiones, reloj, ruta_base
from app.agente import orquestador
from app.dependencias import Identidad


def escenarios(conexion, cfg: dict, ids: set[str]) -> list[tuple[str, str, int | None, str]]:
    """(nombre, tipo, ref, pregunta). Cada uno toma un contrato ficticio que cumpla la situación."""
    casos = sorted(bandeja.casos(conexion, ids).values(), key=lambda c: -c["riesgo"])
    corte = db.leer_meta(conexion)["fecha_corte"]
    registradas, hoy = gestiones.por_contrato(conexion), reloj.hoy(conexion)
    gracia = cfg["mora"]["dias_gracia_promesa"]
    estado = lambda c: gestiones.estado_de_gestion(registradas.get(c["id_contrato"], []), corte, hoy, gracia)
    visibles, recientes = cfg["ficha"]["semanas_visibles"], cfg["protect"]["semanas_sin_senal"]
    sin_senal = lambda c: (t := ficha.trabajo(conexion, c["id_contrato"], corte, visibles)) and any(
        s["sin_senal"] for s in t["semanas"][-recientes:])
    primero = lambda condicion: next((c["ref"] for c in casos if c["grupo_piloto"] != "control" and condicion(c)), None)
    deterioro = {c["ref"] for c in continuidad.listar(conexion, cfg, ids)}
    return [
        ("Cliente con deterioro sostenido", "analisis", primero(lambda c: c["ref"] in deterioro), ""),
        ("Cliente al día con riesgo", "analisis",
         primero(lambda c: c["pestana"] == "sorpresas" and c["ref"] not in deterioro), ""),
        ("Promesa vencida", "analisis", primero(lambda c: estado(c) == "promesa_vencida"), ""),
        ("Falta de GPS", "consulta", primero(sin_senal), "¿Qué información falta para decidir en este contrato?"),
        ("Capacidad diaria limitada", "consulta", None, "Organiza mi jornada de 40 clientes"),
    ]


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", help="base SQLite de la demo")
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

    lineas = []
    with db.conectar(ruta) as conexion:
        situacion = orquestador.estado(conexion)
        if situacion["modo"] != "llm":
            print(f"BLOQUEADO: no se puede probar un modelo real. {situacion['nota']}")
            return 1
        fila = conexion.execute("SELECT id FROM usuarios WHERE rol = 'ejecutivo' AND demo = 1 ORDER BY id").fetchone()
        if fila is None:
            print("La base no tiene cuentas de demostración.")
            return 1
        conexion.commit()
        conexion.execute("SAVEPOINT prueba")
        conexion.execute("DELETE FROM propuestas")  # solo dentro de la prueba: se revierte
        quien = Identidad(auth.usuario_por_id(conexion, fila[0]), conexion)
        correctos = 0
        lista = escenarios(conexion, cfg, quien.contratos("agente.consultar"))
        for nombre, tipo, ref, pregunta in lista:
            if tipo == "analisis" and ref is None or nombre == "Falta de GPS" and ref is None:
                lineas.append(f"## {nombre}\nNo hay un contrato ficticio con esa situación en la cartera probada.\n")
                continue
            inicio = dt.datetime.now()
            if tipo == "analisis":
                r = orquestador.analizar(conexion, cfg, ref, quien)
                resultado = r["propuesta"]["nombre"] if r["propuesta"] else "sin propuesta"
            else:
                r = orquestador.consultar(conexion, cfg, pregunta, quien, ref)
                resultado = r["respuesta"]
            segundos = (dt.datetime.now() - inicio).total_seconds()
            correctos += r["modo"] == "llm"
            pasos = ", ".join(f"{p['herramienta']}{'' if p['ok'] else ' (rechazada)'}" for p in r["pasos"]) or "ninguna"
            lineas.append(f"## {nombre}\n- Modo usado: {r['modo']}\n- Tiempo: {segundos:.1f} s\n"
                          f"- Herramientas ejecutadas: {pasos}\n- Nota: {r['nota'] or '—'}\n- Resultado: {resultado}\n")
            print(f"{nombre}: modo {r['modo']} · {segundos:.1f} s · {pasos}")
        conexion.execute("ROLLBACK TO prueba")
        conexion.execute("RELEASE prueba")
    informe = carpeta_local(cfg) / "pruebas_llm.md"
    informe.write_text(
        f"# Prueba del Copilot con modelo real (datos ficticios)\n\n{dt.datetime.now():%Y-%m-%d %H:%M} · "
        f"proveedor {situacion['proveedor']} · modelo {situacion['modelo']}\n"
        f"Resueltos por el modelo: {correctos} de {len(lista)}\n\n" + "\n".join(lineas), encoding="utf-8")
    print(f"El modelo {situacion['modelo']} resolvió {correctos} de {len(lista)} escenarios. Informe: {informe}")
    return 0 if correctos == len(lista) else 1


if __name__ == "__main__":
    sys.exit(main())
