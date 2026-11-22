"""Sesiones contra la Cassandra de desarrollo. Se corren con:

    uv run --env-file .env pytest -m integration pruebas/integracion
"""

import os

import pytest

from ingesta.conexion import conectar


def secreto(nombre: str) -> str:
    valor = os.environ.get(nombre)
    if not valor:
        pytest.fail(f"Falta {nombre}: corre los tests con `uv run --env-file .env pytest -m integration`")
    return valor


def _sesion(usuario: str, variable: str):
    sesion = conectar(usuario, secreto(variable))
    yield sesion
    sesion.cluster.shutdown()


@pytest.fixture(scope="session")
def sesion_admin():
    yield from _sesion("admin_huella", "CASS_ADMIN_PASS")


@pytest.fixture(scope="session")
def sesion_ingestor():
    yield from _sesion("ingestor", "CASS_INGESTOR_PASS")


@pytest.fixture(scope="session")
def sesion_analista():
    yield from _sesion("analista", "CASS_ANALISTA_PASS")


# --- Tarea 4: store y datos de prueba aislados ---------------------------------------------------

import uuid  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402
from pathlib import Path  # noqa: E402

from ingesta.modelo import Event  # noqa: E402
from ingesta.parser import parse_tile, to_event  # noqa: E402
from ingesta.store import BUCKET, Store  # noqa: E402

FIXTURE_TILE = Path(__file__).parents[1] / "fixtures" / "parcelyard2027h1_tile_3214213.bin"
AHORA = datetime(2026, 11, 16, 12, 0, tzinfo=timezone.utc)


def eventos_del_fixture(log_id: str) -> list[Event]:
    return [to_event(r, log_id, AHORA) for r in parse_tile(FIXTURE_TILE.read_bytes(), 3214213)]


def evento(log_id: str, idx: int, sans=("a.example.com",), *, tbs: str | None = None, entry_type: str = "x509",
           parse_error: bool = False) -> Event:
    """Evento sintético con dominios reservados (example.com) y un tbs_sha256 único por defecto."""
    nb = AHORA - timedelta(hours=1)
    return Event(
        log_id=log_id, idx=idx, log_timestamp=AHORA, entry_type=entry_type,
        tbs_sha256=None if parse_error else (tbs or uuid.uuid4().hex * 2),
        spki_sha256=None if parse_error else uuid.uuid4().hex * 2,
        serial=None if parse_error else "0a1b", issuer_dn=None if parse_error else "CN=Prueba,O=Ejemplo",
        issuer_cn=None if parse_error else "Prueba", not_before=None if parse_error else nb,
        not_after=None if parse_error else nb + timedelta(days=90), subject_cn=None,
        sans=() if parse_error else tuple(sans), key_type=None if parse_error else "ec",
        validation_type="desconocido" if parse_error else "DV", parse_error=parse_error, ingest_ts=AHORA,
        raw_b64="MAMBAQE=" if parse_error else None,
    )


@pytest.fixture
def store(sesion_ingestor):
    return Store(sesion_ingestor)


@pytest.fixture
def log_prueba(sesion_ingestor):
    """Un log_id propio por test. Al terminar se borran sus particiones de entradas y su checkpoint."""
    log_id = f"test-{uuid.uuid4().hex[:8]}"
    yield log_id
    for bucket in (0, 1, 3214213 * 256 // BUCKET):
        sesion_ingestor.execute("DELETE FROM ct.entradas WHERE log_id = %s AND bucket = %s", (log_id, bucket))
    sesion_ingestor.execute("DELETE FROM ct.checkpoints WHERE log_id = %s", (log_id,))
    sesion_ingestor.execute("DELETE FROM ct.conteos_bucket WHERE log_id = %s", (log_id,))


def insertar_idx(sesion, log_id: str, indices, *, issuer_dn: str = "CN=R11,O=Let's Encrypt,C=US",
                 entry_type: str = "x509", parse_error: bool = False) -> None:
    """Filas mínimas en entradas para probar el verificador sin pasar por el parser."""
    sentencia = sesion.prepare("INSERT INTO ct.entradas (log_id, bucket, idx, log_timestamp, entry_type, issuer_dn, "
                               "parse_error) VALUES (?, ?, ?, ?, ?, ?, ?)")
    for idx in indices:
        sesion.execute(sentencia, (log_id, idx // BUCKET, idx, AHORA + timedelta(seconds=idx % 1000), entry_type,
                                   issuer_dn, parse_error))
