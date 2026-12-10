"""Aristas de campañas con exclusiones y componentes (Plan 3, Tarea 3). Nombres inventados, catálogo de prueba."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from deteccion.catalogo import cargar_catalogo
from ingesta.dominios import normalizar_san
from procesamiento.campanas import (EXCLUSIONES, MAX_DOMINIOS_POR_CERT, Arista, aristas, cargar_exclusiones,
                                    componentes, main)
from procesamiento.senales import SenalCompleta

PRUEBA = Path(__file__).resolve().parents[1] / "fixtures" / "catalogo_prueba"
PLAT = cargar_catalogo(PRUEBA).plataformas  # plataforma-prueba.com
CDN = frozenset({"cdn-prueba.net"})  # sufijo de prueba, no está en la PSL
AHORA = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
# Valores ficticios (pruebas/ficticios.py llega con la Tarea 1).
D1, D2, D3 = "zq1banco.com", "zq2banco.com", "zq3pago.com"


def senal(dominio=D1, sans=None, tbs=b"\x01" * 32, spki=b"\x02" * 32, marca="bbva", nivel="senal"):
    return SenalCompleta(marca, AHORA, dominio, tbs, spki, 5, {}, "0.2.0+abcd1234", sans or (dominio,), "CA Prueba",
                         "DV", AHORA, AHORA + timedelta(days=90), "log-a", 1, None, 0, nivel)


def test_cert_de_plataforma_no_une_dominios():
    a, excl = aristas([senal(sans=("zq1banco.com", "x.plataforma-prueba.com", "zq2banco.com"))], PLAT, frozenset())
    assert a == [] and excl["plataforma"] == 1


def test_cert_con_5000_sans_da_aristas_en_estrella():
    sans = tuple(f"zq{i}banco.com" for i in range(5000))
    a, _ = aristas([senal(dominio="zq0banco.com", sans=sans)], PLAT, frozenset(), max_por_cert=None)
    assert len(a) == 4999
    assert {x.a for x in a} == {"zq0banco.com"} and {x.motivo for x in a} == {"cert"}


def test_dos_senales_que_comparten_cert_quedan_juntas():
    sans = (D1, "www." + D1, D2, D3)
    filas = [senal(D1, sans), senal(D2, sans)]
    a, _ = aristas(filas, PLAT, frozenset())
    assert a == [Arista(D1, D2, "cert"), Arista(D1, D3, "cert")]
    assert componentes([D1, D2], a) == [frozenset({D1, D2, D3})]


def test_llave_compartida_une_dominios_de_certs_distintos():
    filas = [senal(D2, tbs=b"\x0a" * 32, spki=b"\x0c" * 32), senal(D1, tbs=b"\x0b" * 32, spki=b"\x0c" * 32),
             senal(D3, tbs=b"\x0d" * 32, spki=None)]
    a, excl = aristas(filas, PLAT, frozenset())
    assert a == [Arista(D1, D2, "llave")] and sum(excl.values()) == 0
    assert componentes([D1, D2, D3], a) == [frozenset({D1, D2}), frozenset({D3})]


def test_mismo_cert_en_dos_marcas_no_duplica_aristas():
    filas = [senal(D1, (D1, D2), marca="bbva"), senal(D1, (D1, D2), marca="banorte")]
    a, _ = aristas(filas, PLAT, frozenset())
    assert a == [Arista(D1, D2, "cert")]


def test_componentes_ordenados_por_tamano():
    nodos = ["f", "d", "e", "a", "b", "c"]
    a = [Arista("d", "e", "cert"), Arista("b", "c", "llave"), Arista("a", "b", "cert")]
    assert componentes(nodos, a) == [frozenset("abc"), frozenset("de"), frozenset("f")]
    assert componentes(["z", "y", "b"], []) == [frozenset("b"), frozenset("y"), frozenset("z")]


def test_cert_de_cdn_en_exclusiones_no_une_dominios():
    a, excl = aristas([senal(sans=(D1, "sni1.cdn-prueba.net", D2))], PLAT, CDN)
    assert a == [] and excl["exclusion"] == 1
    a, excl = aristas([senal(sans=(D1, "zq-cdn-prueba.net", D2))], PLAT, CDN)  # no es sufijo: sí une
    assert len(a) == 2 and sum(excl.values()) == 0


def test_cert_multiinquilino_no_une():
    once = tuple(f"zq{i}banco.com" for i in range(11))
    a, excl = aristas([senal("zq0banco.com", once)], PLAT, frozenset(), max_por_cert=10)
    assert a == [] and excl["multiinquilino"] == 1
    a, excl = aristas([senal("zq0banco.com", once[:10] + ("www.zq0banco.com",))], PLAT, frozenset(), max_por_cert=10)
    assert len(a) == 9 and sum(excl.values()) == 0  # 10 claves distintas: no pasa del máximo
    assert MAX_DOMINIOS_POR_CERT == 10


def test_llave_de_cert_de_plataforma_no_une():
    filas = [senal(D1, (D1, "x.plataforma-prueba.com"), tbs=b"\x0a" * 32),
             senal(D2, (D2, "y.plataforma-prueba.com"), tbs=b"\x0b" * 32)]
    a, excl = aristas(filas, PLAT, frozenset())
    assert a == [] and excl["plataforma"] == 2


def test_mencion_no_entra_a_las_aristas():
    a, excl = aristas([senal(D1, (D1, D2), nivel="mencion")], PLAT, frozenset())
    assert a == [] and sum(excl.values()) == 0


def test_semilla_de_exclusiones_con_fuente(tmp_path):
    texto = EXCLUSIONES.read_text(encoding="utf-8")
    assert "# propuesta (D32)" in texto.splitlines()[0]
    sufijos = cargar_exclusiones()
    assert sufijos and all(normalizar_san(s) == s for s in sufijos)
    for linea in texto.splitlines():
        if linea.split("#", 1)[0].strip():
            assert "https://" in linea, "cada sufijo lleva su fuente pública"
    (tmp_path / "e.txt").write_text("# comentario\nCDN-Prueba.net\t# fuente\n\n")
    assert cargar_exclusiones(tmp_path / "e.txt") == CDN


# --- CLI: el reporte lleva solo conteos -------------------------------------------------------------------------

class SesionFalsa:
    """Filas crudas como las da el driver: fechas sin zona y listas en vez de tuplas."""

    def __init__(self, senales, faltantes=0):
        self.senales, self.faltantes = senales, faltantes

    def execute(self, consulta, parametros=()):
        if "ct.checkpoints" in consulta:
            return [SimpleNamespace(log_id="log-a")]
        if "ct.conteos_bucket" in consulta:
            return [SimpleNamespace(log_id="log-a", bucket=1, esperados=65536, faltantes=self.faltantes,
                                    parse_errors=0, ts_min=datetime(2026, 12, 10),
                                    por_emisor_tipo={"CA Prueba|precert": 3})]
        if "ct.senales" in consulta:
            return [f for f in self.senales if f.marca == parametros[0]]
        raise AssertionError(consulta)


def cruda(dominio, sans, tbs, marca="bbva", nivel="senal"):
    s = senal(dominio, sans, tbs, marca=marca, nivel=nivel)
    return SimpleNamespace(**{**vars(s), "sans": list(sans), "detectado_en": s.detectado_en.replace(tzinfo=None),
                              "not_before": s.not_before.replace(tzinfo=None),
                              "not_after": s.not_after.replace(tzinfo=None)})


def test_cli_reporte_solo_conteos(tmp_path, capsys):
    filas = [cruda(D1, (D1, D2, D3), b"\x01" * 32), cruda(D1, (D1, D2, D3), b"\x01" * 32, "banorte"),
             cruda(D2, (D2, "x.plataforma-prueba.com"), b"\x02" * 32, "hsbc", "mencion")]
    reporte, cat = tmp_path / "r.md", cargar_catalogo(PRUEBA)
    assert main(["--resumen", "--reporte", str(reporte)], sesion=SesionFalsa(filas), cat=cat) == 0
    texto = reporte.read_text() + capsys.readouterr().out
    assert "zq" not in texto and "plataforma-prueba" not in texto
    assert "| filas leídas | 3 |" in texto and "| duplicados colapsados por certificado | 1 |" in texto
    assert "| componentes | 1 |" in texto and "| faltantes | 0 |" in texto
    assert main(["--resumen", "--reporte", str(reporte)], sesion=SesionFalsa(filas, faltantes=2), cat=cat) == 2
