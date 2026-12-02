"""Descarga incremental y reanudable del 2–8/11, sin coordenadas ni tokens en disco.

    python -m pipeline.gps_millennium                 # plan sin consultar la API
    python -m pipeline.gps_millennium --descargar      # token desde entorno o entrada oculta
"""
from __future__ import annotations

import argparse
import datetime as dt
import getpass
import gzip
import hashlib
import json
import os
import re
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import cargar_config, ruta
from pipeline.reto import ventana_gps_nueva

BASE = "https://millenniumtracker.com/api/integrations/v1"
LIMA = dt.timezone(dt.timedelta(hours=-5))
EVENTOS = ("n_desconexion", "n_offline", "n_brusco", "n_parado_largo")


class ErrorGPS(ValueError):
    """Error seguro: no contiene cuerpo HTTP, token, URL ni identificadores."""


class SinRedirecciones(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Cliente:
    def __init__(self, token: str, por_minuto: int, abrir=None, dormir=time.sleep, reloj=time.monotonic, timeout=300):
        if not token or not 1 <= por_minuto <= 240:
            raise ErrorGPS("Falta el token o la tasa debe estar entre 1 y 240 por minuto")
        self._token, self.pausa = token, 60 / por_minuto
        self.abrir = abrir or urllib.request.build_opener(SinRedirecciones()).open
        self.dormir, self.reloj = dormir, reloj
        self.proximo, self.bloqueo = 0.0, threading.Lock()
        self.peticiones = 0
        self.timeout = timeout

    def get(self, codigo: str, desde: str, hasta: str, pagina=1) -> dict:
        if not re.fullmatch(r"[A-Za-z]{6}[0-9]{4}", codigo):
            raise ErrorGPS("Código de unidad inválido")
        parametros = urllib.parse.urlencode({"from": desde, "to": hasta, "limit": 2000, "page": pagina})
        url = f"{BASE}/code/{codigo}?{parametros}"
        for intento in range(4):
            # Bloqueo durante la espera: ni hilos ni reintentos pueden saltarse la tasa.
            with self.bloqueo:
                self.dormir(max(0.0, self.proximo - self.reloj()))
                self.proximo = self.reloj() + self.pausa
                self.peticiones += 1
            pedido = urllib.request.Request(url, headers={"X-API-Key": self._token,
                                                         "Accept": "application/json", "Accept-Encoding": "gzip"})
            try:
                with self.abrir(pedido, timeout=self.timeout) as respuesta:
                    cuerpo = respuesta.read()
                    if respuesta.headers.get("Content-Encoding", "").lower() == "gzip":
                        cuerpo = gzip.decompress(cuerpo)
                datos = json.loads(cuerpo)
                if not isinstance(datos, dict) or datos.get("ok") is not True or datos.get("code") != codigo:
                    raise ErrorGPS("Respuesta de GPS inválida o unidad distinta de la solicitada")
                return datos
            except urllib.error.HTTPError as error:
                if error.code in (401, 403):
                    raise ErrorGPS(f"HTTP {error.code}: el token no está autorizado") from None
                if error.code == 422:
                    raise ErrorGPS("HTTP 422: revisar rango autorizado y filtros de la API") from None
                if error.code != 429 and error.code < 500:
                    raise ErrorGPS(f"HTTP {error.code} en la API GPS") from None
                espera = retry_after(error.headers.get("Retry-After"), 2 ** (intento + 1))
                # Un 429 frena a todos los trabajadores que comparten esta clave.
                with self.bloqueo:
                    self.proximo = max(self.proximo, self.reloj() + espera)
            except (urllib.error.URLError, TimeoutError, OSError):
                self.dormir(2 ** (intento + 1))
            except (json.JSONDecodeError, UnicodeError):
                raise ErrorGPS("Respuesta JSON no válida") from None
        raise ErrorGPS("Se agotaron los reintentos de la API GPS")


def retry_after(valor: str | None, defecto: float) -> float:
    if valor:
        try:
            return max(0.0, float(valor))
        except ValueError:
            from email.utils import parsedate_to_datetime
            try:
                return max(0.0, (parsedate_to_datetime(valor) - dt.datetime.now(dt.timezone.utc)).total_seconds())
            except (ValueError, TypeError):
                pass
    return defecto


def _limites(desde: str, hasta: str) -> tuple[str, str]:
    return f"{desde}T00:00:00-05:00", f"{hasta}T23:59:59-05:00"


def _texto(valor) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", str(valor).casefold()) if not unicodedata.combining(c))


def compactar(datos: dict, codigo: str, desde: str, hasta: str) -> dict:
    """Lista permitida de campos. Nada de lat/lng, direcciones, titulares o mensajes libres."""
    a, b = (pd.Timestamp(v) for v in _limites(desde, hasta))
    try:
        recibido_a, recibido_b = (pd.Timestamp(datos[k]) for k in ("desde", "hasta"))
        if pd.isna(recibido_a) or pd.isna(recibido_b) or recibido_a.tzinfo is None or recibido_b.tzinfo is None or recibido_a > a or recibido_b < b:
            raise ErrorGPS("La API recortó el rango solicitado; no se marca la semana como completa")
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, ErrorGPS):
            raise
        raise ErrorGPS("La API no declara un rango temporal verificable") from None
    puntos = []
    historial = datos.get("historial")
    if not isinstance(historial, dict) or not isinstance(historial.get("items"), list):
        raise ErrorGPS("Falta historial.items en la respuesta GPS")
    for tramo in historial["items"]:
        for p in tramo.get("positions") or []:
            if not isinstance(p, dict) or not p.get("t"):
                raise ErrorGPS("Punto GPS sin hora verificable")
            t = pd.Timestamp(p["t"])
            t = t.tz_localize(LIMA) if t.tzinfo is None else t.tz_convert(LIMA)
            if not a <= t <= b:
                continue
            sensores = p.get("sensores") or {}
            puntos.append({"t": t.isoformat(), "s": p.get("s"),
                           "odo": sensores.get("Odómetro Total"), "senal": sensores.get("Potencia Señal"),
                           "bat": sensores.get("Batería Ext")})
    eventos = []
    for e in (datos.get("eventos") or {}).get("items") or []:
        if not e.get("time"):
            raise ErrorGPS("Evento GPS sin hora verificable")
        t = pd.Timestamp(e["time"])
        t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
        if not a <= t <= b:
            continue
        tipo, mensaje = e.get("type"), _texto(e.get("message", ""))
        categoria = None
        if tipo == "unplugged" or (tipo == "custom" and any(x in mensaje for x in ["desconexion", "energia externa desconectada", "posible manipulacion"])):
            categoria = "n_desconexion"
        elif tipo == "offline_duration": categoria = "n_offline"
        elif tipo == "stop_duration": categoria = "n_parado_largo"
        elif tipo == "custom" and any(x in mensaje for x in ["aceleracion brusca", "frenado brusco", "giro brusco"]):
            categoria = "n_brusco"
        if categoria:
            eventos.append({"time": t.isoformat(), "categoria": categoria})
    return {"formato": "pulse-gps-minimo-1", "unidad": codigo, "desde": desde, "hasta": hasta,
            "descargado_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "puntos": puntos, "eventos": eventos, "completo": True}


def descargar_unidad(cliente: Cliente, codigo: str, desde: str, hasta: str) -> dict:
    inicio, fin = _limites(desde, hasta)
    datos = cliente.get(codigo, inicio, fin)
    eventos = datos.get("eventos")
    if not isinstance(eventos, dict) or not isinstance(eventos.get("items"), list):
        raise ErrorGPS("Falta la lista de eventos de la API")
    # Los puntos se repiten al paginar eventos: se conservan solo los de la primera respuesta.
    items = list(eventos["items"])
    pagina = 1
    firmas = set()
    while eventos.get("hasMore"):
        pagina += 1
        if pagina > 100:
            raise ErrorGPS("Paginación de eventos incoherente")
        siguiente = cliente.get(codigo, inicio, fin, pagina)
        eventos = siguiente.get("eventos") or {}
        lote = eventos.get("items")
        if not isinstance(lote, list) or not lote:
            raise ErrorGPS("Página de eventos incompleta; la semana no se guarda como completa")
        firma = hashlib.sha256(json.dumps(lote, sort_keys=True).encode()).hexdigest()
        if firma in firmas:
            raise ErrorGPS("La API repitió una página de eventos")
        firmas.add(firma)
        items.extend(lote)
    # Deduplicar eventos que puedan solaparse entre páginas.
    unicos = {}
    for e in items:
        clave = (str(e.get("id")),) if e.get("id") is not None else (e.get("time"), e.get("type"), e.get("message"))
        unicos[clave] = e
    datos["eventos"] = {"items": list(unicos.values())}
    return compactar(datos, codigo, desde, hasta)


def _num(valor):
    encontrado = re.search(r"-?\d+(?:[.,]\d+)?", str(valor))
    return float(encontrado.group().replace(",", ".")) if encontrado else np.nan


def resumen_semanal(datos: dict, cfg: dict) -> dict:
    ajustes = cfg["reto"]["gps_nuevo"]
    salida = {"unidad": datos["unidad"], "semana": datos["desde"], "puntos": 0,
              **{c: np.nan for c in ["dias_senal", "odo_ini", "odo_fin", "senal", "bat_min", "dias_activos", "horas", "n_mov", "n_exceso", "n_noche", "pct_exceso", "pct_noche", "km"]},
              **{c: 0 for c in EVENTOS}}
    for e in datos["eventos"]:
        salida[e["categoria"]] += 1
    if not datos["puntos"]:
        return salida  # sin reportes no equivale a cero km o cero horas
    p = pd.DataFrame(datos["puntos"])
    p["t"] = pd.to_datetime(p["t"], utc=True).dt.tz_convert(LIMA)
    p = p.drop_duplicates("t").sort_values("t")
    p["vel"] = p["s"].map(_num)
    p["odo_km"] = p["odo"].map(_num)
    metros = p["odo"].astype(str).str.strip().str.lower().str.endswith("m") & ~p["odo"].astype(str).str.strip().str.lower().str.endswith("km")
    p.loc[metros, "odo_km"] /= 1000
    movimiento = p["vel"] > ajustes["velocidad_movimiento_kmh"]
    intervalos = (p["t"].shift(-1) - p["t"]).dt.total_seconds().clip(0, ajustes["max_intervalo_segundos"]).fillna(0)
    odo = p["odo_km"].dropna()
    inicio, fin = (float(odo.iloc[0]), float(odo.iloc[-1])) if not odo.empty else (np.nan, np.nan)
    km = fin - inicio
    # Un reinicio de odómetro se marca desconocido, sin imputarlo como trayecto real.
    if odo.diff().lt(0).any() or not 0 <= km <= ajustes["km_semana_maximo"]: km = np.nan
    n_mov = int(movimiento.sum())
    noche = p["t"].dt.hour.isin(ajustes["horas_noche"])
    salida.update(puntos=len(p), dias_senal=int(p["t"].dt.date.nunique()), odo_ini=inicio, odo_fin=fin,
                  senal=p["senal"].map(_num).mean(), bat_min=p["bat"].map(_num).min(),
                  dias_activos=int(p.loc[movimiento, "t"].dt.date.nunique()),
                  horas=float(intervalos[movimiento].sum() / 3600), n_mov=n_mov,
                  n_exceso=int((movimiento & (p["vel"] > ajustes["velocidad_exceso_kmh"])).sum()),
                  n_noche=int((movimiento & noche).sum()), km=km)
    salida["pct_exceso"] = salida["n_exceso"] / n_mov if n_mov else np.nan
    salida["pct_noche"] = salida["n_noche"] / n_mov if n_mov else np.nan
    return salida


def resumen_para_cuota(datos: dict, cfg: dict, vencimiento: str, fecha_corte: str) -> dict:
    """Recalcula desde puntos observados antes de vencer, sin usar toda la semana.

    El corte autoriza información hasta el final de ese día; el vencimiento es
    un límite estricto al inicio del día. No usa el resumen semanal precomputado.
    """
    def local(valor):
        t = pd.Timestamp(valor)
        return t.tz_localize(LIMA) if t.tzinfo is None else t.tz_convert(LIMA)
    limite = min(local(vencimiento).normalize(), local(fecha_corte).normalize() + pd.Timedelta(days=1))
    puntos = [p for p in datos["puntos"] if local(p["t"]) < limite]
    eventos = [e for e in datos["eventos"] if local(e["time"]) < limite]
    r = resumen_semanal(dict(datos, puntos=puntos, eventos=eventos), cfg)
    fechas = [local(p["t"]) for p in puntos] + [local(e["time"]) for e in eventos]
    r["fecha_max_datos"] = max(fechas).isoformat() if fechas else None
    r["limite_exclusivo"] = limite.isoformat()
    return r


def cargar_compacto(archivo: Path, codigo: str, desde: str, hasta: str) -> dict | None:
    if not archivo.is_file(): return None
    try:
        with gzip.open(archivo, "rt", encoding="utf-8") as f: datos = json.load(f)
        if (datos.get("formato"), datos.get("unidad"), datos.get("desde"), datos.get("hasta"), datos.get("completo")) == ("pulse-gps-minimo-1", codigo, desde, hasta, True):
            return datos
    except (OSError, ValueError): pass
    return None


def unidades(cfg: dict) -> list[str]:
    ajustes = cfg["reto"]["gps_nuevo"]
    x = pd.read_excel(ruta(ajustes["excel"]), sheet_name=ajustes["hoja"], dtype=str)
    if ajustes["columna_unidad"] not in x:
        raise ErrorGPS("No se encontró la columna de unidad API en el Excel")
    codigos = sorted(x[ajustes["columna_unidad"]].dropna().str.strip().unique())
    if not codigos or any(not re.fullmatch(r"[A-Za-z]{6}[0-9]{4}", c) for c in codigos):
        raise ErrorGPS("El Excel contiene códigos de unidad vacíos o inválidos")
    return codigos


def estado_descarga(cfg: dict) -> dict:
    """Estado local de la caché, sin consultar la API ni pedir credencial."""
    ajustes = cfg["reto"]["gps_nuevo"]
    desde, hasta = ventana_gps_nueva(cfg, ajustes["desde"], ajustes["hasta"])
    codigos = unidades(cfg)
    destino = ruta(ajustes["carpeta"])
    presentes = sum((destino / "compactos" / c / f"{desde}.json.gz").is_file() for c in codigos)
    return {"desde": desde, "hasta": hasta, "unidades": len(codigos),
            "archivos_en_cache": presentes, "pendientes": len(codigos) - presentes,
            "nota": "Archivos guardados de forma atómica; la reanudación valida su contenido. Las predicciones no se actualizan al descargar."}


def ejecutar(cfg: dict, cliente: Cliente | None, limite: int | None = None) -> dict:
    ajustes = cfg["reto"]["gps_nuevo"]
    desde, hasta = ventana_gps_nueva(cfg, ajustes["desde"], ajustes["hasta"])
    codigos = unidades(cfg)
    if limite is not None: codigos = codigos[:limite]
    destino = ruta(ajustes["carpeta"])
    def archivo(c): return destino / "compactos" / c / f"{desde}.json.gz"
    pendientes = [c for c in codigos if cargar_compacto(archivo(c), c, desde, hasta) is None]
    print(f"GPS {desde} al {hasta}: {len(codigos)} unidades, {len(pendientes)} pendientes; tasa {ajustes['peticiones_por_minuto']}/min.", flush=True)
    if cliente is None:
        return {"modo": "plan", "unidades": len(codigos), "pendientes": len(pendientes)}
    destino.mkdir(parents=True, exist_ok=True)
    fallas, realizadas = {}, 0
    def tarea(c):
        compacto = descargar_unidad(cliente, c, desde, hasta)
        f = archivo(c); f.parent.mkdir(parents=True, exist_ok=True)
        temporal = f.with_suffix(".tmp")
        with gzip.open(temporal, "wt", encoding="utf-8") as h: json.dump(compacto, h, ensure_ascii=False)
        temporal.replace(f)
    with ThreadPoolExecutor(max_workers=ajustes["trabajadores"]) as grupo:
        trabajos = {grupo.submit(tarea, c): c for c in pendientes}
        esperando = set(trabajos)
        ultimo = time.monotonic()
        while esperando:
            hechos, esperando = wait(esperando, timeout=15, return_when=FIRST_COMPLETED)
            for futuro in hechos:
                realizadas += 1
                try: futuro.result()
                except ErrorGPS as error:
                    texto = str(error)
                    fallas[texto] = fallas.get(texto, 0) + 1
                except Exception:
                    fallas["Error al procesar o guardar respuesta"] = fallas.get("Error al procesar o guardar respuesta", 0) + 1
            if realizadas % 10 == 0 or time.monotonic() - ultimo >= 30 or not esperando:
                print(f"GPS: {realizadas}/{len(pendientes)} procesadas; fallas {sum(fallas.values())}; peticiones {cliente.peticiones}.", flush=True)
                ultimo = time.monotonic()
    filas = []
    huellas = {}
    for c in codigos:
        f = archivo(c); datos = cargar_compacto(f, c, desde, hasta)
        if datos is not None:
            filas.append(resumen_semanal(datos, cfg))
            huellas[str(f.relative_to(destino))] = hashlib.sha256(f.read_bytes()).hexdigest()
    resumen = {"desde": desde, "hasta": hasta, "unidades": len(codigos), "completas": len(filas),
               "faltantes": len(codigos) - len(filas), "peticiones": cliente.peticiones, "errores": fallas,
               "coordenadas_guardadas": False, "token_guardado": False,
               "zona_puntos": "America/Lima", "zona_eventos": "UTC", "sha256_compactos": huellas,
               "alcance": "Solo semana nueva; no certifica la caché histórica ni actualiza predicciones"}
    if filas:
        nueva = pd.DataFrame(filas)
        nueva.to_csv(destino / "gps_semana_nueva.csv", index=False)
        anterior = ruta(ajustes["cache_anterior"])
        if anterior.is_file():
            vieja = pd.read_csv(anterior, dtype={"unidad": str})
            if vieja.duplicated(["unidad", "semana"]).any():
                raise ErrorGPS("La caché anterior contiene semanas duplicadas")
            # El archivo original se conserva byte por byte.
            combinada = pd.concat([vieja, nueva], ignore_index=True).drop_duplicates(["unidad", "semana"], keep="last")
            combinada.to_csv(destino / "gps_semanal_combinado.csv", index=False)
            resumen["sha256_cache_anterior"] = hashlib.sha256(anterior.read_bytes()).hexdigest()
    (destino / "descarga.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    return {k: v for k, v in resumen.items() if not k.startswith("sha256")}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config_reto.yaml")
    parser.add_argument("--descargar", action="store_true")
    parser.add_argument("--estado", action="store_true", help="muestra la caché disponible sin usar el token ni consultar la API")
    parser.add_argument("--limite", type=int)
    parser.add_argument("--token-stdin", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        cfg = cargar_config(args.config)
        if args.estado:
            print(json.dumps(estado_descarga(cfg), ensure_ascii=False))
            return 0
        if args.limite is not None and args.limite < 1: raise ErrorGPS("El límite debe ser positivo")
        ajustes = cfg["reto"]["gps_nuevo"]
        cliente = None
        if args.descargar:
            token = os.environ.get(ajustes["token_env"])
            if not token:
                print("Esperando credencial por entrada privada.", flush=True)
                token = sys.stdin.readline().strip() if args.token_stdin else getpass.getpass("X-API-Key (oculta): ")
            cliente = Cliente(token, ajustes["peticiones_por_minuto"], timeout=ajustes["timeout_segundos"])
        informe = ejecutar(cfg, cliente, args.limite)
        print(json.dumps(informe, ensure_ascii=False), flush=True)
        return 2 if informe.get("faltantes", 0) else 0
    except (ErrorGPS, OSError, ValueError):
        print("No se pudo completar GPS. Revisa configuración, credencial, conectividad e informe local; no se muestran datos ni secretos.", file=sys.stderr)
        return 1


if __name__ == "__main__": raise SystemExit(main())
