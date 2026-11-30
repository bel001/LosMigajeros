"""Resumen semanal del GPS por unidad, desde la tabla ya procesada o desde los JSON de Millennium Tracker.

Reglas del reto: «Encendido» no se usa (el movimiento sale de la velocidad); no se leen ni guardan coordenadas ni
direcciones; sin señal no es 0 km (la semana queda desconocida).

No se descarga nada salvo que se pida (`--descargar`). La clave y la dirección de la API se leen de variables de
entorno y nunca se escriben en archivos ni en pantalla.
"""
from __future__ import annotations

import gzip
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from app.esquema import ErrorDeDatos

CACHE = "gps_semanal_cache_v18_1.csv"
VARIABLE_CLAVE, VARIABLE_URL = "MILLENNIUM_API_KEY", "PULSE_API_BASE"
CAMPOS_PRIVADOS = ("lat", "lng", "latitude", "longitude", "address")
BRUSCOS = ("aceleracion brusca", "frenado brusco", "giro brusco")
DESCONEXION = ("energía externa desconectada", "energia externa desconectada", "desconexion", "posible manipulacion")
EVENTOS = ("n_desconexion", "n_offline", "n_brusco", "n_parado_largo")


# --------------------------------------------------------------------------- lectura de los JSON

def _num(serie):
    """'628 km' → 628 · '14.07 v' → 14.07 · '100 %' → 100 (vectorizado)."""
    return pd.to_numeric(serie.astype(str).str.replace(",", ".", regex=False).str.extract(r"(-?\d+\.?\d*)")[0],
                         errors="coerce")


def _odometro_km(serie):
    txt = serie.astype(str).str.lower().str.strip()
    x = _num(serie)
    return x.where(txt.str.endswith("km") | ~txt.str.endswith("m"), x / 1000)


def leer_unidad(carpeta: Path):
    Ps, Es = [], []
    for f in sorted(Path(carpeta).glob("*.json*")):
        abrir = gzip.open if f.suffix == ".gz" else open
        with abrir(f, "rt", encoding="utf-8") as h:
            js = json.load(h)
        if js.get("formato") == "pulse-compacto-1":
            Ps.append(pd.DataFrame(js["pos"]))
            Es.append(pd.DataFrame(js.get("eventos") or []))
        else:   # JSON crudo de la API: las coordenadas se ignoran
            filas = []
            for it in _items(js):
                for p in (it or {}).get("positions") or []:
                    se = p.get("sensores") or {}
                    filas.append((p.get("t"), p.get("s"), se.get("Movimiento"), se.get("Odómetro Total"),
                                  se.get("Potencia Señal"), se.get("Batería Ext")))
            Ps.append(pd.DataFrame(filas, columns=["t", "s", "mov", "odo", "senal", "bat"]))
            Es.append(pd.DataFrame(_eventos(js)))
    P = pd.concat(Ps, ignore_index=True) if Ps else pd.DataFrame(columns=["t", "s", "mov", "odo", "senal", "bat"])
    E = pd.concat(Es, ignore_index=True) if Es else pd.DataFrame(columns=["time", "type", "message"])
    P = pd.DataFrame({"t": P.t, "vel": _num(P.s), "odo": _odometro_km(P.odo), "senal": _num(P.senal),
                      "bat": _num(P.bat)})
    E = pd.DataFrame({"time": E.get("time"), "type": E.get("type"),
                      "msg": E.get("message", pd.Series(dtype=str)).astype(str).str.lower()})
    return P, E


def semanas_unidad(P, E, ajustes: dict):
    P = P.assign(t=pd.to_datetime(P.t, errors="coerce")).dropna(subset=["t"]).drop_duplicates("t").sort_values("t")
    if P.empty:
        return pd.DataFrame()
    P["mov"] = P.vel > ajustes["velocidad_movimiento_kmh"]
    P["semana"] = P.t.dt.to_period("W-SUN").dt.start_time
    siguiente = P.groupby("semana").t.shift(-1)
    P["dt_h"] = (siguiente - P.t).dt.total_seconds().clip(lower=0, upper=600).fillna(0) / 3600
    P["dia"] = P.t.dt.normalize()
    P["noche"] = P.t.dt.hour.isin(ajustes["horas_noche"])
    P["exceso"] = P.vel > ajustes["velocidad_exceso_kmh"]
    g, gm = P.groupby("semana"), P[P.mov].groupby("semana")
    w = pd.DataFrame({"puntos": g.size(), "dias_senal": g.dia.nunique(), "odo_ini": g.odo.first(),
                      "odo_fin": g.odo.last(), "senal": g.senal.mean(), "bat_min": g.bat.min()})
    w = w.join(pd.DataFrame({"dias_activos": gm.dia.nunique(), "horas": gm.dt_h.sum(), "n_mov": gm.size(),
                             "n_exceso": gm.exceso.sum(), "n_noche": gm.noche.sum()})).fillna(
        {"dias_activos": 0, "horas": 0, "n_mov": 0, "n_exceso": 0, "n_noche": 0})
    w["pct_exceso"] = w.n_exceso / w.n_mov.clip(lower=1)
    w["pct_noche"] = w.n_noche / w.n_mov.clip(lower=1)
    w["km"] = (w.odo_fin - w.odo_ini).where(lambda x: x.between(0, ajustes["km_semana_maximo"]))
    if E is not None and not E.empty and E.time.notna().any():
        E = E.assign(t=pd.to_datetime(E.time, errors="coerce", utc=True)
                     .dt.tz_convert("America/Lima").dt.tz_localize(None))
        E = E.dropna(subset=["t"])
        E["semana"] = E.t.dt.to_period("W-SUN").dt.start_time
        cuenta = lambda m: E[m].groupby("semana").size()
        w["n_desconexion"] = cuenta(E.type.eq("unplugged") | E.msg.str.contains("|".join(DESCONEXION)))
        w["n_offline"] = cuenta(E.type.eq("offline_duration"))
        w["n_brusco"] = cuenta(E.type.eq("custom") & E.msg.str.contains("|".join(BRUSCOS)))
        w["n_parado_largo"] = cuenta(E.type.eq("stop_duration"))
    return w.reset_index()


def gps_semanal(carpeta_raw: Path, ajustes: dict, destino: Path | None = None) -> pd.DataFrame:
    carpetas = sorted(p for p in Path(carpeta_raw).iterdir() if p.is_dir())
    filas_g = []
    for carpeta in carpetas:
        w = semanas_unidad(*leer_unidad(carpeta), ajustes)
        # Semanas DESCARGADAS (aunque no tengan puntos): sin puntos = sin señal; sin archivo = desconocido.
        bajadas = pd.to_datetime([f.name[:10] for f in carpeta.glob("*.json*")])
        base = pd.DataFrame({"semana": bajadas})
        w = base.merge(w, on="semana", how="left") if not w.empty else base
        w["puntos"] = w.get("puntos", pd.Series(dtype=float)).fillna(0)
        filas_g.append(w.assign(unidad=carpeta.name))
    g = pd.concat(filas_g, ignore_index=True) if filas_g else pd.DataFrame()
    for c in EVENTOS:
        if c in g:
            g[c] = g[c].fillna(0)   # semana con puntos y sin eventos = 0 eventos
    if not g.empty and destino is not None:
        destino = Path(destino)
        destino.mkdir(parents=True, exist_ok=True)
        g.to_csv(destino / CACHE, index=False)
    return g


def limpiar_odometro(g: pd.DataFrame) -> pd.DataFrame:
    """Opcional (apagado en v18.1): imputa km tras un reinicio de odómetro con la velocidad previa de la unidad."""
    g = g.sort_values(["unidad", "semana"]).copy()
    vel = (g.km / g.horas).where(g.km.notna() & (g.horas > 1))
    g["_v"] = vel.groupby(g.unidad).transform(lambda s: s.expanding().median().shift())   # solo semanas anteriores
    g["_v"] = g._v.fillna(g.semana.map(vel.groupby(g.semana).median().sort_index().expanding().median().shift())
                          ).fillna(28.0)
    falta = g.km.isna() & g.puntos.gt(0) & g.horas.notna()
    g.loc[falta, "km"] = g.horas[falta] * g._v[falta]
    g.loc[(g.km == 0) & (g.horas < 0.1), ["horas", "dias_activos", "n_mov"]] = 0
    return g.drop(columns="_v")


def hay_json(carpeta: Path) -> bool:
    return any(Path(carpeta).glob("*/*.json*"))


def cargar(ruta: Path | None, cfg: dict, destino: Path | None = None) -> tuple[pd.DataFrame, str]:
    """(tabla semanal, origen). `ruta` puede ser la tabla procesada, la carpeta de JSON crudos o None."""
    ajustes = cfg["modelo"]["gps"]
    if ruta is None:
        tabla, origen = pd.DataFrame(), "sin_gps"
    elif Path(ruta).is_dir():
        if not hay_json(ruta):
            raise ErrorDeDatos("GPS: la carpeta no tiene archivos <unidad>/<semana>.json(.gz).")
        tabla, origen = gps_semanal(ruta, ajustes, destino), "raw_reprocesado"
    elif Path(ruta).is_file():
        # Una tabla ya procesada no permite comprobar que sus horas no usen puntos futuros: queda «legacy».
        tabla = pd.read_csv(ruta, parse_dates=["semana"], dtype={"unidad": str})
        origen = "cache_legacy_no_certificada"
        faltan = {"unidad", "semana", "puntos", "km", "horas", "odo_ini", "odo_fin"} - set(tabla.columns)
        if faltan:
            raise ErrorDeDatos(f"GPS: a la tabla semanal le faltan las columnas {sorted(faltan)}.")
    else:
        raise ErrorDeDatos(f"GPS: no existe {Path(ruta).name}.")
    if not tabla.empty:
        if tabla.duplicated(["unidad", "semana"]).any() or tabla.semana.isna().any():
            raise ErrorDeDatos("GPS: hay semanas no válidas o repetidas por unidad.")
        tabla.loc[tabla.puntos.eq(0), [c for c in ("km", "horas", "dias_activos") if c in tabla]] = np.nan
        if ajustes["limpiar"] and origen == "raw_reprocesado":
            tabla = limpiar_odometro(tabla)
    return tabla, origen


# --------------------------------------------------------------------------- descarga (solo si se pide)

def semanas_a_descargar(df: pd.DataFrame, cfg: dict) -> list[tuple]:
    """Desde la semana de la primera cuota hasta el límite de información (día siguiente al corte)."""
    primera = df.vence.min().normalize()
    inicio = primera - pd.Timedelta(days=primera.weekday())
    fin = pd.Timestamp(cfg["reglas"]["fecha_corte"]) + pd.Timedelta(days=1)
    bordes = list(pd.date_range(inicio, fin, freq="7D"))
    if bordes[-1] < fin:
        bordes.append(fin)
    return [(a.to_pydatetime(), b.to_pydatetime()) for a, b in zip(bordes[:-1], bordes[1:])]


def limpiar(o):
    """Quita coordenadas y direcciones a cualquier nivel."""
    if isinstance(o, dict):
        return {k: limpiar(v) for k, v in o.items() if k not in CAMPOS_PRIVADOS}
    if isinstance(o, list):
        return [limpiar(v) for v in o]
    return o


class Api:
    """Cliente con límite de velocidad compartido entre hilos."""

    def __init__(self, base: str, clave: str, por_minuto: int):
        self.base, self.clave, self.pausa, self.proximo = base.rstrip("/"), clave, 60 / por_minuto, 0.0
        self.lock = threading.Lock()

    def _turno(self):
        with self.lock:
            ahora = time.time()
            espera = max(0.0, self.proximo - ahora)
            self.proximo = max(ahora, self.proximo) + self.pausa
        time.sleep(espera)

    def get(self, codigo, d0, d1, page=1):
        q = urllib.parse.urlencode({"from": d0, "to": d1, "limit": 2000, "page": page})
        url = f"{self.base}/code/{urllib.parse.quote(codigo)}?{q}"
        espera = 5
        for _ in range(6):
            self._turno()
            pedido = urllib.request.Request(url, headers={"X-API-Key": self.clave, "Accept": "application/json",
                                                          "Accept-Encoding": "gzip"})
            try:
                with urllib.request.urlopen(pedido, timeout=300) as r:
                    cuerpo = r.read()
                    if r.headers.get("Content-Encoding", "").lower() == "gzip":
                        cuerpo = gzip.decompress(cuerpo)
                    return r.status, json.loads(cuerpo)
            except urllib.error.HTTPError as e:
                if e.code == 429 or e.code >= 500:
                    ra = e.headers.get("Retry-After")
                    time.sleep(int(ra) if ra and ra.isdigit() else espera)
                    espera *= 2
                    continue
                return e.code, {}
            except Exception:
                time.sleep(espera)
                espera *= 2
        return 0, {}


def _items(js):
    h = js.get("historial")
    return ((h or {}).get("items") if isinstance(h, dict) else h) or []


def _eventos(js):
    return ((js.get("eventos") or {}).get("items")) or []


def bajar(api: Api, codigo: str, d0, d1):
    iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%S-05:00")
    estado, js = api.get(codigo, iso(d0), iso(d1))
    if estado == 422 and (d1 - d0) > timedelta(days=1):               # rango demasiado grande → día por día
        partes = [bajar(api, codigo, d.to_pydatetime(), min(d.to_pydatetime() + timedelta(days=1), d1))
                  for d in pd.date_range(d0, d1 - timedelta(days=1), freq="D")]
        partes = [p for p in partes if p]
        if not partes:
            return None
        base = partes[0]
        base["historial"] = {"stats": None, "items": [i for p in partes for i in _items(p)]}
        base["eventos"] = {"items": [e for p in partes for e in _eventos(p)]}
        return base
    if estado != 200:
        return None
    pagina = 1
    while (js.get("eventos") or {}).get("hasMore"):
        pagina += 1
        estado2, js2 = api.get(codigo, iso(d0), iso(d1), page=pagina)
        if estado2 != 200:
            break
        js["eventos"]["items"] = _eventos(js) + _eventos(js2)
        js["eventos"]["hasMore"] = (js2.get("eventos") or {}).get("hasMore", False)
    return js


def compactar(js: dict) -> dict:
    """Solo lo que usa el modelo, en columnas y sin coordenadas."""
    columnas = {k: [] for k in ("t", "s", "mov", "odo", "senal", "bat")}
    tramos = []
    for it in _items(js):
        it = it or {}
        tramos.append(limpiar({k: it.get(k) for k in ("status", "title", "start", "end", "stats")}))
        for p in it.get("positions") or []:
            se = p.get("sensores") or {}
            columnas["t"].append(p.get("t"))
            columnas["s"].append(p.get("s"))
            columnas["mov"].append(se.get("Movimiento"))
            columnas["odo"].append(se.get("Odómetro Total"))
            columnas["senal"].append(se.get("Potencia Señal"))
            columnas["bat"].append(se.get("Batería Ext"))
    eventos = [{k: e.get(k) for k in ("time", "type", "type_title", "message", "duration_seconds")}
               for e in _eventos(js)]
    h = js.get("historial")
    return {"formato": "pulse-compacto-1", "code": js.get("code"), "desde": js.get("desde"),
            "hasta": js.get("hasta"), "stats": limpiar(h.get("stats")) if isinstance(h, dict) else None,
            "pos": columnas, "tramos": tramos, "eventos": eventos}


def descargar(df: pd.DataFrame, cfg: dict, destino: Path, avisar=print) -> dict:
    """Baja las semanas que falten en `destino`. Reanudable: lo que ya está en disco no se vuelve a pedir."""
    clave, base = os.environ.get(VARIABLE_CLAVE), os.environ.get(VARIABLE_URL)
    if not clave or not base:
        raise ErrorDeDatos(f"GPS: para descargar define las variables de entorno {VARIABLE_CLAVE} y {VARIABLE_URL}.")
    api = Api(base, clave, int(os.environ.get("PULSE_POR_MINUTO", "60")))
    hilos = int(os.environ.get("PULSE_HILOS", "8"))
    destino = Path(destino)
    codigos = sorted(df.unidad.dropna().astype(str).str.strip().unique())
    # Primero las semanas más recientes: si se corta, ya está lo que más importa para predecir.
    tareas = [(c, d0, d1) for d0, d1 in semanas_a_descargar(df, cfg)[::-1] for c in codigos
              if not (destino / c / f"{d0:%Y-%m-%d}.json.gz").exists()]
    avisar(f"GPS: {len(tareas)} semanas por descargar ({len(codigos)} unidades).")

    def una(codigo, d0, d1) -> bool:
        js = bajar(api, codigo, d0, d1)
        if js is None:
            return False
        archivo = destino / codigo / f"{d0:%Y-%m-%d}.json.gz"
        archivo.parent.mkdir(parents=True, exist_ok=True)
        temporal = archivo.with_suffix(".tmp")
        with gzip.open(temporal, "wt", encoding="utf-8") as g:
            json.dump(compactar(js), g, ensure_ascii=False)
        temporal.replace(archivo)
        return True

    hechas = fallas = 0
    with ThreadPoolExecutor(max_workers=hilos) as grupo:
        for futuro in as_completed([grupo.submit(una, *t) for t in tareas]):
            try:
                correcto = futuro.result()
            except Exception:
                correcto = False
            hechas += 1
            fallas += not correcto
            if hechas % 200 == 0 or hechas == len(tareas):
                avisar(f"GPS: {hechas}/{len(tareas)} semanas · fallas {fallas}")
    return {"pedidas": len(tareas), "fallas": fallas}
