"""Lector de `senales` y `gob_mx`, limpieza del stream y cobertura (Plan 3, Tarea 3). Sesión falsa, nombres inventados.

Las fechas van sin zona, como las devuelve el driver de Cassandra.
"""

from collections import Counter, namedtuple
from datetime import datetime, timedelta, timezone

from procesamiento.senales import (CertGobMx, Cobertura, SenalCompleta, cobertura, leer_gob_mx,
                                   leer_senales_completas, limpiar, separar)

# Valores ficticios (pruebas/ficticios.py llega con la Tarea 1).
D1, D2, D3 = "zq1banco.com", "zq2banco.com", "zq3pago.com"
AHORA = datetime(2026, 12, 10, 12)  # sin zona, como el driver
UTC = timezone.utc

FilaSenal = namedtuple("FilaSenal", "marca detectado_en dominio tbs_sha256 spki_sha256 score evidencia "
                                    "detector_version sans issuer_cn validation_type not_before not_after log_id idx "
                                    "estado nivel_atribucion nivel")
FilaConteo = namedtuple("FilaConteo", "log_id bucket esperados faltantes parse_errors ts_min por_emisor_tipo")
FilaGobMx = namedtuple("FilaGobMx", "dominio_registrado fqdn tbs_sha256 sans not_before not_after issuer_dn issuer_cn "
                                    "validation_type log_id idx log_timestamp")


class SesionFalsa:
    def __init__(self, senales=(), conteos=(), gob_mx=()):
        self.senales, self.conteos, self.gob_mx, self.consultas = list(senales), list(conteos), list(gob_mx), []

    def execute(self, consulta, parametros=()):
        texto = getattr(consulta, "query_string", consulta)
        self.consultas.append((consulta, parametros))
        if "ct.senales" in texto:
            return [f for f in self.senales if f.marca == parametros[0]]
        if "ct.conteos_bucket" in texto:
            return [f for f in self.conteos if f.log_id == parametros[0]]
        if "ct.gob_mx" in texto:
            return self.gob_mx
        raise AssertionError(texto)


def fila(dominio=D1, marca="bbva", nivel="senal", tbs=b"\x01" * 32, sans=(D1,), **cambios):
    base = dict(marca=marca, detectado_en=AHORA, dominio=dominio, tbs_sha256=tbs, spki_sha256=b"\x02" * 32, score=5,
                evidencia={"marca_token:zq": 3}, detector_version="0.2.0+abcd1234", sans=list(sans),
                issuer_cn="CA Prueba", validation_type="DV", not_before=AHORA, not_after=AHORA + timedelta(days=90),
                log_id="log-a", idx=7, estado=None, nivel_atribucion=0, nivel=nivel)
    base.update(cambios)
    return FilaSenal(**base)


def senal(**cambios):
    """Una SenalCompleta ya leída (fechas con zona)."""
    [s] = leer_senales_completas(SesionFalsa([fila(**cambios)]), [cambios.get("marca", "bbva")])
    return s


FILAS_CON_NIVEL_NULO_Y_MENCION = [fila(D1, nivel=None), fila(D2, nivel="senal", tbs=b"\x03" * 32),
                                  fila(D3, nivel="mencion", tbs=b"\x04" * 32)]


def test_nivel_nulo_es_senal_y_mencion_se_separa():
    s, m = separar(leer_senales_completas(SesionFalsa(FILAS_CON_NIVEL_NULO_Y_MENCION), ["bbva"]))
    assert [x.nivel for x in s] == ["senal", "senal"] and [x.nivel for x in m] == ["mencion"]


def test_lector_trae_sans_llave_y_estado():
    f = fila(sans=["*.ZQ1Banco.com", "www.zq1banco.com."], estado="jalisco", nivel_atribucion=2,
             spki_sha256=b"\x09" * 32)
    [s] = leer_senales_completas(SesionFalsa([f]), ["bbva"])
    assert isinstance(s, SenalCompleta)
    assert s.sans == (D1, "www." + D1)
    assert (s.spki_sha256, s.tbs_sha256, s.estado, s.nivel_atribucion) == (b"\x09" * 32, b"\x01" * 32, "jalisco", 2)
    assert s.evidencia == {"marca_token:zq": 3} and s.detector_version == "0.2.0+abcd1234"
    assert (s.detectado_en.tzinfo, s.not_before.tzinfo, s.not_after.tzinfo) == (UTC, UTC, UTC)
    assert (s.issuer_cn, s.validation_type, s.log_id, s.idx, s.score) == ("CA Prueba", "DV", "log-a", 7, 5)


def test_lector_una_consulta_por_marca_con_ventana():
    sesion = SesionFalsa([fila(marca="bbva"), fila(D2, marca="banorte", tbs=b"\x03" * 32)])
    desde, hasta = datetime(2026, 12, 9, tzinfo=UTC), datetime(2026, 12, 11, tzinfo=UTC)
    filas = leer_senales_completas(sesion, ["bbva", "banorte"], desde, hasta)
    assert [f.marca for f in filas] == ["bbva", "banorte"]
    assert [p for _, p in sesion.consultas] == [("bbva", desde, hasta), ("banorte", desde, hasta)]
    for consulta, _ in sesion.consultas:
        assert "WHERE marca = %s" in consulta and "ALLOW FILTERING" not in consulta.upper()


def test_limpiar_cuenta_duplicados_y_san_invalidos():
    filas = [senal(marca="bbva", sans=(D1,)), senal(marca="banorte", sans=(D1,)),
             senal(dominio=D3, tbs=b"\x05" * 32, sans=(D3, "*."), nivel=None)]
    limpias, l = limpiar(filas)
    assert l.duplicados_tbs == 1 and l.san_descartados == 1
    assert [(x.marca, x.sans) for x in limpias] == [("bbva", (D1,)), ("bbva", (D3,))]
    assert (l.filas, l.por_nivel, l.por_version) == (3, Counter({"senal": 3}), Counter({"0.2.0+abcd1234": 3}))
    assert (l.fechas_invalidas, l.certs_plataforma, l.certs_multiinquilino) == (0, 0, 0)


def test_limpiar_descarta_fechas_invalidas_y_prefiere_la_senal():
    al_reves = senal(tbs=b"\x06" * 32, not_after=AHORA - timedelta(days=1))
    mencion, misma_como_senal = senal(dominio=D2, nivel="mencion"), senal(dominio=D1, nivel="senal")
    limpias, l = limpiar([al_reves, mencion, misma_como_senal])
    assert l.fechas_invalidas == 1 and l.duplicados_tbs == 1
    assert [(x.dominio, x.nivel) for x in limpias] == [(D1, "senal")]
    assert l.por_nivel == Counter({"senal": 2, "mencion": 1})


def test_cobertura_suma_faltantes_y_parse_errors():
    dentro, antes = datetime(2026, 12, 10, 1), datetime(2026, 12, 8, 23)
    conteos = [
        FilaConteo("log-a", 1, 65536, 0, 2, dentro, {"CA Uno|precert": 10, "CA Uno|x509": 4}),
        FilaConteo("log-a", 2, 65536, 3, 1, dentro, {"CA Uno|precert": 5, "CA|Dos|precert": 1}),
        FilaConteo("log-a", 3, 65536, 9, 9, antes, {"CA Uno|precert": 99}),  # fuera de la ventana
        FilaConteo("log-b", 1, 65536, 1, 0, dentro, None),
        FilaConteo("log-b", 2, 65536, 1, 0, None, None),  # sin ts_min: no se puede ubicar
    ]
    sesion = SesionFalsa(conteos=conteos)
    cob = cobertura(sesion, ["log-a", "log-b"], datetime(2026, 12, 9, tzinfo=UTC), datetime(2026, 12, 11, tzinfo=UTC))
    assert cob == Cobertura(3, 3 * 65536, 4, 3, Counter({("log-a", "CA Uno", "precert"): 15,
                                                          ("log-a", "CA Uno", "x509"): 4,
                                                          ("log-a", "CA|Dos", "precert"): 1}))
    assert [p for _, p in sesion.consultas] == [("log-a",), ("log-b",)]
    assert all("WHERE log_id = %s" in c and "ALLOW FILTERING" not in c.upper() for c, _ in sesion.consultas)


def test_cobertura_usa_el_inicio_revisado_del_bucket():
    # Un bucket que tardó más de 24 h en llenarse: `entradas` ya caducó, así que su ts_min (la entrada más vieja que
    # queda) cae en la ventana aunque el bucket empezó antes. El inicio revisado lo saca, igual que a cualquier otro
    # que empieza antes de `desde`.
    queda = datetime(2026, 12, 14, 1)
    conteos = [
        FilaConteo("log-a", 0, 65536, 35_239, 2, queda, {"CA Uno|precert": 9}),
        FilaConteo("log-a", 1, 65536, 7, 1, queda, {"CA Uno|precert": 5}),  # faltantes de verdad: se siguen viendo
        FilaConteo("log-b", 0, 65536, 3, 0, queda, {"CA Uno|precert": 4}),  # mismo bucket, otro log
    ]
    ventana = datetime(2026, 12, 10, tzinfo=UTC), datetime(2026, 12, 15, tzinfo=UTC)
    inicios = {("log-a", 0): datetime(2026, 12, 9, tzinfo=UTC)}
    cob = cobertura(SesionFalsa(conteos=conteos), ["log-a", "log-b"], *ventana, inicios=inicios)
    assert (cob.buckets, cob.esperados, cob.faltantes, cob.parse_errors) == (2, 2 * 65536, 10, 1)
    assert cob.por_emisor_log == Counter({("log-a", "CA Uno", "precert"): 5, ("log-b", "CA Uno", "precert"): 4})
    # sin inicios, cuenta como antes
    assert cobertura(SesionFalsa(conteos=conteos), ["log-a", "log-b"], *ventana).faltantes == 35_249


def test_cobertura_un_inicio_revisado_dentro_de_la_ventana_no_esconde_faltantes():
    conteos = [FilaConteo("log-a", 0, 65536, 12, 0, datetime(2026, 12, 12), {"CA Uno|precert": 1})]
    cob = cobertura(SesionFalsa(conteos=conteos), ["log-a"], datetime(2026, 12, 10, tzinfo=UTC),
                    datetime(2026, 12, 15, tzinfo=UTC), inicios={("log-a", 0): datetime(2026, 12, 11, tzinfo=UTC)})
    assert (cob.buckets, cob.faltantes) == (1, 12)


def test_leer_gob_mx_lectura_completa_filtra_por_not_before():
    nuevo, viejo = datetime(2026, 12, 1), datetime(2026, 11, 1)
    filas = [FilaGobMx("zq1.gob.mx", "www.zq1.gob.mx", b"\x07" * 32, ["www.zq1.gob.mx", "*.ZQ1.gob.mx"], nuevo,
                       nuevo + timedelta(days=90), "CN=CA Prueba,O=Prueba", "CA Prueba", "DV", "log-a", 3, nuevo),
             FilaGobMx("zq2.gob.mx", "zq2.gob.mx", b"\x08" * 32, ["zq2.gob.mx"], viejo, viejo + timedelta(days=90),
                       "CN=CA Prueba", "CA Prueba", "DV", "log-b", 4, viejo)]
    sesion = SesionFalsa(gob_mx=filas)
    [c] = leer_gob_mx(sesion, datetime(2026, 11, 21, tzinfo=UTC))
    assert c == CertGobMx("zq1.gob.mx", "www.zq1.gob.mx", b"\x07" * 32, ("www.zq1.gob.mx", "zq1.gob.mx"),
                          nuevo.replace(tzinfo=UTC), (nuevo + timedelta(days=90)).replace(tzinfo=UTC),
                          "CN=CA Prueba,O=Prueba", "CA Prueba", "DV", "log-a", 3, nuevo.replace(tzinfo=UTC))
    assert len(leer_gob_mx(sesion)) == 2
    consulta, _ = sesion.consultas[0]
    assert consulta.fetch_size == 1000 and "ALLOW FILTERING" not in consulta.query_string.upper()
