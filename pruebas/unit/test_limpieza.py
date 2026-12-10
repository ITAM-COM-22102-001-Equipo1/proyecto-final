"""Limpieza de la 69-B y de los contratos de TI (Plan 3, Tarea 4). Fixtures sintéticos en cp1252, sin red.

Las pruebas que dependen de D28, D29 y D30 (`test_situacion_para_consulta_sigue_d28`,
`test_fecha_lista_sigue_d29`) se escriben después de que André decida (Step 6).
"""

import csv
import hashlib
import io
import re
import shutil
from collections import Counter
from dataclasses import astuple, replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

import procesamiento.limpieza as limpieza
from procesamiento.limpieza import (cargar_limpios, es_ti, escribir_limpios, fecha_sat, leer_69b, leer_contratos,
                                    unir_contratos)
from procesamiento.descargas import FUENTES, Descarga, registrar
from procesamiento.estaticos import FiltroTI, cargar_filtro_ti

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "estaticos"
LISTA = FIXTURES / "lista69b_mini.csv"
CONTRATOS = FIXTURES / "contratos_mini.csv"
FILTRO = replace(cargar_filtro_ti(), usar_descripcion=False)
RFC_13 = re.compile(r"[A-ZÑ&]{4}\d{6}[A-Z0-9]{3}")
RFC_12_O_13 = re.compile(r"\b[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}\b")


def por_id(contratos):
    return {c.id: c for c in contratos}


# --- fechas y filtro -----------------------------------------------------------------------------------------

def test_fechas_sucias_de_la_69b():
    assert fecha_sat("15/06/2018 - 20/06/2018") == date(2018, 6, 15)
    assert fecha_sat("44014") == date(2020, 7, 2)
    assert fecha_sat("13-03-206", "500-05-2016-1 de fecha 13 de marzo de 2016") == date(2016, 3, 13)
    assert fecha_sat("13-03-206") is None


def test_fechas_vacias_o_imposibles_dan_none():
    assert fecha_sat("") is None and fecha_sat("  ") is None
    assert fecha_sat("31/02/2019") is None
    assert fecha_sat("13-03-207", "500-05-2019-9 de fecha 13 de marzo de 2019") is None


def test_partida_multiple_se_separa():
    assert es_ti(("33903", "33301"), "Licencias de software", "", FILTRO)
    assert not es_ti(("33903", "33901"), "Licencias de software", "", FILTRO)
    assert not es_ti(("33301",), "Servicio de limpieza", "", FILTRO)
    assert not es_ti(("33301",), "Servicio", "licencias de software", FILTRO)  # usar_descripcion=False
    assert es_ti(("33301",), "Servicio", "licencias de software", replace(FILTRO, usar_descripcion=True))


def test_palabras_por_raiz_sin_acentos_y_en_frase():
    filtro = FiltroTI(frozenset({"33301"}), ("informatic", "certificado digital"), False)
    assert es_ti(("33301",), "SERVICIOS INFORMÁTICOS", "", filtro)
    assert es_ti(("33301",), "Emisión de Certificados Digitales", "", filtro)
    assert not es_ti(("33301",), "Certificados de estudios digitales", "", filtro)
    assert not es_ti(("33301",), "Reinformaticos", "", filtro)  # la raíz va al inicio de una palabra


def test_filtro_ti_partidas_del_spec():
    f = cargar_filtro_ti()
    assert f.partidas == frozenset({"31904", "32301", "32701", "33301", "33304", "35301", "51501", "59101"})
    assert not any(p.startswith("3360") for p in f.partidas)
    assert isinstance(f.usar_descripcion, bool) and f.palabras
    assert all(p == p.lower() and "á" not in p for p in f.palabras)


# --- 69-B ----------------------------------------------------------------------------------------------------

def test_69b_lee_preambulo_y_situaciones():
    lectura = leer_69b(LISTA)
    assert lectura.corte == date(2026, 10, 31)
    assert dict(lectura.conteos) == {"filas": 9, "Definitivo": 6, "Sentencia Favorable": 1, "Presunto": 1,
                                     "Desvirtuado": 1, "suprimidos": 1, "personas_fisicas": 1, "rfc_invalido": 1,
                                     "fecha_ilegible": 1}
    assert [f.rfc for f in lectura.filas] == ["AAA010101AA1", "AAA010101AA1", "BBB020202BB2", "CCC030303CC3",
                                              "DDD040404DD4", "EEE050505EE5"]
    uno, sentencia, presunto, desvirtuado, sin_dof, ilegible = lectura.filas
    assert (uno.situacion, uno.fecha_presuncion, uno.fecha_definitivo, uno.fecha_pag_definitivo) == (
        "Definitivo", date(2018, 6, 15), date(2019, 2, 15), date(2019, 2, 1))
    assert (sentencia.situacion, sentencia.fecha_sentencia) == ("Sentencia Favorable", date(2020, 7, 2))
    assert presunto.fecha_presuncion == date(2016, 3, 13)
    assert (desvirtuado.situacion, desvirtuado.fecha_desvirtuado) == ("Desvirtuado", date(2017, 6, 20))
    assert (sin_dof.fecha_definitivo, sin_dof.fecha_pag_definitivo) == (None, date(2025, 10, 10))
    assert (ilegible.fecha_definitivo, ilegible.fecha_pag_definitivo) == (None, date(2019, 3, 1))


def test_rfc_suprimido_se_excluye():
    lectura = leer_69b(LISTA)
    assert lectura.conteos["suprimidos"] == 1
    assert not any(set(f.rfc) == {"X"} for f in lectura.filas)


def test_69b_descarta_personas_fisicas():
    lectura = leer_69b(LISTA)
    assert lectura.conteos["personas_fisicas"] == 1
    assert all(len(f.rfc) == 12 for f in lectura.filas)
    assert not any(RFC_13.search(" ".join(map(str, astuple(f)))) for f in lectura.filas)


def test_69b_con_otro_encabezado_falla(tmp_path):
    malo = tmp_path / "malo.csv"
    malo.write_bytes(LISTA.read_bytes().replace("Publicación DOF definitivos".encode("cp1252"), b"Otra cosa"))
    with pytest.raises(ValueError):
        leer_69b(malo)


# --- contratos -----------------------------------------------------------------------------------------------

def test_contratos_del_fixture_y_sus_conteos():
    contratos, conteos = leer_contratos(CONTRATOS, 2025, FILTRO)
    assert [c.id for c in contratos] == ["CT-0001", "CT-0002", "CT-0003", "CT-0005"]
    assert dict(conteos) == {"filas": 8, "apf": 7, "ti": 5, "duplicados": 1, "firma_vacia": 1, "no_mxn": 1,
                             "no_mxn_importe_USD": Decimal("10000"), "persona_fisica": 1, "reemplazos": 1}
    c = por_id(contratos)["CT-0001"]
    assert (c.anio_archivo, c.clave_institucion, c.siglas, c.clave_uc, c.tipo_procedimiento) == (
        2025, "99001", "DEPFIC", "099001999", "LICITACIÓN PÚBLICA")
    assert (c.rfc, c.proveedor, c.importe, c.moneda) == (
        "AAA010101AA1", "PROVEEDOR FICTICIO UNO, S.A. DE C.V.", Decimal("1500000.50"), "MXN")


def test_campo_con_salto_de_linea():
    c = por_id(leer_contratos(CONTRATOS, 2025, FILTRO)[0])["CT-0001"]
    assert c.titulo == "Licencias de software\npara oficinas"
    assert c.partidas == ("33903", "33301")


def test_bytes_que_cp1252_no_define_se_reemplazan_y_se_cuentan():
    contratos, conteos = leer_contratos(CONTRATOS, 2025, FILTRO)
    assert "�" in por_id(contratos)["CT-0003"].titulo and conteos["reemplazos"] == 1


def test_firma_vacia_usa_inicio():
    c = por_id(leer_contratos(CONTRATOS, 2025, FILTRO)[0])
    assert (c["CT-0001"].fecha, c["CT-0001"].fuente_fecha) == (date(2024, 3, 15), "firma")
    assert (c["CT-0002"].fecha, c["CT-0002"].fuente_fecha) == (date(2024, 5, 16), "inicio")


def test_usd_no_se_suma():
    contratos, conteos = leer_contratos(CONTRATOS, 2025, FILTRO)
    usd = por_id(contratos)["CT-0003"]
    assert (usd.moneda, usd.importe, usd.importe_mxn) == ("USD", Decimal("10000"), None)
    assert sum(c.importe_mxn for c in contratos if c.importe_mxn is not None) == Decimal("1845000.50")
    assert conteos["no_mxn"] == 1 and conteos["no_mxn_importe_USD"] == Decimal("10000")


def test_solo_apf():
    contratos, conteos = leer_contratos(CONTRATOS, 2025, FILTRO)
    assert "CT-0004" not in por_id(contratos) and conteos["apf"] == 7


def test_contrato_de_persona_fisica_queda_sin_rfc_ni_nombre():
    contratos, conteos = leer_contratos(CONTRATOS, 2025, FILTRO)
    c = por_id(contratos)["CT-0005"]
    assert (c.rfc, c.proveedor, c.importe) == (None, None, Decimal("45000"))
    assert conteos["persona_fisica"] == 1
    texto = " ".join(" ".join(map(str, astuple(x))) for x in contratos)
    assert not RFC_13.search(texto) and "PERSONA FICTICIA" not in texto


def test_codigo_repetido_gana_el_archivo_mas_reciente(tmp_path):
    with CONTRATOS.open(encoding="cp1252", errors="replace", newline="") as f:
        filas = list(csv.reader(f))
    nueva = next(x for x in filas if x[35] == "CT-0001")
    nueva[44] = "999"
    salida = io.StringIO()
    csv.writer(salida, lineterminator="\n").writerows([filas[0], nueva])
    (tmp_path / "c2026.csv").write_bytes(salida.getvalue().encode("cp1252"))
    de_2025 = leer_contratos(CONTRATOS, 2025, FILTRO)[0]
    de_2026 = leer_contratos(tmp_path / "c2026.csv", 2026, FILTRO)[0]
    for orden in ([de_2025, de_2026], [de_2026, de_2025]):
        unidos, duplicados = unir_contratos(orden)
        c = por_id(unidos)["CT-0001"]
        assert (c.anio_archivo, c.importe, duplicados, len(unidos)) == (2026, Decimal("999"), 1, 4)


def test_contratos_con_columna_movida_falla(tmp_path):
    malo = tmp_path / "malo.csv"
    malo.write_bytes(CONTRATOS.read_bytes().replace(b"Importe DRC", b"Otra cosa"))
    with pytest.raises(ValueError):
        leer_contratos(malo, 2025, FILTRO)


# --- limpios y CLI -------------------------------------------------------------------------------------------

def test_limpios_ida_y_vuelta(tmp_path, monkeypatch):
    monkeypatch.setattr(limpieza, "PRIVADO", tmp_path)
    contratos = leer_contratos(CONTRATOS, 2025, FILTRO)[0]
    lectura = leer_69b(LISTA)
    escribir_limpios(tmp_path / "limpios", contratos, lectura)
    otros, otra = cargar_limpios(tmp_path / "limpios")
    assert otros == contratos and otra.filas == lectura.filas and otra.corte == lectura.corte


def _entorno(tmp_path, monkeypatch):
    """datos/privado y el manifiesto dentro de tmp_path; las 5 fuentes registradas como en la VM."""
    privado = tmp_path / "privado"
    monkeypatch.setattr(limpieza, "PRIVADO", privado)
    monkeypatch.setattr(limpieza, "MANIFIESTO", tmp_path / "descargas.json")
    for nombre in limpieza.FUENTES_LIMPIEZA:
        f = FUENTES[nombre]
        ruta = privado / "descargas" / nombre / f"2026-12-10-{f.archivo}"
        ruta.parent.mkdir(parents=True)
        shutil.copy(LISTA if nombre == "69b" else CONTRATOS, ruta)
        cuerpo = ruta.read_bytes()
        registrar(tmp_path / "descargas.json", Descarga(nombre, f.url, ruta.name, len(cuerpo),
                                                        hashlib.sha256(cuerpo).hexdigest(),
                                                        "2026-12-10T05:26:16+00:00"))
    return privado


def _cli(privado, tmp_path, *extra):
    return limpieza.main(["--descargas", str(privado / "descargas"), "--salida", str(privado / "limpios"),
                          "--reporte", str(tmp_path / "reporte.md"), *extra])


def test_limpios_no_traen_rfc_de_13(tmp_path, monkeypatch, capsys):
    privado = _entorno(tmp_path, monkeypatch)
    assert _cli(privado, tmp_path) == 0
    escritos = sorted((privado / "limpios").iterdir())
    assert [p.name for p in escritos] == ["contratos_ti.csv", "lista69b.csv"]
    for p in escritos:
        texto = p.read_text(encoding="utf-8")
        assert not RFC_13.search(texto) and "PERSONA FICTICIA" not in texto
    assert "AAA010101AA1" in (privado / "limpios" / "contratos_ti.csv").read_text(encoding="utf-8")
    reporte = (tmp_path / "reporte.md").read_text(encoding="utf-8")
    salida = capsys.readouterr()
    for texto in (reporte, salida.out + salida.err):
        assert not RFC_12_O_13.search(texto) and "FICTICI" not in texto


def test_reporte_pasa_los_conteos_por_la_celda(tmp_path, monkeypatch):
    privado = _entorno(tmp_path, monkeypatch)
    assert _cli(privado, tmp_path, "--conteo-69b") == 0
    reporte = (tmp_path / "reporte.md").read_text(encoding="utf-8")
    assert "<5" in reporte and "Conteo previo de D40" in reporte
    assert re.search(r"personas físicas descartadas \| <5", reporte)


def test_reporte_no_deja_despejar_una_celda_por_resta():
    d40 = {"Contratos APF sin filtro de TI": {"dof_definitivo": Counter(rfc=26, contratos=38, antes=36, despues=2)}}
    texto = limpieza.armar_reporte(date(2026, 12, 12), {}, leer_69b(LISTA), {}, [], 0, d40)
    fila = next(x for x in texto.splitlines() if x.startswith("| dof_definitivo"))
    assert fila.split(" | ")[1:5] == ["26", "38", "x", "<5"]


def test_cli_verifica_el_manifiesto(tmp_path, monkeypatch):
    privado = _entorno(tmp_path, monkeypatch)
    cambiado = next((privado / "descargas" / "contratos_2024").iterdir())
    cambiado.write_bytes(cambiado.read_bytes() + b"\n")
    assert _cli(privado, tmp_path) == 1
    assert not (privado / "limpios").exists() and not (tmp_path / "reporte.md").exists()


def test_escritor_rechaza_ruta_fuera_de_privado(tmp_path, monkeypatch):
    monkeypatch.setattr(limpieza, "PRIVADO", tmp_path / "privado")
    with pytest.raises(ValueError):
        escribir_limpios(tmp_path / "fuera", [], leer_69b(LISTA))
    assert not (tmp_path / "fuera").exists()


def test_reporte_usa_la_supresion_compartida_sin_perder_claves():
    from analisis import supresion
    assert limpieza.celda_reporte is supresion.celda
    valores = {"antes": 3, "despues": 40, "sin_fecha": 0}
    assert limpieza.grupo_reporte(valores) == supresion.grupo(valores)
    # si la supresión compartida junta todo en «otras», el reporte conserva cada clave como oculta
    junto = {"a": 1, "b": 1, "c": 5}
    if set(supresion.grupo(junto)) == {supresion.OTRAS}:
        assert limpieza.grupo_reporte(junto) == {"a": "x", "b": "x", "c": "x"}
    assert set(limpieza.grupo_reporte(junto)) == {"a", "b", "c"}
