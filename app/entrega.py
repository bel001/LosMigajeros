"""Genera y valida el CSV oficial:  python -m app.entrega

Columnas exactas codigo_cliente,fecha_corte,probabilidad, un contrato elegible por fila. Millennium confirmó que
no hace falta esperar la plantilla; si hay un archivo con «plantilla» en el nombre, se usa su orden y formato y
sirve de verificación adicional. Las probabilidades se copian tal cual de entrega.csv (sin redondear) y los
archivos originales no se modifican. No muestra datos de clientes.

La validación es ESTRUCTURAL: no certifica el modelo.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import math
import re
import sys
from pathlib import Path

from openpyxl import load_workbook

from app import auditoria, cargar_config, carpeta_local, db, excel, reglas, ruta_base
from app.dominio import normalizar
from app.esquema import ARCHIVOS, ErrorDeDatos, _id, leer_csv

SALIDA = "ENTREGA_FINAL.csv"
INFORME = "informe_entrega.md"
COLUMNAS = ["codigo_cliente", "fecha_corte", "probabilidad"]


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


def plantillas(carpeta: Path) -> list[Path]:
    return sorted(p for p in carpeta.glob("*") if p.is_file() and "plantilla" in p.name.lower()
                  and p.suffix.lower() in (".csv", ".xlsx"))


def buscar_plantilla(carpeta: Path) -> Path:
    """La plantilla oficial es el archivo con «plantilla» en el nombre. Nunca se inventa una."""
    candidatas = plantillas(carpeta)
    if len(candidatas) != 1:
        nombres = [p.name for p in candidatas] or "ninguna"
        raise ValueError(f"No hay una única plantilla oficial en {carpeta.name}/ (encontradas: {nombres}). "
                         "Copia ahí el archivo con «plantilla» en el nombre, indícalo con --plantilla o usa "
                         "--sin-plantilla.")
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


def ultima_importacion(cfg: dict) -> tuple[Path, bool]:
    """(carpeta de la última importación, es ficticia). Si no se conoce, datos_locales/kaggle."""
    base = ruta_base(cfg)
    if base.exists():
        with db.conectar(base) as conexion:
            meta = db.leer_meta(conexion)
        if meta.get("carpeta"):
            return Path(meta["carpeta"]), meta.get("origen") == "demo"
    return carpeta_local(cfg) / "kaggle", False


def leer_entrega(ruta: Path) -> list[dict]:
    """Filas de entrega.csv con el texto original de cada celda."""
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        primera = f.readline()
        f.seek(0)
        lector = csv.DictReader(f, delimiter=";" if primera.count(";") > primera.count(",") else ",")
        campos = lector.fieldnames or []
        codigo = next((c for c in ("codigo_cliente", "id_contrato") if c in campos), None)
        if codigo is None or "probabilidad" not in campos or "fecha_corte" not in campos:
            raise ValueError("entrega.csv debe tener codigo_cliente (o id_contrato), fecha_corte y probabilidad.")
        return [{"codigo_cliente": _id(f[codigo] or ""), "fecha_corte": (f["fecha_corte"] or "").strip(),
                 "probabilidad": (f["probabilidad"] or "").strip()} for f in lector]


def canonico(filas: list[dict]) -> bytes:
    salida = io.StringIO()
    escritor = csv.DictWriter(salida, fieldnames=COLUMNAS, lineterminator="\n")
    escritor.writeheader()
    escritor.writerows(filas)
    return salida.getvalue().encode("utf-8")


def _numero(texto: str) -> float | None:
    if not re.fullmatch(r"(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?", texto):
        return None
    valor = float(texto)
    return valor if math.isfinite(valor) else None


def validar(cfg: dict, filas: list[dict], cuotas_excel: list[dict] | None, esperadas: int) -> list[dict]:
    """Verificaciones estructurales del archivo frente a la regla vigente y al Excel oficial."""
    r = cfg["reglas"]
    corte = dt.date.fromisoformat(r["fecha_corte"])
    lista: list[dict] = []

    def anotar(nombre: str, fallas, detalle: str = ""):
        lista.append({"nombre": nombre, "ok": not fallas, "detalle": detalle if fallas else ""})

    codigos = [f["codigo_cliente"] for f in filas]
    probabilidades = [_numero(f["probabilidad"]) for f in filas]
    anotar(f"{esperadas or len(filas)} filas", esperadas is not None and len(filas) != esperadas, f"hay {len(filas)}")
    anotar("Sin códigos duplicados", len(set(codigos)) != len(codigos), f"{len(codigos) - len(set(codigos))} repetidos")
    vacios = sum(not f[c] for f in filas for c in COLUMNAS)
    anotar("Sin valores vacíos", vacios, f"{vacios} celdas")
    otras = sum(f["fecha_corte"] != r["fecha_corte"] for f in filas)
    anotar(f"fecha_corte siempre {r['fecha_corte']}", otras, f"{otras} filas distintas")
    malas = sum(p is None or not 0 <= p <= 1 for p in probabilidades)
    anotar("Probabilidades numéricas entre 0 y 1 con punto decimal", malas, f"{malas} filas")
    if cuotas_excel is None:
        return lista
    por_cliente: dict[str, list[dict]] = {}
    for q in cuotas_excel:
        if q["fecha_esperada"]:
            por_cliente.setdefault(q["cliente"], []).append(
                {**q, "codigo_cliente": q["cliente"], "vence": q["fecha_esperada"]})
    ventana: dict[str, int] = {}
    for cliente, cuotas in por_cliente.items():
        dias = lambda q: (dt.date.fromisoformat(q["vence"]) - corte).days
        elegibles = reglas.elegibles([q for q in cuotas if 0 < dias(q) <= r["horizonte_dias"]],
                                     [q for q in cuotas if dias(q) <= 0], cfg)
        if elegibles:
            ventana[cliente] = len(elegibles)
    faltan, sobran = set(ventana) - set(codigos), set(codigos) - set(ventana)
    anotar(f"Exactamente los {len(ventana)} códigos elegibles del Excel", faltan or sobran,
           f"faltan {len(faltan)}, sobran {len(sobran)}")
    if r["cuotas_por_contrato"] is not None:
        exigidas, filtrado = r["cuotas_por_contrato"], bool(r["filtro_elegibilidad"])
        distintas = sum(n > exigidas if filtrado else n != exigidas for n in ventana.values())
        anotar(f"{'Hasta ' if filtrado else ''}{exigidas} cuotas posteriores al corte por contrato elegible",
               distintas, f"{distintas} contratos con otro número")
    return lista


def _complementarios(cfg: dict, carpeta: Path, filas: list[dict]) -> tuple[list[dict], dict | None]:
    """Coherencia con los demás archivos de la corrida (ranking, cuotas, bandejas) y estado metodológico."""
    presentes = {p.name.lower(): p for p in carpeta.iterdir() if p.is_file()}
    if "prediccion_por_cuota.csv" not in presentes or "backtest.csv" not in presentes:
        return [], auditoria.leer(carpeta)
    avisos: list[str] = []
    tablas = {n: leer_csv(presentes[n], avisos) for n in ARCHIVOS
              if n in presentes and n != "gps_semanal_resumen.csv"}
    contratos = tablas["entrega.csv"]
    declarada = auditoria.leer(carpeta)
    revision = auditoria.revisar(declarada, tablas, contratos[0]["fecha_corte"], contratos, cfg)
    return [{"nombre": v["nombre"], "ok": v["ok"], "detalle": v["detalle"]}
            for v in revision.lista if v["critica"]], declarada


def informe(ruta: Path, filas: list[dict], estructurales: list[dict], coherencia: list[dict], declarada: dict | None,
            origen: Path, salida: bytes, plantilla: Path | None, con_excel: bool) -> None:
    marca = lambda v: f"- {'✅' if v['ok'] else '❌'} {v['nombre']}" + (f" ({v['detalle']})" if v["detalle"] else "")
    a = declarada or {}
    lineas = [
        "# Informe de validación de la entrega", "",
        f"Generado: {dt.datetime.now():%Y-%m-%d %H:%M}",
        f"Filas: {len(filas)} · SHA-256 de entrega.csv de origen: {hashlib.sha256(origen.read_bytes()).hexdigest()}",
        f"SHA-256 del archivo generado: {hashlib.sha256(salida).hexdigest()}",
        f"Plantilla: {plantilla.name if plantilla else 'no usada'} · Excel oficial: "
        f"{'contrastado' if con_excel else 'NO contrastado'}", "",
        "## 1. Validación estructural del archivo", *[marca(v) for v in estructurales], "",
        "## 2. Coherencia con la corrida del cuaderno",
        *([marca(v) for v in coherencia] or ["- No verificada: faltan los archivos complementarios."]), "",
        "## 3. Estado metodológico (no lo certifica esta herramienta)",
        f"- Versión declarada: {a.get('version', 'no declarada')}",
        f"- Estado declarado por el cuaderno: {a.get('estado', 'sin dato')}",
        f"- Origen del GPS: {a.get('gps_origen', 'sin dato')}",
        f"- Cambio de regla: {a.get('cambio_regla', 'sin dato')}", "",
    ]
    ruta.write_text("\n".join(lineas), encoding="utf-8")


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--entrega", type=Path, help="entrega.csv de origen (por defecto, el de la última importación)")
    parser.add_argument("--excel", type=Path, help="Excel oficial de cuotas y pagos")
    parser.add_argument("--sin-excel", action="store_true", help="no contrastar con el Excel (queda anotado)")
    cual = parser.add_mutually_exclusive_group()
    cual.add_argument("--plantilla", type=Path, help="plantilla oficial (por defecto, la de datos_locales/)")
    cual.add_argument("--sin-plantilla", action="store_true",
                      help="no usar ninguna (p. ej. si la regla cambió qué contratos entran)")
    parser.add_argument("--salida", type=Path)
    parser.add_argument("--filas", type=int, help="número de filas esperado (por defecto, el de la regla)")
    parser.add_argument("--regla", type=Path, help="preset de reglas/ con el que se generó la entrega")
    args = parser.parse_args(argumentos)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfg = cargar_config()
    local = carpeta_local(cfg)
    try:
        if args.regla:
            cfg = reglas.con_preset(cfg, args.regla)
        reglas.validar(cfg)
        # La última importación solo se consulta si no se indicó el archivo de origen.
        importada, ficticia = ultima_importacion(cfg) if args.entrega is None else (local / "kaggle", False)
        # Con datos ficticios todo queda en la carpeta de la demo: nunca se pisa una entrega real.
        trabajo = importada if ficticia else local
        if ficticia:
            print("DATOS FICTICIOS: entrega de demostración.")
        origen = args.entrega or importada / "entrega.csv"
        destino = args.salida or trabajo / SALIDA
        plantilla = args.plantilla
        if plantilla is None and not args.sin_plantilla and args.entrega is None and not ficticia and local.is_dir() and any(
                "plantilla" in p.name.lower() for p in local.iterdir() if p.is_file()):
            plantilla = buscar_plantilla(local)
        if destino.resolve() in (origen.resolve(), plantilla and plantilla.resolve()):
            raise ValueError("La salida no puede ser el archivo de origen ni la plantilla.")
        filas = leer_entrega(origen)
        cuotas = None
        if ficticia and args.excel is None:
            print("El Excel ficticio no trae las cuotas posteriores al corte: no se contrastan los elegibles.")
        elif not args.sin_excel:
            ruta_excel = args.excel or excel.buscar_excel(trabajo)
            if ruta_excel is None:
                raise ValueError("No encontré el Excel oficial. Indícalo con --excel o usa --sin-excel.")
            cuotas = excel.leer_excel(ruta_excel, con_comentario=reglas.usa_columna(cfg, "comentario"))
        estructurales = validar(cfg, filas, cuotas, args.filas or cfg["reglas"]["contratos_esperados"])
        coherencia, declarada = _complementarios(cfg, origen.parent, filas) if args.entrega is None else ([], None)
        textos = {f["codigo_cliente"]: f["probabilidad"] for f in filas}
        if plantilla:
            contenido, v = llenar(leer_plantilla(plantilla), textos)
            estructurales.append({"nombre": "Códigos y filas iguales a los de la plantilla",
                                  "ok": v["codigos_coinciden"] and v["filas"] == len(filas),
                                  "detalle": "" if v["codigos_coinciden"] else
                                  f"{v['sin_coincidencia_en_plantilla']} sin dato"})
            muestra = leer_plantilla(plantilla).decode("utf-8-sig", errors="replace").splitlines()
            encabezado = [c.strip().strip('"') for c in re.split(r"[,;\t|]", muestra[0])]
            fechas_p = {l.split(",")[1].strip().strip('"') for l in muestra[1:] if l.count(",") >= 2}
            estructurales.append({"nombre": "La plantilla tiene las columnas y la fecha oficiales",
                                  "ok": encabezado == COLUMNAS and fechas_p <= {cfg["reglas"]["fecha_corte"]},
                                  "detalle": ""})
        else:
            contenido = canonico(sorted(filas, key=lambda f: f["codigo_cliente"]))
    except (ValueError, OSError, ErrorDeDatos, reglas.ReglasInvalidas) as error:
        print(f"No se creó el archivo. {error}", file=sys.stderr)
        return 1
    for v in [*estructurales, *coherencia]:
        print(f"{'OK ' if v['ok'] else 'NO '} {v['nombre']}" + (f" ({v['detalle']})" if v["detalle"] else ""))
    if not all(v["ok"] for v in [*estructurales, *coherencia]):
        print("No se creó el archivo porque una verificación falló.", file=sys.stderr)
        if plantilla and any(not v["ok"] and "plantilla" in v["nombre"].lower() for v in estructurales):
            print(f"La plantilla {plantilla.name} no corresponde a esta entrega. Si la regla cambió, indica la nueva "
                  "con --plantilla o usa --sin-plantilla.", file=sys.stderr)
        return 1
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(contenido)
    releidas = leer_entrega(destino)
    if {f["codigo_cliente"]: f["probabilidad"] for f in releidas} != textos:
        destino.unlink()
        print("No se conservó el archivo: al releerlo no coincide con el origen.", file=sys.stderr)
        return 1
    ruta_informe = destino.parent / INFORME
    informe(ruta_informe, filas, estructurales, coherencia, declarada, origen, contenido, plantilla, cuotas is not None)
    if declarada and declarada.get("estado"):
        print(f"Aviso: el cuaderno declara estado «{declarada['estado']}». Esto no es una aprobación metodológica.")
    print(f"Creado: {destino.parent.name}/{destino.name} · informe: {ruta_informe.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
