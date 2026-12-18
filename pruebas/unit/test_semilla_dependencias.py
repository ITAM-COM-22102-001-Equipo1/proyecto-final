"""Semilla del mapa de dependencias a gob.mx (Plan 3, Tarea 5): funciones puras sobre filas inyectadas.

Los dominios son inventados (`zq…gob.mx`) o portales estatales oficiales de `estados.yaml`; el RFC y el proveedor
salen de `pruebas/ficticios.py`. Ninguna prueba resuelve ni visita un dominio.
"""

import csv
import hashlib
import json
from collections import namedtuple
from dataclasses import astuple, fields, replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from deteccion.catalogo import cargar_catalogo
from procesamiento.estaticos import cargar_dependencias
from procesamiento.limpieza import CONTRATOS_CSV, LISTA_CSV, Contrato
from procesamiento.semilla_dependencias import (FilaSemilla, certificados_por_dominio, escribir, instituciones,
                                                main, nombres_del_directorio, proponer)
from procesamiento.senales import CertGobMx
from pruebas.ficticios import PROVEEDOR_DOS, PROVEEDOR_UNO, RFC_DOS, RFC_UNO

UTC = timezone.utc
HOY = datetime(2026, 12, 10, tzinfo=UTC)
ESTADOS = cargar_catalogo().estados


def contrato(clave="06ZQ1", siglas="ZQ1", institucion="Instituto Ficticio Uno", rfc=RFC_UNO,
             proveedor=PROVEEDOR_UNO, id="C-1") -> Contrato:
    return Contrato(id, 2025, clave, siglas, institucion, "000001", ("32701",), "LICITACION", "Licencias",
                    date(2025, 3, 1), "firma", Decimal("1000.00"), "MXN", rfc, proveedor)


def cert(dominio, tbs=b"\x01", fqdn=None) -> CertGobMx:
    return CertGobMx(dominio, fqdn or dominio, tbs * 32, (fqdn or dominio,), HOY, HOY + timedelta(days=90),
                     "CN=CA Prueba", "CA Prueba", "DV", "log-a", 1, HOY)


def por_dominio(filas: list[FilaSemilla]) -> dict[str, FilaSemilla]:
    return {f.dominio: f for f in filas}


# --- piezas ---------------------------------------------------------------------------------------------------

def test_certificados_contados_por_dominio_registrado():
    certs = [cert("zq1.gob.mx", b"\x01", "www.zq1.gob.mx"), cert("zq1.gob.mx", b"\x01", "zq1.gob.mx"),
             cert("zq1.gob.mx", b"\x02"), cert("zq2.gob.mx", b"\x01"), cert("gob.mx", b"\x03")]
    assert certificados_por_dominio(certs) == {"zq1.gob.mx": 2, "zq2.gob.mx": 1}  # el ápice gob.mx no es dominio


def test_instituciones_solo_clave_siglas_y_nombre():
    inst = instituciones([contrato(id="C-1"), contrato(id="C-2", rfc=RFC_DOS, proveedor=PROVEEDOR_DOS),
                          contrato("06ZQ2", "ZQ2", "Comisión Ficticia Dos", id="C-3")])
    assert {k: (i.clave, i.siglas, i.nombre, i.contratos) for k, i in inst.items()} == {
        "06ZQ1": ("06ZQ1", "ZQ1", "Instituto Ficticio Uno", 2), "06ZQ2": ("06ZQ2", "ZQ2", "Comisión Ficticia Dos", 1)}
    assert {x.name for x in fields(next(iter(inst.values())))} == {"clave", "siglas", "nombre", "contratos"}


def test_directorio_da_nombre_solo_si_es_unico_por_dominio():
    js = ('{short_name:"Ficticia",name:"Secretaría Ficticia",src:"x",url:"https://www.gob.mx/ficticia"},'
          '{name:"Otra Secretaría Ficticia",url:"https://www.gob.mx/otra"},'
          '{name:"Comisión Ficticia Dos",url:"https://www.zq2.gob.mx/inicio"},'
          '{name:"Jalisco ",src:"x",states:125,url:"https://jalisco.gob.mx/",tipo:"Municipios"},'
          '{name:"Puerto Ficticio",url:"https://www.zq3puerto.com.mx/"}')
    assert nombres_del_directorio(js) == {"zq2.gob.mx": "Comisión Ficticia Dos", "jalisco.gob.mx": "Jalisco"}


def test_directorio_lee_nombres_con_comillas_simples():
    """El directorio real escribe con comillas simples los nombres que llevan comillas dobles."""
    js = '{name:\'Instituto "Dr. Ficticio"\',url:"https://www.zq6.gob.mx/"}'
    assert nombres_del_directorio(js) == {"zq6.gob.mx": 'Instituto "Dr. Ficticio"'}


# --- propuesta ------------------------------------------------------------------------------------------------

def test_propone_apf_por_siglas_con_clave_de_institucion():
    [f] = proponer({"zq1.gob.mx": 4}, instituciones([contrato()]), {}, ESTADOS)
    assert f == FilaSemilla("zq1.gob.mx", "06ZQ1", "ZQ1", "Instituto Ficticio Uno", "APF", "", 4, "siglas",
                            "propuesta")


def test_propone_apf_por_nombre_del_directorio():
    inst = instituciones([contrato("06ZQ2", "XYZ", "COMISIÓN FICTICIA DOS, S.A. DE C.V.")])
    [f] = proponer({"zq2.gob.mx": 1}, inst, {"zq2.gob.mx": "Comisión Ficticia Dos S.A. de C.V."}, ESTADOS)
    assert (f.orden, f.clave, f.siglas, f.fuente) == ("APF", "06ZQ2", "XYZ", "directorio")


def test_siglas_ambiguas_o_fuentes_en_desacuerdo_no_proponen():
    ambiguas = instituciones([contrato("06ZQ1", "ZQ1"), contrato("07ZQ1", "ZQ1", "Otro Instituto Ficticio")])
    [f] = proponer({"zq1.gob.mx": 1}, ambiguas, {}, ESTADOS)
    assert (f.orden, f.clave) == ("otro", "OTR-zq1.gob.mx")
    desacuerdo = instituciones([contrato("06ZQ1", "ZQ1"), contrato("06ZQ9", "ZQ9", "Instituto Ficticio Nueve")])
    [f] = proponer({"zq1.gob.mx": 1}, desacuerdo, {"zq1.gob.mx": "Instituto Ficticio Nueve"}, ESTADOS)
    assert (f.orden, f.clave, f.nombre) == ("otro", "OTR-zq1.gob.mx", "Instituto Ficticio Nueve")


def test_estatal_por_estados_yaml_oficial_o_token():
    filas = por_dominio(proponer({"jalisco.gob.mx": 9, "ags.gob.mx": 2, "edomex.gob.mx": 1}, {}, {}, ESTADOS))
    assert filas["jalisco.gob.mx"] == FilaSemilla("jalisco.gob.mx", "EST-14-JALISCO", "JALISCO", "Jalisco",
                                                  "estatal", "14", 9, "estados.yaml", "propuesta")
    assert (filas["ags.gob.mx"].cve_ent, filas["ags.gob.mx"].clave) == ("01", "EST-01-AGS")  # token
    assert filas["edomex.gob.mx"].cve_ent == "15"


def test_propuesta_por_token_dice_token():
    """`<token>.gob.mx` es una adivinanza, no un portal de estados.yaml: su fuente lo dice (ags.gob.mx y
    colima.gob.mx no son los portales oficiales que lista estados.yaml)."""
    filas = por_dominio(proponer({"ags.gob.mx": 2, "colima.gob.mx": 1, "aguascalientes.gob.mx": 3,
                                  "col.gob.mx": 4}, {}, {}, ESTADOS))
    assert {d: (f.cve_ent, f.fuente) for d, f in filas.items()} == {
        "ags.gob.mx": ("01", "token"), "colima.gob.mx": ("06", "token"),
        "aguascalientes.gob.mx": ("01", "estados.yaml"), "col.gob.mx": ("06", "estados.yaml")}


def test_estatal_gana_a_siglas_iguales():
    [f] = proponer({"jalisco.gob.mx": 1}, instituciones([contrato("06JAL", "JALISCO")]), {}, ESTADOS)
    assert f.orden == "estatal"


def test_clave_por_orden_y_misma_clave_para_cada_dominio(tmp_path):
    """Una institución con dos dominios: los dos llevan su clave (la llave del mapa es el dominio, no la clave)."""
    inst = instituciones([contrato("06ZQ1", "ZQ1", "Instituto Ficticio Uno"), contrato("06ZQ1", "ZQ1")])
    # zq1 (por siglas) y zqinstituto (por el directorio) caen en la misma clave: las dos filas la proponen.
    filas = por_dominio(proponer({"zq1.gob.mx": 2, "zqinstituto.gob.mx": 5, "zq4.gob.mx": 1, "jalisco.gob.mx": 3},
                                 inst, {"zqinstituto.gob.mx": "Instituto Ficticio Uno"}, ESTADOS))
    assert {d: (f.clave, f.orden, f.fuente) for d, f in filas.items() if f.orden == "APF"} == {
        "zqinstituto.gob.mx": ("06ZQ1", "APF", "directorio"), "zq1.gob.mx": ("06ZQ1", "APF", "siglas")}
    assert (filas["zq1.gob.mx"].siglas, filas["zq1.gob.mx"].nombre) == (
        filas["zqinstituto.gob.mx"].siglas, filas["zqinstituto.gob.mx"].nombre)
    assert filas["zq4.gob.mx"].clave == "OTR-zq4.gob.mx" and filas["zq4.gob.mx"].fuente == ""
    assert filas["jalisco.gob.mx"].clave == "EST-14-JALISCO"
    assert all(f.cve_ent == "" for f in filas.values() if f.orden != "estatal")
    # Revisadas tal cual, las dos filas cargan: son coherentes.
    salida = tmp_path / "dependencias_gobmx.csv"
    escribir(salida, [replace(f, estado_revision="revisado") for f in filas.values()])
    assert {d.clave for d in cargar_dependencias(salida).values() if d.orden == "APF"} == {"06ZQ1"}


def test_todo_sale_propuesta_y_ordenado_por_certificados():
    filas = proponer({"zq1.gob.mx": 1, "zq2.gob.mx": 5, "jalisco.gob.mx": 5}, instituciones([contrato()]), {},
                     ESTADOS)
    assert {f.estado_revision for f in filas} == {"propuesta"}
    assert [f.dominio for f in filas] == ["jalisco.gob.mx", "zq2.gob.mx", "zq1.gob.mx"]


def test_salida_nunca_lleva_rfc_ni_proveedor(tmp_path):
    inst = instituciones([contrato(rfc=RFC_UNO, proveedor=PROVEEDOR_UNO),
                          contrato("06ZQ2", "ZQ2", "Comisión Ficticia Dos", RFC_DOS, PROVEEDOR_DOS, "C-2")])
    salida = tmp_path / "dependencias_gobmx.csv"
    escribir(salida, proponer({"zq1.gob.mx": 3, "zq2.gob.mx": 1}, inst, {}, ESTADOS))
    texto = salida.read_text(encoding="utf-8")
    assert all(x not in texto for x in (RFC_UNO, RFC_DOS, PROVEEDOR_UNO, PROVEEDOR_DOS))
    assert set(cargar_dependencias(salida, solo_revisadas=False)) == {"zq1.gob.mx", "zq2.gob.mx"}


# --- CLI ------------------------------------------------------------------------------------------------------

class SesionGobMx:
    """Devuelve filas de `ct.gob_mx` como el driver (fechas sin zona)."""

    def __init__(self, certs):
        self.certs = certs

    def execute(self, consulta, parametros=()):
        assert "ct.gob_mx" in getattr(consulta, "query_string", consulta)
        return list(self.certs)


FilaGobMx = namedtuple("FilaGobMx", [x.name for x in fields(CertGobMx)])


def _fila_driver(c: CertGobMx) -> FilaGobMx:
    sin_zona = {k: (v.replace(tzinfo=None) if isinstance(v, datetime) else v)
                for k, v in zip(FilaGobMx._fields, astuple(c))}
    return FilaGobMx(**{**sin_zona, "sans": list(c.sans)})


def _preparar(tmp_path, js: str, sha: str | None = None):
    limpios = tmp_path / "limpios"
    limpios.mkdir()
    with (limpios / CONTRATOS_CSV).open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([x.name for x in fields(Contrato)])
        c = contrato()
        w.writerow([("|".join(v) if isinstance(v, tuple) else v.isoformat() if isinstance(v, date) else v)
                    for v in astuple(c)])
    (limpios / LISTA_CSV).write_text("corte,rfc,situacion,fecha_presuncion,fecha_definitivo,fecha_desvirtuado,"
                                     "fecha_sentencia,fecha_pag_definitivo\n2026-10-31," + RFC_DOS +
                                     ",Definitivo,,,,,\n", encoding="utf-8")
    archivo = "2026-12-10-chunk-ficticio.js"
    descargas = tmp_path / "descargas"
    (descargas / "directorio_gobmx").mkdir(parents=True)
    (descargas / "directorio_gobmx" / archivo).write_text(js, encoding="utf-8")
    manifiesto = tmp_path / "descargas.json"
    manifiesto.write_text(json.dumps([{"nombre": "directorio_gobmx", "url": "https://www.gob.mx/gobierno/x.js",
                                       "archivo": archivo, "bytes": len(js),
                                       "sha256": sha or hashlib.sha256(js.encode()).hexdigest(),
                                       "fecha": "2026-12-10T05:26:24+00:00"}]))
    return limpios, descargas, manifiesto


CERTS = [cert("zq1.gob.mx", b"\x01"), cert("zq1.gob.mx", b"\x02"), cert("jalisco.gob.mx", b"\x03"),
         cert("zq5.gob.mx", b"\x04"), cert("gob.mx", b"\x05")]


def test_cli_escribe_el_csv_e_imprime_solo_conteos(tmp_path, capsys):
    limpios, descargas, manifiesto = _preparar(tmp_path, '{name:"Comisión Ficticia Cinco",url:"https://zq5.gob.mx/"}')
    salida = tmp_path / "dependencias_gobmx.csv"
    codigo = main(["--limpios", str(limpios), "--salida", str(salida)],
                  sesion=SesionGobMx([_fila_driver(c) for c in CERTS]), descargas=descargas, manifiesto=manifiesto)
    assert codigo == 0
    deps = cargar_dependencias(salida, solo_revisadas=False)
    assert {d: x.orden for d, x in deps.items()} == {"zq1.gob.mx": "APF", "jalisco.gob.mx": "estatal",
                                                     "zq5.gob.mx": "otro"}
    salida_std = capsys.readouterr()
    assert salida_std.out.splitlines() == ["dominios registrados: 3", "con propuesta APF: 1",
                                           "claves APF propuestas en más de un dominio: 0",
                                           "con propuesta estatal: 1", "estatales solo por token (adivinanza): 0",
                                           "sin propuesta: 1"]
    assert salida_std.err == ""
    texto = salida.read_text(encoding="utf-8")
    assert RFC_UNO not in texto and RFC_DOS not in texto and PROVEEDOR_UNO not in texto


def test_cli_no_escribe_si_el_directorio_no_es_el_del_manifiesto(tmp_path, capsys):
    limpios, descargas, manifiesto = _preparar(tmp_path, "{}", sha="0" * 64)
    salida = tmp_path / "dependencias_gobmx.csv"
    codigo = main(["--limpios", str(limpios), "--salida", str(salida)],
                  sesion=SesionGobMx([_fila_driver(c) for c in CERTS]), descargas=descargas, manifiesto=manifiesto)
    assert codigo == 1 and not salida.exists()
    assert "ArchivoCambiado" in capsys.readouterr().err


@pytest.mark.parametrize("falta", ["--limpios", "--salida"])
def test_cli_exige_limpios_y_salida(tmp_path, falta):
    args = {"--limpios": str(tmp_path), "--salida": str(tmp_path / "x.csv")}
    del args[falta]
    with pytest.raises(SystemExit):
        main([x for kv in args.items() for x in kv], sesion=SesionGobMx([]))
