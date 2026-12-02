"""API GPS y caché incremental: pruebas con respuestas y unidades ficticias."""
import copy
import gzip
import json
import urllib.error
import urllib.parse

import pandas as pd
import pytest

from pipeline import cargar_config
from pipeline.gps_millennium import (
    Cliente, ErrorGPS, SinRedirecciones, compactar, descargar_unidad,
    ejecutar, estado_descarga, resumen_semanal, resumen_para_cuota, retry_after,
)


@pytest.fixture
def cfg():
    return copy.deepcopy(cargar_config())


def respuesta():
    return {"ok": True, "code": "ABCDEF0001", "desde": "2026-11-02T05:00:00+00:00",
            "hasta": "2026-11-09T04:59:59+00:00", "historial": {"items": [{"positions": [
                {"t": "2026-11-02 22:00:00", "s": "22", "lat": -12, "lng": -77,
                 "sensores": {"Odómetro Total": "1000 km", "Potencia Señal": "90 %", "Batería Ext": "14 v", "Bloqueo": "OFF"}},
                {"t": "2026-11-02 22:05:00", "s": "20", "lat": -12, "lng": -77,
                 "sensores": {"Odómetro Total": "1010 km"}},
            ]}]}, "eventos": {"hasMore": False, "items": []}}


def test_compactar_no_guarda_coordenadas_direcciones_o_sensores_ajenos():
    d = respuesta()
    d["eventos"]["items"] = [{"id": 1, "time": "2026-11-03 03:00:00", "type": "unplugged",
                                 "address": "direccion ficticia", "latitude": -12, "message": "no guardar este mensaje"}]
    c = compactar(d, "ABCDEF0001", "2026-11-02", "2026-11-08")
    serializado = json.dumps(c)
    for prohibido in ["lat", "lng", "address", "Bloqueo", "no guardar este mensaje"]:
        assert prohibido not in serializado
    assert c["eventos"] == [{"time": "2026-11-03T03:00:00+00:00", "categoria": "n_desconexion"}]
    assert c["puntos"][0]["t"].endswith("-05:00")


def test_resumen_noche_odometro_y_horas(cfg):
    compacto = compactar(respuesta(), "ABCDEF0001", "2026-11-02", "2026-11-08")
    r = resumen_semanal(compacto, cfg)
    assert r["puntos"] == 2 and r["km"] == 10
    assert r["dias_activos"] == 1 and r["n_noche"] == 2
    assert r["horas"] == pytest.approx(5 / 60)
    assert r["pct_noche"] == 1 and r["n_offline"] == 0


def test_sin_reportes_es_desconocido_no_cero(cfg):
    d = respuesta(); d["historial"]["items"] = []
    r = resumen_semanal(compactar(d, "ABCDEF0001", "2026-11-02", "2026-11-08"), cfg)
    assert r["puntos"] == 0
    assert pd.isna(r["km"]) and pd.isna(r["horas"]) and pd.isna(r["dias_activos"])


def test_puntos_fuera_de_la_semana_no_entran(cfg):
    d = respuesta()
    d["historial"]["items"][0]["positions"].append({"t": "2026-11-09 00:00:00", "s": "90"})
    r = resumen_semanal(compactar(d, "ABCDEF0001", "2026-11-02", "2026-11-08"), cfg)
    assert r["puntos"] == 2


def test_cuota_del_dos_no_puede_usar_la_semana_nueva(cfg):
    c = compactar(respuesta(), "ABCDEF0001", "2026-11-02", "2026-11-08")
    r = resumen_para_cuota(c, cfg, "2026-11-02", "2026-11-08")
    assert r["puntos"] == 0 and pd.isna(r["km"])


def test_cambiar_futuro_no_cambia_features_de_la_cuota(cfg):
    c = compactar(respuesta(), "ABCDEF0001", "2026-11-02", "2026-11-08")
    original = resumen_para_cuota(c, cfg, "2026-11-03", "2026-11-08")
    c["puntos"].append({"t": "2026-11-03T01:00:00-05:00", "s": "90", "odo": "9000 km", "senal": "0 %", "bat": "0 v"})
    c["eventos"].append({"time": "2026-11-03T07:00:00+00:00", "categoria": "n_offline"})
    alterado = resumen_para_cuota(c, cfg, "2026-11-03", "2026-11-08")
    pd.testing.assert_series_equal(pd.Series(original), pd.Series(alterado))


def test_corte_anterior_al_vencimiento_tambien_limita(cfg):
    c = compactar(respuesta(), "ABCDEF0001", "2026-11-02", "2026-11-08")
    assert resumen_para_cuota(c, cfg, "2026-11-09", "2026-11-01")["puntos"] == 0


def test_api_no_puede_recortar_silenciosamente_la_semana():
    d = respuesta(); d["desde"] = "2026-11-04T05:00:00+00:00"
    with pytest.raises(ErrorGPS, match="recortó"):
        compactar(d, "ABCDEF0001", "2026-11-02", "2026-11-08")


class RespuestaHTTP:
    headers = {}
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self): return json.dumps(respuesta()).encode()


def test_credencial_solo_en_header_y_fechas_lima():
    pedidos = []
    def abrir(pedido, timeout):
        pedidos.append(pedido)
        return RespuestaHTTP()
    c = Cliente("token-ficticio", 60, abrir=abrir, dormir=lambda _: None)
    descargar_unidad(c, "ABCDEF0001", "2026-11-02", "2026-11-08")
    req = pedidos[0]
    assert req.get_header("X-api-key") == "token-ficticio"
    assert "token-ficticio" not in req.full_url and "api_key" not in req.full_url
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(req.full_url).query)
    assert q["from"] == ["2026-11-02T00:00:00-05:00"]
    assert q["to"] == ["2026-11-08T23:59:59-05:00"]
    assert SinRedirecciones().redirect_request(None, None, 302, "", {}, "https://example.com") is None


def test_error_http_no_filtra_token_cuerpo_ni_unidad():
    def abrir(pedido, timeout):
        raise urllib.error.HTTPError(pedido.full_url, 401, "mensaje privado", {}, None)
    c = Cliente("token-ficticio", 60, abrir=abrir, dormir=lambda _: None)
    with pytest.raises(ErrorGPS) as error:
        c.get("ABCDEF0001", "2026-11-02", "2026-11-08")
    assert "401" in str(error.value)
    assert not any(t in str(error.value) for t in ["token-ficticio", "mensaje privado", "ABCDEF0001"])


def test_paginacion_no_duplica_posiciones_ni_eventos():
    d = respuesta()
    e = {"id": 1, "time": "2026-11-03 03:00:00", "type": "offline_duration"}
    d["eventos"] = {"hasMore": True, "items": [e]}
    d2 = respuesta(); d2["eventos"] = {"hasMore": False, "items": [e, dict(e, id=2)]}
    class Fake:
        def get(self, codigo, inicio, fin, pagina=1): return copy.deepcopy(d if pagina == 1 else d2)
    r = descargar_unidad(Fake(), "ABCDEF0001", "2026-11-02", "2026-11-08")
    assert len(r["puntos"]) == 2 and len(r["eventos"]) == 2


def test_paginacion_incompleta_no_se_acepta():
    d = respuesta(); d["eventos"]["hasMore"] = True
    class Fake:
        def get(self, *args): return copy.deepcopy(d)
    with pytest.raises(ErrorGPS, match="incompleta"):
        descargar_unidad(Fake(), "ABCDEF0001", "2026-11-02", "2026-11-08")


def test_limite_compartido_respeta_retry_after():
    reloj, esperas = [0.0], []
    def dormir(segundos): esperas.append(segundos); reloj[0] += segundos
    n = [0]
    def abrir(req, timeout):
        n[0] += 1
        if n[0] == 1: raise urllib.error.HTTPError(req.full_url, 429, "", {"Retry-After": "12"}, None)
        return RespuestaHTTP()
    c = Cliente("token-ficticio", 60, abrir=abrir, dormir=dormir, reloj=lambda: reloj[0])
    c.get("ABCDEF0001", "2026-11-02", "2026-11-08")
    assert c.peticiones == 2 and max(esperas) >= 12
    assert retry_after("invalido", 3) == 3


def test_reanudacion_sin_consultar_api_y_original_intacto(tmp_path, cfg, monkeypatch):
    from pipeline import gps_millennium as gps
    ajustes = cfg["reto"]["gps_nuevo"]
    ajustes.update(carpeta=str(tmp_path / "gps"), cache_anterior=str(tmp_path / "anterior.csv"))
    anterior = tmp_path / "anterior.csv"
    anterior.write_text("unidad,semana,puntos\nABCDEF0001,2026-10-26,2\n", encoding="utf-8")
    originales = anterior.read_bytes()
    monkeypatch.setattr(gps, "unidades", lambda cfg: ["ABCDEF0001"])
    class Fake:
        peticiones = 0
        def get(self, *args):
            self.peticiones += 1
            return respuesta()
    uno = Fake()
    assert ejecutar(cfg, uno)["completas"] == 1
    assert uno.peticiones == 1 and anterior.read_bytes() == originales
    dos = Fake()
    assert ejecutar(cfg, dos)["completas"] == 1
    assert dos.peticiones == 0
    estado = estado_descarga(cfg)
    assert estado["archivos_en_cache"] == 1 and estado["pendientes"] == 0
    combinada = pd.read_csv(tmp_path / "gps" / "gps_semanal_combinado.csv")
    assert set(combinada.semana) == {"2026-10-26", "2026-11-02"}
    f = next((tmp_path / "gps" / "compactos").rglob("*.gz"))
    with gzip.open(f, "rt", encoding="utf-8") as h:
        assert "token-ficticio" not in h.read()
