from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass(frozen=True)
class RawEntry:
    """Una entrada del log tal como viene, antes de parsear el certificado.

    Para un precert, `der` es el pre_certificate completo (con poison) y `tbs` es el TBS de la hoja.
    Para un x509, `der` es el certificado final y `tbs` es None.
    """

    idx: int
    timestamp_ms: int
    entry_type: Literal["x509", "precert"]
    der: bytes
    tbs: bytes | None


@dataclass(frozen=True)
class Event:
    """Los 17 atributos de un evento del stream, más `raw_b64` cuando el parseo falla."""

    log_id: str
    idx: int
    log_timestamp: datetime
    entry_type: str
    tbs_sha256: str | None
    spki_sha256: str | None
    serial: str | None
    issuer_dn: str | None
    issuer_cn: str | None
    not_before: datetime | None
    not_after: datetime | None
    subject_cn: str | None
    sans: tuple[str, ...]
    key_type: str | None
    validation_type: str
    parse_error: bool
    ingest_ts: datetime
    raw_b64: str | None
