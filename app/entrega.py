"""Llena la plantilla oficial con las probabilidades:  python -m app.entrega --plantilla <ruta>

Solo cambia las celdas de la columna de probabilidad. Orden, columnas, fecha_corte, separador,
comillas, saltos de línea y codificación quedan como en la plantilla. No muestra datos de clientes.
"""
from __future__ import annotations

import argparse
import csv
import io
import math
import re
import sys
from pathlib import Path

from openpyxl import load_workbook

from app import cargar_config, carpeta_local, db, reglas, ruta_base
from app.dominio import normalizar
from app.esquema import _id

SALIDA = "ENTREGA_FINAL.csv"


def _campos(linea: str, separador: str) -> list[str]:
    """Divide una línea conservando cada campo tal cual (con sus comillas)."""
    campos, actual, entre_comillas = [], "", False
    for letra in linea:
        if letra == '"':
            entre_comillas = not entre_comillas
        if letra == separador and not entre_comillas:
            campos.append(actual)
            actual = ""
        else:
            actual += letra
    return [*campos, actual]


def _limpio(campo: str) -> str:
    return campo.strip().strip('"').strip()


def _columna(encabezados: list[str], condicion, nombre: str) -> int:
    candidatas = [i for i, c in enumerate(encabezados) if condicion(normalizar(c))]
    if len(candidatas) != 1:
        raise ValueError(f"La plantilla debe tener exactamente una columna de {nombre}.")
    return candidatas[0]


def llenar(plantilla: bytes, probabilidades: dict[str, str]) -> tuple[bytes, dict]:
    """Devuelve (contenido nuevo, verificación). `probabilidades`: código -> texto de la probabilidad."""
    codificacion = "utf-8-sig" if plantilla.startswith(b"\xef\xbb\xbf") else "utf-8"
    try:
        texto = plantilla.decode(codificacion)
    except UnicodeDecodeError:
        codificacion = "latin-1"
        texto = plantilla.decode(codificacion)
    lineas = texto.splitlines(keepends=True)
    if not lineas:
        raise ValueError("La plantilla está vacía.")
    partes = [(l.rstrip("\r\n"), l[len(l.rstrip("\r\n")):]) for l in lineas]
    separador = max(";,\t|", key=partes[0][0].count)
    encabezados = [_limpio(c) for c in _campos(partes[0][0], separador)]
    col_codigo = _columna(encabezados, lambda c: "codigo" in c or c == "id_contrato", "código de cliente")
    col_prob = _columna(encabezados, lambda c: "prob" in c, "probabilidad")

    filas = [(_campos(cuerpo, separador), fin) for cuerpo, fin in partes[1:] if cuerpo.strip()]
    if any(len(campos) != len(encabezados) for campos, _ in filas):
        raise ValueError("Hay filas de la plantilla con un número de columnas distinto al encabezado.")
    # Si la plantilla trae valores de muestra, se imitan su separador decimal y sus decimales.
    muestras = [v for campos, _ in filas if (v := _limpio(campos[col_prob]))]
    decimal = "," if any("," in v for v in muestras) else "."
    largos = {len(re.split(r"[.,]", v)[1]) for v in muestras if re.fullmatch(r"\d+[.,]\d+", v)}
    # Un valor de relleno como 0.5 no define precisión: solo se redondea si la plantilla usa 2 o más decimales.
    decimales = largos.pop() if len(largos) == 1 and max(largos) >= 2 else None

    sin_coincidencia, usados, nuevas, valores = 0, [], [partes[0][0] + partes[0][1]], []
    iterador = iter(filas)
    for cuerpo, fin in partes[1:]:
        if not cuerpo.strip():
            nuevas.append(cuerpo + fin)
            continue
        campos, _ = next(iterador)
        codigo = _id(_limpio(campos[col_codigo]))
        usados.append(codigo)
        crudo = probabilidades.get(codigo)
        if crudo is None:
            sin_coincidencia += 1
        else:
            numero = float(crudo)
            valores.append(numero)
            escrito = f"{numero:.{decimales}f}" if decimales else crudo
            escrito = escrito.replace(".", decimal)
            entre = campos[col_prob].strip().startswith('"') or separador in escrito
            campos[col_prob] = f'"{escrito}"' if entre else escrito
        nuevas.append(separador.join(campos) + fin)

    salida = "".join(nuevas)
    formato = f"decimal '{decimal}', " + (f"{decimales} decimales como la plantilla (se redondea)"
                                          if decimales else "con los decimales de entrega.csv")
    celdas = [_limpio(c) for cuerpo in salida.splitlines()[1:] if cuerpo.strip() for c in _campos(cuerpo, separador)]
    verificacion = {
        "formato": formato, "filas": len(filas),
        "codigos_coinciden": sin_coincidencia == 0 and len(set(usados)) == len(usados)
                             and set(usados) == set(probabilidades),
        "sin_coincidencia_en_plantilla": sin_coincidencia,
        "codigos_de_entrega_que_faltan_en_plantilla": len(set(probabilidades) - set(usados)),
        "celdas_vacias": sum(c == "" for c in celdas),
        "probabilidades_en_rango": len(valores) == len(filas)
                                   and all(math.isfinite(v) and 0 <= v <= 1 for v in valores),
    }
    return salida.encode(codificacion), verificacion


def leer_probabilidades(ruta: Path) -> dict[str, str]:
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        lector = csv.DictReader(f)
        columna = next((c for c in ("codigo_cliente", "id_contrato") if c in (lector.fieldnames or [])), None)
        if columna is None or "probabilidad" not in lector.fieldnames:
            raise ValueError("entrega.csv debe tener codigo_cliente (o id_contrato) y probabilidad.")
        filas = [(_id(f[columna]), f["probabilidad"].strip()) for f in lector]
    if len({c for c, _ in filas}) != len(filas):
        raise ValueError("entrega.csv tiene códigos repetidos.")
    return dict(filas)


def buscar_plantilla(carpeta: Path) -> Path:
    """La plantilla oficial es el archivo con «plantilla» en el nombre. Nunca se inventa una."""
    candidatas = [p for p in carpeta.glob("*") if p.is_file() and "plantilla" in p.name.lower()
                  and p.suffix.lower() in (".csv", ".xlsx")]
    if len(candidatas) != 1:
        nombres = [p.name for p in candidatas] or "ninguna"
        raise ValueError(f"No hay una única plantilla oficial en {carpeta.name}/ (encontradas: {nombres}). "
                         "Copia ahí el archivo con «plantilla» en el nombre o indícalo con --plantilla.")
    return candidatas[0]


def leer_plantilla(ruta: Path) -> bytes:
    """Contenido CSV de la plantilla; una plantilla .xlsx se pasa a CSV con su orden y sus columnas."""
    if ruta.suffix.lower() != ".xlsx":
        return ruta.read_bytes()
    libro = load_workbook(ruta, read_only=True, data_only=True)
    try:
        salida = io.StringIO()
        escritor = csv.writer(salida, lineterminator="\n")
        for fila in libro.worksheets[0].iter_rows(values_only=True):
            if any(c is not None for c in fila):
                escritor.writerow(["" if c is None else c.strftime("%Y-%m-%d") if hasattr(c, "strftime") else c
                                   for c in fila])
        return salida.getvalue().encode("utf-8")
    finally:
        libro.close()


def carpeta_importada(cfg: dict) -> Path:
    """La carpeta de la última importación real; si no se conoce, datos_locales/kaggle."""
    base = ruta_base(cfg)
    if base.exists():
        with db.conectar(base) as conexion:
            meta = db.leer_meta(conexion)
        if meta.get("origen") == "real" and meta.get("carpeta"):
            return Path(meta["carpeta"])
    return carpeta_local(cfg) / "kaggle"


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plantilla", type=Path)
    parser.add_argument("--entrega", type=Path)
    parser.add_argument("--salida", type=Path)
    parser.add_argument("--filas", type=int, default=None, help="número de filas esperado (default en config.yaml)")
    args = parser.parse_args(argumentos)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfg = cargar_config()
    filas_esperadas = args.filas if args.filas is not None else reglas.obtener(cfg)["alertas"]["contratos_esperados"]
    local = carpeta_local(cfg)
    try:
        plantilla = args.plantilla or buscar_plantilla(local)
        destino = args.salida or local / SALIDA
        if destino.resolve() == plantilla.resolve():
            raise ValueError("La salida no puede ser la propia plantilla.")
        entrega = args.entrega or carpeta_importada(cfg) / "entrega.csv"
        contenido, v = llenar(leer_plantilla(plantilla), leer_probabilidades(entrega))
    except (ValueError, OSError) as error:
        print(f"No se creó el archivo. {error}", file=sys.stderr)
        return 1
    correcto = (v["filas"] == filas_esperadas and v["codigos_coinciden"] and v["celdas_vacias"] == 0
                and v["probabilidades_en_rango"])
    si_no = lambda b: "sí" if b else "NO"
    print(f"Filas: {v['filas']} (esperadas {filas_esperadas}) -> {si_no(v['filas'] == filas_esperadas)}")
    print(f"Todos los códigos coinciden: {si_no(v['codigos_coinciden'])}"
          + ("" if v["codigos_coinciden"] else
             f" (sin dato: {v['sin_coincidencia_en_plantilla']}; faltan en la plantilla: "
             f"{v['codigos_de_entrega_que_faltan_en_plantilla']})"))
    print(f"Sin celdas vacías: {si_no(v['celdas_vacias'] == 0)}")
    print(f"Todas las probabilidades entre 0 y 1: {si_no(v['probabilidades_en_rango'])}")
    if not correcto:
        print("No se creó el archivo porque una verificación falló.", file=sys.stderr)
        return 1
    destino.write_bytes(contenido)
    print(f"Creado: {destino.parent.name}/{destino.name} ({v['formato']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
