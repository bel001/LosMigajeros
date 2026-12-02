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


def importe_en_mora(probabilidades: list[float], cuota: float | None) -> float | None:
    """Importe que se espera que esté en mora: suma de (probabilidad de cada cuota × cuota semanal).

    No es una pérdida definitiva: una cuota en mora puede pagarse después. Sin datos, no se inventa nada.
    """
    if cuota is None or not probabilidades:
        return None
    return round(sum(probabilidades) * cuota, 2)


def terminos_en(texto: str, prohibidos: list[str]) -> list[str]:
    limpio = normalizar(texto)
    return [t for t in prohibidos if normalizar(t) in limpio]


DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "set", "oct", "nov", "dic"]


def fecha_de(valor: str | None) -> dt.date | None:
    for formato in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(str(valor).strip(), formato).date()
        except ValueError:
            continue
    return None


def dia_corto(fecha: dt.date) -> str:
    return f"{DIAS[fecha.weekday()]} {fecha.day} {MESES[fecha.month - 1]}"


def texto_cuota(valor: str | None) -> str | None:
    """Fecha AAAA-MM-DD -> 'vie 27 nov'; '12' -> 'cuota N° 12'; otro texto se muestra tal cual."""
    if not valor:
        return None
    valor = str(valor).strip()
    if re.fullmatch(r"\d+(\.0)?", valor):
        return f"cuota N° {int(float(valor))}"
    fecha = fecha_de(valor)
    return dia_corto(fecha) if fecha else valor


def ventana_de_contacto(proxima_cuota: str | None, grupo_piloto: str | None, cfg: dict):
    """(desde, hasta) para contactar a un contrato al día; (None, None) si no hay fecha de vencimiento."""
    vence = fecha_de(proxima_cuota)
    if vence is None:
        return None, None
    c = cfg["contacto"]
    desde, hasta = (c["actual"], c["actual"]) if grupo_piloto == "control" else (c["pulse_desde"], c["pulse_hasta"])
    return vence - dt.timedelta(days=desde), vence - dt.timedelta(days=hasta)


def inicio_del_plan(corte: str) -> dt.date:
    """El lunes del corte, o el siguiente si el corte no cae en lunes."""
    fecha = dt.date.fromisoformat(corte)
    return fecha + dt.timedelta(days=(7 - fecha.weekday()) % 7)


def texto_contacto(pestana: str, proxima_cuota: str | None, grupo_piloto: str | None, cfg: dict,
                   corte: str | None = None, hoy: dt.date | None = None) -> str:
    """`hoy` es la fecha operativa; sin ella se usa el lunes en que empieza el plan del corte."""
    if pestana == "atrasados":
        return f"cuanto antes (en mora desde el día {cfg['reglas']['mora_operativa_desde_dia']})"
    c = cfg["contacto"]
    desde, hasta = ventana_de_contacto(proxima_cuota, grupo_piloto, cfg)
    if desde and (corte or hoy):
        inicio = hoy or inicio_del_plan(corte)
        if hasta < inicio:  # la ventana se cerró antes de poder llamar
            return f"lo antes posible (vence el {dia_corto(fecha_de(proxima_cuota))})"
        if desde < inicio < hasta or desde < inicio == hasta and grupo_piloto != "control":
            return f"a más tardar el {dia_corto(hasta)}"
    if grupo_piloto == "control":
        return f"el {dia_corto(desde)} (un día antes)" if desde else "el día anterior al vencimiento"
    if desde is None:
        return f"{c['pulse_hasta']} a {c['pulse_desde']} días antes del vencimiento"
    return f"entre el {dia_corto(desde)} y el {dia_corto(hasta)}"


CAIDA_SOSTENIDA = "Ofrecer refinanciamiento o fraccionar la cuota. Requiere revisión de un supervisor."


def resumen_capacidad(alertas: int, por_dia: int) -> str:
    """'99 alertas = 2,5 días de un ejecutivo'."""
    dias = f"{alertas / por_dia:.1f}".replace(".", ",").removesuffix(",0")
    return f"{alertas} alertas = {dias} {'día' if dias == '1' else 'días'} de un ejecutivo"
