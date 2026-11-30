"""Importador:  python -m app.importar --desde <carpeta> [--excel <ruta>]
                python -m app.importar --demo

Primero valida TODO; solo si no hay errores reemplaza los datos del modelo en una transacción.
Repetirlo no duplica nada y nunca borra las gestiones registradas.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import traceback
from pathlib import Path

from app import RAIZ, cargar_config, carpeta_local, ruta_base
from app import asignacion, auditoria, auth, db, demo, dominio, esquema, eventos, excel, piloto, reglas
from app.esquema import ARCHIVOS, ErrorDeDatos, citar, leer_csv

MARCA_FICTICIA = ".ficticio"  # la escribe el generador: esos datos siempre se rotulan como ficticios
GPS = "gps_semanal_resumen.csv"


def _buscar(carpeta: Path) -> dict[str, Path]:
    presentes = {p.name.lower(): p for p in carpeta.iterdir() if p.is_file()}
    return {nombre: presentes[nombre] for nombre in ARCHIVOS if nombre in presentes}


def _carpeta_de_salidas(carpeta: Path) -> Path:
    """El zip del cuaderno trae una subcarpeta (p. ej. pulse_v18_1/): se usa si es la única con entrega.csv."""
    if (carpeta / "entrega.csv").is_file():
        return carpeta
    dentro = [p for p in carpeta.iterdir() if p.is_dir() and (p / "entrega.csv").is_file()]
    return dentro[0] if len(dentro) == 1 else carpeta


def _buscar_excel(carpeta: Path) -> Path | None:
    candidatos = sorted(
        p for p in carpeta.glob("*.xlsx")
        if "cuotas" in p.name.lower() and "pagos" in p.name.lower() and not p.name.startswith("~$")
    )
    return candidatos[0] if candidatos else None


def _vecinos(cfg: dict, carpeta: Path) -> tuple[Path | None, Path | None]:
    """Excel y GPS dejados junto a la carpeta, dentro de datos_locales/. Nunca para datos ficticios."""
    local = carpeta_local(cfg).resolve()
    if (carpeta / MARCA_FICTICIA).exists() or local not in carpeta.resolve().parents[:2]:
        return None, None
    gps = local / "gps" / "gps_semanal_cache.csv"
    return _buscar_excel(local), gps if gps.is_file() else None


def leer_carpeta(cfg: dict, carpeta: Path, ruta_excel: Path | None = None, ruta_gps: Path | None = None) -> dict:
    """Lee y valida todo sin tocar la base. Devuelve las tablas, los avisos y lo que falta."""
    if not carpeta.is_dir():
        raise ErrorDeDatos(f"No existe la carpeta: {carpeta}")
    elegida, carpeta = carpeta, _carpeta_de_salidas(carpeta)
    encontrados = _buscar(carpeta)
    obligatorios = [n for n, r in ARCHIVOS.items() if r["obligatorio"] and n not in encontrados]
    if obligatorios:
        raise ErrorDeDatos(f"Faltan archivos obligatorios en {carpeta}: {obligatorios}")

    avisos: list[str] = []
    excel_vecino, gps_vecino = _vecinos(cfg, elegida)
    propio = carpeta / "data" / "gps_semanal_cache.csv"  # así lo entrega el notebook
    ruta_gps = ruta_gps or encontrados.pop(GPS, None) or (propio if propio.is_file() else gps_vecino)
    encontrados.pop(GPS, None)
    tablas = {nombre: leer_csv(camino, avisos) for nombre, camino in encontrados.items()}
    faltantes = [n for n in ARCHIVOS if n not in tablas and n != GPS]
    if ruta_gps:
        if not ruta_gps.is_file():
            raise ErrorDeDatos(f"No existe el archivo de GPS: {ruta_gps}")
        tablas[GPS] = leer_csv(ruta_gps, avisos, contrato=GPS)

    # Solo se trabaja con el corte más reciente.
    corte = max(f["fecha_corte"] for f in tablas["entrega.csv"])
    contratos = [f for f in tablas["entrega.csv"] if f["fecha_corte"] == corte]
    if len(contratos) < len(tablas["entrega.csv"]):
        avisos.append(f"entrega.csv trae varios cortes; se usa solo el más reciente ({corte}).")
    probabilidad = {f["id_contrato"]: f["probabilidad"] for f in contratos}
    ids = set(probabilidad)

    for nombre in ("bandeja_cobranzas.csv", "sorpresas.csv"):
        filas = tablas.get(nombre, [])
        ajenos = [f["id_contrato"] for f in filas if f["id_contrato"] not in ids]
        if ajenos:
            raise ErrorDeDatos(
                f"{nombre}: {len(ajenos)} contrato(s) no están en entrega.csv (ej. {citar(ajenos[:3])}). "
                "¿Los archivos son de la misma corrida del notebook?"
            )
        distintos = sum(1 for f in filas if abs(f["riesgo_contrato"] - probabilidad[f["id_contrato"]]) > 0.005)
        if distintos:
            avisos.append(f"{nombre}: en {distintos} filas riesgo_contrato no coincide con entrega.csv; "
                          "la bandeja usa el valor de este archivo.")
        otro_nivel = sum(
            1 for f in filas if f["nivel"]
            and dominio.normalizar(f["nivel"]) != dominio.normalizar(
                dominio.nivel(f["riesgo_contrato"], cfg["reglas"]["niveles"]))
        )
        if otro_nivel:
            avisos.append(f"{nombre}: {otro_nivel} nivel(es) difieren de los cortes de la app; se muestra el de la app.")
        # Ningún texto importado puede proponer ni insinuar sanciones.
        reemplazos = {"accion": "Revisar el caso con un supervisor antes de contactar.",
                      "meta_de_rescate": None, "ruta_de_rescate": None, "motivo_principal": "Motivo en revisión",
                      "otros_motivos": None, "senal_principal": "Motivo en revisión", "otras_senales": None}
        for f in filas:
            for campo, sustituto in reemplazos.items():
                malos = dominio.terminos_en(f[campo], cfg["terminos_prohibidos"]) if f.get(campo) else []
                if malos:
                    avisos.append(f"{nombre}: '{campo}' contenía lenguaje no permitido {malos} y fue reemplazado.")
                    f[campo] = sustituto

    nocturnos = 0
    for nombre, principal, resto in (("bandeja_cobranzas.csv", "motivo_principal", "otros_motivos"),
                                     ("sorpresas.csv", "senal_principal", "otras_senales")):
        for f in tablas.get(nombre, []):
            textos = [f[principal], *dominio.separar_lista(f[resto])]
            limpios = [t for t in textos if not dominio.terminos_en(t, cfg["motivos_excluidos"])]
            if len(limpios) < len(textos):
                nocturnos += len(textos) - len(limpios)
                f[principal] = limpios[0] if limpios else "Cambios recientes en sus pagos o en su trabajo"
                f[resto] = " · ".join(limpios[1:]) or None
    if nocturnos:
        avisos.append(f"Se quitaron {nocturnos} motivo(s) que mencionaban el manejo nocturno: es normal en este rubro.")

    sin_ruta = sum(
        1 for f in tablas.get("bandeja_cobranzas.csv", [])
        if f["ruta_de_rescate"] and dominio.parsear_ruta(f["ruta_de_rescate"]) is None
    )
    if sin_ruta:
        avisos.append(f"bandeja_cobranzas.csv: {sin_ruta} ruta(s) de rescate no tienen el formato esperado; "
                      "se muestran como texto.")

    # Excel opcional
    ruta_excel = ruta_excel or _buscar_excel(carpeta) or excel_vecino
    historial: list[dict] = []
    contraste = None
    clave_excel = None
    if ruta_excel:
        if not ruta_excel.is_file():
            raise ErrorDeDatos(f"No existe el Excel: {ruta_excel}")
        cuotas_excel = excel.leer_excel(ruta_excel, con_comentario=reglas.usa_columna(cfg, "comentario"))
        _completar_refinanciadas(cuotas_excel, corte, avisos)
        if tablas.get("oof_validacion.csv"):
            contraste = auditoria.contrastar_eventos(tablas["oof_validacion.csv"], cuotas_excel, corte, cfg)
        clave_excel, historial = excel.unir_con_contratos(cuotas_excel, ids)
        if clave_excel is None:
            avisos.append("El Excel no se pudo unir: ningún código coincide con id_contrato. Sin historial de pagos.")
        else:
            cubiertos = len({f["id_contrato"] for f in historial})
            avisos.append(f"Excel unido por '{clave_excel}': historial para {cubiertos} de {len(ids)} contratos.")
    else:
        faltantes.append("Excel de cuotas y pagos (opcional)")

    # Predicción por cuota: 'cli' puede ser el id del contrato o el código de cliente del Excel.
    por_cliente: dict[str, set] = {}
    for f in historial:
        por_cliente.setdefault(f["cliente"], set()).add(f["id_contrato"])
    cuotas, ajenas = {}, 0
    for f in tablas["prediccion_por_cuota.csv"]:
        candidatos = por_cliente.get(f["cli"], set())
        destino = f["cli"] if f["cli"] in ids else next(iter(candidatos)) if len(candidatos) == 1 else None
        if destino is None:
            ajenas += 1
            continue
        cuotas[(destino, f["n_cuota"])] = {**f, "id_contrato": destino}
    if not cuotas:
        raise ErrorDeDatos(
            "prediccion_por_cuota.csv: ningún valor de 'cli' coincide con los id_contrato de entrega.csv "
            "(ni con un código de cliente del Excel)."
        )
    if ajenas:
        avisos.append(f"prediccion_por_cuota.csv: {ajenas} fila(s) sin contrato en entrega.csv, se ignoran.")

    # GPS semanal opcional
    por_unidad = {f["unidad"]: f["id_contrato"] for f in historial if f["unidad"]}
    gps = {}
    for f in tablas.get(GPS, []):
        destino = por_unidad.get(f["unidad"]) or (f["unidad"] if f["unidad"] in ids else None)
        if destino:
            gps[(destino, f["semana"])] = {**f, "id_contrato": destino}
    if tablas.get(GPS):
        cubiertos = len({destino for destino, _ in gps})
        avisos.append(f"GPS semanal: termómetro de trabajo para {cubiertos} de {len(ids)} contratos."
                      + ("" if gps else " Ninguna unidad coincide; para unirlas suele hacer falta el Excel."))

    unicas = {(f["id_contrato"], f["n_cuota"]): f for f in historial}
    if len(unicas) < len(historial):
        avisos.append(f"Excel: {len(historial) - len(unicas)} cuota(s) repetidas; se conserva la última.")

    es_demo = any((c / MARCA_FICTICIA).exists() for c in (elegida, carpeta))
    if not es_demo and corte != cfg["reglas"]["fecha_corte"]:
        avisos.append(f"El corte importado ({corte}) no es el de la regla vigente ({cfg['reglas']['fecha_corte']}).")
    declarada = auditoria.leer(carpeta)
    revision = auditoria.revisar(declarada, tablas, corte, contratos, cfg)
    if contraste:
        revision.anotar("Los eventos calculados por la app coinciden con los del modelo", contraste["distintos"],
                        f"{contraste['distintos']} de {contraste['comparados']} difieren", critica=False)
    exigir = declarada is not None and str(declarada.get("version", "")).startswith("v18")
    if exigir and revision.falladas():
        detalle = "\n  - ".join(f"{v['nombre']} ({v['detalle']})" for v in revision.falladas())
        raise ErrorDeDatos(f"Las salidas declaran {declarada['version']} pero no son coherentes entre sí:\n  - {detalle}")
    avisos += [f"Verificación: {v['nombre']} → no se cumple ({v['detalle']})."
               for v in revision.falladas(solo_criticas=False)]
    if declarada is None:
        avisos.append("Sin auditoria_final.json: la versión del modelo queda como no declarada.")
    modelo = auditoria.resumen_modelo(declarada, revision)
    if gps and not modelo["gps_certificado"]:
        avisos.append("GPS sin certificar: las horas históricas no se muestran como evidencia.")
    limpio = [f for f in faltantes if f not in ("oof_validacion.csv", "incertidumbre_gps.csv", "pruebas_fuga.csv")
              or declarada is not None]

    return {
        "fecha_corte": corte, "contratos": contratos, "tablas": tablas, "cuotas": list(cuotas.values()),
        "historial": list(unicas.values()), "gps": list(gps.values()), "avisos": avisos, "faltantes": limpio,
        "modelo": modelo, "carpeta": carpeta,
    }


def _completar_refinanciadas(filas: list[dict], corte: str, avisos: list[str]) -> None:
    """Sin columna Comentario, se aplica la regla observable de la hoja Definiciones."""
    if all(f["refinanciada"] is not None for f in filas):
        return
    por_cliente: dict[str, list[dict]] = {}
    for f in filas:
        por_cliente.setdefault(f["cliente"], []).append(f)
    for propias in por_cliente.values():
        marcadas = set(eventos.inferir_refinanciadas(propias, corte))
        for f in propias:
            f["refinanciada"] = int(f["n_cuota"] in marcadas)
    avisos.append("El Excel no trae comentario: las refinanciaciones se infieren (sin pago y la siguiente pagada).")


def _insertar(conexion, tabla: str, filas: list[dict], mapa: dict[str, str]) -> None:
    columnas = ",".join(mapa)
    marcas = ",".join("?" * len(mapa))
    conexion.executemany(
        f"INSERT INTO {tabla} ({columnas}) VALUES ({marcas})",
        [[fila.get(origen) for origen in mapa.values()] for fila in filas],
    )


def _mismos(*nombres: str) -> dict[str, str]:
    return {n: n for n in nombres}


def importar(cfg: dict, carpeta: Path, ruta_excel: Path | None = None, reiniciar: bool = False,
             ruta_gps: Path | None = None) -> dict:
    leido = leer_carpeta(cfg, carpeta, ruta_excel, ruta_gps)
    es_demo = any((c / MARCA_FICTICIA).exists() for c in (carpeta, leido["carpeta"]))
    origen = "demo" if es_demo else "real"
    tablas = leido["tablas"]

    with db.conectar(ruta_base(cfg)) as conexion:
        anterior = db.leer_meta(conexion).get("origen")
        if anterior == "real" and origen == "demo" and not reiniciar:
            raise ErrorDeDatos(
                "La base tiene datos REALES. Para probar la demo aparte usa "
                "--base datos_locales/ficticio/pulse.db (o --reiniciar para reemplazarlos)."
            )
        borrar = list(db.TABLAS_MODELO)
        cambia_origen = anterior is not None and anterior != origen
        if reiniciar or cambia_origen:  # nada ficticio se mezcla con lo real
            borrar += db.TABLAS_TRABAJO
        if cambia_origen:  # tampoco las cuentas: las de demostración tienen clave pública
            borrar += db.TABLAS_ACCESO
            conexion.execute("DELETE FROM meta WHERE clave LIKE 'reloj_%'")
        if reiniciar:
            conexion.execute("DELETE FROM meta WHERE clave LIKE 'reloj_%'")
        for tabla in borrar:
            conexion.execute(f"DELETE FROM {tabla}")

        _insertar(conexion, "contratos", leido["contratos"], _mismos("id_contrato", "fecha_corte", "probabilidad"))
        conexion.executemany(
            "INSERT OR IGNORE INTO refs (id_contrato) VALUES (?)",
            [(f["id_contrato"],) for f in sorted(leido["contratos"], key=lambda f: f["id_contrato"])],
        )
        _insertar(conexion, "alertas", tablas.get("bandeja_cobranzas.csv", []), {
            **_mismos("id_contrato", "grupo", "proxima_cuota", "riesgo_proxima", "motivo_principal",
                      "otros_motivos", "riesgo_con_meta", "accion"),
            "riesgo": "riesgo_contrato", "meta": "meta_de_rescate", "ruta": "ruta_de_rescate",
            **_mismos("caida_sostenida")})
        _insertar(conexion, "sorpresas", tablas.get("sorpresas.csv", []), {
            **_mismos("id_contrato", "proxima_cuota", "senal_principal", "otras_senales", "accion"),
            "riesgo": "riesgo_contrato"})
        _insertar(conexion, "cuotas", leido["cuotas"], _mismos("id_contrato", "n_cuota", "vence", "p"))
        _insertar(conexion, "historial", leido["historial"], _mismos(
            "id_contrato", "n_cuota", "fecha_esperada", "n_pagos", "fecha_primer_pago", "fecha_completada",
            "dias_primer_pago", "dias_atraso", "sin_pagos", "refinanciada"))
        for f in leido["gps"]:
            if f.get("puntos") == 0:  # semana sin señal: desconocida, no 0 km
                f["km"] = f["horas"] = None
        _insertar(conexion, "gps", leido["gps"], _mismos("id_contrato", "semana", "km", "horas", "puntos"))
        for nombre in ("backtest", "backtest_sorpresas", "calibracion", "importancia", "equidad", "equidad_noche"):
            if f"{nombre}.csv" in tablas:
                conexion.execute("INSERT INTO evidencia VALUES (?, ?)",
                                 (nombre, json.dumps(tablas[f"{nombre}.csv"], ensure_ascii=False)))
        agregados = {
            "signal_delta": auditoria.signal_delta(tablas.get("oof_validacion.csv", [])),
            "incertidumbre_gps": auditoria.incertidumbre(tablas.get("incertidumbre_gps.csv", [])),
        }
        conexion.executemany("INSERT INTO evidencia VALUES (?, ?)",
                             [(k, json.dumps(v, ensure_ascii=False)) for k, v in agregados.items() if v])
        db.guardar_meta(
            conexion, origen=origen, fecha_corte=leido["fecha_corte"],
            importado_en=dt.datetime.now().isoformat(timespec="seconds"),
            avisos=json.dumps(leido["avisos"], ensure_ascii=False),
            faltantes=json.dumps(leido["faltantes"], ensure_ascii=False), carpeta=leido["carpeta"],
            modelo=json.dumps(leido["modelo"], ensure_ascii=False), regla=cfg["reglas"]["id"],
        )
        if origen == "demo":
            auth.sembrar_demo(conexion, cfg)
        asignacion.repartir(conexion)  # solo si ya hay ejecutivos
        if origen == "demo":
            demo.sembrar_gestiones(conexion, leido["fecha_corte"])
        piloto.asignar_nuevos(conexion, cfg)  # solo si hay un piloto en curso
        auth.registrar_evento(conexion, None, "datos.importacion", origen, f"corte {leido['fecha_corte']}")

    return {
        "origen": origen, "fecha_corte": leido["fecha_corte"], "contratos": len(leido["contratos"]),
        "alertas": len(tablas.get("bandeja_cobranzas.csv", [])), "sorpresas": len(tablas.get("sorpresas.csv", [])),
        "cuotas_predichas": len(leido["cuotas"]), "cuotas_historial": len(leido["historial"]),
        "semanas_gps": len(leido["gps"]), "avisos": leido["avisos"], "faltantes": leido["faltantes"],
        "modelo": leido["modelo"],
    }


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    origen = parser.add_mutually_exclusive_group(required=True)
    origen.add_argument("--desde", type=Path, help="carpeta con los archivos descargados de Kaggle")
    origen.add_argument("--demo", action="store_true", help="genera y carga datos ficticios")
    parser.add_argument("--excel", type=Path, help="Excel de cuotas y pagos (opcional)")
    parser.add_argument("--gps", type=Path, help="resumen semanal por unidad: unidad, semana, km, horas")
    parser.add_argument("--base", help="otra base SQLite (p. ej. para la demo, aparte de los datos reales)")
    parser.add_argument("--regla", type=Path, help="preset de reglas/ con el que se generaron las salidas")
    parser.add_argument("--reiniciar", action="store_true", help="borra también gestiones, piloto y ajustes")
    parser.add_argument("--sin-valores", action="store_true",
                        help="los mensajes no citan contenido de los archivos (para compartir la salida)")
    args = parser.parse_args(argumentos)
    esquema.OCULTAR = args.sin_valores
    if args.base:
        os.environ["PULSE_BASE"] = args.base
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")

    cfg = cargar_config()
    try:
        if args.regla:
            cfg = reglas.con_preset(cfg, args.regla)
        reglas.validar(cfg)
        if args.demo:
            if args.excel:
                parser.error("--excel no se combina con --demo")
            carpeta = demo.generar(carpeta_local(cfg) / "demo", cfg)
        else:
            carpeta = args.desde.expanduser().resolve()
            if RAIZ in carpeta.parents and carpeta_local(cfg) not in [carpeta, *carpeta.parents]:
                print(f"AVISO: mueve esa carpeta a {carpeta_local(cfg).name}/ para que nunca entre a git.")
        gps = args.gps.expanduser().resolve() if args.gps else None
        resumen = importar(cfg, carpeta, args.excel, args.reiniciar, gps)
    except (ErrorDeDatos, reglas.ReglasInvalidas) as error:
        print(f"\nNo se importó nada.\n{error}", file=sys.stderr)
        return 1
    except Exception as error:
        if not args.sin_valores:
            raise
        donde = traceback.extract_tb(error.__traceback__)[-1]  # sin el mensaje: podría citar datos
        print(f"\nNo se importó nada. Error inesperado {type(error).__name__} en "
              f"{Path(donde.filename).name}:{donde.lineno}", file=sys.stderr)
        return 1

    etiqueta = "DATOS FICTICIOS" if resumen["origen"] == "demo" else "datos reales"
    print(f"Importación completa ({etiqueta}), corte {resumen['fecha_corte']}:")
    for clave in ("contratos", "alertas", "sorpresas", "cuotas_predichas", "cuotas_historial", "semanas_gps"):
        print(f"  {clave.replace('_', ' ')}: {resumen[clave]}")
    m = resumen["modelo"]
    if m["declarado"]:
        cumplidas = sum(v["ok"] for v in m["verificaciones"])
        print(f"  modelo: {m['version']} · {m['estado']} · verificaciones {cumplidas}/{len(m['verificaciones'])}")
    for aviso in resumen["avisos"]:
        print(f"  aviso: {aviso}")
    if resumen["faltantes"]:
        print(f"  no disponible: {', '.join(resumen['faltantes'])}")
    print("Ahora ejecuta:  python -m app" + (f" --base {args.base}" if args.base else "")
          + (f" --regla {args.regla}" if args.regla else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
