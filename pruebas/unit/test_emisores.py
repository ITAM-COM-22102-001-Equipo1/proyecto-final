"""Mapa de emisores: CN del emisor → organización → nombre público de la CA (Plan 3, Tarea 6). Sesión falsa.

Los nombres de CA y de organizaciones emisoras son públicos (vienen en cada certificado); no son datos privados.
"""

import csv
from collections import namedtuple

from procesamiento.emisores import COLUMNAS, armar_mapa, cargar_emisores, cn_y_o, main, nombre_publico, problemas

FilaEmisor = namedtuple("FilaEmisor", "issuer_cn issuer_dn")
FilaConteo = namedtuple("FilaConteo", "bucket")
FilaCheckpoint = namedtuple("FilaCheckpoint", "log_id")
FilaCN = namedtuple("FilaCN", "issuer_cn")


def test_cn_y_o_del_dn():
    assert cn_y_o("CN=R11,O=Let's Encrypt,C=US") == ("R11", "Let's Encrypt")
    assert cn_y_o("CN=Solo CN") == ("Solo CN", "desconocido")
    assert cn_y_o(None) == (None, "desconocido")
    assert cn_y_o("esto no es un DN") == (None, "desconocido")


def test_nombre_publico_sin_forma_de_dominio_ni_sufijo():
    assert nombre_publico("GoDaddy.com, Inc.") == "GoDaddy"
    assert nombre_publico("Sectigo Limited") == "Sectigo"
    assert nombre_publico("Google Trust Services LLC") == "Google Trust Services"
    assert nombre_publico("GlobalSign nv-sa") == "GlobalSign"
    assert nombre_publico("Let's Encrypt") == "Let's Encrypt"
    assert nombre_publico("DigiCert Inc") == "DigiCert"
    assert nombre_publico("Actalis S.p.A.") == "Actalis"
    assert nombre_publico("desconocido", "Amazon RSA 2048 M02") == "Amazon RSA 2048 M02"
    for n in ("GoDaddy", "Sectigo", "Let's Encrypt"):
        assert problemas(n) == []
    assert problemas("GoDaddy.com") and problemas("Sectigo Limited") and problemas("")


def test_armar_mapa_usa_la_organizacion_mas_comun_del_cn():
    pares = [("R11", "CN=R11,O=Let's Encrypt"), ("R11", "CN=R11,O=Let's Encrypt"), ("R11", "CN=R11,O=Otra"),
             ("E5", "CN=E5,O=Let's Encrypt"), (None, "CN=Sin Columna,O=Prueba Inc"), (None, None)]
    assert armar_mapa(pares) == {"R11": ("Let's Encrypt", "Let's Encrypt"), "E5": ("Let's Encrypt", "Let's Encrypt"),
                                 "Sin Columna": ("Prueba Inc", "Prueba")}


class SesionFalsa:
    def __init__(self):
        self.consultas = []

    def execute(self, consulta, parametros=()):
        texto = getattr(consulta, "query_string", consulta)
        self.consultas.append((texto, parametros))
        assert texto.startswith("SELECT")
        if "ct.gob_mx" in texto:
            return [FilaEmisor("R11", "CN=R11,O=Let's Encrypt")]
        if "ct.checkpoints" in texto:
            return [FilaCheckpoint("log-a")]
        if "ct.conteos_bucket" in texto:
            return [FilaConteo(b) for b in (3, 7, 5)]
        if "ct.entradas" in texto:
            return [FilaEmisor("WE1", "CN=WE1,O=Google Trust Services")] if parametros[1] == 7 else []
        if "ct.senales" in texto:
            return [FilaCN("R11"), FilaCN("Sin Mapa CA"), FilaCN(None)] if parametros[0] == "bbva" else []
        raise AssertionError(texto)


def test_cli_lee_gob_mx_y_los_dos_buckets_mas_recientes(tmp_path, capsys):
    from pathlib import Path

    from deteccion.catalogo import cargar_catalogo

    cat = cargar_catalogo(Path(__file__).resolve().parents[1] / "fixtures" / "catalogo_prueba")
    salida = tmp_path / "emisores.csv"
    sesion = SesionFalsa()
    assert main(["--salida", str(salida)], sesion=sesion, cat=cat) == 0
    leidos = sorted(p[1] for t, p in sesion.consultas if "ct.entradas" in t)
    assert leidos == [5, 7]
    with salida.open(newline="") as f:
        lector = csv.DictReader(f)
        assert tuple(lector.fieldnames) == COLUMNAS
        filas = list(lector)
    assert [f["issuer_cn"] for f in filas] == ["R11", "WE1"]
    assert cargar_emisores(salida) == {"R11": "Let's Encrypt", "WE1": "Google Trust Services"}
    out = capsys.readouterr().out
    assert "2 CN con mapa" in out and "1 CN de senales sin mapa" in out
