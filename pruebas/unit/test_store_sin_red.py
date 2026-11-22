"""Partes del store que no necesitan Cassandra."""

from datetime import datetime, timezone

from ingesta.modelo import Event
from ingesta.store import BUCKET, lotes_por_particion, serial_a_bytes

AHORA = datetime(2026, 11, 16, tzinfo=timezone.utc)


def _ev(log_id, idx):
    return Event(log_id, idx, AHORA, "x509", None, None, None, None, None, None, None, None, (), None,
                 "desconocido", True, AHORA, "")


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
