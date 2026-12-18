"""Aristas de campañas con exclusiones y componentes (Plan 3, Tarea 3). Nombres inventados, catálogo de prueba."""

import re
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from deteccion.catalogo import cargar_catalogo
from ingesta.dominios import normalizar_san
from procesamiento.campanas import (EXCLUSIONES, MAX_DOMINIOS_POR_CERT, MAX_DOMINIOS_POR_LLAVE, REGLA_RECUENTO,
                                    Arista, aplicar_recuento, aristas, bajan_sin_llave_repetida, cargar_exclusiones,
                                    componentes, dominios_por_llave, llaves_compartidas, main, rebajar_por_gobmx,
                                    recontar, se_rebaja_por_gobmx, solo_por_llave)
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


def test_comodin_de_plataforma_no_une_ni_es_puente():
    """`*.plataforma-prueba.com` y `*.github.io` se normalizan al ápice, que `partes` no evalúa: igual es plataforma."""
    casos = [("*.plataforma-prueba.com", PLAT), ("*.github.io", PLAT),  # lista del catálogo; sufijo privado de la PSL
             ("*.zqplataforma.mx", PLAT | {"zqplataforma.*"})]  # ápice de una plataforma «nombre.*» de la lista
    for comodin, plataformas in casos:
        filas = [senal(D1, (D1, comodin), tbs=b"\x0a" * 32, spki=b"\x0c" * 32),
                 senal(D2, (D2, comodin), tbs=b"\x0b" * 32, spki=b"\x0d" * 32)]
        a, excl = aristas(filas, plataformas, frozenset())
        assert a == [] and excl["plataforma"] == 2, comodin


def test_llave_vacia_no_une():
    filas = [senal(D1, tbs=b"\x0a" * 32, spki=b""), senal(D2, tbs=b"\x0b" * 32, spki=b"")]
    a, excl = aristas(filas, PLAT, frozenset())
    assert a == [] and sum(excl.values()) == 0


def _misma_llave(n, spki=b"\x0c" * 32):
    """n certificados distintos, cada uno de un dominio distinto, todos con la misma llave."""
    return [senal(f"zq{i}banco.com", tbs=bytes([i + 1]) * 32, spki=spki) for i in range(n)]


_DE_PLATAFORMA_CON_LA_LLAVE = senal("zq99banco.com", ("zq99banco.com", "x.plataforma-prueba.com"), tbs=b"\xff" * 32,
                                    spki=b"\x0c" * 32)


def test_llave_en_mas_de_n_dominios_no_une():
    a, excl = aristas(_misma_llave(11), PLAT, frozenset(), max_por_llave=10)
    assert [x for x in a if x.motivo == "llave"] == [] and excl["llave_compartida"] == 1
    a, excl = aristas(_misma_llave(10), PLAT, frozenset(), max_por_llave=10)  # 10 dominios: no pasa del tope
    assert len(a) == 9 and excl["llave_compartida"] == 0


def test_llave_vista_en_cert_excluido_no_une():
    filas = _misma_llave(2) + [_DE_PLATAFORMA_CON_LA_LLAVE]
    a, excl = aristas(filas, PLAT, frozenset(), excluir_llaves_de_excluidos=True)
    assert a == [] and excl["llave_de_excluido"] == 1 and excl["plataforma"] == 1


def test_por_omision_una_llave_con_mas_de_10_dominios_no_une():
    # D32/D37, decidido por André el 13-dic: tope de 10 dominios con señal por llave.
    assert MAX_DOMINIOS_POR_LLAVE == 10
    a, excl = aristas(_misma_llave(11) + [_DE_PLATAFORMA_CON_LA_LLAVE], PLAT, frozenset())
    assert a == [] and excl["llave_compartida"] == 1
    a, _ = aristas(_misma_llave(10), PLAT, frozenset())
    assert len(a) == 9 and {x.motivo for x in a} == {"llave"}
    assert excl == {"plataforma": 1, "llave_compartida": 1}


# --- recuento por llave compartida (D32/D37) ------------------------------------------------------------------
# Una fila «senal» que llega al umbral (4 en el catálogo de prueba) solo por `llave_repetida`, en una llave que el
# tope corta, cuenta como mención. «Llave compartida» se calcula una sola vez, sobre lo leído y antes del recuento.

def _con(s, score, evidencia):
    return replace(s, score=score, evidencia=evidencia)


def _solo_por_llave(s):  # 5 - 2 = 3 < 4: llega al umbral solo por la llave
    return _con(s, 5, {"marca_token": 3, "llave_repetida": 2})


def _sin_la_llave(s):  # 6 - 2 = 4: llega sin la llave
    return _con(s, 6, {"marca_token": 4, "llave_repetida": 2})


def test_llaves_compartidas_usa_el_tope():
    otra = b"\x0d" * 32
    filas = _misma_llave(11) + [senal(f"zq{i}pago.com", tbs=bytes([0x80 + i]) * 32, spki=otra) for i in range(10)]
    assert llaves_compartidas(filas, PLAT, frozenset()) == frozenset({b"\x0c" * 32})  # 11 > 10; la otra, 10
    assert llaves_compartidas(filas, PLAT, frozenset(), max_por_llave=9) == frozenset({b"\x0c" * 32, otra})
    assert llaves_compartidas(filas, PLAT, frozenset(), max_por_llave=None) == frozenset()
    # Cuenta como `aristas`: sin menciones y sin certificados de plataforma.
    con_menciones = _misma_llave(10) + [senal("zq50banco.com", tbs=b"\xf0" * 32, spki=b"\x0c" * 32, nivel="mencion"),
                                        _DE_PLATAFORMA_CON_LA_LLAVE]
    assert llaves_compartidas(con_menciones, PLAT, frozenset()) == frozenset()


def test_recontar_rebaja_solo_lo_que_llega_por_llave_compartida():
    compartida, propia = b"\x0c" * 32, b"\x0d" * 32
    filas = [_solo_por_llave(senal(D1, tbs=b"\x0a" * 32, spki=compartida)),  # se rebaja
             _sin_la_llave(senal(D2, tbs=b"\x0b" * 32, spki=compartida)),  # llega sin la llave: se queda
             _solo_por_llave(senal(D3, tbs=b"\x0e" * 32, spki=propia)),  # llave no compartida: se queda
             _solo_por_llave(senal("zq4banco.com", tbs=b"\x0f" * 32, spki=compartida, nivel="mencion")),  # ya es
             _con(senal("zq5banco.com", tbs=b"\x10" * 32, spki=compartida), 5,  # clave con sufijo, nivel nulo
                  {"marca_token": 3, "llave_repetida:otra": 2}),
             _solo_por_llave(senal("zq6banco.com", tbs=b"\x11" * 32, spki=None))]  # sin llave: se queda
    filas[4] = replace(filas[4], nivel=None)
    salida, rebajadas = recontar(filas, frozenset({compartida}), umbral=4)
    assert rebajadas == 2
    assert [s.nivel for s in salida] == ["mencion", "senal", "senal", "mencion", "mencion", "senal"]
    assert salida[1] is filas[1] and salida[3] is filas[3]  # lo que no cambia sale tal cual
    assert [s.score for s in salida] == [s.score for s in filas] and salida[0].evidencia == filas[0].evidencia
    assert recontar(filas, frozenset(), umbral=4) == (filas, 0)


def test_aristas_con_compartidas_precalculadas_no_recuenta():
    """12 dominios con la llave: el tope la corta, 5 se rebajan a mención y quedan 7. Si `aristas` volviera a contar
    sobre lo recontado, 7 <= 10 y la llave uniría; con el conjunto precalculado no une."""
    filas = [(_solo_por_llave if i < 5 else _sin_la_llave)(s) for i, s in enumerate(_misma_llave(12))]
    compartidas = llaves_compartidas(filas, PLAT, frozenset())
    recontadas, rebajadas = recontar(filas, compartidas, umbral=4)
    assert compartidas == frozenset({b"\x0c" * 32}) and rebajadas == 5
    a, excl = aristas(recontadas, PLAT, frozenset(), llaves_compartidas=compartidas)
    assert a == [] and excl["llave_compartida"] == 1
    a, _ = aristas(recontadas, PLAT, frozenset())  # el error que se evita: contar otra vez da 7 y une
    assert len(a) == 6
    assert aplicar_recuento(filas, PLAT, frozenset(), umbral=4) == (recontadas, compartidas, 5, 0)


# --- señal en un certificado con un SAN de gob.mx (decidido por André el 13-dic) ---------------------------------
# La CA valida el control de cada SAN: quien obtuvo el certificado controla ese nombre de gob.mx, así que la fila
# cuenta como mención («probablemente oficial»). Nombres inventados bajo gob.mx.
GOB = "portal.zq9.gob.mx"


def test_senal_con_san_de_gobmx_cuenta_como_mencion():
    filas = [senal(D1, (D1, GOB), tbs=b"\x0a" * 32),  # se rebaja
             replace(senal(D2, (D2, "*.zq9.gob.mx"), tbs=b"\x0b" * 32), nivel=None),  # nivel nulo = señal: se rebaja
             senal(D3, (D3, GOB), tbs=b"\x0e" * 32, nivel="mencion")]  # ya es mención: no se cuenta
    salida, rebajadas = rebajar_por_gobmx(filas)
    assert rebajadas == 2 and [s.nivel for s in salida] == ["mencion", "mencion", "mencion"]
    assert salida[2] is filas[2]
    assert aplicar_recuento(filas, PLAT, frozenset(), umbral=4)[1:] == (frozenset(), 0, 2)


def test_fila_con_dominio_propio_bajo_gobmx_no_se_toca():
    fila = senal("zq8.gob.mx", ("zq8.gob.mx", GOB), tbs=b"\x0a" * 32)
    assert not se_rebaja_por_gobmx(fila.nivel, fila.dominio, fila.sans)
    assert rebajar_por_gobmx([fila]) == ([fila], 0)


def test_fila_sin_san_de_gobmx_no_se_toca():
    """Ni el ápice gob.mx (no es un dominio registrable) ni un nombre que solo contiene «gob.mx» cuentan."""
    filas = [senal(D1, (D1, D2), tbs=b"\x0a" * 32), senal(D2, (D2, "gob.mx"), tbs=b"\x0b" * 32),
             senal(D3, (D3, "zqgob.mx", "gob.mx.zq7banco.com"), tbs=b"\x0e" * 32)]
    assert rebajar_por_gobmx(filas) == (filas, 0)


def test_llaves_compartidas_se_cuentan_antes_de_rebajar_por_gobmx():
    """11 dominios con la misma llave, 2 con un SAN de gob.mx: la llave se cuenta sobre lo leído (11 > 10) y queda
    compartida, aunque después de la regla de gob.mx solo le queden 9 señales."""
    filas = _misma_llave(11)
    filas[:2] = [replace(s, sans=(s.dominio, GOB)) for s in filas[:2]]
    recontadas, compartidas, por_llave, por_gobmx = aplicar_recuento(filas, PLAT, frozenset(), umbral=4)
    assert compartidas == frozenset({b"\x0c" * 32}) and (por_llave, por_gobmx) == (0, 2)
    assert sum(s.nivel == "mencion" for s in recontadas) == 2


def test_una_fila_que_cumple_las_dos_reglas_cuenta_por_la_llave():
    filas = [(_solo_por_llave if i == 0 else _sin_la_llave)(s) for i, s in enumerate(_misma_llave(11))]
    filas[0] = replace(filas[0], sans=(filas[0].dominio, GOB))
    _, _, por_llave, por_gobmx = aplicar_recuento(filas, PLAT, frozenset(), umbral=4)
    assert (por_llave, por_gobmx) == (1, 0)


def test_regla_recuento_nombra_la_regla_de_gobmx():
    """`:Carga.regla_recuento` cambia con la regla: el CLI de consultas pide recargar un grafo cargado sin ella."""
    assert "gob.mx" in REGLA_RECUENTO and "llave_repetida" in REGLA_RECUENTO


def test_aristas_con_compartidas_precalculadas_ignora_max_por_llave():
    filas = _misma_llave(3)
    a, excl = aristas(filas, PLAT, frozenset(), max_por_llave=1, llaves_compartidas=frozenset())
    assert len(a) == 2 and excl["llave_compartida"] == 0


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
    assert "| filas leídas | <5 |" in texto and "| duplicados colapsados por certificado | <5 |" in texto
    assert "| componentes | <5 |" in texto and "| faltantes | 0 |" in texto
    assert main(["--resumen", "--reporte", str(reporte)], sesion=SesionFalsa(filas, faltantes=2), cat=cat) == 2


def test_cli_reporte_pasa_los_conteos_por_la_celda(tmp_path):
    """Cuatro certificados multiinquilino y componentes chicos: ningún conteo de 1 a 4 sale en el reporte."""
    multi = [cruda(f"zq{i}pago.com", tuple(f"zq{i}x{j}banco.com" for j in range(11)) + (f"zq{i}pago.com",),
                   bytes([0x40 + i]) * 32) for i in range(4)]
    filas = multi + [cruda(D1, (D1, D2), b"\x01" * 32), cruda(D2, (D2,), b"\x02" * 32), cruda(D3, (D3,), b"\x03" * 32)]
    reporte = tmp_path / "r.md"
    assert main(["--resumen", "--reporte", str(reporte)], sesion=SesionFalsa(filas), cat=cargar_catalogo(PRUEBA)) == 0
    texto = reporte.read_text(encoding="utf-8")
    assert "| motivo multiinquilino | <5 |" in texto
    celdas = [c.strip() for linea in texto.splitlines() if linea.startswith("|") for c in linea.strip("|").split("|")]
    assert not [c for c in celdas if re.fullmatch(r"[1-4]", c)], "ninguna celda de 1 a 4"
    tamanos = next(linea for linea in texto.splitlines() if linea.startswith("| tamaños mayores"))
    assert not re.search(r"(?<![<\d])[1-4](?!\d)", tamanos.split("|")[2]), tamanos


def test_medidas_para_d32_d37():
    """Lo que André necesita para D32/D37: el grupo mayor de una llave, los componentes unidos solo por llave y
    cuántos dominios del componente mayor bajarían del umbral sin `llave_repetida`."""
    llave = b"\x0c" * 32

    def con(s, score, evidencia):
        return replace(s, score=score, evidencia=evidencia)

    filas = [con(senal(D1, tbs=b"\x0a" * 32, spki=llave), 6, {"marca_token": 4, "llave_repetida": 2}),  # 4: se queda
             con(senal(D2, tbs=b"\x0b" * 32, spki=llave), 4, {"marca_token": 2, "llave_repetida": 2}),  # 2: baja
             con(senal(D3, tbs=b"\x0d" * 32, spki=llave), 5, {"marca_token": 3, "llave_repetida": 2}),  # 3, pero…
             con(senal(D3, tbs=b"\x0e" * 32, spki=None), 4, {"marca_token": 4}),  # …otra señal de D3 pasa sola
             senal("zq4banco.com", ("zq4banco.com", "zq5banco.com"), tbs=b"\x0f" * 32, spki=None)]
    a, _ = aristas(filas, PLAT, frozenset())
    comps = componentes([D1, D2, D3, "zq4banco.com"], a)
    assert max(map(len, dominios_por_llave(filas, PLAT, frozenset()).values())) == 3
    assert solo_por_llave(comps, a) == 1  # {D1, D2, D3}; {zq4, zq5} se une por certificado
    assert bajan_sin_llave_repetida(filas, comps[0], PLAT, umbral=4) == 1


def test_cli_reporte_trae_el_recuento(tmp_path):
    """11 dominios con la misma llave: el tope la corta y 6 filas que solo llegaban por ella cuentan como mención."""
    filas = []
    for i in range(11):
        s = cruda(f"zq{i}banco.com", (f"zq{i}banco.com",), bytes([0x20 + i]) * 32)
        s.score, s.evidencia = (5, {"marca_token": 3, "llave_repetida": 2}) if i < 6 else (6, {"marca_token": 4,
                                                                                            "llave_repetida": 2})
        filas.append(s)
    reporte = tmp_path / "r.md"
    assert main(["--resumen", "--reporte", str(reporte)], sesion=SesionFalsa(filas), cat=cargar_catalogo(PRUEBA)) == 0
    texto = reporte.read_text(encoding="utf-8")
    assert "| llaves con más de 10 dominios con señal (no unen) | <5 |" in texto
    assert "| filas «senal» que llegan al umbral solo por una llave compartida (cuentan como mención) | 6 |" in texto
    assert "| filas con nivel «mencion» | 6 |" in texto and "| filas con nivel «senal» | 5 |" in texto
    assert "| aristas por llave | 0 |" in texto


def test_cli_reporte_cuenta_lo_rebajado_por_san_de_gobmx(tmp_path):
    filas = [cruda(f"zq{i}banco.com", (f"zq{i}banco.com", f"www.zq{i}.gob.mx"), bytes([0x20 + i]) * 32)
             for i in range(6)]
    filas += [cruda(f"zq{i}pago.com", (f"zq{i}pago.com",), bytes([0x40 + i]) * 32) for i in range(5)]
    reporte = tmp_path / "r.md"
    assert main(["--resumen", "--reporte", str(reporte)], sesion=SesionFalsa(filas), cat=cargar_catalogo(PRUEBA)) == 0
    texto = reporte.read_text(encoding="utf-8")
    assert ("| filas «senal» en un certificado con un SAN de gob.mx (cuentan como mención, probablemente oficial) "
            "| 6 |") in texto
    assert "| filas con nivel «mencion» | 6 |" in texto and "| filas con nivel «senal» | 5 |" in texto
