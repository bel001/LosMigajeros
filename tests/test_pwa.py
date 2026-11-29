"""La PWA es instalable y no guarda datos en el teléfono."""
import json
import struct

from app import FRONTEND


def test_manifest_e_iconos():
    manifest = json.loads((FRONTEND / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["display"] == "standalone" and manifest["start_url"] == "/"
    for icono in manifest["icons"]:
        cabecera = (FRONTEND / icono["src"].lstrip("/")).read_bytes()[:24]
        ancho, alto = struct.unpack(">II", cabecera[16:24])
        assert cabecera[:4] == b"\x89PNG" and f"{ancho}x{alto}" == icono["sizes"]


def test_el_service_worker_cachea_la_interfaz_completa_y_nunca_la_api():
    codigo = (FRONTEND / "sw.js").read_text(encoding="utf-8")
    assert 'url.pathname.startsWith("/api")) return;' in codigo
    for modulo in (FRONTEND / "js").glob("*.js"):
        assert f'"/js/{modulo.name}"' in codigo, f"falta {modulo.name} en la lista del service worker"
    assert '"/api' not in codigo.split("const INTERFAZ")[1].split("];")[0]


def test_la_interfaz_no_usa_recursos_externos():
    for archivo in [*FRONTEND.rglob("*.html"), *FRONTEND.rglob("*.css"), *FRONTEND.rglob("*.js")]:
        texto = archivo.read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")
        assert "http://" not in texto and "https://" not in texto, archivo.name
        assert ".innerHTML" not in texto, archivo.name
