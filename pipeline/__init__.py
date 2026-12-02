"""Pipeline de anticipación de atrasos. Aquí vive la carga de configuración."""
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent


def ruta(relativa: str) -> Path:
    """Convierte una ruta de config.yaml en absoluta (relativa a la raíz del proyecto)."""
    p = Path(relativa)
    return p if p.is_absolute() else RAIZ / p


def carpeta_datos(cfg: dict) -> Path:
    clave = {"sintetico": "carpeta_sintetica", "real": "carpeta_real"}
    return ruta(cfg["datos"][clave[cfg["datos"]["origen"]]])


def features_activas(cfg: dict, familia: str) -> list[str]:
    """Features activas de una familia: 'pagos', 'gps' o 'pagos_gps'."""
    if familia == "pagos_gps":
        return features_activas(cfg, "pagos") + features_activas(cfg, "gps")
    return [nombre for nombre, activa in cfg["features"][familia].items() if activa]


def validar_config(cfg: dict) -> None:
    """Falla temprano y con un mensaje claro si una regla quedó mal escrita."""
    if cfg["datos"]["origen"] not in ("sintetico", "real"):
        raise ValueError("datos.origen debe ser 'sintetico' o 'real'")
    if "reto" in cfg:
        reto = cfg["reto"]
        if reto["umbral_dias_atraso"] < 1 or not 0 < reto["fraccion_top"] < 1:
            raise ValueError("Umbral o fracción top del reto inválidos")
        for nombre in ("entregable_1", "entregable_2"):
            regla = reto[nombre]
            k = regla["top_k"]
            if regla["filas"] < 1 or (k is not None and not 1 <= k <= regla["filas"]):
                raise ValueError("Filas o cupo del entregable inválidos")
    reglas = cfg["reglas_negocio"]
    if reglas["umbral_dias_atraso"] < 1 or reglas["horizonte_semanas"] < 1:
        raise ValueError("umbral_dias_atraso y horizonte_semanas deben ser >= 1")
    if not 0 < reglas["pct_top"] < 1 or not 0 <= reglas["pct_medio"] <= 1 - reglas["pct_top"]:
        raise ValueError("pct_top debe estar en (0,1) y pct_top + pct_medio <= 1")

    activas = features_activas(cfg, "pagos_gps")
    if len(activas) > cfg["features"]["max_activas"]:
        raise ValueError(
            f"Hay {len(activas)} features activas y el máximo es {cfg['features']['max_activas']}"
        )
    for familia in ("pagos", "gps"):
        if not features_activas(cfg, familia):
            raise ValueError(f"Activa al menos una feature en features.{familia}")

    algoritmos = cfg["modelo"]["algoritmos_comparar"]
    if cfg["modelo"]["algoritmo_principal"] not in algoritmos:
        raise ValueError("algoritmo_principal debe estar en algoritmos_comparar")

    # Las acciones son gestiones de cobranza: se rechaza cualquier lenguaje de sanción.
    acciones = cfg["acciones"]
    textos = [s["accion"] for s in acciones["segmentos"]] + list(acciones["fuera_del_top"].values())
    for texto in textos:
        prohibidos = [t for t in acciones["terminos_prohibidos"] if t.lower() in texto.lower()]
        if prohibidos:
            raise ValueError(f"Acción no permitida (contiene {prohibidos}): {texto}")


def cargar_config(archivo: str | Path = "config_reto.yaml") -> dict:
    with open(ruta(str(archivo)), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    validar_config(cfg)
    return cfg
