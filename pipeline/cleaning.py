"""Limpieza: unificar columnas y unidades, deduplicar, normalizar rastreadores y marcar sin señal.

IMPORTANTE (anti-fuga): aquí no se calcula ninguna estadística global (medianas, percentiles,
etc.). Cada valor depende solo de su propio reporte, de reportes anteriores o de su propio día,
y de umbrales fijos de config.yaml. Así, limpiar antes de cortar no filtra información futura.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from pipeline import carpeta_datos


@dataclass
class DatosLimpios:
    contratos: pd.DataFrame  # contrato_id, producto, fecha_inicio
    estados: pd.DataFrame    # contrato_id, fecha_medicion, fecha_vencimiento, dias_atraso
    diario: pd.DataFrame     # una fila por contrato y día, con los días sin señal explícitos
    zonas: pd.DataFrame      # contrato_id, fecha, zona, reportes (solo en movimiento)
    informe: dict = field(default_factory=dict)


def leer_crudos(cfg: dict) -> dict[str, pd.DataFrame]:
    """Lee SOLO las columnas declaradas en config.yaml (las columnas trampa ni se cargan)."""
    carpeta = carpeta_datos(cfg)
    tablas = {}
    for nombre, archivo in cfg["datos"]["archivos"].items():
        mapa = {ext: interno for interno, ext in cfg["datos"]["columnas"][nombre].items() if ext}
        camino = carpeta / archivo
        if not camino.exists():
            raise FileNotFoundError(f"No existe {camino}. Revisa datos.origen y datos.archivos.")
        texto = {ext: str for ext, interno in mapa.items()
                 if interno in ("contrato_id", "movimiento", "zona", "modelo_rastreador", "producto")}
        tablas[nombre] = pd.read_csv(camino, usecols=list(mapa), dtype=texto).rename(columns=mapa)
    return tablas


def normalizar_columnas(tabla: pd.DataFrame, mapa_config: dict) -> pd.DataFrame:
    """Para datos ya en memoria: renombra y descarta todo lo no declarado."""
    mapa = {ext: interno for interno, ext in mapa_config.items() if ext}
    return tabla[[c for c in tabla.columns if c in mapa]].rename(columns=mapa)


def normalizar_rastreadores(gps: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Lleva ambos modelos a: hora local, km/h, km, odómetro en km y movimiento booleano."""
    gps = gps.copy()
    gps["fecha_hora"] = pd.to_datetime(gps["fecha_hora"], errors="coerce", format="ISO8601")
    gps = gps.dropna(subset=["contrato_id", "fecha_hora"])
    desconocidos = set(gps["modelo_rastreador"].astype(str).unique()) - set(cfg["rastreadores"])
    if desconocidos:
        raise ValueError(f"Modelos de rastreador sin configurar en 'rastreadores': {sorted(desconocidos)}")

    modelo = gps["modelo_rastreador"].astype(str)
    por_modelo = lambda clave: modelo.map({m: r[clave] for m, r in cfg["rastreadores"].items()}).astype(float)

    gps["fecha_hora"] += pd.to_timedelta(por_modelo("desfase_horas"), unit="h")
    gps["velocidad_kmh"] = pd.to_numeric(gps["velocidad"], errors="coerce") * por_modelo("velocidad_a_kmh")
    gps["distancia_km"] = pd.to_numeric(gps["distancia"], errors="coerce") * por_modelo("distancia_a_km")
    gps["odometro_km"] = pd.to_numeric(gps["odometro"], errors="coerce") * por_modelo("odometro_a_km")

    mov = gps["movimiento"].astype(str).str.strip().str.lower()
    gps["movimiento_flag"] = False
    for m, reglas in cfg["rastreadores"].items():
        valores = [str(v).lower() for v in reglas["valores_en_movimiento"]]
        mascara = modelo == m
        gps.loc[mascara, "movimiento_flag"] = mov[mascara].isin(valores)

    vmax = cfg["limpieza"]["velocidad_max_plausible_kmh"]
    gps.loc[(gps["velocidad_kmh"] < 0) | (gps["velocidad_kmh"] > vmax), "velocidad_kmh"] = np.nan
    columnas = ["contrato_id", "fecha_hora", "velocidad_kmh", "movimiento_flag", "zona",
                "distancia_km", "odometro_km", "modelo_rastreador"]
    return gps[columnas]


def deduplicar(gps: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Un reporte por (contrato, instante): se conserva el más completo, de forma determinista."""
    completitud = gps[["velocidad_kmh", "zona", "distancia_km", "odometro_km"]].notna().sum(axis=1)
    ordenado = gps.assign(_completo=completitud).sort_values(
        ["contrato_id", "fecha_hora", "_completo", "odometro_km", "distancia_km"],
        ascending=[True, True, False, False, False],
        kind="mergesort",
    )
    limpio = ordenado.drop_duplicates(["contrato_id", "fecha_hora"], keep="first").drop(columns="_completo")
    return limpio.reset_index(drop=True), len(gps) - len(limpio)


def derivar_actividad(gps: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Kilómetros y tiempo en movimiento por reporte. No usa 'ignition' ni 'totaldistance'."""
    lim = cfg["limpieza"]
    gps = gps.copy()
    grupo = gps.groupby("contrato_id", sort=False)
    hueco_min = grupo["fecha_hora"].diff().dt.total_seconds() / 60.0
    delta_odo = grupo["odometro_km"].diff()

    maximo = lim["distancia_max_por_reporte_km"]
    distancia_ok = gps["distancia_km"].between(0, maximo)
    odometro_ok = delta_odo.between(0, maximo)
    km = gps["distancia_km"].where(distancia_ok, delta_odo.where(odometro_ok))
    # Tras un silencio largo el incremento mezcla días sin señal: no se atribuye a ningún día.
    tras_silencio = hueco_min > lim["hueco_sin_senal_horas"] * 60
    gps["km"] = km.mask(tras_silencio)

    en_mov = gps["movimiento_flag"] & (gps["velocidad_kmh"] >= lim["velocidad_min_movimiento_kmh"])
    minutos = hueco_min.where(~tras_silencio, lim["minutos_nominales_por_reporte"])
    minutos = minutos.fillna(lim["minutos_nominales_por_reporte"]).clip(upper=lim["minutos_max_por_reporte"])
    gps["en_movimiento"] = en_mov
    gps["horas_mov"] = np.where(en_mov, minutos / 60.0, 0.0)
    nocturno = gps["fecha_hora"].dt.hour.isin(lim["horas_nocturnas"])
    gps["horas_noche"] = np.where(en_mov & nocturno, gps["horas_mov"], 0.0)
    return gps


def agregar_diario(gps: pd.DataFrame, contratos: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Tabla contrato-día con calendario completo. Un día sin reportes es 'sin_senal', nunca 0 km."""
    lim = cfg["limpieza"]
    gps = gps.assign(
        fecha=gps["fecha_hora"].dt.normalize(),
        bloque=gps["fecha_hora"].dt.hour // lim["bloque_cobertura_horas"],
    )
    n_bloques = int(np.ceil(24 / lim["bloque_cobertura_horas"]))
    grupo = gps.groupby(["contrato_id", "fecha"], sort=False)
    diario = pd.DataFrame(
        {
            "reportes": grupo.size(),
            "km": grupo["km"].sum(min_count=1),
            "horas_mov": grupo["horas_mov"].sum(),
            "horas_noche": grupo["horas_noche"].sum(),
            "cobertura": grupo["bloque"].nunique() / n_bloques,
        }
    ).reset_index()

    if gps.empty:
        raise ValueError("No hay reportes GPS válidos")
    primera, ultima = gps["fecha"].min(), gps["fecha"].max()
    calendario = []
    for c in contratos.itertuples():
        desde = max(c.fecha_inicio.normalize(), primera)
        if desde <= ultima:
            calendario.append(
                pd.DataFrame({"contrato_id": c.contrato_id, "fecha": pd.date_range(desde, ultima, freq="D")})
            )
    diario = pd.concat(calendario, ignore_index=True).merge(diario, on=["contrato_id", "fecha"], how="left")
    return marcar_senal(diario, cfg)


def marcar_senal(diario: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Categoriza cada día: 'completa', 'parcial' o 'sin_senal'."""
    lim = cfg["limpieza"]
    diario = diario.copy()
    diario["reportes"] = diario["reportes"].fillna(0).astype(int)
    diario["cobertura"] = diario["cobertura"].fillna(0.0)
    diario["sin_senal"] = diario["reportes"] == 0
    diario["dia_valido"] = (diario["cobertura"] >= lim["cobertura_minima_dia"]) & diario["km"].notna()
    diario["estado_senal"] = np.select(
        [diario["sin_senal"], diario["dia_valido"]], ["sin_senal", "completa"], default="parcial"
    )
    # Sin señal: no se sabe nada del uso. Queda sin dato Y marcado (sin_senal = True).
    diario.loc[diario["sin_senal"], ["km", "horas_mov", "horas_noche"]] = np.nan
    diario["activo"] = diario["dia_valido"] & (diario["km"] >= lim["km_min_dia_activo"])
    return diario


def preparar_contratos(contratos: pd.DataFrame) -> pd.DataFrame:
    # Lista blanca: solo atributos conocidos al firmar (otras columnas podrían reflejar el futuro).
    contratos = contratos[["contrato_id", "producto", "fecha_inicio"]].copy()
    contratos["contrato_id"] = contratos["contrato_id"].astype(str)
    contratos["fecha_inicio"] = pd.to_datetime(contratos["fecha_inicio"])
    return contratos.drop_duplicates("contrato_id").reset_index(drop=True)


def preparar_estados(estados: pd.DataFrame) -> pd.DataFrame:
    estados = estados.copy()
    estados["contrato_id"] = estados["contrato_id"].astype(str)
    estados["fecha_medicion"] = pd.to_datetime(estados["fecha_medicion"]).dt.normalize()
    if "fecha_vencimiento" in estados:
        estados["fecha_vencimiento"] = pd.to_datetime(estados["fecha_vencimiento"]).dt.normalize()
    else:
        estados["fecha_vencimiento"] = pd.NaT
    estados["dias_atraso"] = pd.to_numeric(estados["dias_atraso"], errors="coerce")
    estados = estados.dropna(subset=["fecha_medicion", "dias_atraso"])
    # Si hay dos mediciones el mismo día, se toma la de mayor atraso (conservador).
    estados = estados.sort_values(["contrato_id", "fecha_medicion", "dias_atraso"])
    estados = estados.drop_duplicates(["contrato_id", "fecha_medicion"], keep="last")
    return estados[["contrato_id", "fecha_medicion", "fecha_vencimiento", "dias_atraso"]].reset_index(drop=True)


def limpiar(crudos: dict[str, pd.DataFrame], cfg: dict) -> DatosLimpios:
    contratos = preparar_contratos(crudos["contratos"])
    estados = preparar_estados(crudos["estados"])

    gps = normalizar_rastreadores(crudos["gps"], cfg)
    gps["contrato_id"] = gps["contrato_id"].astype(str)
    gps, n_duplicados = deduplicar(gps)
    gps = derivar_actividad(gps, cfg)
    diario = agregar_diario(gps, contratos, cfg)

    zonas = (
        gps.loc[gps["en_movimiento"] & gps["zona"].notna()]
        .assign(fecha=lambda t: t["fecha_hora"].dt.normalize())
        .groupby(["contrato_id", "fecha", "zona"], sort=False)
        .size()
        .rename("reportes")
        .reset_index()
    )
    informe = {
        "reportes_crudos": int(len(crudos["gps"])),
        "duplicados_eliminados": int(n_duplicados),
        "reportes_por_rastreador": {str(k): int(v) for k, v in gps["modelo_rastreador"].value_counts().items()},
        "pct_dias_sin_senal": float(diario["sin_senal"].mean()),
        "pct_dias_parciales": float((diario["estado_senal"] == "parcial").mean()),
        "filas_contrato_semana": int(len(estados)),
        "contratos": int(len(contratos)),
    }
    return DatosLimpios(contratos, estados, diario, zonas, informe)
