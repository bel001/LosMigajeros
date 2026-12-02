"""La plantilla oficial se llena sin alterar su formato. Datos ficticios."""
import pytest

from app import demo, entrega, ruta_base
from app.entrega import llenar, main
from app.importar import importar

PROBS = {"CLI0001": "0.5231", "CLI0002": "0.0100"}


def test_solo_cambia_la_columna_de_probabilidad():
    plantilla = b"\xef\xbb\xbfcodigo_cliente,fecha_corte,probabilidad\r\nCLI0002,2026-11-01,\r\nCLI0001,2026-11-01,\r\n"
    salida, v = llenar(plantilla, PROBS)
    assert salida == (b"\xef\xbb\xbfcodigo_cliente,fecha_corte,probabilidad\r\n"
                      b"CLI0002,2026-11-01,0.0100\r\nCLI0001,2026-11-01,0.5231\r\n")
    assert v["filas"] == 2 and v["codigos_coinciden"] and v["celdas_vacias"] == 0 and v["probabilidades_en_rango"]


def test_imita_separador_decimal_decimales_y_comillas():
    plantilla = b'"codigo_cliente";"fecha_corte";"probabilidad"\n"CLI0001";01/11/2026;0,00\n"CLI0002";01/11/2026;0,00'
    salida, v = llenar(plantilla, PROBS)
    assert salida == (b'"codigo_cliente";"fecha_corte";"probabilidad"\n"CLI0001";01/11/2026;0,52\n'
                      b'"CLI0002";01/11/2026;0,01')
    assert v["codigos_coinciden"]


@pytest.mark.parametrize("filas", ["CLI0001,x,\nCLI0099,x,\n", "CLI0001,x,\n", "CLI0001,x,\nCLI0001,x,\n"])
def test_detecta_codigos_que_no_coinciden(filas):
    _, v = llenar(("codigo_cliente,fecha_corte,probabilidad\n" + filas).encode(), PROBS)
    assert not v["codigos_coinciden"]


def test_no_escribe_si_algo_falla(tmp_path, capsys):
    plantilla = tmp_path / "plantilla.csv"
    plantilla.write_text("codigo_cliente,fecha_corte,probabilidad\nCLI0001,2026-11-01,\n", encoding="utf-8")
    entrega = tmp_path / "entrega.csv"
    entrega.write_text("codigo_cliente,fecha_corte,probabilidad\nCLI0001,2026-11-01,1.5\n", encoding="utf-8")
    argumentos = ["--plantilla", str(plantilla), "--entrega", str(entrega), "--salida", str(tmp_path / "s.csv"),
                  "--sin-excel"]
    assert main([*argumentos, "--filas", "1"]) == 1 and not (tmp_path / "s.csv").exists()
    entrega.write_text("codigo_cliente,fecha_corte,probabilidad\nCLI0001,2026-11-01,0.4\n", encoding="utf-8")
    assert main([*argumentos, "--filas", "1"]) == 0
    assert "CLI0001" not in capsys.readouterr().out      # no muestra datos de clientes


def test_con_datos_ficticios_usa_la_demo_y_no_toca_la_entrega_real(cfg, monkeypatch, capsys):
    carpeta = ruta_base(cfg).parent / "demo"
    importar(cfg, demo.generar(carpeta, cfg))
    real = ruta_base(cfg).parent / "ENTREGA_FINAL.csv"
    real.write_text("entrega real anterior", encoding="utf-8")
    monkeypatch.setattr(entrega, "cargar_config", lambda: cfg)
    assert entrega.main([]) == 0, capsys.readouterr()
    assert "DATOS FICTICIOS" in capsys.readouterr().out
    assert (carpeta / "ENTREGA_FINAL.csv").is_file()
    assert real.read_text(encoding="utf-8") == "entrega real anterior"


def test_un_relleno_de_un_decimal_no_recorta_las_probabilidades():
    plantilla = b"codigo_cliente,fecha_corte,probabilidad\nCLI0001,x,0.5\nCLI0002,x,0.5\n"
    salida, _ = llenar(plantilla, PROBS)
    assert b"0.5231" in salida and b"0.0100" in salida
