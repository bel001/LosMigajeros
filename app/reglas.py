"""Reglas de negocio centralizadas (sección `reglas` de config.yaml).

Cuando Millennium anuncie el cambio de regla, se edita ESA sección y se vuelve a importar la salida del cuaderno
generada con la misma regla. Ningún módulo repite estos valores.
"""
from __future__ import annotations

import copy
import datetime as dt
import math
from pathlib import Path

import yaml

from app.dominio import normalizar

REDONDEOS = {"arriba": lambda x: math.ceil(x - 1e-9), "abajo": lambda x: math.floor(x + 1e-9),
             "cercano": lambda x: math.floor(x + 0.5)}
AGREGACIONES = ("alguna", "todas", "al_menos_k")
MEDIDAS_FRACCIONADA = ("ultimo_pago", "primer_pago")
PONDERACIONES = (None, "dias_atraso", "monto")
# Filtro de elegibilidad: solo columnas conocidas al corte (nada de pagos posteriores) y comparaciones sin eval.
COLUMNAS_FILTRO = {"codigo_cliente": "texto", "unidad": "texto", "n_cuota": "numero", "vence": "fecha",
                   "comentario": "texto"}
AMBITOS = ("ventana", "historial")
OPERADORES = {
    "==": lambda a, b: a == b, "!=": lambda a, b: a != b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
    "<": lambda a, b: a < b, "<=": lambda a, b: a <= b, "en": lambda a, b: a in b, "no_en": lambda a, b: a not in b,
    "contiene": lambda a, b: b in a, "no_contiene": lambda a, b: b not in a,
}


class ReglasInvalidas(ValueError):
    pass


def validar(cfg: dict) -> dict:
    """Comprueba tipos y rangos al arrancar: una regla mal escrita no debe pasar en silencio."""
    r = cfg.get("reglas")
    if not isinstance(r, dict):
        raise ReglasInvalidas("config.yaml no tiene la sección 'reglas'.")
    problemas = []
    try:
        dt.date.fromisoformat(r["fecha_corte"])
        dt.date.fromisoformat(r["fecha_limite_observacion"])
    except (KeyError, TypeError, ValueError):
        problemas.append("fecha_corte y fecha_limite_observacion deben ser fechas AAAA-MM-DD")
    for clave in ("horizonte_dias", "umbral_evento_dias", "mora_operativa_desde_dia", "cortes_validacion",
                  "top_preventivos"):
        if not isinstance(r.get(clave), int) or r[clave] < 1:
            problemas.append(f"{clave} debe ser un entero positivo")
    esperados = r.get("contratos_esperados")
    if esperados is not None and (not isinstance(esperados, int) or esperados < 1):
        problemas.append("contratos_esperados debe ser un entero positivo o null")
    if not 0 < r.get("fraccion_alertas", 0) <= 1:
        problemas.append("fraccion_alertas debe estar entre 0 y 1")
    if r.get("redondeo_top") not in REDONDEOS:
        problemas.append(f"redondeo_top debe ser uno de {sorted(REDONDEOS)}")
    cuotas = r.get("cuotas_por_contrato")
    if cuotas is not None and (not isinstance(cuotas, int) or cuotas < 1):
        problemas.append("cuotas_por_contrato debe ser un entero positivo o null")
    t = r.get("transformacion")
    if not (isinstance(t, list) and len(t) == 2 and all(isinstance(x, (int, float)) for x in t)
            and 0 <= t[0] and t[1] > 0 and t[0] + t[1] <= 1):
        problemas.append("transformacion debe ser [base, factor] con base + factor <= 1")
    if not r.get("id") or not r.get("version_modelo"):
        problemas.append("faltan id o version_modelo")
    problemas += _validar_evento(r.get("evento")) + _validar_filtro(r.get("filtro_elegibilidad"))
    n = r.get("niveles")
    if not (isinstance(n, dict) and all(isinstance(n.get(k), (int, float)) for k in ("muy_alto", "alto", "medio"))
            and 1 >= n["muy_alto"] > n["alto"] > n["medio"] > 0):
        problemas.append("niveles debe cumplir 1 >= muy_alto > alto > medio > 0")
    if not problemas:
        corte = dt.date.fromisoformat(r["fecha_corte"])
        limite = dt.date.fromisoformat(r["fecha_limite_observacion"])
        if limite < corte + dt.timedelta(days=r["horizonte_dias"]):
            problemas.append("fecha_limite_observacion debe ser igual o posterior a fecha_corte + horizonte_dias")
    if problemas:
        raise ReglasInvalidas("Reglas inválidas en config.yaml: " + "; ".join(problemas))
    return r


def _validar_evento(e) -> list[str]:
    if not isinstance(e, dict):
        return ["falta la sección evento"]
    problemas = []
    if e.get("agregacion") not in AGREGACIONES:
        problemas.append(f"evento.agregacion debe ser uno de {list(AGREGACIONES)}")
    if not isinstance(e.get("k"), int) or e["k"] < 1:
        problemas.append("evento.k debe ser un entero positivo")
    if not isinstance(e.get("refinanciada_es_evento"), bool):
        problemas.append("evento.refinanciada_es_evento debe ser true o false")
    if e.get("fraccionada_se_mide_hasta") not in MEDIDAS_FRACCIONADA:
        problemas.append(f"evento.fraccionada_se_mide_hasta debe ser uno de {list(MEDIDAS_FRACCIONADA)}")
    if e.get("ponderacion") not in PONDERACIONES:
        problemas.append("evento.ponderacion debe ser null, dias_atraso o monto")
    return problemas


def _valor_valido(valor, tipo: str) -> bool:
    if tipo == "numero":
        return isinstance(valor, (int, float)) and not isinstance(valor, bool)
    if tipo == "fecha":
        try:
            dt.date.fromisoformat(str(valor))
            return True
        except ValueError:
            return False
    return isinstance(valor, str)


def _validar_filtro(filtro) -> list[str]:
    if not isinstance(filtro, list):
        return ["filtro_elegibilidad debe ser una lista (vacía = sin filtro)"]
    problemas = []
    for i, c in enumerate(filtro, start=1):
        donde = f"filtro_elegibilidad, condición {i}"
        if not isinstance(c, dict) or not {"columna", "op", "valor"} <= set(c) <= {"columna", "op", "valor", "ambito"}:
            problemas.append(f"{donde}: usa columna, op, valor y, opcional, ambito")
            continue
        tipo, op = COLUMNAS_FILTRO.get(c["columna"]), c["op"]
        if tipo is None:
            problemas.append(f"{donde}: columna debe ser una de {sorted(COLUMNAS_FILTRO)}")
        elif op not in OPERADORES:
            problemas.append(f"{donde}: op debe ser uno de {list(OPERADORES)}")
        elif op in ("contiene", "no_contiene") and (tipo != "texto" or not isinstance(c["valor"], str)):
            problemas.append(f"{donde}: {op} solo compara textos")
        elif op in ("en", "no_en") and not (isinstance(c["valor"], list)
                                            and all(_valor_valido(v, tipo) for v in c["valor"])):
            problemas.append(f"{donde}: {op} necesita una lista de valores de tipo {tipo}")
        elif op not in ("en", "no_en") and not _valor_valido(c["valor"], tipo):
            problemas.append(f"{donde}: el valor debe ser de tipo {tipo}")
        if c.get("ambito", "ventana") not in AMBITOS:
            problemas.append(f"{donde}: ambito debe ser ventana o historial")
    return problemas


def _comparable(valor, tipo: str):
    if tipo == "numero":
        return None if valor is None else float(valor)
    if tipo == "fecha":
        return "" if valor is None else str(valor)[:10]
    return "" if valor is None or valor != valor else normalizar(str(valor))     # valor != valor: NaN


def cumple(condicion: dict, fila: dict) -> bool:
    """¿La cuota cumple la condición? `fila` usa los nombres de COLUMNAS_FILTRO. Un dato ausente no es igual a nada."""
    tipo = COLUMNAS_FILTRO[condicion["columna"]]
    a = _comparable(fila.get(condicion["columna"]), tipo)
    referencia = condicion["valor"]
    b = ([_comparable(v, tipo) for v in referencia] if isinstance(referencia, list)
         else _comparable(referencia, tipo))
    if a is None or a != a:
        return condicion["op"] in ("!=", "no_en")
    return bool(OPERADORES[condicion["op"]](a, b))


def usa_columna(cfg: dict, columna: str) -> bool:
    return any(c["columna"] == columna for c in cfg["reglas"]["filtro_elegibilidad"])


def elegibles(ventana: list[dict], historial: list[dict], cfg: dict) -> list[dict]:
    """Las cuotas de la ventana de un contrato que cuentan según el filtro ([] = contrato no elegible).

    Condiciones de «ventana»: cada cuota a predecir debe cumplirlas. Condiciones de «historial»: todas las cuotas
    anteriores al corte deben cumplirlas.
    """
    filtro = cfg["reglas"]["filtro_elegibilidad"]
    de_historial = [c for c in filtro if c.get("ambito") == "historial"]
    if any(not cumple(c, f) for c in de_historial for f in historial):
        return []
    de_ventana = [c for c in filtro if c.get("ambito", "ventana") == "ventana"]
    return [f for f in ventana if all(cumple(c, f) for c in de_ventana)]


def agregar(probabilidades, cfg: dict) -> float:
    """Probabilidad del contrato a partir de las de sus cuotas (supone independencia entre ellas)."""
    ps = [min(max(float(p), 0.0), 1.0) for p in probabilidades]
    e = cfg["reglas"]["evento"]
    if e["agregacion"] == "todas":
        return math.prod(ps) if ps else 0.0
    if e["agregacion"] == "alguna":
        return 1 - math.prod(1 - p for p in ps)
    # Al menos k: distribución del número de cuotas con evento.
    cuenta = [1.0]
    for p in ps:
        cuenta = [(cuenta[i] * (1 - p) if i < len(cuenta) else 0) + (cuenta[i - 1] * p if i else 0)
                  for i in range(len(cuenta) + 1)]
    return min(sum(cuenta[e["k"]:]), 1.0)


def evento_contrato(resultados, cfg: dict) -> bool:
    e = cfg["reglas"]["evento"]
    resultados = [bool(r) for r in resultados]
    if e["agregacion"] == "todas":
        return bool(resultados) and all(resultados)
    return sum(resultados) >= (e["k"] if e["agregacion"] == "al_menos_k" else 1)


def dias_de_observacion(cfg: dict) -> int:
    """Días entre el corte y la fecha límite de observación."""
    r = cfg["reglas"]
    return (dt.date.fromisoformat(r["fecha_limite_observacion"]) - dt.date.fromisoformat(r["fecha_corte"])).days


def opciones_evento(cfg: dict, inicio: dt.date | None = None) -> dict:
    """Argumentos para `eventos.evento_cuota`. `inicio`: primer día de la ventana que se juzga (aplica el límite
    de observación a la misma distancia que en el corte oficial)."""
    e = cfg["reglas"]["evento"]
    limite = None if inicio is None else (inicio + dt.timedelta(days=dias_de_observacion(cfg) - 1)).isoformat()
    return {"refinanciada_es_evento": e["refinanciada_es_evento"],
            "primer_pago": e["fraccionada_se_mide_hasta"] == "primer_pago", "limite_observacion": limite}


def textos(cfg: dict) -> dict:
    """Cómo se nombra la regla vigente en pantallas y salidas: nunca se escribe a mano."""
    r, e = cfg["reglas"], cfg["reglas"]["evento"]
    u, pct = r["umbral_evento_dias"], f"{100 * r['fraccion_alertas']:g}"
    cuantas = {"alguna": "alguna cuota", "todas": "todas las cuotas",
               "al_menos_k": f"al menos {e['k']} cuota(s)"}[e["agregacion"]]
    evento = f"{cuantas} de la ventana con {u} o más días de atraso, o impaga al {r['fecha_limite_observacion']}"
    if e["refinanciada_es_evento"]:
        evento += "; las refinanciadas cuentan como evento"
    if e["fraccionada_se_mide_hasta"] == "primer_pago":
        evento += "; las cuotas en partes se miden hasta el primer pago"
    ponderada = {None: "", "dias_atraso": " (ponderada por días de atraso)", "monto": " (ponderada por monto)"}
    filtro = "; ".join(
        f"{c['columna']} {c['op']} {c['valor']}" + (" (en todo el historial)" if c.get("ambito") == "historial" else "")
        for c in r["filtro_elegibilidad"])
    return {"evento_corto": f"{u}+ días de atraso", "evento": evento, "alertas": f"{pct} % de mayor riesgo",
            "porcentaje_alertas": f"{pct} %", "filtro": filtro or "sin filtro",
            "metrica": "parte de los eventos que queda entre las alertas" + ponderada[e["ponderacion"]]}


def _fundir(base: dict, cambios: dict, donde: str) -> dict:
    """Sobrescribe solo claves que ya existen: un nombre mal escrito en un preset no debe pasar en silencio."""
    desconocidas = sorted(set(cambios) - set(base))
    if desconocidas:
        raise ReglasInvalidas(f"{donde}: parámetros desconocidos {desconocidas}.")
    for clave, valor in cambios.items():
        if isinstance(base[clave], dict) and isinstance(valor, dict):
            base[clave] = _fundir(base[clave], valor, donde)
        else:
            base[clave] = valor
    return base


def con_preset(cfg: dict, ruta: str | Path) -> dict:
    """Copia de la configuración con las reglas de un preset de reglas/ encima de las de config.yaml."""
    ruta = Path(ruta)
    try:
        preset = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise ReglasInvalidas(f"No se pudo leer el preset {ruta.name} ({type(error).__name__}).") from error
    if not isinstance(preset, dict) or set(preset) != {"reglas"} or not isinstance(preset["reglas"], dict):
        raise ReglasInvalidas(f"{ruta.name}: un preset tiene una única sección 'reglas'.")
    nueva = copy.deepcopy(cfg)
    nueva["reglas"] = _fundir(nueva["reglas"], preset["reglas"], ruta.name)
    validar(nueva)
    return nueva


def alertas(total: int, cfg: dict) -> int:
    """Número de alertas oficiales: la fracción del ranking, con el redondeo de la regla vigente."""
    r = cfg["reglas"]
    return REDONDEOS[r["redondeo_top"]](r["fraccion_alertas"] * total)


def publicas(cfg: dict) -> dict:
    """Lo que la interfaz y el agente necesitan saber de la regla vigente."""
    r = cfg["reglas"]
    return {**{k: r[k] for k in (
        "id", "descripcion", "cambio_anunciado_incorporado", "fecha_corte", "horizonte_dias",
        "fecha_limite_observacion", "umbral_evento_dias", "mora_operativa_desde_dia", "fraccion_alertas",
        "redondeo_top", "cuotas_por_contrato", "contratos_esperados", "transformacion", "cortes_validacion",
        "top_preventivos", "niveles", "evento", "filtro_elegibilidad", "version_modelo")}, "textos": textos(cfg)}
