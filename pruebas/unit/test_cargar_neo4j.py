"""Modelo del grafo y carga a Neo4j (Plan 3, Tarea 6). Sin Neo4j: driver y sesión falsos, nombres y RFC ficticios.

Las pruebas de producción, con el Neo4j de la VM en solo lectura, están en pruebas/integracion_neo4j/test_modelo.py.
"""

import csv
from collections import namedtuple
from dataclasses import astuple, fields
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from neo4j.exceptions import ClientError

from analisis.contrato import Prohibidos, acusaciones, fugas_en
from deteccion.catalogo import cargar_catalogo
from procesamiento.campanas import MAX_DOMINIOS_POR_CERT
from procesamiento.cargar_neo4j import (CLAVE_PROVEEDOR, ETIQUETAS, SIN_MAPA, Grafo, armar_grafo, borrar_modelo,
                                        cargar, main)
from procesamiento.emisores import COLUMNAS, EMISORES, SUFIJOS_SOCIETARIOS
from procesamiento.estaticos import Dependencia
from procesamiento.limpieza import (CONTRATOS_CSV, DEFINITIVO, LISTA_CSV, PRESUNTO, SENTENCIA, Contrato, Fila69B,
                                    fecha_lista, situacion_para_consulta)
from procesamiento.senales import CertGobMx, SenalCompleta
from pruebas.ficticios import DOMINIO_DOS, DOMINIO_UNO, PROVEEDOR_UNO, RFC_DOS, RFC_LIMPIEZA, RFC_UNO

PRUEBA = Path(__file__).resolve().parents[1] / "fixtures" / "catalogo_prueba"
CAT = cargar_catalogo(PRUEBA)
PLAT = CAT.plataformas  # plataforma-prueba.com
CDN = frozenset({"cdn-prueba.net"})  # sufijo de prueba
AHORA = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
CORTE = date(2026, 10, 31)
D1, D2, D3 = DOMINIO_UNO, DOMINIO_DOS, "zq3pago.com"
RFC_TRES = RFC_LIMPIEZA[0]
TBS1, TBS2, TBS3 = b"\x01" * 32, b"\x02" * 32, b"\x03" * 32


def senal(dominio=D1, sans=None, tbs=TBS1, spki=b"\x0a" * 32, marca="bbva", nivel="senal", issuer_cn="CA Prueba",
          **cambios):
    base = dict(marca=marca, detectado_en=AHORA, dominio=dominio, tbs_sha256=tbs, spki_sha256=spki, score=5,
                evidencia={}, detector_version="0.2.0+abcd1234", sans=sans or (dominio,), issuer_cn=issuer_cn,
                validation_type="DV", not_before=AHORA, not_after=AHORA + timedelta(days=90), log_id="log-a", idx=1,
                estado=None, nivel_atribucion=0, nivel=nivel)
    base.update(cambios)
    return SenalCompleta(**base)


def gob(dominio="sat.gob.mx", fqdn="portal.sat.gob.mx", tbs=b"\x0b" * 32, issuer_cn="CA Prueba"):
    return CertGobMx(dominio, fqdn, tbs, (fqdn,), AHORA, AHORA + timedelta(days=90), f"CN={issuer_cn},O=Prueba",
                     issuer_cn, "DV", "log-a", 9, AHORA)


def contrato(id_="C-1", rfc=RFC_UNO, moneda="MXN", importe="1000.50", clave="06101"):
    return Contrato(id_, 2025, clave, "SIG", "Institución de prueba", "UC-1", ("33301",), "Adjudicación Directa",
                    "Licencias de software", date(2025, 3, 1), "firma", Decimal(importe), moneda, rfc,
                    PROVEEDOR_UNO if rfc else None)


def fila69b(rfc=RFC_UNO, situacion=DEFINITIVO, definitivo=date(2020, 1, 15), sentencia=None):
    return Fila69B(rfc, situacion, date(2019, 6, 1), definitivo, None, sentencia, None)


def armar(senales=(), gob_mx=(), contratos=(), lista69b=(), dependencias=None, emisores=None, exclusiones=CDN):
    return armar_grafo(list(senales), list(gob_mx), list(contratos), list(lista69b), dependencias or {},
                       emisores if emisores is not None else {"CA Prueba": "Prueba CA"}, PLAT, exclusiones, CORTE)


def nodos(g: Grafo, etiqueta: str, clave: str) -> dict:
    return {n[clave]: n for n in g.nodos.get(etiqueta, [])}


def rels(g: Grafo, tipo: str) -> list[tuple]:
    return sorted((r["a"], r["b"]) for r in g.relaciones.get(tipo, []))


# --- armar_grafo ----------------------------------------------------------------------------------------------

def test_armar_grafo_solo_senales_no_menciones():
    g = armar([senal(D1), senal(D3, tbs=TBS3, marca="banorte", nivel="mencion", spki=b"\x0c" * 32)])
    assert set(nodos(g, "Dominio", "nombre")) == {D1}
    assert set(nodos(g, "Certificado", "tbs_sha256")) == {TBS1.hex()}
    assert set(nodos(g, "Marca", "nombre")) == {"bbva"}
    assert set(nodos(g, "Llave", "spki_sha256")) == {(b"\x0a" * 32).hex()}
    assert rels(g, "IMITA") == [(D1, "bbva")]


def test_imita_por_cada_marca_aunque_compartan_certificado():
    # `limpiar` deja un renglón por certificado; IMITA sale de lo leído, así que no se pierde la segunda marca.
    g = armar([senal(D1, marca="bbva"), senal(D1, marca="banorte")])
    assert rels(g, "IMITA") == [(D1, "banorte"), (D1, "bbva")]
    assert len(g.nodos["Certificado"]) == 1 and rels(g, "EN_CERT") == [(D1, TBS1.hex())]


def test_imita_lleva_la_primera_deteccion_y_el_mayor_score():
    g = armar([senal(D1, tbs=TBS1, score=4, detectado_en=AHORA, estado="jalisco", nivel_atribucion=2),
               senal(D1, tbs=TBS2, score=7, detectado_en=AHORA - timedelta(days=2), estado="jalisco",
                     nivel_atribucion=2)])
    [imita] = g.relaciones["IMITA"]
    assert imita["props"] == {"score": 7, "detectado_en": AHORA - timedelta(days=2), "estado": "jalisco",
                              "nivel_atribucion": 2, "detector_version": "0.2.0+abcd1234"}


def test_cert_de_plataforma_queda_marcado():
    muchos = tuple(f"zq{i}banco.com" for i in range(MAX_DOMINIOS_POR_CERT + 1))
    g = armar([senal(D1, (D1, "x.plataforma-prueba.com"), tbs=TBS1),
               senal(D2, (D2, "a.cdn-prueba.net"), tbs=TBS2),
               senal("zq0banco.com", muchos, tbs=TBS3),
               senal(D3, (D3,), tbs=b"\x04" * 32)])
    certs = nodos(g, "Certificado", "tbs_sha256")
    assert {k: c["plataforma"] for k, c in certs.items()} == {
        TBS1.hex(): True, TBS2.hex(): True, TBS3.hex(): True, (b"\x04" * 32).hex(): False}
    assert all(c["con_senal"] for c in certs.values())


def test_san_sin_senal_es_dominio_con_senal_false():
    g = armar([senal(D1, (D1, "www." + D1, D2))])
    dominios = nodos(g, "Dominio", "nombre")
    assert {k: (d["senal"], d["gob_mx"]) for k, d in dominios.items()} == {D1: (True, False), D2: (False, False)}
    assert rels(g, "EN_CERT") == [(D1, TBS1.hex()), (D2, TBS1.hex())]
    assert nodos(g, "Certificado", "tbs_sha256")[TBS1.hex()]["fqdns"] == [D1, "www." + D1, D2]


def test_cert_de_gob_mx_no_es_con_senal_y_su_dominio_si_es_gob_mx():
    g = armar([senal(D1)], gob_mx=[gob("sat.gob.mx", "portal.sat.gob.mx", tbs=b"\x0b" * 32),
                                   gob("sat.gob.mx", "www.sat.gob.mx", tbs=b"\x0b" * 32)])
    certs = nodos(g, "Certificado", "tbs_sha256")
    assert certs[(b"\x0b" * 32).hex()]["con_senal"] is False
    assert nodos(g, "Dominio", "nombre")["sat.gob.mx"] == {"nombre": "sat.gob.mx", "senal": False, "gob_mx": True}
    assert ("sat.gob.mx", (b"\x0b" * 32).hex()) in rels(g, "EN_CERT")
    assert len([r for r in rels(g, "EN_CERT") if r[0] == "sat.gob.mx"]) == 1


def test_opera_y_dependencia_del_mapa_revisado():
    dep = Dependencia("sat.gob.mx", "06101", "SAT", "Servicio de Administración Tributaria", "APF", "revisado")
    g = armar(gob_mx=[gob()], contratos=[contrato(clave="06101")], dependencias={"sat.gob.mx": dep})
    assert rels(g, "OPERA") == [("06101", "sat.gob.mx")]
    assert nodos(g, "Dependencia", "clave") == {
        "06101": {"clave": "06101", "siglas": "SAT", "nombre": "Servicio de Administración Tributaria",
                  "orden": "APF"}}
    assert rels(g, "DE") == [("C-1", "06101")]


def test_contrato_usd_sin_importe_mxn():
    g = armar(contratos=[contrato("C-1", moneda="USD"), contrato("C-2", moneda="MXN", importe="2500.25")])
    c = nodos(g, "Contrato", "id")
    assert c["C-1"]["importe_mxn"] is None and c["C-1"]["moneda"] == "USD"
    assert c["C-2"]["importe_mxn"] == 2500.25 and type(c["C-2"]["importe_mxn"]) is float  # Neo4j no tiene Decimal
    assert c["C-2"] == {"id": "C-2", "importe_mxn": 2500.25, "moneda": "MXN", "fecha": date(2025, 3, 1),
                        "fuente_fecha": "firma", "partidas": ["33301"], "tipo_procedimiento": "Adjudicación Directa",
                        "anio": 2025}


def test_grafo_sin_personas_fisicas():
    g = armar(contratos=[contrato("C-1", rfc=None)])
    assert g.nodos.get("Proveedor", []) == [] and g.relaciones.get("GANO", []) == []
    assert set(nodos(g, "Contrato", "id")) == {"C-1"} and rels(g, "DE") == [("C-1", "06101")]


def test_proveedor_no_lleva_nombre():
    g = armar(contratos=[contrato("C-1")])
    [p] = g.nodos["Proveedor"]
    assert set(p) == {CLAVE_PROVEEDOR, "situacion_69b", "fecha_lista"}
    assert PROVEEDOR_UNO not in repr(g)


def test_proveedor_lleva_situacion_y_fecha_lista():
    lista = [fila69b(RFC_UNO, DEFINITIVO, date(2020, 1, 15)),
             fila69b(RFC_DOS, DEFINITIVO, date(2021, 2, 1)), fila69b(RFC_DOS, SENTENCIA, None, date(2022, 5, 5))]
    g = armar(contratos=[contrato("C-1", RFC_UNO), contrato("C-2", RFC_DOS), contrato("C-3", RFC_TRES)],
              lista69b=lista)
    p = nodos(g, "Proveedor", CLAVE_PROVEEDOR)
    assert (p[RFC_UNO]["situacion_69b"], p[RFC_UNO]["fecha_lista"]) == (DEFINITIVO, date(2020, 1, 15))
    regla = situacion_para_consulta(lista)[RFC_DOS]  # la regla de D28 vive en un solo lugar
    assert (p[RFC_DOS]["situacion_69b"], p[RFC_DOS]["fecha_lista"]) == (regla.situacion, fecha_lista(regla))
    assert (p[RFC_TRES]["situacion_69b"], p[RFC_TRES]["fecha_lista"]) == (None, None)
    assert rels(g, "GANO") == [(RFC_UNO, "C-1"), (RFC_DOS, "C-2"), (RFC_TRES, "C-3")]


def test_en_69b_solo_para_rfc_con_contrato():
    lista = [fila69b(RFC_UNO, DEFINITIVO), fila69b(RFC_UNO, SENTENCIA, None, date(2022, 5, 5)),
             fila69b(RFC_DOS, PRESUNTO, None)]
    g = armar(contratos=[contrato("C-1", RFC_UNO)], lista69b=lista)
    assert rels(g, "EN_69B") == [(RFC_UNO, "2026-10-31"), (RFC_UNO, "2026-10-31")]
    assert sorted(r["props"]["situacion"] for r in g.relaciones["EN_69B"]) == [DEFINITIVO, SENTENCIA]
    assert set(nodos(g, "Proveedor", CLAVE_PROVEEDOR)) == {RFC_UNO}
    assert g.nodos["Lista69B"] == [{"corte": "2026-10-31"}]


def test_ca_sin_mapa_va_a_sin_mapa():
    g = armar([senal(D1, tbs=TBS1, issuer_cn="CA Prueba"), senal(D2, tbs=TBS2, issuer_cn="CA Desconocida"),
               senal(D3, tbs=TBS3, issuer_cn=None)])
    assert set(nodos(g, "CA", "nombre")) == {"Prueba CA", SIN_MAPA}
    assert rels(g, "EMITIDO_POR") == sorted([(TBS1.hex(), "Prueba CA"), (TBS2.hex(), SIN_MAPA),
                                             (TBS3.hex(), SIN_MAPA)])


def test_nombre_publico_de_ca_pasa_validar():
    """Recorre el emisores.csv real: ningún nombre público tiene forma de dominio, RFC ni sufijo societario."""
    vacio = Prohibidos(frozenset(), frozenset(), frozenset())
    with EMISORES.open(newline="", encoding="utf-8") as f:
        lector = csv.DictReader(f)
        assert tuple(lector.fieldnames) == COLUMNAS
        filas = list(lector)
    assert filas
    for fila in filas:
        nombre = fila["nombre_publico"]
        assert nombre and "." not in nombre
        assert nombre.split()[-1].casefold().strip(",") not in SUFIJOS_SOCIETARIOS
        assert fugas_en(nombre, vacio, dominios_por_patron=True) == [] and acusaciones(nombre) == []


# --- cargar y borrar_modelo -----------------------------------------------------------------------------------

class Resultado(SimpleNamespace):
    pass


class SesionNeo4jFalsa:
    def __init__(self, driver, database):
        self.driver, self.database = driver, database

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def run(self, consulta, parametros=None, **_):
        self.driver.corridas.append((self.database, consulta))
        contadores = SimpleNamespace(nodes_deleted=self.driver.borrados.get(consulta.split(":")[1].split(")")[0], 0))
        return SimpleNamespace(consume=lambda: SimpleNamespace(counters=contadores))


class DriverFalso:
    """Guarda cada consulta. `acceso` es lo que responde SHOW DATABASE; `existentes`, los nodos del modelo."""

    def __init__(self, acceso="read-write", existentes=0, falla_en=None, borrados=None):
        self.acceso, self.existentes, self.falla_en = acceso, existentes, falla_en
        self.borrados = borrados or {}
        self.consultas, self.corridas = [], []

    def execute_query(self, consulta, parametros=None, database_=None, **_):
        self.consultas.append((database_, consulta, parametros))
        if consulta.startswith("SHOW DATABASE"):
            return Resultado(records=[{"access": self.acceso}])
        if consulta.startswith("MATCH (n) WHERE"):
            return Resultado(records=[{"n": self.existentes}])
        if self.falla_en and self.falla_en in consulta:
            raise ClientError(f"Node(7) already exists with label `Proveedor` and property `rfc` = '{RFC_UNO}'")
        return Resultado(records=[])

    def session(self, database=None, **_):
        return SesionNeo4jFalsa(self, database)

    def escrituras(self):
        return [c for _, c, _ in self.consultas if "MERGE" in c or "CREATE" in c]


def test_cargar_manda_lotes_de_1000():
    g = Grafo({"Dominio": [{"nombre": f"zq{i}banco.com", "senal": True, "gob_mx": False} for i in range(2500)]}, {})
    d = DriverFalso()
    assert cargar(d, g) == {"Dominio": 2500}
    lotes = [p["filas"] for _, c, p in d.consultas if ":Dominio" in c]
    assert [len(x) for x in lotes] == [1000, 1000, 500]
    assert all(db == "neo4j" for db, _, _ in d.consultas)
    assert all("UNWIND $filas" in c and "MERGE" in c for _, c, _ in d.consultas)


def test_cargar_reporta_etiqueta_y_lote_sin_filas():
    g = Grafo({"Proveedor": [{CLAVE_PROVEEDOR: f"R{i}", "situacion_69b": None, "fecha_lista": None}
                             for i in range(1500)]}, {})
    with pytest.raises(RuntimeError) as error:
        cargar(DriverFalso(falla_en=":Proveedor"), g)
    mensaje = str(error.value)
    assert "Proveedor" in mensaje and "lote 1" in mensaje
    assert RFC_UNO not in mensaje and error.value.__cause__ is None and error.value.__suppress_context__


def test_cargar_relaciones_despues_de_los_nodos():
    g = armar([senal(D1, (D1, D2))], contratos=[contrato("C-1")], lista69b=[fila69b()])
    d = DriverFalso()
    conteos = cargar(d, g)
    orden = [c for _, c, _ in d.consultas]
    ultimo_nodo = max(i for i, c in enumerate(orden) if "]->" not in c)
    primera_rel = min(i for i, c in enumerate(orden) if "]->" in c)
    assert ultimo_nodo < primera_rel
    assert conteos["Dominio"] == 2 and conteos["EN_CERT"] == 2 and conteos["EN_69B"] == 1


def test_borrar_modelo_no_toca_prueba_acceso():
    d = DriverFalso()
    borrar_modelo(d)
    consultas = [c for _, c in d.corridas]
    assert consultas and not any("PruebaAcceso" in c for c in consultas)
    nombradas = [next(e for e in ETIQUETAS if f"(n:{e})" in c) for c in consultas]
    assert sorted(nombradas) == sorted(ETIQUETAS)


def test_borrar_modelo_usa_transaccion_implicita():
    d = DriverFalso(borrados={"Dominio": 7, "Contrato": 3})
    assert borrar_modelo(d) == 10
    assert d.consultas == []  # nada por execute_query (ahí IN TRANSACTIONS falla)
    assert all(db == "neo4j" for db, _ in d.corridas)
    assert all(c.endswith("CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 10000 ROWS") for _, c in d.corridas)


# --- CLI ------------------------------------------------------------------------------------------------------

FilaSenal = namedtuple("FilaSenal", "marca detectado_en dominio tbs_sha256 spki_sha256 score evidencia "
                                    "detector_version sans issuer_cn validation_type not_before not_after log_id idx "
                                    "estado nivel_atribucion nivel")
FilaGobMx = namedtuple("FilaGobMx", "dominio_registrado fqdn tbs_sha256 sans not_before not_after issuer_dn issuer_cn "
                                    "validation_type log_id idx log_timestamp")


class SesionCassandraFalsa:
    def __init__(self, senales=(), gob_mx=()):
        self.senales, self.gob_mx, self.consultas = list(senales), list(gob_mx), []

    def execute(self, consulta, parametros=()):
        texto = getattr(consulta, "query_string", consulta)
        self.consultas.append(texto)
        assert texto.lstrip().upper().startswith("SELECT")
        if "ct.senales" in texto:
            return [f for f in self.senales if f.marca == parametros[0]]
        if "ct.gob_mx" in texto:
            return self.gob_mx
        raise AssertionError(texto)


def _sesion_con_datos():
    a = astuple(senal(D1, (D1, D2)))
    sin_zona = [x.replace(tzinfo=None) if isinstance(x, datetime) else x for x in a]
    fila = FilaSenal(*sin_zona)._replace(sans=list(sin_zona[8]), evidencia={})
    g = gob()
    filag = FilaGobMx(g.dominio_registrado, g.fqdn, g.tbs_sha256, list(g.sans), AHORA.replace(tzinfo=None),
                      None, g.issuer_dn, g.issuer_cn, g.validation_type, g.log_id, g.idx, None)
    return SesionCassandraFalsa([fila], [filag])


def _limpios(tmp_path: Path) -> Path:
    """Los dos CSV con el mismo formato que escribe procesamiento.limpieza.escribir_limpios."""
    d = tmp_path / "limpios"
    d.mkdir()
    texto = lambda x: "" if x is None else "|".join(x) if isinstance(x, tuple) else (
        x.isoformat() if isinstance(x, date) else str(x))
    with (d / CONTRATOS_CSV).open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([x.name for x in fields(Contrato)])
        for c in (contrato("C-1", RFC_UNO), contrato("C-2", RFC_DOS), contrato("C-3", None)):
            w.writerow([texto(x) for x in astuple(c)])
    with (d / LISTA_CSV).open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["corte"] + [x.name for x in fields(Fila69B)])
        w.writerow([texto(x) for x in (CORTE, *astuple(fila69b(RFC_UNO)))])
    return d


def _estaticos(tmp_path: Path) -> list[str]:
    emisores = tmp_path / "emisores.csv"
    emisores.write_text("issuer_cn,organizacion,nombre_publico\nCA Prueba,Prueba CA Inc,Prueba CA\n")
    deps = tmp_path / "dependencias.csv"
    deps.write_text("dominio,clave,siglas,nombre,orden,cve_ent,certificados,fuente,estado_revision\n"
                    "sat.gob.mx,06101,SAT,Servicio de Administración Tributaria,APF,,1,prueba,revisado\n")
    excl = tmp_path / "exclusiones.txt"
    excl.write_text("cdn-prueba.net  # prueba\n")
    return ["--emisores", str(emisores), "--dependencias", str(deps), "--exclusiones", str(excl)]


def test_cli_sin_reemplazar_y_con_nodos_sale_con_2(tmp_path, capsys):
    d = DriverFalso(existentes=5)
    reporte = tmp_path / "carga.md"
    codigo = main(["--limpios", str(_limpios(tmp_path)), "--reporte", str(reporte), *_estaticos(tmp_path)],
                  driver=d, sesion=_sesion_con_datos(), cat=CAT)
    assert codigo == 2
    assert d.escrituras() == [] and d.corridas == [] and not reporte.exists()
    assert "--reemplazar" in capsys.readouterr().err


def test_cli_en_solo_lectura_no_escribe(tmp_path, capsys):
    d = DriverFalso(acceso="read-only")
    reporte = tmp_path / "carga.md"
    codigo = main(["--limpios", str(_limpios(tmp_path)), "--reporte", str(reporte), "--reemplazar",
                   *_estaticos(tmp_path)], driver=d, sesion=_sesion_con_datos(), cat=CAT)
    assert codigo == 3
    assert d.escrituras() == [] and d.corridas == [] and not reporte.exists()
    assert "NEO4J_SOLO_LECTURA=" in capsys.readouterr().err


def test_cli_con_reemplazar_borra_carga_y_reporta_solo_conteos(tmp_path, capsys):
    d = DriverFalso(existentes=5)
    reporte = tmp_path / "carga.md"
    codigo = main(["--limpios", str(_limpios(tmp_path)), "--reporte", str(reporte), "--reemplazar",
                   *_estaticos(tmp_path)], driver=d, sesion=_sesion_con_datos(), cat=CAT)
    assert codigo == 0
    assert d.corridas and d.escrituras()
    assert max(i for i, (_, c, _) in enumerate(d.consultas) if c.startswith("MATCH (n) WHERE")) < min(
        i for i, (_, c, _) in enumerate(d.consultas) if "MERGE" in c)
    texto = reporte.read_text()
    salida = capsys.readouterr()
    prohibidos = Prohibidos(frozenset({D1, D2}), frozenset({RFC_UNO, RFC_DOS}), frozenset({PROVEEDOR_UNO}))
    for t in (texto, salida.out, salida.err):
        assert fugas_en(t, prohibidos) == []
    assert "| Proveedor | <5 |" in texto and "| EN_69B | <5 |" in texto
    assert "| Contrato | 3 |" in texto and "| OPERA | 1 |" in texto


def test_esquema_tiene_una_restriccion_por_etiqueta_del_modelo():
    import re

    from procesamiento.cargar_neo4j import CLAVES

    esquema = (Path(__file__).resolve().parents[2] / "infra" / "neo4j" / "esquema.cypher").read_text()
    restricciones = dict(re.findall(r"FOR \(n:(\w+)\) REQUIRE n\.(\w+) IS UNIQUE", esquema))
    assert restricciones == CLAVES
