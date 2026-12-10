"""Mapa de emisores: CN del emisor → organización → nombre público de la CA (Plan 3, Tarea 6). Sesión falsa.

Los nombres de CA y de organizaciones emisoras son públicos (vienen en cada certificado); no son datos privados.
"""

import csv
from collections import namedtuple
from pathlib import Path

import pytest

from deteccion.catalogo import cargar_catalogo
from procesamiento.emisores import COLUMNAS, armar_mapa, cargar_emisores, cn_y_o, main, nombre_publico, problemas

FilaEmisor = namedtuple("FilaEmisor", "issuer_cn issuer_dn")
FilaConteo = namedtuple("FilaConteo", "bucket")
FilaCheckpoint = namedtuple("FilaCheckpoint", "log_id")
FilaCN = namedtuple("FilaCN", "issuer_cn")
CAT = cargar_catalogo(Path(__file__).resolve().parents[1] / "fixtures" / "catalogo_prueba")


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


class SesionSinEntradas(SesionFalsa):
    """Una segunda sesión: `gob_mx` solo trae R11 y los buckets ya no tienen entradas (WE1 no se ve)."""

    def execute(self, consulta, parametros=()):
        texto = getattr(consulta, "query_string", consulta)
        if "ct.entradas" in texto:
            self.consultas.append((texto, parametros))
            return []
        return super().execute(consulta, parametros)


def test_cli_conserva_nombres_revisados_y_cn_ya_mapeados(tmp_path):
    salida = tmp_path / "emisores.csv"
    assert main(["--salida", str(salida)], sesion=SesionFalsa(), cat=CAT) == 0
    # André revisa un nombre entre corridas; la segunda corrida ya no ve WE1.
    texto = salida.read_text()
    assert "R11,Let's Encrypt,Let's Encrypt\n" in texto
    salida.write_text(texto.replace("R11,Let's Encrypt,Let's Encrypt", "R11,Let's Encrypt,ISRG Let's Encrypt"))
    assert main(["--salida", str(salida)], sesion=SesionSinEntradas(), cat=CAT) == 0
    assert cargar_emisores(salida) == {"R11": "ISRG Let's Encrypt", "WE1": "Google Trust Services"}


def test_cli_agrega_solo_cn_nuevos_como_propuesta(tmp_path, capsys):
    salida = tmp_path / "emisores.csv"
    salida.write_text("issuer_cn,organizacion,nombre_publico\nR11,Let's Encrypt,ISRG Let's Encrypt\n")
    assert main(["--salida", str(salida)], sesion=SesionFalsa(), cat=CAT) == 0
    assert cargar_emisores(salida) == {"R11": "ISRG Let's Encrypt", "WE1": "Google Trust Services"}
    assert "1 CN nuevos" in capsys.readouterr().out


def test_cargar_emisores_valida_cada_nombre_publico(tmp_path):
    ruta = tmp_path / "emisores.csv"
    for malo in ("", "GoDaddy.com", "Sectigo Limited", "zq1banco.com", "Fraude CA"):
        ruta.write_text(f"issuer_cn,organizacion,nombre_publico\nCN Ficticio,Organizacion Secreta,{malo}\n")
        with pytest.raises(ValueError, match="CN Ficticio") as error:
            cargar_emisores(ruta)
        assert "Organizacion Secreta" not in str(error.value) and (not malo or malo not in str(error.value))
    ruta.write_text("issuer_cn,organizacion,nombre_publico\nCN Ficticio,Uno,Uno\nCN Ficticio,Dos,Dos\n")
    with pytest.raises(ValueError, match="CN Ficticio"):
        cargar_emisores(ruta)


def test_cli_no_escribe_si_el_mapa_existente_no_pasa(tmp_path, capsys):
    salida = tmp_path / "emisores.csv"
    original = "issuer_cn,organizacion,nombre_publico\nR11,Let's Encrypt,Lets.Encrypt\n"
    salida.write_text(original)
    assert main(["--salida", str(salida)], sesion=SesionFalsa(), cat=CAT) == 1
    assert salida.read_text() == original
    assert "R11" in capsys.readouterr().err
