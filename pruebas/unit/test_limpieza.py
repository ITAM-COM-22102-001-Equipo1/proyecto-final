"""Limpieza de la 69-B y de los contratos de TI (Plan 3, Tarea 4). Fixtures sintéticos en cp1252, sin red.

Las pruebas `*_por_omision` fijan las opciones por omisión de D28 y D29 (pendientes de André); cuando él decida,
se cambian junto con la regla (Step 6).
"""

import csv
import hashlib
import io
import re
import shutil
from collections import Counter
from dataclasses import astuple, replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

import procesamiento.limpieza as limpieza
from analisis import supresion
from procesamiento.limpieza import (cargar_limpios, es_ti, escribir_limpios, fecha_sat, leer_69b, leer_contratos,
                                    unir_contratos)
from procesamiento.descargas import FUENTES, Descarga, registrar
from procesamiento.estaticos import FiltroTI, cargar_filtro_ti, sin_acentos
from pruebas.ficticios import RFC_UNO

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
    fuera = [limpieza.Contrato("F-1", 2024, "99001", "DEPFIC", "DEPENDENCIA FICTICIA UNO", "099001999", ("21101",),
                               "ADJUDICACIÓN DIRECTA", "", date(2024, 1, 10), "firma", Decimal("30000.50"), "MXN",
                               "EEE050505EE5", None)]
    escribir_limpios(tmp_path / "limpios", contratos, lectura, fuera)
    otros, otra = cargar_limpios(tmp_path / "limpios")
    assert otros == contratos and otra.filas == lectura.filas and otra.corte == lectura.corte
    assert limpieza.cargar_fuera_ti(tmp_path / "limpios") == fuera


def _entorno(tmp_path, monkeypatch, contratos: bytes | None = None):
    """datos/privado y el manifiesto dentro de tmp_path; las 5 fuentes registradas como en la VM. `contratos`
    reemplaza al fixture en los 4 archivos de contratos."""
    privado = tmp_path / "privado"
    monkeypatch.setattr(limpieza, "PRIVADO", privado)
    monkeypatch.setattr(limpieza, "MANIFIESTO", tmp_path / "descargas.json")
    for nombre in limpieza.FUENTES_LIMPIEZA:
        f = FUENTES[nombre]
        ruta = privado / "descargas" / nombre / f"2026-12-10-{f.archivo}"
        ruta.parent.mkdir(parents=True)
        if nombre != "69b" and contratos is not None:
            ruta.write_bytes(contratos)
        else:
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
    assert [p.name for p in escritos] == ["contratos_69b_fuera_ti.csv", "contratos_ti.csv", "lista69b.csv"]
    for p in escritos:
        texto = p.read_text(encoding="utf-8")
        assert not RFC_13.search(texto) and "PERSONA FICTICIA" not in texto
    assert "AAA010101AA1" in (privado / "limpios" / "contratos_ti.csv").read_text(encoding="utf-8")
    reporte = (tmp_path / "reporte.md").read_text(encoding="utf-8")
    salida = capsys.readouterr()
    for texto in (reporte, salida.out + salida.err):
        assert not RFC_12_O_13.search(texto) and "FICTICI" not in texto


def test_fuera_de_ti_solo_contratos_apf_de_rfc_en_la_69b_sin_nombre(tmp_path, monkeypatch, capsys):
    """Consulta 5, conjunto «fuera de TI» (D40): `contratos_69b_fuera_ti.csv` lleva los contratos APF que NO son de
    TI de los RFC (personas morales) que están en la 69-B con cualquier situación (la consulta decide cuáles
    cuentan, D28). Del fixture: CT-0006 y CT-0007 (EEE…, definitivo); más F-BBB (presunto) y F-CCC (desvirtuado),
    copias de CT-0006 con otro RFC. No entran F-FFF (su RFC no está en la lista), los de TI (CT-0001, CT-0002,
    CT-0003), el estatal (CT-0004) ni el de persona física (CT-0005). Sin nombre ni título: la consulta no los usa."""
    extra = [_fila("F-BBB", c64="BBB020202BB2"), _fila("F-CCC", c64="CCC030303CC3"),
             _fila("F-FFF", c64="FFF060606FF6")]
    privado = _entorno(tmp_path, monkeypatch, _cp1252(_filas_contratos() + extra))
    assert _cli(privado, tmp_path) == 0
    fuera = limpieza.cargar_fuera_ti(privado / "limpios")
    assert sorted(c.id for c in fuera) == ["CT-0006", "CT-0007", "F-BBB", "F-CCC"]
    assert {c.rfc for c in fuera} == {"EEE050505EE5", "BBB020202BB2", "CCC030303CC3"}
    assert all(c.proveedor is None and c.titulo == "" for c in fuera)
    assert not {c.id for c in cargar_limpios(privado / "limpios")[0]} & {c.id for c in fuera}
    escrito = (privado / "limpios" / limpieza.FUERA_TI_CSV).read_text(encoding="utf-8")
    assert "PROVEEDOR FICTICIO" not in escrito and "limpieza" not in escrito.lower()
    salida = capsys.readouterr().out
    assert "fuera de TI" in salida and not RFC_12_O_13.search(salida)


def test_reporte_pasa_los_conteos_por_la_celda(tmp_path, monkeypatch):
    privado = _entorno(tmp_path, monkeypatch)
    assert _cli(privado, tmp_path, "--conteo-69b") == 0
    reporte = (tmp_path / "reporte.md").read_text(encoding="utf-8")
    assert "Conteo previo de D40" in reporte
    assert re.search(r"\| personas físicas descartadas \| <5 \|", reporte)
    assert re.search(r"\| fechas ilegibles o fuera de \[2014, fecha de lectura\] \(campos\) \| <5 \|", reporte)  # 1 aquí
    # D40 del fixture: solo EEE… (1 RFC, 2 contratos fuera de TI, después de su listado)
    fuera = next(t for s, t in _d40(reporte) if s == "Contratos APF fuera de TI" and t)
    assert fuera == [{"RFC definitivos con contrato": "<5", "Contratos": "<5", "Fechados por inicio": 0}]


def test_reporte_no_deja_despejar_una_celda_por_resta():
    momentos = Counter({("antes", "antes", "antes"): 36, ("despues", "despues", "despues"): 2})
    d40 = {"Contratos APF fuera de TI": limpieza.ConteoD40(26, 38, 0, momentos)}
    texto = limpieza.armar_reporte(date(2026, 12, 12), {}, leer_69b(LISTA), {}, [], 0, d40)
    assert "| 26 | 38 | 0 |" in texto
    fila = next(x for x in texto.splitlines() if x.startswith("| dof_definitivo |") and "presuncion" not in x)
    assert fila.split(" | ")[1:4] == ["x", "<5", "0"]


def test_cli_verifica_el_manifiesto(tmp_path, monkeypatch):
    privado = _entorno(tmp_path, monkeypatch)
    cambiado = next((privado / "descargas" / "contratos_2024").iterdir())
    cambiado.write_bytes(cambiado.read_bytes() + b"\n")
    assert _cli(privado, tmp_path) == 1
    assert not (privado / "limpios").exists() and not (tmp_path / "reporte.md").exists()


def test_escritor_rechaza_ruta_fuera_de_privado(tmp_path, monkeypatch):
    monkeypatch.setattr(limpieza, "PRIVADO", tmp_path / "privado")
    with pytest.raises(ValueError):
        escribir_limpios(tmp_path / "fuera", [], leer_69b(LISTA), [])
    assert not (tmp_path / "fuera").exists()


def test_reporte_usa_la_supresion_compartida_sin_perder_claves():
    assert limpieza.celda_reporte is supresion.celda
    valores = {"antes": 3, "despues": 40, "sin_fecha": 0}
    assert limpieza.grupo_reporte(valores) == supresion.grupo(valores)
    # si la supresión compartida junta todo en «otras», el reporte conserva cada clave como oculta
    junto = {"a": 1, "b": 1, "c": 5}
    assert set(supresion.grupo(junto)) == {supresion.OTRAS}
    assert limpieza.grupo_reporte(junto) == {"a": "x", "b": "x", "c": "x"}


# --- auditoría del Step 8 (T4-1 a T4-7) ----------------------------------------------------------------------

def _filas_contratos() -> list[list[str]]:
    with CONTRATOS.open(encoding="cp1252", errors="replace", newline="") as f:
        return list(csv.reader(f))


def _cp1252(filas: list[list[str]]) -> bytes:
    """CSV en cp1252; un U+FFFD se escribe como 0x81, un byte que cp1252 no define (así llega en los datos)."""
    salida = io.StringIO()
    csv.writer(salida, lineterminator="\n").writerows(filas)
    return b"\x81".join(x.encode("cp1252") for x in salida.getvalue().split("�"))


def _fila(id_: str, **cambios: str) -> list[str]:
    """Una fila del fixture (CT-0006: APF, partida 33301, RFC EEE…, definitivo) con otro código y cambios por
    índice de columna: `_fila("X", c37="Licencias de software")`."""
    fila = list(next(x for x in _filas_contratos() if x[35] == "CT-0006"))
    fila[35] = id_
    for k, v in cambios.items():
        fila[int(k[1:])] = v
    return fila


def _valor(texto: str):
    t = texto.strip()
    return int(t) if re.fullmatch(r"\d+", t) else t


def _tablas(texto: str) -> list[tuple[str, list[dict]]]:
    """Cada tabla markdown del reporte como (último encabezado «#», [fila como dict por columna])."""
    salida, seccion, encabezado = [], "", None
    for linea in texto.splitlines():
        if linea.startswith("#"):
            seccion = linea.lstrip("#").strip()
        if not linea.startswith("|"):
            encabezado = None
            continue
        celdas = [x.strip() for x in linea.strip().strip("|").split("|")]
        if encabezado is None:
            encabezado = celdas
            salida.append((seccion, []))
        elif set(linea.replace("|", "").strip()) - {"-"}:
            salida[-1][1].append(dict(zip(encabezado, map(_valor, celdas))))
    return salida


def _d40(texto: str) -> list[tuple[str, list[dict]]]:
    return _tablas(texto[texto.index("Conteo previo de D40"):])


def _definitivo(presuncion: date, definitivo: date) -> limpieza.Fila69B:
    return limpieza.Fila69B(RFC_UNO, limpieza.DEFINITIVO, presuncion, definitivo, None, None, None)


def _contrato(id_: str, fecha: date, fuente: str = "firma", rfc: str | None = RFC_UNO) -> limpieza.Contrato:
    return limpieza.Contrato(id_, 2024, "99001", "DEPFIC", "DEPENDENCIA FICTICIA UNO", "099001999", ("33301",),
                             "LICITACIÓN PÚBLICA", "Licencias de software", fecha, fuente, Decimal("1000"), "MXN",
                             rfc, "PROVEEDOR FICTICIO UNO" if rfc else None)


def _reporte_d40(contratos, fila) -> str:
    d40 = {"Contratos APF de TI": limpieza.conteo_d40(contratos, {RFC_UNO: fila})}
    return limpieza.armar_reporte(date(2026, 12, 12), {}, leer_69b(LISTA), {}, [], 0, d40)


def test_d40_cambian_no_despeja_despues():
    """13 contratos de un RFC: con la presunción 10 quedan después y 3 antes; con el DOF, los 13 antes. Si
    «Cambian» (10) se ve junto al «Después» por omisión (0), despeja la «x» de «Después» y con ella el 3."""
    fila = _definitivo(date(2020, 1, 1), date(2025, 1, 1))
    contratos = ([_contrato(f"C{i}", date(2022, 1, 1)) for i in range(10)]
                 + [_contrato(f"D{i}", date(2019, 1, 1)) for i in range(3)])
    texto = _reporte_d40(contratos, fila)
    presuncion = [f for _, t in _d40(texto) for f in t if f.get("Fecha de listado (D29)") == "presuncion"]
    assert presuncion
    for f in presuncion:
        cambian = next(v for k, v in f.items() if k.startswith("Cambian"))
        assert not any(isinstance(v, int) for v in (f["Antes"], f["Después"], cambian)), f
    momentos = next(t for _, t in _d40(texto) if t and "presuncion" in t[0])
    assert supresion.despejadas(13, [f["Contratos"] for f in momentos]) == []


def test_d40_inicio_no_despeja_firma():
    """13 contratos, 10 por inicio: «Fechados por inicio» junto a «Contratos» despejaría los 3 de firma."""
    fila = _definitivo(date(2020, 1, 1), date(2025, 1, 1))
    contratos = ([_contrato(f"C{i}", date(2019, 1, 1), "inicio") for i in range(10)]
                 + [_contrato(f"D{i}", date(2019, 1, 1)) for i in range(3)])
    celdas = [f["Fechados por inicio"] for _, t in _d40(_reporte_d40(contratos, fila)) for f in t
              if "Fechados por inicio" in f]
    assert celdas and not any(isinstance(v, int) for v in celdas), celdas


def test_tabla_por_archivo_no_despeja_sin_fecha():
    """TI 20 y 30, 3 sin fecha en un archivo, 47 únicos: «<5» sale de 20 + 30 − 47 si nada más se oculta."""
    por_archivo = {"contratos_2024": Counter(filas=40, apf=35, ti=20),
                   "contratos_2025": Counter(filas=60, apf=50, ti=30, sin_fecha=3)}
    contratos = [_contrato(f"C{i}", date(2024, 1, 1)) for i in range(47)]
    texto = limpieza.armar_reporte(date(2026, 12, 12), {}, leer_69b(LISTA), por_archivo, contratos, 0)
    archivos = next(t for _, t in _tablas(texto) if t and "Archivo" in t[0])
    unidos = {f["Contratos de TI, 2023-2026 unidos"]: f["Contratos"] for _, t in _tablas(texto)
              for f in t if "Contratos de TI, 2023-2026 unidos" in f}
    total = sum(f["TI"] for f in archivos)
    assert total == 50  # los dos TI se ven: el total de la resta es público
    celdas = [unidos["únicos"], unidos["código repetido entre archivos (gana el más reciente)"]]
    celdas += [f[c] for f in archivos for c in ("repetidos", "sin fecha", "importe ilegible", "sin código") if c in f]
    assert supresion.despejadas(total, celdas) == []
    assert all("sin código" in f for f in archivos)  # se publica (antes ni salía y también se despejaba)


def test_sin_rfc_no_despeja_con_rfc():
    """10 únicos y 8 sin RFC: el complemento (2 con RFC) sale de la resta."""
    contratos = ([_contrato(f"C{i}", date(2024, 1, 1), rfc=None) for i in range(8)]
                 + [_contrato(f"D{i}", date(2024, 1, 1)) for i in range(2)])
    texto = limpieza.armar_reporte(date(2026, 12, 12), {}, leer_69b(LISTA), {}, contratos, 0)
    fila = next(f for _, t in _tablas(texto) for f in t
                if str(f.get("Contratos de TI, 2023-2026 unidos", "")).startswith("sin RFC ni nombre"))
    assert not isinstance(fila["Contratos"], int), fila


def _contratos_d40(*extra: list[str]) -> bytes:
    """13 contratos APF del RFC definitivo EEE… (2024, después de su listado): 10 de TI y 3 que no."""
    filas = [_fila(f"D40-{i:02}", c37="Licencias de software") for i in range(10)]
    filas += [_fila(f"D40-{i:02}") for i in range(10, 13)]  # «Servicio de limpieza»: no es TI
    return _cp1252([_filas_contratos()[0], *filas, *extra])


def test_d40_tablas_no_se_restan(tmp_path, monkeypatch):
    """Si una tabla de D40 es subconjunto de otra (TI ⊂ toda la APF), la resta de sus celdas despeja una chica:
    13 en la APF y 10 de TI dejan ver 3 fuera de TI."""
    privado = _entorno(tmp_path, monkeypatch, _contratos_d40())
    assert _cli(privado, tmp_path, "--conteo-69b") == 0
    texto = (tmp_path / "reporte.md").read_text(encoding="utf-8")
    contratos = [f["Contratos"] for _, t in _d40(texto) for f in t[:1]
                 if "RFC definitivos con contrato" in f and isinstance(f["Contratos"], int)]
    assert contratos  # alguna tabla de D40 publica sus contratos
    assert not [(a, b) for a in contratos for b in contratos if 1 <= a - b <= 4], contratos


def test_d40_reporta_descartes_de_la_segunda_pasada(tmp_path, monkeypatch):
    """La pasada sin filtro de TI descarta filas del RFC definitivo (importe vacío, sin fechas): se cuentan."""
    sin_importe = [_fila(f"D40-I{i}", c44="") for i in range(2)]
    sin_fechas = _fila("D40-F", c41="", c43="")
    privado = _entorno(tmp_path, monkeypatch, _contratos_d40(*sin_importe, sin_fechas))
    assert _cli(privado, tmp_path, "--conteo-69b") == 0
    texto = (tmp_path / "reporte.md").read_text(encoding="utf-8")
    descartes = [f for _, t in _d40(texto) for f in t if "importe ilegible" in f]
    assert descartes == [{"sin fecha": "<5", "importe ilegible": 8, "sin código": 0}]  # 4 archivos iguales


# T4-2: las opciones por omisión de D28 y D29, con valores del fixture.

def test_situacion_para_consulta_por_omision():
    filas = leer_69b(LISTA).filas
    for orden in (filas, filas[::-1]):  # al revés, la fila Definitivo de AAA… queda al final: no gana por eso
        s = limpieza.situacion_para_consulta(orden)
        assert {r: f.situacion for r, f in s.items()} == {
            "AAA010101AA1": "Sentencia Favorable", "BBB020202BB2": "Presunto", "CCC030303CC3": "Desvirtuado",
            "DDD040404DD4": "Definitivo", "EEE050505EE5": "Definitivo"}
        assert s["AAA010101AA1"].fecha_sentencia == date(2020, 7, 2)  # la fila Sentencia, no la Definitivo


def test_fecha_lista_por_omision():
    f = {x.rfc: x for x in leer_69b(LISTA).filas if x.situacion in ("Definitivo", "Presunto")}
    assert limpieza.fecha_lista(f["EEE050505EE5"]) == date(2019, 3, 1)  # DOF ilegible: página del SAT
    assert limpieza.fecha_lista(f["DDD040404DD4"]) == date(2025, 10, 10)  # sin DOF: página del SAT
    assert limpieza.fecha_lista(f["AAA010101AA1"]) == date(2019, 2, 15)  # DOF
    assert limpieza.fecha_lista(f["AAA010101AA1"], "pag_definitivo") == date(2019, 2, 1)
    assert limpieza.fecha_lista(f["AAA010101AA1"], "presuncion") == date(2018, 6, 15)
    for fuente in limpieza.FUENTES_LISTADO:
        assert limpieza.fecha_lista(f["BBB020202BB2"], fuente) == date(2016, 3, 13)  # un presunto: su presunción


def test_conteo_d40_del_fixture():
    """Sin filtro de TI, del fixture solo cuenta EEE… (DDD… es GEM; AAA… tiene sentencia): CT-0006 y CT-0007,
    de enero de 2024, después de su listado del 1-mar-2019."""
    situaciones = limpieza.situacion_para_consulta(leer_69b(LISTA).filas)
    definitivos = {r for r, f in situaciones.items() if f.situacion == limpieza.DEFINITIVO}
    todos = [c for c, _ in limpieza._iterar_contratos(CONTRATOS, 2025, None, Counter()) if c.rfc in definitivos]
    conteo = limpieza.conteo_d40(unir_contratos([todos])[0], situaciones)
    assert (conteo.rfc, conteo.contratos) == (1, 2)
    assert conteo.por_fuente("dof_definitivo") == Counter(despues=2)


def test_momento_mismo_dia():
    # Regla actual de desempate: un contrato del mismo día del listado cuenta como «después». Pendiente de André
    # (D29); si decide otra cosa, cambia esta prueba junto con `_momento`.
    assert limpieza._momento(date(2019, 3, 1), date(2019, 3, 1)) == "despues"
    assert limpieza._momento(date(2019, 2, 28), date(2019, 3, 1)) == "antes"
    assert limpieza._momento(date(2019, 3, 1), None) == "sin_fecha"


# T4-3: en el fixture la 43 y la 49, y la 45 y la 55, ya no coinciden.

def test_firma_se_lee_de_la_columna_43():
    assert any(x[43] != x[49] for x in _filas_contratos()[1:])
    c = por_id(leer_contratos(CONTRATOS, 2025, FILTRO)[0])
    assert (c["CT-0001"].fecha, c["CT-0001"].fuente_fecha) == (date(2024, 3, 15), "firma")  # la 49: 2023-12-01
    assert (c["CT-0002"].fecha, c["CT-0002"].fuente_fecha) == (date(2024, 5, 16), "inicio")  # la 49 no llena la 43


def test_moneda_es_la_del_importe_drc():
    assert any(x[45] != x[55] for x in _filas_contratos()[1:])
    c = por_id(leer_contratos(CONTRATOS, 2025, FILTRO)[0])
    assert (c["CT-0001"].moneda, c["CT-0003"].moneda) == ("MXN", "USD")  # la 55 dice USD y MXN


# T4-4: el RFC de persona moral se reconoce por su forma completa, no por su largo.

RFC_RAROS = ("AAAA010101AA",  # 12 con forma de persona física (4 letras)
             "AA�A010101AA1",  # 13 con un byte que cp1252 no define: sin él quedaban 12
             "AAÃ‘A010101AA1")  # Ñ en UTF-8 leída como cp1252 (mojibake): sin «Ã‘» quedaban 12


def test_rfc_de_12_con_forma_de_fisica_no_es_moral(tmp_path):
    for r in RFC_RAROS:
        assert limpieza._rfc(r)[1] != "moral", r
    assert limpieza._rfc(" aaa010101aa1 ") == ("AAA010101AA1", "moral")
    ruta = tmp_path / "c.csv"
    filas = [_fila(f"RFC-{i}", c64=r, c65="PERSONA FICTICIA UNO") for i, r in enumerate(RFC_RAROS)]
    ruta.write_bytes(_cp1252([_filas_contratos()[0], *filas]))
    contratos, conteos = leer_contratos(ruta, 2025, replace(FILTRO, palabras=("servicio",)))
    assert [(c.id, c.rfc, c.proveedor) for c in contratos] == [(f"RFC-{i}", None, None) for i in range(3)]
    assert conteos["persona_fisica"] + conteos["rfc_invalido"] == 3
    # en la 69-B la fila no se queda (cp1252 estricto: ahí no llega un U+FFFD)
    lista = LISTA.read_bytes().decode("cp1252")
    extra = "".join(f"{10 + i},{r},PERSONA FICTICIA UNO,Definitivo,,,,,,,,,,01/02/2019,,15/02/2019,,,,\r\n"
                    for i, r in enumerate((RFC_RAROS[0], RFC_RAROS[2])))
    (tmp_path / "l.csv").write_bytes((lista + extra).encode("cp1252"))
    lectura = leer_69b(tmp_path / "l.csv")
    assert len(lectura.filas) == 6 and lectura.conteos["filas"] == 11
    assert lectura.conteos["personas_fisicas"] + lectura.conteos["rfc_invalido"] == 4  # 2 del fixture + 2


# T4-5: el título de un contrato de persona física no lleva su nombre ni su RFC.

def test_titulo_de_persona_fisica_no_lleva_nombre_ni_rfc(tmp_path, monkeypatch):
    monkeypatch.setattr(limpieza, "PRIVADO", tmp_path)
    contratos = leer_contratos(CONTRATOS, 2025, FILTRO)[0]
    c = por_id(contratos)["CT-0005"]
    assert c.titulo.startswith("Mantenimiento de sistema de citas") and "[persona física]" in c.titulo
    escribir_limpios(tmp_path / "limpios", contratos, leer_69b(LISTA), [])
    escrito = (tmp_path / "limpios" / "contratos_ti.csv").read_text(encoding="utf-8")
    for texto in (" ".join(map(str, astuple(c))), escrito):
        assert not RFC_13.search(texto.upper()) and "persona ficticia" not in sin_acentos(texto)
    assert por_id(contratos)["CT-0001"].titulo == "Licencias de software\npara oficinas"  # moral: intacto


# T4-7: fechas fuera de un rango plausible.

def test_fechas_fuera_de_rango_se_cuentan(tmp_path):
    for t in ("13/03/2106", "13/03/0216", "0023-05-01", "2203-05-01", "12345", "99999", "01/01/2013"):
        assert fecha_sat(t) is None, t
    assert fecha_sat("44014") == date(2020, 7, 2)
    assert fecha_sat("01/12/2026", hasta=date(2026, 10, 31)) is None  # después del corte
    ruta = tmp_path / "c.csv"
    fuera = _fila("F-1", c41="01/03/2024", c43="0023-05-01 00:00:00", c37="Licencias de software")
    lejos = _fila("F-2", c41="01/03/2034", c43="", c37="Licencias de software")
    ruta.write_bytes(_cp1252([_filas_contratos()[0], fuera, lejos]))
    contratos, conteos = leer_contratos(ruta, 2025, FILTRO)
    assert [(c.id, c.fecha, c.fuente_fecha) for c in contratos] == [("F-1", date(2024, 3, 1), "inicio")]
    assert (conteos["firma_ilegible"], conteos["sin_fecha"]) == (1, 1)
    lista = LISTA.read_bytes().decode("cp1252")
    extra = "10,FFF060606FF6,PROVEEDOR FICTICIO SIETE,Definitivo,,,,,,,,,,01/02/2019,,13/03/2106,,,,\r\n"
    (tmp_path / "l.csv").write_bytes((lista + extra).encode("cp1252"))
    lectura = leer_69b(tmp_path / "l.csv")
    assert lectura.conteos["fecha_ilegible"] == 2  # 1 del fixture + 1
    assert next(f for f in lectura.filas if f.rfc == "FFF060606FF6").fecha_definitivo is None


def test_69b_acepta_publicaciones_dof_posteriores_al_corte(tmp_path):
    # El DOF publica los definitivos después de la página del SAT: la lista trae fechas DOF posteriores al corte
    # de su preámbulo (en la VM, 92 de noviembre con corte al 31-oct). El tope es la fecha de lectura, no el corte.
    lista = LISTA.read_bytes().decode("cp1252")
    corte = leer_69b(LISTA).corte
    dof = corte + timedelta(days=15)
    extra = (f"10,FFF060606FF6,PROVEEDOR FICTICIO SIETE,Definitivo,,,,,,,,,,{corte:%d/%m/%Y},,"
             f"{dof:%d/%m/%Y},,,,\r\n")
    (tmp_path / "l.csv").write_bytes((lista + extra).encode("cp1252"))
    lectura = leer_69b(tmp_path / "l.csv")
    fila = next(f for f in lectura.filas if f.rfc == "FFF060606FF6")
    assert fila.fecha_definitivo == dof
    assert lectura.conteos["fecha_ilegible"] == leer_69b(LISTA).conteos["fecha_ilegible"]
