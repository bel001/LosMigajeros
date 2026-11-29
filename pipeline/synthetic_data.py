"""Generador de datos SINTÉTICOS con el mismo esquema y las mismas trampas que los reales.

Nada de lo que sale de aquí describe a personas reales. La relación entre cambio de uso y
atraso está PUESTA A PROPÓSITO (sintetico.fuerza_senal_gps) para poder probar el pipeline:
los resultados sobre estos datos NO son evidencia sobre la cartera real.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import carpeta_datos

ZONAS = np.array([f"Z{i:02d}" for i in range(1, 16)])


def _crear_perfiles(cfg: dict, rng: np.random.Generator) -> list[dict]:
    s = cfg["sintetico"]
    inicio = pd.Timestamp(s["fecha_inicio"])
    productos = cfg["features"]["productos"]
    perfiles = []
    for i in range(s["n_contratos"]):
        producto = str(rng.choice(productos, p=s["prob_productos"]))
        modelos = list(cfg["rastreadores"])
        modelo = modelos[1] if rng.random() < s["pct_rastreador_rt200"] else modelos[0]
        nuevo = rng.random() < s["pct_contratos_nuevos"]
        if nuevo:
            semana_inicio = int(rng.integers(4, max(5, s["n_semanas"] - 8)))
            fecha_inicio = inicio + pd.Timedelta(weeks=semana_inicio)
        else:
            semana_inicio = 0
            fecha_inicio = inicio - pd.Timedelta(weeks=int(rng.integers(1, 70)))
        zonas = rng.choice(ZONAS, size=4, replace=False)
        perfiles.append(
            {
                "contrato_id": f"C{i + 1:04d}",
                "producto": producto,
                "modelo": modelo,
                "semana_inicio": semana_inicio,
                "fecha_inicio": fecha_inicio,
                # Propensión latente: pocos contratos concentran más riesgo.
                "riesgo": float(rng.beta(1.3, 4.0)) * {"A": 0.9, "B": 1.05, "C": 1.25}.get(producto, 1.0),
                "km_dia": float(np.clip(rng.normal(140, 30), 60, 230)),
                "prob_activo": float(rng.uniform(0.80, 0.95)),
                "turno_noche": bool(rng.random() < 0.18),
                "zonas": zonas,
                "pesos_zonas": rng.dirichlet([6, 3, 2, 1]),
            }
        )
    return perfiles


def _simular_semanas(cfg: dict, perfil: dict, rng: np.random.Generator):
    """Simula, por semana, los días de atraso y las perturbaciones de uso del vehículo."""
    s = cfg["sintetico"]
    n = s["n_semanas"]
    fuerza = s["fuerza_senal_gps"]
    atraso = np.zeros(n, dtype=int)
    factor_km = np.ones(n)
    factor_activo = np.ones(n)
    prob_silencio = np.zeros(n)
    cambio_zona = np.zeros(n)

    tipos = list(s["mezcla_episodios"])
    probs = np.array([s["mezcla_episodios"][t] for t in tipos], dtype=float)
    probs /= probs.sum()

    ocupado_hasta = perfil["semana_inicio"] + 1
    for w in range(perfil["semana_inicio"], n):
        # Ruido: bajones y silencios que NO terminan en atraso.
        if rng.random() < s["prob_bajon_sin_atraso"]:
            largo = int(rng.integers(1, 3))
            factor_km[w:w + largo] *= rng.uniform(0.45, 0.75)
            factor_activo[w:w + largo] *= rng.uniform(0.6, 0.85)
        if rng.random() < s["prob_silencio_aleatorio"]:
            prob_silencio[w:w + int(rng.integers(1, 3))] = rng.uniform(0.4, 0.9)
        # Atrasos cortos habituales (más frecuentes en contratos con mayor propensión).
        if atraso[w] == 0 and rng.random() < 0.25 * perfil["riesgo"]:
            atraso[w] = int(rng.integers(1, 6))

        p_episodio = s["prob_inicio_episodio"] * (0.25 + 2.8 * perfil["riesgo"])
        if w >= ocupado_hasta and rng.random() < p_episodio:
            tipo = str(rng.choice(tipos, p=probs))
            antelacion = int(rng.integers(0, 4))      # semanas de aviso (0 = atraso sorpresa, sin señal previa)
            duracion = int(rng.integers(1, 5))        # semanas en atraso grave
            entrada = w + antelacion
            previas = slice(w, min(entrada + duracion, n))
            if tipo == "caida_uso":
                factor_km[previas] *= 1 - fuerza * rng.uniform(0.15, 0.50)
                factor_activo[previas] *= 1 - fuerza * rng.uniform(0.05, 0.30)
                if rng.random() < 0.4:
                    cambio_zona[previas] = fuerza * rng.uniform(0.5, 0.9)
                prob_aviso = 0.25
            elif tipo == "sin_senal":
                prob_silencio[previas] = np.maximum(prob_silencio[previas], fuerza * rng.uniform(0.35, 0.8))
                prob_aviso = 0.25
            else:  # solo_pago: uso normal; la señal está en los pagos
                prob_aviso = 0.55
            for k in range(w, min(entrada, n)):
                if rng.random() < prob_aviso:
                    atraso[k] = int(rng.integers(1, 7))
            dias = int(rng.integers(7, 11))
            for k in range(entrada, min(entrada + duracion, n)):
                atraso[k] = dias
                dias += 7
            ocupado_hasta = entrada + duracion + int(rng.integers(2, 6))

    return atraso, factor_km, factor_activo, prob_silencio, cambio_zona


def _reportes_del_dia(cfg, perfil, dia, fk, fa, p_sil, cz, odometro_m, rng):
    """Reportes de un día. Devuelve (diccionario de arreglos | None, odómetro actualizado)."""
    s = cfg["sintetico"]
    paso = s["intervalo_reporte_min"]
    finde = dia.day_of_week >= 5
    activo = rng.random() < perfil["prob_activo"] * fa * (0.9 if dia.day_of_week == 6 else 1.0)
    km = perfil["km_dia"] * fk * rng.lognormal(0, 0.22) * (1.08 if finde else 1.0) if activo else 0.0

    # Turno de trabajo y latidos de equipo estacionado (en minutos desde medianoche).
    latidos = np.arange(0, 24 * 60, s["latido_estacionado_horas"] * 60) + rng.integers(0, 40)
    if activo:
        inicio = (17.5 if perfil["turno_noche"] else 6.5) + rng.normal(0, 1.0)
        horas = float(np.clip(rng.normal(11, 1.5) * np.sqrt(fk), 3, 14))
        trabajo = np.arange(inicio * 60, (inicio + horas) * 60, paso)
        trabajo = (trabajo + rng.uniform(-4, 4, trabajo.size)) % (24 * 60)
        latidos = latidos[~np.isin((latidos // paso).astype(int), (trabajo // paso).astype(int))]
        minutos = np.concatenate([trabajo, latidos])
        en_mov = np.concatenate([rng.random(trabajo.size) < 0.78, np.zeros(latidos.size, bool)])
    else:
        minutos = latidos.astype(float)
        en_mov = np.zeros(latidos.size, bool)

    orden = np.argsort(minutos)
    minutos, en_mov = minutos[orden], en_mov[orden]
    if rng.random() < 0.015:  # día con señal parcial: el equipo deja de reportar a media jornada
        visibles = minutos < rng.uniform(5, 14) * 60
        if visibles.any():
            minutos, en_mov = minutos[visibles], en_mov[visibles]
    distancia = np.zeros(minutos.size)
    if en_mov.any():
        pesos = rng.uniform(0.4, 1.6, en_mov.sum())
        distancia[en_mov] = km * pesos / pesos.sum()
    odo = odometro_m + np.cumsum(distancia) * 1000.0
    odometro_final = odometro_m + km * 1000.0 if en_mov.any() else odometro_m

    # Silencios: el odómetro sigue contando, pero no llegan reportes.
    if p_sil > 0 and rng.random() < p_sil:
        return None, odometro_final

    velocidad = np.where(en_mov, np.clip(rng.normal(28, 11, minutos.size), 7, 90), rng.uniform(0, 1.5, minutos.size))
    zonas = rng.choice(perfil["zonas"], size=minutos.size, p=perfil["pesos_zonas"])
    if cz > 0:
        nuevas = rng.choice(np.setdiff1d(ZONAS, perfil["zonas"])[:3], size=minutos.size)
        zonas = np.where(rng.random(minutos.size) < cz, nuevas, zonas)

    return (
        {
            "segundos": (minutos * 60).astype(np.int64),
            "velocidad": velocidad,
            "en_mov": en_mov,
            "zona": zonas,
            "distancia": distancia,
            "odometro": odo,
        },
        odometro_final,
    )


def generar(cfg: dict) -> dict[str, pd.DataFrame]:
    """Genera en memoria las tres tablas con el esquema de los archivos crudos."""
    s = cfg["sintetico"]
    rng = np.random.default_rng(cfg["semilla"])
    inicio = pd.Timestamp(s["fecha_inicio"])
    cols = cfg["datos"]["columnas"]
    contratos, estados, bloques_gps = [], [], []

    for perfil in _crear_perfiles(cfg, rng):
        atraso, fk, fa, p_sil, cz = _simular_semanas(cfg, perfil, rng)
        contratos.append(
            {"contrato_id": perfil["contrato_id"], "producto": perfil["producto"],
             "fecha_inicio": perfil["fecha_inicio"].date().isoformat()}
        )
        for w in range(perfil["semana_inicio"], s["n_semanas"]):
            lunes = inicio + pd.Timedelta(weeks=w)
            estados.append(
                {
                    "contrato_id": perfil["contrato_id"],
                    "fecha_medicion": (lunes + pd.Timedelta(days=6)).date().isoformat(),
                    "fecha_vencimiento": lunes.date().isoformat(),
                    "dias_atraso": int(atraso[w]),
                    "se_cobro_mora": int(rng.random() < 0.1),  # columna trampa: no usar
                }
            )

        odometro_m = float(rng.uniform(2e6, 9e7))
        modelo = perfil["modelo"]
        reglas_modelo = cfg["rastreadores"][modelo]
        partes: dict[str, list] = {}
        for w in range(perfil["semana_inicio"], s["n_semanas"]):
            for d in range(7):
                dia = inicio + pd.Timedelta(days=7 * w + d)
                rep, odometro_m = _reportes_del_dia(
                    cfg, perfil, dia, fk[w], fa[w], p_sil[w], cz[w], odometro_m, rng
                )
                if rep is None:
                    continue
                rep["fecha_hora"] = dia.to_datetime64() + rep.pop("segundos").astype("timedelta64[s]")
                for clave, valores in rep.items():
                    partes.setdefault(clave, []).append(valores)

        datos = {k: np.concatenate(v) for k, v in partes.items()}
        n = datos["velocidad"].size
        en_mov = datos["en_mov"]
        # Cada modelo de rastreador reporta en sus propias unidades.
        hora = pd.to_datetime(datos["fecha_hora"]) - pd.Timedelta(hours=reglas_modelo["desfase_horas"])
        valor_mov = reglas_modelo["valores_en_movimiento"][0]
        valor_quieto = "0" if valor_mov == "1" else "stopped"
        bloques_gps.append(
            pd.DataFrame(
                {
                    "contrato_id": perfil["contrato_id"],
                    "fecha_hora": hora,
                    "velocidad": np.round(datos["velocidad"] / reglas_modelo["velocidad_a_kmh"], 1),
                    "movimiento": np.where(en_mov, valor_mov, valor_quieto),
                    "zona": datos["zona"],
                    "distancia": np.round(datos["distancia"] / reglas_modelo["distancia_a_km"], 3),
                    "odometro": np.round(datos["odometro"] * 0.001 / reglas_modelo["odometro_a_km"]),
                    "modelo_rastreador": modelo,
                    # Columnas trampa: ruido sin relación fiable. El pipeline no debe leerlas.
                    "ignition": rng.integers(0, 2, n),
                    "totaldistance": rng.integers(0, 10**9, n),
                }
            )
        )

    gps = pd.concat(bloques_gps, ignore_index=True)
    duplicados = gps.sample(frac=s["tasa_duplicados"], random_state=cfg["semilla"])
    gps = pd.concat([gps, duplicados], ignore_index=True)
    gps = gps.sample(frac=1.0, random_state=cfg["semilla"] + 1).reset_index(drop=True)  # desordenado

    tablas = {"gps": gps, "contratos": pd.DataFrame(contratos), "estados": pd.DataFrame(estados)}
    # Renombra a los nombres de columna configurados (como vendrían en los archivos reales).
    for nombre, tabla in tablas.items():
        mapa = {interno: externo for interno, externo in cols[nombre].items() if externo}
        tablas[nombre] = tabla.rename(columns=mapa)
    return tablas


def _huella(cfg: dict) -> str:
    """Cambia si cambia algo que afecte a los datos sintéticos (config o este generador)."""
    relevante = {k: cfg[k] for k in ("semilla", "sintetico", "rastreadores")}
    relevante.update(columnas=cfg["datos"]["columnas"], archivos=cfg["datos"]["archivos"],
                     productos=cfg["features"]["productos"])
    codigo = Path(__file__).read_bytes()
    return hashlib.sha256(json.dumps(relevante, sort_keys=True, default=str).encode() + codigo).hexdigest()


def generar_y_guardar(cfg: dict, forzar: bool = False) -> tuple[Path, bool]:
    """Escribe los CSV sintéticos. Devuelve (carpeta, True si generó / False si reutilizó)."""
    if cfg["datos"]["origen"] != "sintetico":
        raise RuntimeError("El generador solo escribe cuando datos.origen es 'sintetico'.")
    destino = carpeta_datos(cfg)
    destino.mkdir(parents=True, exist_ok=True)
    marca = destino / ".huella"
    archivos = [destino / a for a in cfg["datos"]["archivos"].values()]
    huella = _huella(cfg)
    if not forzar and marca.exists() and marca.read_text() == huella and all(a.exists() for a in archivos):
        return destino, False
    marca.unlink(missing_ok=True)
    for nombre, tabla in generar(cfg).items():
        columna_hora = cfg["datos"]["columnas"]["gps"]["fecha_hora"]
        if nombre == "gps":  # convertir a texto de una vez es mucho más rápido que hacerlo en to_csv
            tabla[columna_hora] = np.datetime_as_string(tabla[columna_hora].to_numpy(), unit="s")
        tabla.to_csv(destino / cfg["datos"]["archivos"][nombre], index=False)
    marca.write_text(huella)
    return destino, True


if __name__ == "__main__":
    from pipeline import cargar_config

    print("Datos sintéticos en:", generar_y_guardar(cargar_config(), forzar=True)[0])
