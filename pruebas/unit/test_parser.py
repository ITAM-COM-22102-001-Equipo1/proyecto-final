import dataclasses
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
from cryptography import x509

from ingesta.modelo import RawEntry
from ingesta.parser import parse_rfc6962, parse_tile, to_event

FIXTURES = Path(__file__).parent.parent / "fixtures"
FIXTURE_TILE = (FIXTURES / "parcelyard2027h1_tile_3214213.bin").read_bytes()
FIXTURE_RFC = FIXTURES / "elephant2027h1_entries.json"
NOW = datetime(2026, 11, 16, 12, 0, tzinfo=timezone.utc)


def test_tile_real_tiene_256_entradas_con_indices_correctos():
    raws = parse_tile(FIXTURE_TILE, tile_index=3214213)
    assert len(raws) == 256
    assert all(r.idx == 3214213 * 256 + i for i, r in enumerate(raws))


def test_tile_real_mezcla_precert_y_x509():
    raws = parse_tile(FIXTURE_TILE, 3214213)
    assert sum(r.entry_type == "x509" for r in raws) == 158
    assert sum(r.entry_type == "precert" for r in raws) == 98
    assert all((r.tbs is None) == (r.entry_type == "x509") for r in raws)


def test_event_tiene_17_atributos_y_hashes_hex():
    ev = to_event(parse_tile(FIXTURE_TILE, 3214213)[0], "parcelyard2027h1", NOW)
    assert len(dataclasses.fields(ev)) == 18  # 17 atributos + raw_b64
    assert re.fullmatch(r"[0-9a-f]{64}", ev.tbs_sha256)
    assert re.fullmatch(r"[0-9a-f]{64}", ev.spki_sha256)
    assert ev.parse_error is False and ev.raw_b64 is None


def test_rfc6962_real_parsea():
    data = json.load(open(FIXTURE_RFC))
    raws = [parse_rfc6962(e, data["start"] + i) for i, e in enumerate(data["entries"])]
    evs = [to_event(r, "elephant2027h1", NOW) for r in raws]
    assert all(not e.parse_error and e.sans for e in evs)


def test_tbs_de_x509_excluye_sct():  # el hash debe coincidir con el de su precert
    raw = next(r for r in parse_tile(FIXTURE_TILE, 3214213) if r.entry_type == "x509")
    cert = x509.load_der_x509_certificate(raw.der)
    ev = to_event(raw, "parcelyard2027h1", NOW)
    assert ev.tbs_sha256 == hashlib.sha256(cert.tbs_precertificate_bytes).hexdigest()


def test_der_corrupto_da_parse_error():
    raw = RawEntry(idx=7, timestamp_ms=1_700_000_000_000, entry_type="x509", der=b"\x30\x03basura", tbs=None)
    ev = to_event(raw, "x", NOW)
    assert ev.parse_error is True and ev.raw_b64 and ev.sans == () and ev.tbs_sha256 is None


def test_tile_truncado_lanza_y_no_se_vuelve_parse_error():
    with pytest.raises(ValueError):
        parse_tile(FIXTURE_TILE[:-10], 3214213)


def test_leaf_index_que_no_coincide_lanza():
    with pytest.raises(ValueError):
        parse_tile(FIXTURE_TILE, 3214212)
