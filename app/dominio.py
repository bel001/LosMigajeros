"""Reglas del producto, sin base de datos ni web: niveles, porcentajes, ruta de rescate, dinero."""
from __future__ import annotations

import datetime as dt
import re
import unicodedata

NIVELES = ("Muy alto", "Alto", "Medio", "Bajo")
TOPE_VISIBLE = 0.95
_PCT = r"(?:(?:más de|menos de|[<>])\s*)?\d+(?:[.,]\d+)?\s*%"


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes ni espacios repetidos (para comparar encabezados y valores)."""
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", str(texto)) if not unicodedata.combining(c))
    return " ".join(sin_tildes.lower().split())


def nivel(probabilidad: float, cortes: dict) -> str:
    if probabilidad >= cortes["muy_alto"]:
        return "Muy alto"
    if probabilidad >= cortes["alto"]:
        return "Alto"
    if probabilidad >= cortes["medio"]:
        return "Medio"
    return "Bajo"


def porcentaje(probabilidad: float | None) -> str | None:
    """Texto para el detalle. Nunca muestra certeza: tope en 'más de 95 %'."""
    if probabilidad is None:
        return None
    if probabilidad > TOPE_VISIBLE:
        return "más de 95 %"
    if probabilidad < 0.01:
        return "menos de 1 %"
    return f"{round(100 * probabilidad)} %"


def barra(probabilidad: float | None) -> float | None:
    return None if probabilidad is None else min(probabilidad, TOPE_VISIBLE)


def tope_porcentajes(texto: str | None) -> str | None:
    """Aplica el tope también a porcentajes escritos dentro de textos importados."""
    if not texto:
        return texto

    def reemplazo(m: re.Match) -> str:
        return "más de 95 %" if float(m.group(1).replace(",", ".")) > 95 else m.group(0)

    return re.sub(r"(?:más de\s*|[>]\s*)?(\d+(?:[.,]\d+)?)\s*%", reemplazo, texto)


def sin_porcentajes(texto: str | None) -> str | None:
    """Versión para las tarjetas de la bandeja, donde no se muestran porcentajes."""
    if not texto:
        return texto
    t = re.sub(r"\s*\([^()]*\d\s*%[^()]*\)", "", texto)                        # "(46 %)"
    t = re.sub(rf"\s*(?::|→|->|=>)\s*{_PCT}", "", t)                           # ": 46 %"
    t = re.sub(rf"\b(?:el|un|del)\s+{_PCT}\s+de\b", "parte de", t, flags=re.I)  # "el 75 % de"
    t = re.sub(rf"{_PCT}", "", t)
    return " ".join(t.split()).strip(" :;,-")


def parsear_ruta(texto: str | None) -> list[dict] | None:
    """'pagar 1 cuota: 74% → ponerse al día: 61%' -> [{paso, riesgo}]. None si no se entiende."""
    if not texto or not texto.strip():
        return None
    pasos = []
    for parte in re.split(r"\s*(?:→|->|=>)\s*", texto.strip()):
        m = re.match(r"^(?P<paso>.+?)\s*:\s*(?:(?:más de|menos de|[<>])\s*)?(?P<pct>\d+(?:[.,]\d+)?)\s*%\.?$", parte.strip())
        if not m:
            return None
        riesgo = float(m.group("pct").replace(",", ".")) / 100
        if riesgo > 1:
            return None
        pasos.append({"paso": m.group("paso").strip(), "riesgo": riesgo})
    return pasos


def separar_lista(texto: str | None) -> list[str]:
    """Motivos o señales secundarias, separados por ' · ' (también se aceptan ';' y '|')."""
    return [p.strip() for p in re.split(r"\s*[;|]\s*|\s+[·•]\s+", texto or "") if p.strip()]


def perdida_esperada(probabilidad: float | None, cuota: float | None, cuotas_ventana: int | None) -> float | None:
    """probabilidad × cuota semanal × cuotas de la ventana. Sin algún dato, no se inventa nada."""
    if probabilidad is None or cuota is None or not cuotas_ventana:
        return None
    return round(probabilidad * cuota * cuotas_ventana, 2)


def terminos_en(texto: str, prohibidos: list[str]) -> list[str]:
    limpio = normalizar(texto)
    return [t for t in prohibidos if normalizar(t) in limpio]


DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "set", "oct", "nov", "dic"]


def texto_cuota(valor: str | None) -> str | None:
    """'2026-11-27' -> 'vie 27 nov'; '12' -> 'cuota N° 12'; otro texto se muestra tal cual."""
    if not valor:
        return None
    valor = str(valor).strip()
    if re.fullmatch(r"\d+(\.0)?", valor):
        return f"cuota N° {int(float(valor))}"
    for formato in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y"):
        try:
            fecha = dt.datetime.strptime(valor, formato)
        except ValueError:
            continue
        return f"{DIAS[fecha.weekday()]} {fecha.day} {MESES[fecha.month - 1]}"
    return valor
