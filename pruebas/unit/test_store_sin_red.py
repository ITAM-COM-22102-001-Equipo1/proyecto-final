"""Partes del store que no necesitan Cassandra."""

from datetime import datetime, timedelta, timezone

import pytest
from cassandra.concurrent import ExecutionResult

import ingesta.store as modulo_store
from ingesta.modelo import Event
from ingesta.store import BUCKET, Store, lotes_por_particion, serial_a_bytes

AHORA = datetime(2026, 11, 16, tzinfo=timezone.utc)


def _ev(log_id, idx):
    return Event(log_id, idx, AHORA, "x509", None, None, None, None, None, None, None, None, (), None,
                 "desconocido", True, AHORA, "")


def _evento(idx, sans):
    """Evento parseado con dominios reservados (example.com)."""
    nb = AHORA - timedelta(hours=1)
    return Event("log-prueba", idx, AHORA, "x509", "ab" * 32, "cd" * 32, "0a", "CN=Prueba", "Prueba", nb,
                 nb + timedelta(days=90), None, tuple(sans), "ec", "DV", False, AHORA, None)


class Preparada:
    def __init__(self, cql):
        self.cql = cql


class SesionFalsa:
    def __init__(self):
        self.preparadas = []

    def prepare(self, cql):
        self.preparadas.append(cql)
        return Preparada(cql)


class LoteFalso:
    def __init__(self, batch_type=None):
        self.filas = []

    def add(self, sentencia, valores):
        self.filas.append((sentencia, valores))


@pytest.fixture
def enviadas(monkeypatch):
    """Lo que write_block manda a Cassandra, sin Cassandra: (cql, valores) por sentencia, con los lotes abiertos.
    Las lecturas vuelven sin filas."""
    registro = []

    def ejecutar(sesion, sentencias, concurrency, raise_on_first_error):
        for sentencia, valores in sentencias:
            if isinstance(sentencia, LoteFalso):
                registro.extend((p.cql, v) for p, v in sentencia.filas)
            else:
                registro.append((sentencia.cql, valores))
        return [ExecutionResult(True, []) for _ in sentencias]

    monkeypatch.setattr(modulo_store, "execute_concurrent", ejecutar)
    monkeypatch.setattr(modulo_store, "BatchStatement", LoteFalso)
    return registro


def _tablas(enviadas):
    return [cql.split()[2] for cql, _ in enviadas]


class DetectorQueFallaEn:
    """Lanza en `candidatos` para un índice; con los demás no encuentra nada."""

    version = "prueba"

    def __init__(self, idx):
        self.idx = idx

    def candidatos(self, ev):
        if ev.idx == self.idx:
            raise RuntimeError("regla rota")
        return []

    def finalizar(self, c, *, no_visto_24h, llave_repetida):
        raise AssertionError("sin candidatos no se finaliza nada")


def test_sin_detector_no_cambia_nada(enviadas):
    sesion = SesionFalsa()
    conteos = Store(sesion).write_block([_evento(5, ("a.example.com",))])
    assert set(conteos) == {"entradas", "por_dominio", "gob_mx", "sin_dominio_registrado"}
    assert not any("senal" in cql for cql in sesion.preparadas)
    assert sorted(_tablas(enviadas)) == ["ct.entradas", "ct.por_dominio"]


def test_error_del_detector_no_atasca_el_bloque(enviadas):
    evs = [_evento(7, ("a.example.com",)), _evento(8, ("b.example.com",))]
    conteos = Store(SesionFalsa(), detector=DetectorQueFallaEn(7)).write_block(evs)
    assert conteos["errores_detector"] == 1 and conteos["primer_idx_error_detector"] == 7
    assert conteos["detalle_error_detector"] == "RuntimeError: regla rota"
    assert (conteos["candidatos"], conteos["senales"]) == (0, 0)
    assert conteos["entradas"] == 2 and _tablas(enviadas).count("ct.entradas") == 2


def test_sin_errores_del_detector_no_hay_primer_idx(enviadas):
    conteos = Store(SesionFalsa(), detector=DetectorQueFallaEn(-1)).write_block([_evento(9, ("a.example.com",))])
    assert conteos["errores_detector"] == 0 and "primer_idx_error_detector" not in conteos


def test_lotes_por_particion_nunca_mezcla_buckets():
    evs = [_ev("a", i) for i in (BUCKET - 2, BUCKET - 1, BUCKET, BUCKET + 1)] + [_ev("b", 5)]
    lotes = lotes_por_particion(evs)
    assert {k: [e.idx for e in v] for k, v in lotes.items()} == {
        ("a", 0): [BUCKET - 2, BUCKET - 1], ("a", 1): [BUCKET, BUCKET + 1], ("b", 0): [5]}


def test_serial_a_bytes_acepta_hex_impar_y_negativo():
    assert serial_a_bytes("a") == b"\x0a"
    assert serial_a_bytes("80") == b"\x00\x80"  # como en DER: el bit alto no lo vuelve negativo
    assert serial_a_bytes("-5") == b"\xfb"
    assert serial_a_bytes(None) is None


class DetectorQueMenciona:
    """Un candidato por evento; `finalizar` lo deja en el nivel que se le pida."""

    version = "prueba"

    def __init__(self, nivel):
        self.nivel = nivel

    def candidatos(self, ev):
        from deteccion.detector import Candidato
        return [Candidato("marca-prueba", ev.sans[0], ev.sans[0], {"marca_token:x": 3}, None, 3)]

    def finalizar(self, c, *, no_visto_24h, llave_repetida):
        from deteccion.detector import Senal
        return Senal(c.marca, c.dominio, 3, dict(c.puntos), None, 3, self.version, self.nivel)


def _senales_escritas(enviadas):
    return [v for cql, v in enviadas if cql.split()[2] == "ct.senales"]


def test_mencion_se_escribe_con_su_nivel_y_sin_llave(enviadas):
    conteos = Store(SesionFalsa(), detector=DetectorQueMenciona("mencion")).write_block([_evento(7, ("a.example.com",))])
    assert (conteos["senales"], conteos["menciones"]) == (0, 1)
    [fila] = _senales_escritas(enviadas)
    assert fila[-1] == "mencion"
    assert "ct.llaves_senal" not in _tablas(enviadas)


def test_senal_se_escribe_con_su_nivel_y_su_llave(enviadas):
    conteos = Store(SesionFalsa(), detector=DetectorQueMenciona("senal")).write_block([_evento(7, ("a.example.com",))])
    assert (conteos["senales"], conteos["menciones"]) == (1, 0)
    assert _senales_escritas(enviadas)[0][-1] == "senal"
    assert _tablas(enviadas).count("ct.llaves_senal") == 1
