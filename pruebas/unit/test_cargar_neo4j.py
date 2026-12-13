"""Modelo del grafo y carga a Neo4j (Plan 3, Tarea 6). Sin Neo4j: driver y sesión falsos, nombres y RFC ficticios.

Las pruebas de producción, con el Neo4j de la VM en solo lectura, están en pruebas/integracion_neo4j/test_modelo.py.
"""

import csv
import hashlib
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
from procesamiento.campanas import MAX_DOMINIOS_POR_CERT, MAX_DOMINIOS_POR_LLAVE
import procesamiento.cargar_neo4j as cn
from procesamiento.cargar_neo4j import (CLAVE_PROVEEDOR, CON_CELDA, ETIQUETAS, RELACIONES, SIN_MAPA, Grafo,
                                        _cypher_relacion, armar_grafo, armar_reporte, borrar_modelo, cargar, main)
from procesamiento.emisores import COLUMNAS, EMISORES, SUFIJOS_SOCIETARIOS
from procesamiento.estaticos import Dependencia, cargar_dependencias
from procesamiento.limpieza import (CONTRATOS_CSV, DEFINITIVO, FUERA_TI_CSV, LISTA_CSV, PRESUNTO, SENTENCIA, Contrato, Fila69B,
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


def gob(dominio="sat.gob.mx", fqdn="portal.sat.gob.mx", tbs=b"\x0b" * 32, issuer_cn="CA Prueba", sans=None,
        not_before=AHORA):
    return CertGobMx(dominio, fqdn, tbs, sans or (fqdn,), not_before, not_before + timedelta(days=90),
                     f"CN={issuer_cn},O=Prueba", issuer_cn, "DV", "log-a", 9, AHORA)


def contrato(id_="C-1", rfc=RFC_UNO, moneda="MXN", importe="1000.50", clave="06101"):
    return Contrato(id_, 2025, clave, "SIG", "Institución de prueba", "UC-1", ("33301",), "Adjudicación Directa",
                    "Licencias de software", date(2025, 3, 1), "firma", Decimal(importe), moneda, rfc,
                    PROVEEDOR_UNO if rfc else None)


def fila69b(rfc=RFC_UNO, situacion=DEFINITIVO, definitivo=date(2020, 1, 15), sentencia=None):
    return Fila69B(rfc, situacion, date(2019, 6, 1), definitivo, None, sentencia, None)


def armar(senales=(), gob_mx=(), contratos=(), lista69b=(), dependencias=None, emisores=None, exclusiones=CDN,
          llaves_compartidas=frozenset()):
    return armar_grafo(list(senales), list(gob_mx), list(contratos), list(lista69b), dependencias or {},
                       emisores if emisores is not None else {"CA Prueba": "Prueba CA"}, PLAT, exclusiones, CORTE,
                       llaves_compartidas)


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
                  "orden": "APF", "cve_ent": None}}
    assert rels(g, "DE") == [("C-1", "06101")]


def _deps_csv(tmp_path: Path, *filas: str) -> Path:
    ruta = tmp_path / "dependencias.csv"
    ruta.write_text("dominio,clave,siglas,nombre,orden,cve_ent,certificados,fuente,estado_revision\n"
                    + "".join(f + "\n" for f in filas), encoding="utf-8")
    return ruta


def test_mapa_revisado_no_cambia_el_orden_de_una_dependencia_compradora():
    """Una clave que compra en los contratos es APF: un renglón revisado que le dé otro orden es un error (si no,
    sus contratos saldrían del cruce APF de la consulta 4)."""
    dep = Dependencia("zq1.gob.mx", "06ZQ1", "ZQ1", "Instituto Ficticio Uno", "autonomo", "revisado")
    with pytest.raises(ValueError, match="06ZQ1"):
        armar(contratos=[contrato(clave="06ZQ1")], dependencias={"zq1.gob.mx": dep})
    apf = Dependencia("zq1.gob.mx", "06ZQ1", "ZQ1", "Instituto Ficticio Uno", "APF", "revisado")
    g = armar(contratos=[contrato(clave="06ZQ1")], dependencias={"zq1.gob.mx": apf})
    assert nodos(g, "Dependencia", "clave")["06ZQ1"]["orden"] == "APF"


def test_dos_dominios_de_la_misma_dependencia_cargan(tmp_path):
    deps = cargar_dependencias(_deps_csv(
        tmp_path, "zq1.gob.mx,06ZQ1,ZQ1,Instituto Ficticio Uno,APF,,9,siglas,revisado",
        "zq1bis.gob.mx,06ZQ1,ZQ1,Instituto Ficticio Uno,APF,,2,directorio,revisado"))
    g = armar(contratos=[contrato(clave="06ZQ1")], dependencias=deps)
    assert list(nodos(g, "Dependencia", "clave")) == ["06ZQ1"]
    assert rels(g, "OPERA") == [("06ZQ1", "zq1.gob.mx"), ("06ZQ1", "zq1bis.gob.mx")]
    assert {"zq1.gob.mx", "zq1bis.gob.mx"} <= set(nodos(g, "Dominio", "nombre"))


def test_clave_apf_revisada_que_no_esta_en_contratos_se_cuenta():
    """Una clave APF mal tecleada (6101 por 06101) no puede quedar como nodo huérfano en silencio."""
    deps = {"zq1.gob.mx": Dependencia("zq1.gob.mx", "6101", "ZQ1", "Instituto Ficticio Uno", "APF", "revisado"),
            "jalisco.gob.mx": Dependencia("jalisco.gob.mx", "EST-14-JALISCO", "JALISCO", "Jalisco", "estatal",
                                          "revisado", "14")}
    g = armar(contratos=[contrato(clave="06101")], dependencias=deps)
    assert g.claves_apf_sin_contratos == ["6101"]
    assert g.medidas["claves APF revisadas que no están en los contratos"] == 1


def test_dependencia_estatal_conserva_cve_ent(tmp_path):
    deps = cargar_dependencias(_deps_csv(tmp_path, "jalisco.gob.mx,EST-14-JALISCO,JALISCO,Jalisco,estatal,14,5,"
                                                   "estados.yaml,revisado"))
    assert deps["jalisco.gob.mx"].cve_ent == "14"
    g = armar(dependencias=deps)
    assert nodos(g, "Dependencia", "clave") == {"EST-14-JALISCO": {
        "clave": "EST-14-JALISCO", "siglas": "JALISCO", "nombre": "Jalisco", "orden": "estatal", "cve_ent": "14"}}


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


def test_fqdn_de_gob_mx_pertenece_a_un_solo_dominio():
    """El ápice `gob.mx` no es un dominio registrable: no se vuelve `:Dominio` (todo *.gob.mx caería en él por
    sufijo). Cada EN_CERT de gob_mx lleva los FQDN de ESE dominio registrado en ese certificado."""
    t, solo_apice = b"\x0b" * 32, b"\x0c" * 32
    sans = ("portal.zq1.gob.mx", "*.zq1.gob.mx", "gob.mx", "www.zq2.gob.mx")
    g = armar(gob_mx=[gob("zq1.gob.mx", "portal.zq1.gob.mx", t, sans=sans),
                      gob("zq1.gob.mx", "*.zq1.gob.mx", t, sans=sans),
                      gob("gob.mx", "gob.mx", t, sans=sans),
                      gob("zq2.gob.mx", "www.zq2.gob.mx", t, sans=sans),
                      gob("gob.mx", "gob.mx", solo_apice, sans=("gob.mx",))])
    assert "gob.mx" not in nodos(g, "Dominio", "nombre")
    en_cert = {(r["a"], r["b"]): r["props"].get("fqdns") for r in g.relaciones["EN_CERT"]}
    assert en_cert == {("zq1.gob.mx", t.hex()): ["portal.zq1.gob.mx", "zq1.gob.mx"],
                       ("zq2.gob.mx", t.hex()): ["www.zq2.gob.mx"]}
    todos = [f for fs in en_cert.values() for f in fs]
    assert len(todos) == len(set(todos))
    assert set(nodos(g, "Certificado", "tbs_sha256")) == {t.hex()}  # un certificado solo del ápice no queda suelto
    assert g.medidas["filas de gob_mx con dominio no registrable (ápice gob.mx)"] == 2


def test_en_69b_se_crea_una_por_fila():
    assert "CREATE (a)-[r:EN_69B]->(b)" in _cypher_relacion("EN_69B")
    assert all(f"MERGE (a)-[r:{t}]->(b)" in _cypher_relacion(t) for t in RELACIONES if t != "EN_69B")


def test_proveedor_presunto_lleva_fecha_de_presuncion():
    presunto = Fila69B(RFC_UNO, PRESUNTO, date(2019, 6, 1), None, None, None, None)
    g = armar(contratos=[contrato("C-1", RFC_UNO)], lista69b=[presunto])
    [p] = g.nodos["Proveedor"]
    assert (p["situacion_69b"], p["fecha_lista"]) == (PRESUNTO, date(2019, 6, 1))


def test_proveedor_con_rfc_que_no_es_moral_no_se_carga():
    fisica = RFC_LIMPIEZA[3]  # 13 caracteres: persona física, nunca debió llegar a los limpios
    for rfc in (fisica, RFC_UNO.lower(), RFC_UNO[:-1]):
        with pytest.raises(ValueError) as error:
            armar(contratos=[contrato("C-1", RFC_UNO), contrato("C-2", rfc)])
        assert rfc not in str(error.value) and "1 contrato" in str(error.value)


def test_llave_vacia_no_crea_llave():
    g = armar([senal(D1, tbs=TBS1, spki=b""), senal(D2, tbs=TBS2, spki=b"")])
    assert g.nodos["Llave"] == [] and g.relaciones["USA_LLAVE"] == []


def test_llave_lleva_compartida_del_conjunto_precalculado():
    k1, k2 = b"\x0a" * 32, b"\x0c" * 32
    g = armar([senal(D1, tbs=TBS1, spki=k1), senal(D2, tbs=TBS2, spki=k2)], llaves_compartidas=frozenset({k2}))
    assert {k: n["compartida"] for k, n in nodos(g, "Llave", "spki_sha256").items()} == {k1.hex(): False,
                                                                                        k2.hex(): True}
    assert all(n["compartida"] is False for n in armar([senal(D1)]).nodos["Llave"])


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
        self.driver.bitacora.append(("run", consulta))
        contadores = SimpleNamespace(nodes_deleted=self.driver.borrados.get(consulta.split(":")[1].split(")")[0], 0))
        return SimpleNamespace(consume=lambda: SimpleNamespace(counters=contadores))


class DriverFalso:
    """Guarda cada consulta. `acceso` es lo que responde SHOW DATABASE; `existentes`, los nodos del modelo.
    `bitacora` guarda en orden lo que pasa por `session.run` y por `execute_query`. Una escritura crea tantos nodos
    o relaciones como filas manda, salvo en la consulta que contiene `pierde_en` (crea una menos)."""

    def __init__(self, acceso="read-write", existentes=0, falla_en=None, borrados=None, pierde_en=None):
        self.acceso, self.existentes, self.falla_en, self.pierde_en = acceso, existentes, falla_en, pierde_en
        self.borrados = borrados or {}
        self.consultas, self.corridas, self.bitacora = [], [], []

    def execute_query(self, consulta, parametros=None, database_=None, **_):
        self.consultas.append((database_, consulta, parametros))
        self.bitacora.append(("execute_query", consulta))
        if consulta.startswith("SHOW DATABASE"):
            return Resultado(records=[{"access": self.acceso}])
        if consulta.startswith("MATCH (n) WHERE"):
            return Resultado(records=[{"n": self.existentes}])
        if self.falla_en and self.falla_en in consulta:
            raise ClientError(f"Node(7) already exists with label `Proveedor` and property `rfc` = '{RFC_UNO}'")
        n = len((parametros or {}).get("filas", ()))
        if self.pierde_en and self.pierde_en in consulta:
            n -= 1
        es_rel = "]->" in consulta
        contadores = SimpleNamespace(nodes_created=0 if es_rel else n, relationships_created=n if es_rel else 0)
        return Resultado(records=[], summary=SimpleNamespace(counters=contadores))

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


def test_cargar_cuenta_lo_creado_y_falla_si_no_cuadra():
    """Un MATCH que no encuentra su nodo no crea la relación y no da error: el conteo debe ser lo creado, no lo
    mandado, y una diferencia detiene la carga (sin filas en el mensaje; Proveedor y EN_69B por la celda)."""
    g = armar([senal(D1, (D1, D2))], contratos=[contrato("C-1")], lista69b=[fila69b()])
    assert cargar(DriverFalso(), g)["EN_CERT"] == 2
    with pytest.raises(RuntimeError, match=r"EN_CERT: 2 mandadas, 1 creadas"):
        cargar(DriverFalso(pierde_en="[r:EN_CERT]"), g)
    with pytest.raises(RuntimeError) as error:
        cargar(DriverFalso(pierde_en="[r:EN_69B]"), g)
    assert "EN_69B: <5 mandadas, 0 creadas" in str(error.value)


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
            filas = [f for f in self.senales if f.marca == parametros[0]]
            if "detectado_en >= %s" in texto:
                filas = [f for f in filas if f.detectado_en.replace(tzinfo=timezone.utc) >= parametros[1]]
            if "detectado_en < %s" in texto:  # como Cassandra: el driver devuelve fechas sin zona, en UTC
                filas = [f for f in filas if f.detectado_en.replace(tzinfo=timezone.utc) < parametros[-1]]
            return filas
        if "ct.gob_mx" in texto:
            return self.gob_mx
        raise AssertionError(texto)


def _fila_senal(s: SenalCompleta) -> FilaSenal:
    sin_zona = [x.replace(tzinfo=None) if isinstance(x, datetime) else x for x in astuple(s)]
    return FilaSenal(*sin_zona)._replace(sans=list(sin_zona[8]), evidencia={})


def _fila_gob(g: CertGobMx) -> FilaGobMx:
    return FilaGobMx(g.dominio_registrado, g.fqdn, g.tbs_sha256, list(g.sans), g.not_before.replace(tzinfo=None),
                     None, g.issuer_dn, g.issuer_cn, g.validation_type, g.log_id, g.idx, None)


def _sesion_con_datos(senales=(), gob_mx=()):
    return SesionCassandraFalsa([_fila_senal(s) for s in (senal(D1, (D1, D2)), *senales)],
                                [_fila_gob(g) for g in (gob(), *gob_mx)])


def _limpios(tmp_path: Path) -> Path:
    """Los tres CSV con el mismo formato que escribe procesamiento.limpieza.escribir_limpios (el de fuera de TI no
    se carga al grafo, pero su huella va en :Carga)."""
    d = tmp_path / "limpios"
    d.mkdir(exist_ok=True)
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
    with (d / FUERA_TI_CSV).open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([x.name for x in fields(Contrato)])
        w.writerow([texto(x) for x in astuple(contrato("C-9", RFC_UNO))])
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
    assert "| claves APF revisadas que no están en los contratos | 0 |" in texto
    assert "| filas de gob_mx con dominio no registrable (ápice gob.mx) | 0 |" in texto


def _cli(tmp_path, d, *extra, sesion=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    reporte = tmp_path / "carga.md"
    codigo = main(["--limpios", str(_limpios(tmp_path)), "--reporte", str(reporte), *extra, *_estaticos(tmp_path)],
                  driver=d, sesion=sesion or _sesion_con_datos(), cat=CAT)
    return codigo, reporte


def _filas_mandadas(d: DriverFalso, etiqueta: str) -> list[dict]:
    return [f for _, c, p in d.consultas if f"(n:{etiqueta} " in c for f in p["filas"]]


def test_cli_borra_antes_de_cargar(tmp_path):
    d = DriverFalso(existentes=5)
    assert _cli(tmp_path, d, "--reemplazar")[0] == 0
    borrados = [i for i, (_, c) in enumerate(d.bitacora) if "DETACH DELETE" in c]
    escrituras = [i for i, (_, c) in enumerate(d.bitacora) if "MERGE" in c or "CREATE" in c]
    assert borrados and escrituras and max(borrados) < min(escrituras)


def test_salida_no_despeja_las_celdas(tmp_path, capsys):
    """El total por pantalla no puede dejar sacar por resta el conteo de Proveedor o EN_69B que oculta el reporte."""
    import re

    codigo, reporte = _cli(tmp_path, DriverFalso(), "--reemplazar")
    assert codigo == 0
    conteos = dict(re.findall(r"^\| (\w+) \| (\d+|<5) \|$", reporte.read_text(), re.MULTILINE))
    assert conteos["EN_69B"] == "<5" and conteos["Proveedor"] == "<5"
    nodos = sum(int(conteos[e]) for e in ETIQUETAS if e not in CON_CELDA)
    relaciones = sum(int(conteos[t]) for t in RELACIONES if t not in CON_CELDA)
    assert f"{nodos} nodos y {relaciones} relaciones" in capsys.readouterr().out


def test_borrados_por_pantalla_no_despejan_la_celda(tmp_path, capsys):
    """Recargar con --reemplazar borra los nodos de la carga anterior (con sus Proveedor): el número de borrados
    tampoco puede incluirlos, o se restaría de los conteos visibles del reporte anterior."""
    d = DriverFalso(existentes=5, borrados={"Dominio": 7, "Proveedor": 2})
    codigo, reporte = _cli(tmp_path, d, "--reemplazar")
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "7 nodos borrados antes" in salida
    assert "| nodos del modelo borrados antes de cargar (sin Proveedor) | 7 |" in reporte.read_text()


def test_reporte_se_lee_de_vuelta():
    conteos = {**{e: 7 for e in ETIQUETAS}, **{t: 3 for t in RELACIONES}}
    texto = armar_reporte(AHORA, [("filas", 1)], conteos)
    assert cn.leer_conteos_reporte(texto) == {k: ("<5" if k in CON_CELDA and v < 5 else v)
                                              for k, v in conteos.items()}


def test_carga_registra_la_configuracion(tmp_path):
    d = DriverFalso()
    assert _cli(tmp_path, d, "--hasta", "2026-12-11T15:00Z")[0] == 0
    [carga] = _filas_mandadas(d, "Carga")
    sha = lambda nombre: hashlib.sha256((tmp_path / nombre).read_bytes()).hexdigest()
    assert (cn.REGLA_D28, cn.FUENTE_D29) == ("sin_reversa", "dof_definitivo")  # recomendaciones de D28 y D29
    assert {k: v for k, v in carga.items() if k != "cargado_en"} == {
        "id": "actual", "sha256_exclusiones_wcc": sha("exclusiones.txt"), "sha256_emisores": sha("emisores.csv"),
        "sha256_dependencias": sha("dependencias.csv"), "sha256_limpios": cn.huella_limpios(tmp_path / "limpios"),
        "max_dominios_por_cert": MAX_DOMINIOS_POR_CERT,
        "max_dominios_por_llave": MAX_DOMINIOS_POR_LLAVE, "regla_recuento": cn.REGLA_RECUENTO,
        "umbral": CAT.reglas.umbral,
        "regla_d28": cn.REGLA_D28, "fuente_d29": cn.FUENTE_D29, "version_codigo": cn.version_codigo(),
        "desde": None, "hasta": datetime(2026, 12, 11, 15, tzinfo=timezone.utc)}
    assert carga["cargado_en"].tzinfo is not None
    d = DriverFalso()
    assert _cli(tmp_path / "x", d, "--desde", "2026-12-10T00:00Z", "--hasta", "2026-12-11T15:00Z")[0] == 0
    [carga] = _filas_mandadas(d, "Carga")
    assert carga["desde"] == datetime(2026, 12, 10, tzinfo=timezone.utc)


def test_diferencias_de_carga_compara_toda_la_configuracion(tmp_path):
    """Una sola comparación entre `:Carga` y la configuración actual: la usan el CLI de consultas y
    test_grafo_cargado_con_la_configuracion_actual. Cada archivo, tope, regla y fecha que cambie aparece."""
    rutas = [tmp_path / n for n in ("emisores.csv", "dependencias.csv", "exclusiones.txt")]
    _estaticos(tmp_path)
    limpios = _limpios(tmp_path)
    esperada = cn.configuracion_carga(*rutas, umbral=4, limpios=limpios)
    assert set(esperada) == {"sha256_exclusiones_wcc", "sha256_emisores", "sha256_dependencias", "sha256_limpios",
                             "max_dominios_por_cert", "max_dominios_por_llave", "regla_recuento", "umbral",
                             "regla_d28", "fuente_d29", "version_codigo"}
    carga = {"id": "actual", **esperada, "cargado_en": AHORA}
    assert cn.diferencias_carga(carga, esperada) == []
    for clave in esperada:
        assert cn.diferencias_carga({**carga, clave: "otro"}, esperada) == [clave]
    assert cn.diferencias_carga({k: v for k, v in carga.items() if k != "umbral"}, esperada) == ["umbral"]
    # Fechas: el driver devuelve `neo4j.time.DateTime`; se comparan como datetime de Python.
    desde = datetime(2026, 12, 10, tzinfo=timezone.utc)
    nativa = SimpleNamespace(to_native=lambda: desde)
    assert cn.diferencias_carga({"desde": nativa}, {"desde": desde}) == []
    assert cn.diferencias_carga({"desde": None}, {"desde": desde}) == ["desde"]
    assert cn.metadatos_carga(*rutas, desde=desde, hasta=AHORA, ahora=AHORA, umbral=4, limpios=limpios) == {
        "id": "actual", **esperada, "desde": desde, "hasta": AHORA, "cargado_en": AHORA}


def test_huella_de_limpios_cambia_con_cada_archivo_y_sin_alguno_es_none(tmp_path):
    """`sha256_limpios` (en :Carga) cubre los tres CSV limpios: la consulta 5 junta el grafo (contratos de TI y
    situación de la 69-B de cada proveedor) con contratos_69b_fuera_ti.csv y lista69b.csv, que deben salir de la
    misma corrida de la limpieza. Cambia si cambia cualquiera; sin alguno, None (y el CLI de consultas se detiene)."""
    d = _limpios(tmp_path)
    original = cn.huella_limpios(d)
    assert isinstance(original, str) and len(original) == 64
    vistas = {original}
    for nombre in (CONTRATOS_CSV, LISTA_CSV, FUERA_TI_CSV):
        ruta = d / nombre
        guardado = ruta.read_bytes()
        ruta.write_bytes(guardado + b"\n")
        vistas.add(cn.huella_limpios(d))
        ruta.unlink()
        assert cn.huella_limpios(d) is None, nombre
        ruta.write_bytes(guardado)
    assert len(vistas) == 4 and cn.huella_limpios(d) == original


def test_cli_alto_si_faltan_los_contratos_fuera_de_ti(tmp_path, capsys):
    """Sin contratos_69b_fuera_ti.csv (limpios de antes de la Tarea 9) no se carga: la huella de los limpios en
    :Carga no se podría comparar y la consulta 5 no tendría su conjunto de fuera de TI."""
    (_limpios(tmp_path) / FUERA_TI_CSV).unlink()
    d = DriverFalso(existentes=5)
    codigo = main(["--limpios", str(tmp_path / "limpios"), "--reporte", str(tmp_path / "carga.md"), "--reemplazar",
                   *_estaticos(tmp_path)], driver=d, sesion=_sesion_con_datos(), cat=CAT)
    assert codigo == 1 and d.escrituras() == [] and d.corridas == [] and not (tmp_path / "carga.md").exists()
    assert "procesamiento.limpieza" in capsys.readouterr().err


def test_carga_recuenta_por_llave_compartida(tmp_path):
    """D32/D37: 11 dominios con la misma llave (pasa el tope de 10). Las 6 filas que solo llegan al umbral por
    `llave_repetida` cuentan como mención: ni su :Dominio con señal ni su :Certificado entran al grafo. La :Llave
    queda `compartida`, calculado sobre lo leído (antes del recuento le quedan 5 dominios, no 11)."""
    llave = b"\x0c" * 32
    filas = []
    for i in range(11):
        score, evidencia = (5, {"marca_token": 3, "llave_repetida": 2}) if i < 6 else (6, {"marca_token": 4,
                                                                                         "llave_repetida": 2})
        s = senal(f"zq{i}banco.com", tbs=bytes([0x20 + i]) * 32, spki=llave, score=score, evidencia=evidencia)
        filas.append(_fila_senal(s)._replace(evidencia=evidencia))
    sesion = _sesion_con_datos()
    sesion.senales += filas
    d = DriverFalso()
    codigo, reporte = _cli(tmp_path, d, sesion=sesion)
    assert codigo == 0
    con_senal = {f["nombre"] for f in _filas_mandadas(d, "Dominio") if f["senal"]}
    certs = {f["tbs_sha256"] for f in _filas_mandadas(d, "Certificado")}
    assert con_senal == {D1} | {f"zq{i}banco.com" for i in range(6, 11)}
    assert not any((bytes([0x20 + i]) * 32).hex() in certs for i in range(6))
    assert all((bytes([0x20 + i]) * 32).hex() in certs for i in range(6, 11))
    llaves = {f["spki_sha256"]: f["compartida"] for f in _filas_mandadas(d, "Llave")}
    assert llaves == {(b"\x0a" * 32).hex(): False, llave.hex(): True}
    texto = reporte.read_text()
    assert "| llaves con más de 10 dominios con señal (no unen; D32/D37) | 1 |" in texto
    assert ("| filas «senal» que llegan al umbral solo por una llave compartida (cuentan como mención) | 6 |"
            in texto)
    assert "| filas «senal» (después del recuento) | 6 |" in texto
    assert "| filas «mencion» (con las rebajadas; no entran al grafo) | 6 |" in texto


def test_version_codigo_del_archivo(tmp_path):
    assert cn.version_codigo(tmp_path / "no_existe") is None
    (tmp_path / "VERSION_CODIGO").write_text("a" * 40 + "\n")
    assert cn.version_codigo(tmp_path / "VERSION_CODIGO") == "a" * 40


def test_carga_respeta_hasta(tmp_path):
    tarde = AHORA + timedelta(days=1)
    t_tarde = b"\x0d" * 32
    sesion = _sesion_con_datos(senales=[senal(D3, tbs=TBS3, detectado_en=tarde, not_before=tarde)],
                               gob_mx=[gob("zq9.gob.mx", "www.zq9.gob.mx", tbs=t_tarde, not_before=tarde)])
    d = DriverFalso()
    assert _cli(tmp_path, d, "--hasta", (AHORA + timedelta(hours=1)).isoformat(), sesion=sesion)[0] == 0
    dominios = {f["nombre"] for f in _filas_mandadas(d, "Dominio")}
    certs = {f["tbs_sha256"] for f in _filas_mandadas(d, "Certificado")}
    assert D1 in dominios and D3 not in dominios and "zq9.gob.mx" not in dominios
    assert (b"\x0b" * 32).hex() in certs and t_tarde.hex() not in certs and TBS3.hex() not in certs
    d = DriverFalso()
    assert _cli(tmp_path / "x", d, "--hasta", (tarde + timedelta(hours=1)).isoformat(), sesion=sesion)[0] == 0
    assert {D3, "zq9.gob.mx"} <= {f["nombre"] for f in _filas_mandadas(d, "Dominio")}


def test_carga_respeta_desde_solo_en_senales(tmp_path):
    """`--desde` corta las señales (y con ellas el conjunto de llaves compartidas), no `gob_mx`: la consulta 4 tiene su
    propia ventana. Así el grafo cubre lo mismo que `analisis.consultas`, que lee desde el primer régimen."""
    antes = AHORA - timedelta(days=1)
    t_antes = b"\x0d" * 32
    sesion = _sesion_con_datos(senales=[senal(D3, tbs=TBS3, detectado_en=antes, not_before=antes)],
                               gob_mx=[gob("zq9.gob.mx", "www.zq9.gob.mx", tbs=t_antes, not_before=antes)])
    d = DriverFalso()
    desde = (AHORA - timedelta(hours=1)).isoformat()
    assert _cli(tmp_path, d, "--desde", desde, sesion=sesion)[0] == 0
    dominios = {f["nombre"]: f for f in _filas_mandadas(d, "Dominio")}
    certs = {f["tbs_sha256"] for f in _filas_mandadas(d, "Certificado")}
    assert D1 in dominios and D3 not in dominios and TBS3.hex() not in certs
    assert "zq9.gob.mx" in dominios and t_antes.hex() in certs  # gob_mx no se corta
    consultas = [c for c in sesion.consultas if "ct.senales" in c]
    assert consultas and all("detectado_en >= %s" in c for c in consultas)
    assert not any("not_before >=" in c for c in sesion.consultas if "ct.gob_mx" in c)


@pytest.mark.parametrize("desde", ["2026-12-10T00:00", "2026-12-10", "2026-12-10T00:00-06:00"])
def test_desde_exige_utc_con_zona(tmp_path, desde):
    d = DriverFalso()
    with pytest.raises(SystemExit):
        _cli(tmp_path, d, "--desde", desde)
    assert d.escrituras() == []


def test_carga_rebaja_senal_con_san_de_gobmx(tmp_path):
    """Decidido por André el 13-dic: la señal cuyo certificado trae un SAN de gob.mx es «probablemente oficial»: su
    dominio no entra con señal y el certificado no es `con_senal`. Se cuenta aparte en el reporte."""
    t_gob = b"\x0e" * 32
    sesion = _sesion_con_datos(senales=[senal(D3, (D3, "www.zq9.gob.mx"), tbs=t_gob)])
    d = DriverFalso()
    codigo, reporte = _cli(tmp_path, d, sesion=sesion)
    assert codigo == 0
    con_senal = {f["nombre"] for f in _filas_mandadas(d, "Dominio") if f["senal"]}
    assert con_senal == {D1} and t_gob.hex() not in {f["tbs_sha256"] for f in _filas_mandadas(d, "Certificado")}
    texto = reporte.read_text()
    assert ("| filas «senal» en un certificado con un SAN de gob.mx (cuentan como mención, probablemente oficial) "
            "| 1 |") in texto


@pytest.mark.parametrize("hasta", ["2026-12-11T15:00", "2026-12-11", "2026-12-11T15:00-06:00", "mañana"])
def test_hasta_exige_utc_con_zona(tmp_path, hasta):
    d = DriverFalso()
    with pytest.raises(SystemExit):
        _cli(tmp_path, d, "--hasta", hasta)
    assert d.escrituras() == []


def test_esquema_tiene_una_restriccion_por_etiqueta_del_modelo():
    import re

    from procesamiento.cargar_neo4j import CLAVES

    esquema = (Path(__file__).resolve().parents[2] / "infra" / "neo4j" / "esquema.cypher").read_text()
    restricciones = dict(re.findall(r"FOR \(n:(\w+)\) REQUIRE n\.(\w+) IS UNIQUE", esquema))
    assert restricciones == CLAVES
