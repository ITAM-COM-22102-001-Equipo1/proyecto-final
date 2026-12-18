"""Trazabilidad de un certificado (Plan 3, Tarea 12). Log, sesión y driver falsos; certificados y nombres inventados
(pruebas/ficticios.py). Nada toca la red."""

import base64
import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import NameOID

from analisis.contrato import SIN_DEPENDENCIA, Prohibidos, validar
from analisis.trazabilidad import NODO_GOB_MX, NODO_SENAL, NoPublicable, Paso, main, seguir
from deteccion.catalogo import cargar_catalogo
from ingesta.dominios import dominio_registrado
from ingesta.logs import tile_path
from ingesta.store import BUCKET
from procesamiento.cargar_neo4j import CLAVES, RELACIONES, armar_grafo
from procesamiento.estaticos import Dependencia
from procesamiento.senales import CertGobMx, SenalCompleta
from pruebas.ficticios import DOMINIO_DOS, DOMINIO_UNO, DOMINIOS

UTC = timezone.utc
EJEMPLO = Path(__file__).parents[2] / "publico" / "agregados.ejemplo.json"
RFC, TILED = "elephant2027h1", "parcelyard2027h1"  # un log de cada tipo, de ingesta/config.yaml
IDX = 4_822_530 * 256 + 1  # el segundo de su tile
NOT_BEFORE = datetime(2026, 12, 12, 10, 30, tzinfo=UTC)
GOB, FQDN = "zq1.gob.mx", "portal.zq1.gob.mx"
DEPENDENCIA = "SECRETARIA FICTICIA UNO"
TABLAS_GOB = ["log de CT", "entradas", "por_dominio", "gob_mx", "Neo4j", "JSON público"]
TABLAS_SENAL = ["log de CT", "entradas", "por_dominio", "senales", "Neo4j", "JSON público"]


def certificado(sans, semilla=1):
    """DER de un certificado inventado; `semilla` cambia el emisor, la llave, el serial y la huella."""
    nombre = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"CA Ficticia | {semilla}")])
    llave = Ed25519PrivateKey.from_private_bytes(bytes([semilla]) * 32)
    cert = x509.CertificateBuilder(nombre, nombre, llave.public_key(), int.from_bytes(bytes([semilla]) * 16, "big"),
                                   NOT_BEFORE, NOT_BEFORE + timedelta(days=90))
    if sans:
        cert = cert.add_extension(x509.SubjectAlternativeName([x509.DNSName(s) for s in sans]), False)
    return cert.sign(llave, None).public_bytes(Encoding.DER)


def cliente_de(der, visto=NOT_BEFORE + timedelta(hours=2), peticiones=None):
    """Los dos tipos de log con `der` en la entrada IDX (en el tile, otra entrada la precede)."""
    ts = int(visto.timestamp() * 1000).to_bytes(8, "big")

    def largo(datos):
        return len(datos).to_bytes(3, "big") + datos

    def responder(peticion):
        if peticiones is not None:
            peticiones.append(peticion)
        if peticion.url.path.endswith("get-entries"):
            hoja = b"\0\0" + ts + b"\0\0" + largo(der) + b"\0\0"
            return httpx.Response(200, json={"entries": [{"leaf_input": base64.b64encode(hoja).decode(),
                                                          "extra_data": ""}]})
        otra = certificado(["otro.test"], semilla=9)
        return httpx.Response(200, content=b"".join(ts + b"\0\0" + largo(d) + b"\0\0" + b"\0\0" for d in (otra, der)))

    return httpx.Client(transport=httpx.MockTransport(responder))


def _naive(v):
    return v.astimezone(UTC).replace(tzinfo=None) if isinstance(v, datetime) and v.tzinfo else v


class SesionFalsa:
    """Filas por tabla. Responde a un SELECT por igualdad de columnas y da fechas sin zona, como el driver."""

    def __init__(self, **tablas):
        self.tablas = tablas

    def execute(self, consulta, parametros=()):
        m = re.fullmatch(r"SELECT (.+) FROM ct\.(\w+) WHERE (.+)", consulta)
        columnas, filtros = m[1].split(", "), m[3].split(" AND ")
        assert all(re.fullmatch(r"\w+ = %s", f) for f in filtros) and len(filtros) == len(parametros)
        claves = [f.split(" ")[0] for f in filtros]
        return [SimpleNamespace(**{c: _naive(f[c]) for c in columnas}) for f in self.tablas.get(m[2], [])
                if all(_naive(f[c]) == _naive(p) for c, p in zip(claves, parametros))]


class DriverFalso:
    """Un grafo de un solo certificado: da `registro` si le piden ese dominio y esa huella."""

    def __init__(self, dominio, tbs, registro):
        self.dominio, self.tbs, self.registro = dominio, tbs, registro

    def execute_query(self, cypher, parametros=None, database_=None):
        assert not re.search(r"\b(CREATE|MERGE|SET|DELETE)\b", cypher)
        p = parametros or {}
        assert set(re.findall(r"\$(\w+)", cypher)) == set(p)  # Neo4j lanza si falta un parámetro
        assert not p.get("fqdn", "").startswith("*.")  # EN_CERT.fqdns va sin comodín
        hay = self.registro is not None and (p["dominio"], p["tbs"]) == (self.dominio, self.tbs)
        return SimpleNamespace(records=[self.registro] if hay else [])


class TodoFalla:
    def execute(self, *a, **k):
        raise RuntimeError(f"falla con {DOMINIO_UNO} {IDX}")

    execute_query = execute


class SinSenales(SesionFalsa):
    """Solo falla la lectura de `senales`."""

    def execute(self, consulta, parametros=()):
        if "ct.senales" in consulta:
            raise RuntimeError(f"falla con {GOB}")
        return super().execute(consulta, parametros)


def documento(**cambios):
    """Lo que la trazabilidad lee de agregados.json."""
    return {
        "sintetico": False,
        "regimenes": [{"id": "r1", "desde": "2026-12-10T00:00:00Z", "hasta": None}],
        "ventana_gob_mx": {"desde": "2026-11-21T00:00:00Z", "hasta": "2026-12-16T15:00:00Z", "zona": "UTC"},
        "marcas_por_dia": {"tiempos": [{"t": f"2026-12-{d}", "regimen": "r1", "completa": True} for d in (11, 12)],
                           "series": [{"id": "bbva", "nombre": "BBVA", "puntos": [0, 25]},
                                      {"id": "otras", "nombre": "Otras marcas", "puntos": [7, "<5"]}]},
        "consulta_4": [{"dependencia": DEPENDENCIA, "subdominios": 40},
                       {"dependencia": SIN_DEPENDENCIA, "subdominios": 500}],
        "estados": {"gobmx_estatal": [{"cve": "14", "n": 12}]},
        **cambios}


class Caso:
    """Un certificado en el log, en las tablas, en el grafo y en el JSON: todo lo que pide `seguir`."""

    def __init__(self, sans, senal=None, *, marca="bbva", nivel="senal", log=RFC, idx=IDX, semilla=1, orden="APF",
                 cve=None):
        self.senal, self.log, self.idx = senal, log, idx
        self.der = certificado(sans, semilla)
        tbs = hashlib.sha256(x509.load_der_x509_certificate(self.der).tbs_certificate_bytes).digest()
        self.tbs = tbs.hex()
        comun = {"tbs_sha256": tbs, "not_before": NOT_BEFORE, "sans": list(sans),
                 "issuer_cn": f"CA Ficticia | {semilla}", "log_id": log, "idx": idx,
                 "log_timestamp": NOT_BEFORE + timedelta(hours=2)}
        dominio = senal or GOB
        tablas = {"entradas": [{**comun, "bucket": idx // BUCKET, "entry_type": "x509"}],
                  "por_dominio": [{**comun, "dominio_registrado": dominio_registrado(dominio), "fqdns": list(sans)}]}
        if senal:
            tablas["senales"] = [{**comun, "marca": marca, "detectado_en": NOT_BEFORE, "dominio": senal, "score": 80,
                                  "nivel": nivel, "evidencia": {"marca_token": 50, "engano": 30},
                                  "detector_version": "0.2.0+abcd1234"}]
            registro = {"dominio": senal, "marca": marca} if nivel != "mencion" else None
        else:
            tablas["gob_mx"] = [{**comun, "dominio_registrado": GOB, "fqdn": s, "validation_type": "OV"} for s in sans]
            registro = {"dominio": GOB, "clave": "A01", "dependencia": DEPENDENCIA if orden else None, "orden": orden,
                        "cve_ent": cve}
        self.sesion = SesionFalsa(**tablas)
        self.driver = DriverFalso(dominio, self.tbs, registro)
        self.cliente = cliente_de(self.der)
        self.doc = documento()

    def seguir(self, publicable=False):
        return seguir(self.sesion, self.driver, self.doc, self.log, self.idx, publicable, self.cliente)

    def cli(self, tmp_path, *extra):
        """(código, reporte versionado, copia privada)."""
        privado = tmp_path / "privado"
        (tmp_path / "agregados.json").write_text(json.dumps(self.doc))
        rutas = tmp_path / "reporte.md", privado / "trazabilidad.md"
        codigo = main(["--log", self.log, "--idx", str(self.idx), "--agregados", str(tmp_path / "agregados.json"),
                       "--reporte", str(rutas[0]), "--privado", str(rutas[1]), *extra],
                      sesion=self.sesion, driver=self.driver, cliente=self.cliente, raiz_privada=privado)
        return codigo, *rutas


def gobmx(**k):
    return Caso([FQDN, f"*.{GOB}"], **k)


def con_senal(dominio=DOMINIO_UNO, **k):
    return Caso([dominio, f"www.{dominio}"], dominio, **k)


def rastros(texto, caso):
    """Lo que delataría un caso no publicable: dominio, log, índice, hexadecimal largo, entero largo u hora."""
    fijos = [x for x in (caso.senal, caso.log, str(caso.idx), caso.tbs[:8]) if x and x in texto]
    return fijos + re.findall(r"(?i)\b[0-9a-f]{16,}\b|\d{6,}|\d\d:\d\d", texto)


# --- la cadena completa (gob.mx) ----------------------------------------------------------------------------------

@pytest.mark.parametrize("log, ruta", [(RFC, f"get-entries?start={IDX}&end={IDX}"), (TILED, tile_path(IDX // 256))])
def test_trazabilidad_gobmx_muestra_cadena_completa(tmp_path, log, ruta):
    caso = gobmx(log=log)
    pasos = caso.seguir(publicable=True)
    assert all(isinstance(p, Paso) and p.encontrado for p in pasos)
    assert [p.tabla for p in pasos] == TABLAS_GOB
    assert pasos[0].clave == {"log_id": log, "idx": str(IDX)} and ruta in pasos[0].detalle
    assert pasos[1].clave["bucket"] == str(IDX // BUCKET)
    assert pasos[2].clave["dominio_registrado"] == GOB and pasos[3].clave["fqdn"] == FQDN
    assert DEPENDENCIA in pasos[4].detalle
    assert pasos[5].clave == {"bloque": "consulta_4", "celda": f"[dependencia={DEPENDENCIA}].subdominios"}
    assert "40" in pasos[5].detalle

    codigo, reporte, privado = caso.cli(tmp_path, "--publicable")
    texto = reporte.read_text()
    assert codigo == 0 and not privado.exists()  # el reporte versionado ya lo trae todo
    assert FQDN in texto and caso.tbs in texto and ruta in texto and texto.count("| sí |") == 6
    assert "CA Ficticia \\| 1" in texto  # una barra no parte la tabla


@pytest.mark.parametrize("orden, cve, bloque, celda", [
    (None, None, "consulta_4", f"[dependencia={SIN_DEPENDENCIA}].subdominios"),
    ("estatal", "14", "estados", "gobmx_estatal[cve=14].n"),
])
def test_gobmx_sin_dependencia_o_estatal_suma_a_su_bloque(orden, cve, bloque, celda):
    assert gobmx(orden=orden, cve=cve).seguir(True)[5].clave == {"bloque": bloque, "celda": celda}


def test_gobmx_con_comodin_usa_la_clave_de_cada_base():
    """`gob_mx.fqdn` guarda el «*.» y el grafo no."""
    pasos = Caso([f"*.{GOB}"]).seguir(True)
    assert pasos[3].encontrado and pasos[3].clave["fqdn"] == f"*.{GOB}" and pasos[4].encontrado


@pytest.mark.parametrize("cambio", [
    {"sintetico": True},
    {"ventana_gob_mx": {"desde": "2026-12-13T00:00:00Z", "hasta": "2026-12-16T15:00:00Z"}},
    {"consulta_4": []},
    {"consulta_4": [{"dependencia": DEPENDENCIA, "subdominios": 0}]},
])
def test_gobmx_que_no_suma_al_json_se_reporta(cambio):
    caso = gobmx()
    caso.doc = documento(**cambio)
    pasos = caso.seguir(True)
    assert [p.encontrado for p in pasos] == [True] * 5 + [False] and pasos[5].detalle


@pytest.mark.parametrize("valor", ["<5", "x"])
def test_celda_oculta_de_gobmx_sale_como_se_publico(tmp_path, valor):
    caso = gobmx()
    caso.doc = documento(consulta_4=[{"dependencia": DEPENDENCIA, "subdominios": valor}])
    texto = caso.cli(tmp_path, "--publicable")[1].read_text()
    assert f"valor publicado: {valor} (celda oculta por la regla de publicación) |" in texto


# --- el grafo -----------------------------------------------------------------------------------------------------

def leer_cypher(cypher):
    """(relaciones {(origen, tipo, destino)}, filtros {(etiqueta, propiedad, valor)}, columnas {alias: (etiqueta o tipo,
    propiedad)}) de una consulta de patrones `(a:Etiqueta {p: $x})-[r:TIPO]->(b)`."""
    es = {v: e for v, e in re.findall(r"[(\[](\w+):(\w+)", cypher)}  # variable → etiqueta o tipo
    nodo = r"\((\w+)[^)]*\)"
    relaciones = {(es[a], t, es[b]) for a, t, b in re.findall(rf"(?={nodo}-\[\w*:(\w+)\]->{nodo})", cypher)}
    filtros = {(e, *f.split(": ")) for e, ps in re.findall(r"\(\w+:(\w+) \{([^}]*)\}", cypher) for f in ps.split(", ")}
    filtros |= {(es[v], p, f"{x} IN") for x, v, p in re.findall(r"(\$\w+) IN (\w+)\.(\w+)", cypher)}
    return relaciones, filtros, {a: (es[v], p) for v, p, a in re.findall(r"(\w+)\.(\w+) AS (\w+)", cypher)}


@pytest.mark.parametrize("cypher, relaciones, filtros, columnas", [
    (NODO_SENAL, {"EN_CERT", "IMITA"},
     {("Dominio", "nombre", "$dominio"), ("Dominio", "senal", "true"), ("Certificado", "tbs_sha256", "$tbs"),
      ("Certificado", "con_senal", "true"), ("Marca", "nombre", "$marca")},
     {"dominio": ("Dominio", "nombre"), "marca": ("Marca", "nombre")}),
    (NODO_GOB_MX, {"EN_CERT", "OPERA"},
     {("Dominio", "nombre", "$dominio"), ("Certificado", "tbs_sha256", "$tbs"), ("EN_CERT", "fqdns", "$fqdn IN")},
     {"dominio": ("Dominio", "nombre"), "clave": ("Dependencia", "clave"), "dependencia": ("Dependencia", "nombre"),
      "orden": ("Dependencia", "orden"), "cve_ent": ("Dependencia", "cve_ent")}),
])
def test_cypher_de_los_nodos_usa_el_modelo_que_se_carga(cypher, relaciones, filtros, columnas):
    """`DriverFalso` no evalúa la consulta: aquí se compara con lo que arma `procesamiento.cargar_neo4j`. Neo4j no da
    error con una etiqueta o una propiedad que no existe: solo no devuelve nada."""
    halladas, pide, devuelve = leer_cypher(cypher)
    assert halladas == {(RELACIONES[t][0], t, RELACIONES[t][1]) for t in relaciones}
    assert pide == filtros and devuelve == columnas
    assert "dep:" not in cypher or "OPTIONAL MATCH (dep:" in cypher  # sin dependencia, el certificado también está

    tiempos = {"not_before": NOT_BEFORE, "not_after": NOT_BEFORE + timedelta(days=90)}
    senal = SenalCompleta(marca="bbva", detectado_en=NOT_BEFORE, dominio=DOMINIO_UNO, tbs_sha256=b"\1" * 32,
                          spki_sha256=None, score=80, evidencia={}, detector_version="0.2.0", sans=(DOMINIO_UNO,),
                          issuer_cn=None, validation_type="DV", log_id=RFC, idx=1, estado=None, nivel_atribucion=0,
                          nivel="senal", **tiempos)
    gob = CertGobMx(GOB, FQDN, b"\2" * 32, (FQDN,), *tiempos.values(), None, None, "OV", RFC, 2, NOT_BEFORE)
    grafo = armar_grafo([senal], [gob], [], [], {GOB: Dependencia(GOB, "A01", "SFU", DEPENDENCIA, "APF", "revisada")},
                        {}, frozenset(), frozenset(), date(2026, 10, 31))
    propiedades = {e: set().union(*filas) for e, filas in grafo.nodos.items()}
    propiedades |= {t: set().union(*(f["props"] for f in filas)) for t, filas in grafo.relaciones.items()}
    usadas = {(e, p) for e, p, _ in pide} | set(devuelve.values())
    assert [(e, p) for e, p in usadas if p not in propiedades[e]] == []
    assert all((e, CLAVES[e]) in usadas for e, _, _ in halladas)


# --- paso 0: el log -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("log", [RFC, TILED])
def test_paso_0_relee_el_log_y_compara_tbs(log):
    caso, peticiones = gobmx(log=log), []
    caso.cliente = cliente_de(caso.der, peticiones=peticiones)
    igual = caso.seguir(True)[0]
    assert igual.encontrado and caso.tbs in igual.detalle and "igual" in igual.detalle
    assert len(peticiones) == 1  # una sola lectura, y es la que dice el reporte
    assert str(peticiones[0].url).endswith(igual.detalle.removeprefix("releído con ").split(";")[0])

    caso.cliente = cliente_de(certificado([FQDN, f"*.{GOB}"], semilla=2))
    distinto = caso.seguir(True)
    assert not distinto[0].encontrado and "distinto" in distinto[0].detalle
    assert distinto[1].encontrado  # lo demás sigue al certificado que se guardó


def test_certificado_ilegible_en_el_log_no_cuenta_como_igual():
    """Dos huellas nulas (parse_error en el log y en entradas) no son «la misma huella»."""
    caso = con_senal()
    caso.cliente = cliente_de(b"\x30\x03xyz")
    caso.sesion.tablas["entradas"][0].update(tbs_sha256=None, not_before=None, sans=None)
    assert [p.encontrado for p in caso.seguir()] == [False, True, False, False, False, False]


def test_entradas_sin_huella_no_cuenta_como_igual():
    """La fila está, pero con parse_error: «sí» en el log y en entradas diría que las huellas coinciden."""
    caso = gobmx()
    caso.sesion.tablas["entradas"][0].update(tbs_sha256=None, not_before=None, sans=None)
    pasos = caso.seguir(True)
    assert [p.encontrado for p in pasos] == [False] + [True] * 5  # lo demás sigue al certificado releído
    assert "sin comparar" in pasos[0].detalle and caso.tbs in pasos[0].detalle


# --- pasos que faltan ---------------------------------------------------------------------------------------------

def test_paso_faltante_se_reporta_sin_lanzar():
    """`entradas` y `por_dominio` guardan 24 h: pasadas, la cadena sigue con el certificado releído del log."""
    caso = gobmx()
    caso.sesion.tablas["entradas"] = caso.sesion.tablas["por_dominio"] = []
    caso.cliente = cliente_de(caso.der, visto=datetime.now(UTC) - timedelta(hours=30))
    pasos = caso.seguir(True)
    assert [p.encontrado for p in pasos] == [True, False, False, True, True, True]
    assert "caducó" in pasos[1].detalle and "caducó" in pasos[2].detalle
    assert "sin comparar" in pasos[0].detalle

    caso.cliente = cliente_de(caso.der, visto=datetime.now(UTC) - timedelta(hours=1))
    reciente = caso.seguir(True)[1]
    assert not reciente.encontrado and "caducó" not in reciente.detalle  # todavía debería estar


def test_si_todo_falla_hay_seis_pasos_sin_encontrar_y_ningun_valor_en_el_detalle(tmp_path):
    caso = con_senal()
    todo_falla(caso)
    assert [p.encontrado for p in caso.seguir()] == [False] * 6
    codigo, reporte, privado = caso.cli(tmp_path)
    assert codigo == 0 and reporte.read_text().count("| no |") == 6
    assert DOMINIO_UNO not in privado.read_text()  # del error solo queda el tipo, no su mensaje


def test_falla_de_neo4j_no_esconde_los_demas_pasos():
    caso = con_senal()
    caso.driver = TodoFalla()
    # sin el grafo no se sabe si la carga contó la fila, así que tampoco se afirma que sume al JSON
    assert [p.encontrado for p in caso.seguir()] == [True] * 4 + [False] * 2


def test_si_no_se_puede_leer_senales_un_gobmx_no_se_sigue_como_si_no_tuviera_senal(tmp_path):
    """Un certificado con señal también puede traer un SAN de gob.mx: sin leer `senales` no se sabe por dónde va."""
    caso = gobmx()
    caso.sesion = SinSenales(**caso.sesion.tablas)
    pasos = caso.seguir()
    assert [p.tabla for p in pasos] == TABLAS_SENAL and [p.encontrado for p in pasos] == [True] * 3 + [False] * 3
    _, reporte, privado = caso.cli(tmp_path)
    assert "| 4 | senales | no |" in reporte.read_text()
    assert "no se pudo leer (RuntimeError)" in privado.read_text()


# --- publicable ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("sans", [[FQDN, DOMINIO_UNO], [FQDN, f"{GOB}.{DOMINIO_UNO}"], ["zq1gob.mx", FQDN], []])
def test_publicable_rechaza_cert_con_san_fuera_de_gobmx(tmp_path, capsys, sans):
    caso = Caso(sans)
    with pytest.raises(NoPublicable):
        caso.seguir(True)
    codigo, reporte, privado = caso.cli(tmp_path, "--publicable")
    salida = capsys.readouterr()
    assert codigo == 1 and not reporte.exists() and not privado.exists()
    assert "ALTO" in salida.err and rastros(salida.out + salida.err, caso) == []
    assert DOMINIO_UNO not in salida.err


def test_publicable_rechaza_si_el_san_de_fuera_solo_esta_en_el_log():
    caso = gobmx()
    caso.cliente = cliente_de(certificado([FQDN, DOMINIO_UNO], semilla=2))
    with pytest.raises(NoPublicable):
        caso.seguir(True)


def test_publicable_rechaza_si_no_se_leyo_ningun_san():
    caso = gobmx()
    caso.sesion.tablas["entradas"] = []
    caso.cliente = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(NoPublicable):
        caso.seguir(True)


def test_publicable_rechaza_un_cert_que_esta_en_senales():
    """Ningún archivo versionado lleva un dominio con señal, aunque termine en .gob.mx."""
    with pytest.raises(NoPublicable):
        Caso([FQDN], GOB).seguir(True)


def test_publicable_rechaza_si_no_se_puede_leer_senales():
    caso = gobmx()
    caso.sesion = TodoFalla()  # los SAN sí se leyeron, del log
    with pytest.raises(NoPublicable):
        caso.seguir(True)


# --- no publicable: la señal ----------------------------------------------------------------------------------------

def test_trazabilidad_redacta_senal(tmp_path):
    caso = con_senal()
    pasos = caso.seguir()
    assert [p.tabla for p in pasos] == TABLAS_SENAL and all(p.encontrado for p in pasos)
    assert all(p.clave == {} and p.detalle == "" for p in pasos)

    codigo, reporte, privado = caso.cli(tmp_path)
    texto = reporte.read_text()
    assert codigo == 0
    assert [r for r in texto.splitlines() if r.startswith("|")] == [
        "| paso | tabla | encontrado |", "|---|---|---|",
        *(f"| {i} | {t} | sí |" for i, t in enumerate(TABLAS_SENAL, 1)),
        "| marca | día (UTC) | bloque del JSON |", "|---|---|---|",
        "| bbva | 2026-12-12 | marcas_por_dia |"]  # marca, día UTC y bloque: nada más del caso
    assert rastros(texto, caso) == []
    # `validar` no marca nada: ni dominios por patrón, ni RFC, ni vocabulario
    doc = json.loads(EJEMPLO.read_text())
    doc["notas"].append({"id": "trazabilidad", "texto": texto})
    assert validar(doc, Prohibidos(frozenset(DOMINIOS), frozenset(), frozenset())) == []

    # si cambia todo menos la marca, el día y el bloque, el reporte versionado es el mismo
    otro, carpeta = con_senal(DOMINIO_DOS, log=TILED, idx=IDX + 256 * 70_000, semilla=3), tmp_path / "otro"
    otro.sesion.tablas["senales"][0].update(score=61, nivel=None, evidencia={"tld": 61}, detector_version="0.1.0+ef")
    otro.doc["marcas_por_dia"]["series"][0]["puntos"] = [0, 31]
    carpeta.mkdir()
    _, reporte, otro_privado = otro.cli(carpeta)
    assert reporte.read_text() == texto
    assert all(x in otro_privado.read_text() for x in (otro.tbs, "\\| 3", "score 61", "0.1.0+ef", "publicado: 31"))

    detalle = privado.read_text()  # la copia privada sí trae la cadena completa
    assert all(x in detalle for x in (DOMINIO_UNO, caso.log, str(caso.idx), caso.tbs, "marca_token"))


def caducada(caso):
    caso.sesion.tablas["entradas"] = []


def otra_huella(caso):
    caso.cliente = cliente_de(certificado([DOMINIO_UNO], semilla=2))


def todo_falla(caso):
    caso.sesion = caso.driver = TodoFalla()
    caso.cliente = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    caso.doc = {}


@pytest.mark.parametrize("preparar, resumen", [
    (lambda caso: None, "6 de 6 pasos encontrados"),
    (caducada, "5 de 6 pasos encontrados; sin encontrar: entradas"),
    (otra_huella, "5 de 6 pasos encontrados; sin encontrar: log de CT"),
    (todo_falla, f"0 de 6 pasos encontrados; sin encontrar: {', '.join(TABLAS_SENAL)}"),
])
def test_cli_no_imprime_datos_del_caso(tmp_path, capsys, preparar, resumen):
    caso = con_senal()
    preparar(caso)
    codigo, reporte, privado = caso.cli(tmp_path)
    salida = capsys.readouterr()
    assert codigo == 0 and salida.err == ""
    assert salida.out == f"{resumen} → {reporte} (cadena completa → {privado})\n"
    assert rastros(resumen, caso) == []


def test_cli_sin_conexion_no_imprime_el_mensaje_del_error(tmp_path, capsys, monkeypatch):
    caso = con_senal()
    caso.sesion = None  # que el CLI se conecte
    monkeypatch.setenv("CASS_ANALISTA_PASS", "ficticia")
    monkeypatch.setattr("ingesta.conexion.conectar", TodoFalla().execute)
    codigo, reporte, privado = caso.cli(tmp_path)
    salida = capsys.readouterr()
    assert codigo == 1 and not reporte.exists() and not privado.exists()
    assert "ALTO" in salida.err and "RuntimeError" in salida.err and rastros(salida.out + salida.err, caso) == []


@pytest.mark.parametrize("mal", [[f"--idx={IDX}x"], [f"--idx=-{IDX}"], ["--idx", "12", str(IDX)],
                                 ["--idx", "12", f"--publicable={IDX}"], ["--idx", "12", f"--p={IDX}"]])
def test_idx_mal_escrito_no_se_repite_por_pantalla(tmp_path, capsys, mal):
    """argparse repite en sus errores lo que no entiende."""
    with pytest.raises(SystemExit) as salio:
        main(["--log", RFC, "--reporte", str(tmp_path / "r.md"), *mal], raiz_privada=tmp_path)
    salida = capsys.readouterr()
    assert salio.value.code == 2 and "error: " in salida.err and str(IDX) not in salida.out + salida.err


def test_privado_fuera_de_datos_privado_falla(tmp_path):
    for privado in (tmp_path / "fuera.md", tmp_path / "privado" / "r.md"):  # fuera, o el mismo archivo que --reporte
        with pytest.raises(SystemExit):
            main(["--log", RFC, "--idx", "1", "--reporte", str(tmp_path / "privado" / "r.md"), "--privado",
                  str(privado)], raiz_privada=tmp_path / "privado")
    assert list(tmp_path.iterdir()) == []


def test_una_mencion_esta_en_senales_pero_no_suma_al_json():
    pasos = con_senal(nivel="mencion").seguir()
    assert [p.encontrado for p in pasos] == [True] * 4 + [False] * 2


def test_senal_en_una_plataforma_lee_por_dominio_con_el_dominio_registrado():
    """Ahí `senales` y el grafo guardan la etiqueta con su plataforma, y `por_dominio`, el dominio registrado."""
    plataforma = min(p for p in cargar_catalogo().plataformas if dominio_registrado(p) == p)
    caso = con_senal(f"zq1banco.{plataforma}")
    assert caso.sesion.tablas["por_dominio"][0]["dominio_registrado"] == plataforma
    assert all(p.encontrado for p in caso.seguir())


def test_con_dos_marcas_sigue_la_senal_de_mayor_score(tmp_path):
    caso = con_senal()
    fila = caso.sesion.tablas["senales"][0]
    caso.sesion.tablas["senales"] += [{**fila, "marca": "banorte", "score": 95, "nivel": "mencion"},
                                      {**fila, "marca": "hsbc", "score": 70}]
    assert "| bbva |" in caso.cli(tmp_path)[1].read_text()


@pytest.mark.parametrize("marcas_por_dia, celda, valor", [
    # la marca chica va dentro de «otras»; su celda está oculta, pero es la celda a la que suma
    ({"tiempos": [{"t": "2026-12-12", "regimen": "r1"}], "series": [{"id": "otras", "puntos": ["<5"]}]},
     "series[id=otras].puntos[t=2026-12-12]", "<5 (celda oculta por la regla de publicación)"),
    # la serie que bajó a un punto por régimen lleva el primer día del régimen
    ({"tiempos": [{"t": "2026-12-10", "regimen": "r1"}], "series": [{"id": "bbva", "puntos": [60]}]},
     "series[id=bbva].puntos[t=2026-12-10]", "60"),
])
def test_celda_de_la_senal_en_otras_marcas_o_en_un_punto_por_regimen(tmp_path, marcas_por_dia, celda,
                                                                             valor):
    caso = con_senal()
    caso.doc = documento(marcas_por_dia=marcas_por_dia)
    assert caso.seguir()[5].encontrado
    assert f"celda = {celda} | sí | valor publicado: {valor} |" in caso.cli(tmp_path)[2].read_text()


def test_senal_fuera_del_regimen_no_suma():
    caso = con_senal()
    caso.doc = documento(ventana_gob_mx={"desde": "2026-11-21T00:00:00Z", "hasta": "2026-12-12T10:00:00Z"})
    assert not caso.seguir()[5].encontrado  # la corrida cerró antes de su not_before
