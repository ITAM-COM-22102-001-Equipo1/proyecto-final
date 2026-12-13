"""Mapa por estado (Plan 3, Tarea 7; spec §5.6b). Nombres inventados (pruebas/ficticios.py)."""

from datetime import datetime, timedelta, timezone

from analisis.estados import FilaEstado, MapaEstados, mapa
from procesamiento.estaticos import Dependencia
from procesamiento.senales import CertGobMx, SenalCompleta

UTC = timezone.utc
CUANDO = datetime(2026, 12, 10, 12, tzinfo=UTC)
D1, D2, D3, D4 = "zq1banco.com", "zq2banco.com", "zq3pago.com", "zq4pago.com"


def senal(dominio, estado=None, nivel_atribucion=3, marca="gobierno-estatal", nivel="senal", evidencia=None):
    return SenalCompleta(marca, CUANDO, dominio, b"\x01" * 32, b"\x02" * 32, 5, evidencia or {}, "0.2.0+abcd1234",
                         (dominio,), "CA Prueba", "DV", CUANDO, CUANDO + timedelta(days=90), "log-a", 1, estado,
                         nivel_atribucion, nivel)


def por_cve(m: MapaEstados) -> dict[str, tuple[int, int]]:
    return {f.cve: (f.nivel1, f.nivel2) for f in m.filas}


def test_mapa_niveles_1_y_2_y_sin_estado():
    m = mapa([senal(D1, "09", 1), senal(D2, "15", 2), senal(D3), senal(D4, None, 2)], [], {})
    assert por_cve(m)["09"] == (1, 0) and por_cve(m)["15"] == (0, 1)
    assert m.sin_estado == 2  # nivel 3, y nivel 2 sin estado


def test_mapa_excluye_menciones():
    m = mapa([senal(D1, "09", 1, nivel="mencion"), senal(D2, "09", 1, nivel="mencion"), senal(D2, "09", 1)], [], {})
    assert por_cve(m)["09"] == (1, 0)
    assert m.menciones_excluidas == 1  # D2 también tiene señal: cuenta como señal, no como mención
    assert sum(a + b for a, b in por_cve(m).values()) + m.sin_estado == 1


def test_mapa_32_entidades_aunque_den_cero():
    m = mapa([], [], {})
    assert [f.cve for f in m.filas] == [f"{i:02d}" for i in range(1, 33)]
    assert all(f.nivel1 == f.nivel2 == 0 for f in m.filas)
    assert m.filas[8] == FilaEstado("09", "Ciudad de México", 0, 0)
    assert m.sin_estado == 0 and m.menciones_excluidas == 0


def test_mapa_dominio_con_dos_marcas_cuenta_una_vez():
    m = mapa([senal(D1, "14", 2, marca="sat"), senal(D1, "14", 2, marca="gobierno-estatal")], [], {})
    assert por_cve(m)["14"] == (0, 1)


def test_mapa_toma_la_atribucion_mas_fuerte_del_dominio():
    m = mapa([senal(D1), senal(D1, "14", 2, marca="sat"), senal(D2, "14", 2), senal(D2, "09", 1, marca="sat")], [], {})
    assert por_cve(m)["14"] == (0, 1) and por_cve(m)["09"] == (1, 0) and m.sin_estado == 0


def test_estados_mas_sin_estado_suman_el_kpi_de_senales():
    filas = [senal(D1, "09", 1), senal(D1, "09", 1, marca="sat"), senal(D2, "15", 2), senal(D3),
             senal(D4, "15", 2, nivel="mencion"), senal("zq5pago.com", "99", 1)]
    m = mapa(filas, [], {})
    kpi_senales = len({f.dominio for f in filas if f.nivel != "mencion"})
    assert sum(f.nivel1 + f.nivel2 for f in m.filas) + m.sin_estado == kpi_senales == 4


def test_por_servicio_cuenta_cada_dominio_una_vez():
    filas = [senal(D1, "09", 2, evidencia={"servicio_estatal:predial": 2, "marca_token:x": 3}),
             senal(D1, "09", 2, marca="sat", evidencia={"servicio_estatal:predial": 2}),
             senal(D2, evidencia={"servicio_estatal:tenencia": 2}),
             senal(D3, evidencia={"servicio_estatal:placas": 2}), senal(D3, marca="sat",
                                                                       evidencia={"servicio_estatal:agua": 2}),
             senal(D4, nivel="mencion", evidencia={"servicio_estatal:predial": 2})]
    m = mapa(filas, [], {})
    assert m.por_servicio["predial"] == 1 and m.por_servicio["tenencia"] == 1
    assert m.por_servicio["agua"] + m.por_servicio["placas"] == 1  # un servicio por dominio
    assert sum(m.por_servicio.values()) == 3


def gob(registrado, fqdn, tbs=b"\x07" * 32):
    return CertGobMx(registrado, fqdn, tbs, (fqdn,), CUANDO, CUANDO + timedelta(days=90), "CN=CA Prueba",
                     "CA Prueba", "DV", "log-a", 1, CUANDO)


def test_gobmx_estatal_por_cve_ent_de_las_dependencias_estatales():
    deps = {"zqestado.gob.mx": Dependencia("zqestado.gob.mx", "EST-07-ZQE", "ZQE", "Estado Ficticio", "estatal",
                                           "revisado", "07"),
            "zqsecretaria.gob.mx": Dependencia("zqsecretaria.gob.mx", "00001", "ZQS", "Secretaría Ficticia", "APF",
                                               "revisado")}
    certs = [gob("zqestado.gob.mx", "a.zqestado.gob.mx"), gob("zqestado.gob.mx", "a.zqestado.gob.mx", b"\x08" * 32),
             gob("zqestado.gob.mx", "*.b.zqestado.gob.mx"), gob("zqsecretaria.gob.mx", "c.zqsecretaria.gob.mx"),
             gob("zqotro.gob.mx", "d.zqotro.gob.mx")]
    m = mapa([], certs, deps)
    assert m.gobmx_estatal["07"] == 2
    assert sum(m.gobmx_estatal.values()) == 2
    assert set(m.gobmx_estatal) == {f"{i:02d}" for i in range(1, 33)}
