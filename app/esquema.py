"""CONTRATO DE DATOS: columnas y tipos de los archivos que produce el notebook.

Si algo no calza se lanza ErrorDeDatos con el archivo, la fila y lo que se esperaba.
"""
from __future__ import annotations

import csv
import datetime as dt
import math
import re
from pathlib import Path

from app.dominio import normalizar

VACIOS = {"", "nan", "none", "nat", "null", "<na>"}
# Datos que permitirían ubicar o identificar a una persona: se rechaza el archivo.
COLUMNAS_PROHIBIDAS = {"lat", "lon", "lng", "latitud", "longitud", "latitude", "longitude", "coordenada",
                       "coordenadas", "direccion", "telefono", "celular", "dni", "nombre", "nombres",
                       "apellido", "apellidos", "placa"}


class ErrorDeDatos(Exception):
    pass


# Con --sin-valores los mensajes no citan nada del contenido de los archivos.
OCULTAR = False


def citar(valor) -> str:
    return "‹oculto›" if OCULTAR else repr(valor)


def vacio(valor) -> bool:
    return valor is None or str(valor).strip().lower() in VACIOS


def _texto(v: str) -> str:
    return v.strip()


def _id(v: str) -> str:
    return re.sub(r"^(\d+)\.0$", r"\1", v.strip())  # pandas escribe "18.0" en columnas con vacíos


def _numero(v: str) -> float:
    x = float(v.strip().replace(",", "."))
    if not math.isfinite(x):
        raise ValueError("se esperaba un número")
    return x


def _entero(v: str) -> int:
    x = _numero(v)
    if not x.is_integer() or x < 0:
        raise ValueError("se esperaba un entero no negativo")
    return int(x)


def _prob(v: str) -> float:
    v = v.strip()
    x = _numero(v[:-1]) / 100 if v.endswith("%") else _numero(v)
    if not 0 <= x <= 1:
        raise ValueError("se esperaba una probabilidad entre 0 y 1 (o con signo %)")
    return x


def fecha_iso(v: str) -> str:
    v = v.strip()
    for formato in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(v, formato).date().isoformat()
        except ValueError:
            continue
    raise ValueError("se esperaba una fecha AAAA-MM-DD o dd/mm/aaaa")


def _grupo(v: str) -> str:
    g = normalizar(v)
    if g == "ya atrasado":
        return "atrasado"
    if g.startswith("al dia"):
        return "al_dia"
    raise ValueError("grupo debe ser 'Ya atrasado' o 'Al día (sorpresa)'")


def _si_no(v: str) -> int:
    t = normalizar(v)
    if t in ("si", "true", "1", "1.0"):
        return 1
    if t in ("no", "false", "0", "0.0"):
        return 0
    raise ValueError("se esperaba Sí o No")


TIPOS = {"si_no": _si_no, "id": _id, "texto": _texto, "numero": _numero, "entero": _entero, "prob": _prob,
         "fecha": fecha_iso, "grupo": _grupo}

# columna: tipo. El sufijo "?" permite celdas vacías.
ARCHIVOS = {
    "entrega.csv": {
        "obligatorio": True, "clave": ["id_contrato", "fecha_corte"], "alias": {"id_contrato": ["codigo_cliente"]},
        "columnas": {"id_contrato": "id", "fecha_corte": "fecha", "probabilidad": "prob"}},
    "bandeja_cobranzas.csv": {
        "obligatorio": False, "clave": ["id_contrato"], "alias": {"id_contrato": ["codigo_cliente"]},
        "columnas": {"id_contrato": "id", "riesgo_contrato": "prob", "nivel": "texto?", "grupo": "grupo",
                     "proxima_cuota": "texto?", "riesgo_proxima": "prob?", "motivo_principal": "texto",
                     "otros_motivos": "texto?", "meta_de_rescate": "texto?", "riesgo_con_meta": "prob?",
                     "ruta_de_rescate": "texto?", "accion": "texto"},
        "opcionales": {"tipo_alerta": "texto?", "caida_sostenida": "si_no?"}},
    "sorpresas.csv": {
        "obligatorio": False, "clave": ["id_contrato"], "alias": {"id_contrato": ["codigo_cliente"]},
        "columnas": {"id_contrato": "id", "riesgo_contrato": "prob", "nivel": "texto?", "proxima_cuota": "texto?",
                     "senal_principal": "texto", "otras_senales": "texto?", "accion": "texto"},
        "opcionales": {"tipo_alerta": "texto?"}},
    "prediccion_por_cuota.csv": {
        "obligatorio": True, "clave": ["cli", "n_cuota"], "alias": {"cli": ["codigo_cliente", "id_contrato"]},
        "columnas": {"cli": "id", "n_cuota": "entero", "vence": "fecha", "p": "prob"}},
    "backtest.csv": {
        "obligatorio": True, "clave": ["corte", "modelo"],
        "columnas": {"corte": "texto", "modelo": "texto", "recall_top20": "prob", "pr_auc": "prob?",
                     "brier": "prob?", "moras": "entero"}},
    "backtest_sorpresas.csv": {
        "obligatorio": True, "clave": ["corte"], "extras_numericas": True,
        "columnas": {"corte": "texto", "contratos_al_dia": "entero", "moras": "entero", "azar": "numero",
                     "modelo_principal": "texto?"}},
    "calibracion.csv": {
        "obligatorio": False, "clave": ["nivel"],
        "columnas": {"nivel": "texto", "contratos": "entero", "riesgo_predicho": "prob?", "mora_real": "prob?"}},
    "importancia.csv": {
        "obligatorio": True, "clave": ["variable"], "detectar_importancia": True,
        "columnas": {"variable": "texto", "importancia": "numero"}},
    "equidad.csv": {
        "obligatorio": False, "clave": ["grupo"],
        "columnas": {"grupo": "texto", "n": "entero", "mora_real": "prob?", "alertados": "prob?",
                     "recall": "prob?", "precision": "prob?"}},
    "equidad_noche.csv": {
        "obligatorio": False, "clave": ["pct_noche_ult"],
        "columnas": {"pct_noche_ult": "texto", "mora_real": "prob?", "alertados": "prob?", "riesgo_medio": "prob?"}},
    # Salidas de auditoría del cuaderno v18. oof_validacion trae resultados por cliente: solo se guardan agregados.
    "oof_validacion.csv": {
        "obligatorio": False, "clave": ["cli", "corte"], "alias": {"cli": ["codigo_cliente", "id_contrato"]},
        "columnas": {"cli": "id", "corte": "fecha", "y": "entero", "p_solo_pagos": "prob",
                     "top20_solo_pagos": "entero"},
        "opcionales": {"p_pagos_gps": "prob?", "top20_pagos_gps": "entero?", "peso": "numero?",
                       "evento_ganado_gps": "entero?", "evento_perdido_gps": "entero?"}},
    "incertidumbre_gps.csv": {
        "obligatorio": False, "clave": [""], "columnas": {"": "texto", "valor": "texto"}},
    "pruebas_fuga.csv": {
        "obligatorio": False, "clave": ["prueba"],
        "columnas": {"prueba": "texto", "pasan": "entero", "cortes": "entero"}},
    "gps_semanal_resumen.csv": {
        # Resumen semanal opcional: solo se cargan estas columnas; cualquier otra se descarta.
        "obligatorio": False, "clave": ["unidad", "semana"], "descartar_extras": True,
        "columnas": {"unidad": "id", "semana": "texto", "km": "numero?", "horas": "numero?"},
        "opcionales": {"puntos": "numero?"}},
}


def _es_numerica(celdas: list[str]) -> bool:
    llenas = [c for c in celdas if not vacio(c)]
    try:
        return bool(llenas) and all(math.isfinite(float(c.replace(",", "."))) for c in llenas)
    except ValueError:
        return False


def _columnas_de_importancia(encabezados: list[str], filas: list[list[str]], avisos: list[str]) -> list[str]:
    """Cada librería nombra distinto estas dos columnas: se reconocen por nombre o por su contenido."""
    nombres = [normalizar(c) for c in encabezados]
    numericas = [_es_numerica([f[i] for f in filas if i < len(f)]) for i in range(len(encabezados))]
    indices = range(len(encabezados))

    def elegir(alias, candidatas):
        por_nombre = next((i for a in alias for i, n in enumerate(nombres) if n == a), None)
        return por_nombre if por_nombre is not None else next(iter(candidatas), None)

    variable = elegir(["variable", "feature", "feature id", "feature_id", "senal", "caracteristica"],
                      [i for i in indices if not numericas[i]])
    otras = [i for i in indices if numericas[i] and i != variable]
    valor = elegir(["importancia", "importance", "importances", "importance_mean", "gain"],
                   sorted(otras, key=lambda i: not nombres[i]))  # el índice sin nombre va al final
    if variable is None or valor is None:
        return encabezados
    salida = list(encabezados)
    if salida[valor] != "importancia":
        avisos.append("importancia.csv: la columna de importancia se reconoció por su contenido o un nombre equivalente.")
    salida[variable], salida[valor] = "variable", "importancia"
    return salida


def revisar_privacidad(archivo: str, encabezados) -> None:
    for encabezado in encabezados:
        partes = set(re.split(r"[^a-z]+", normalizar(encabezado or "")))
        if partes & COLUMNAS_PROHIBIDAS:
            raise ErrorDeDatos(
                f"{archivo}: la columna '{encabezado}' podría ubicar o identificar a una persona. "
                "Quítala del archivo antes de importar."
            )


def leer_csv(ruta: Path, avisos: list[str], contrato: str | None = None) -> list[dict]:
    """Lee y valida un archivo del contrato de datos. Devuelve filas ya convertidas."""
    nombre = contrato or ruta.name.lower()
    regla = ARCHIVOS[nombre]
    try:
        contenido = ruta.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise ErrorDeDatos(f"{nombre}: no está en UTF-8. Vuelve a descargarlo desde Kaggle.") from error
    lineas = contenido.splitlines()
    if not lineas:
        raise ErrorDeDatos(f"{nombre}: el archivo está vacío.")
    separador = ";" if lineas[0].count(";") > lineas[0].count(",") else ","
    lector = csv.reader(lineas if '"' not in contenido else contenido.splitlines(keepends=True), delimiter=separador)
    tabla = [f for f in lector if any(c.strip() for c in f)]
    encabezados = [c.strip() for c in tabla[0]]
    if not regla.get("descartar_extras"):
        revisar_privacidad(nombre, encabezados)

    if regla.get("detectar_importancia"):
        encabezados = _columnas_de_importancia(encabezados, tabla[1:], avisos)
    for oficial, otros in regla.get("alias", {}).items():  # nombres alternativos de una misma columna
        if oficial not in encabezados:
            posicion_alias = next((i for o in otros for i, c in enumerate(encabezados) if normalizar(c) == o), None)
            if posicion_alias is not None:
                encabezados[posicion_alias] = oficial
    faltan = [c for c in regla["columnas"] if c not in encabezados]
    if faltan:
        aceptadas = [f"{c} (o {', '.join(regla['alias'][c])})" if c in regla.get("alias", {}) else c for c in faltan]
        raise ErrorDeDatos(f"{nombre}: faltan las columnas {aceptadas}. Se encontraron: {citar(encabezados)}")

    columnas = dict(regla["columnas"])
    columnas.update({c: t for c, t in regla.get("opcionales", {}).items() if c in encabezados})
    sobran = [c for c in encabezados if c not in columnas and c]
    if regla.get("extras_numericas"):
        columnas.update({c: "numero?" for c in sobran})
    elif sobran:
        avisos.append(f"{nombre}: se descartan {len(sobran)} columna(s) que la app no usa: {citar(sobran)}")

    posicion = {c: encabezados.index(c) for c in columnas}
    salida, errores, vistas = [], [], set()
    for numero, celdas in enumerate(tabla[1:], start=2):
        fila = {}
        for columna, tipo in columnas.items():
            crudo = celdas[posicion[columna]] if posicion[columna] < len(celdas) else ""
            if vacio(crudo):
                if not tipo.endswith("?"):
                    errores.append(f"fila {numero}, columna '{columna}': está vacía")
                fila[columna] = None
                continue
            try:
                fila[columna] = TIPOS[tipo.rstrip("?")](crudo)
            except ValueError as error:
                detalle = str(error) if str(error).startswith(("se esperaba", "grupo")) else "valor no válido"
                errores.append(f"fila {numero}, columna '{columna}' = {citar(crudo[:40])}: {detalle}")
        clave = tuple(fila.get(c) for c in regla["clave"])
        if clave in vistas:
            errores.append(f"fila {numero}: repetida para {regla['clave']}")
        vistas.add(clave)
        salida.append(fila)
        if len(errores) >= 6:
            break
    if errores:
        raise ErrorDeDatos(f"{nombre}:\n  - " + "\n  - ".join(errores[:6]))
    if not salida and regla["obligatorio"]:
        raise ErrorDeDatos(f"{nombre}: no tiene filas.")
    return salida
