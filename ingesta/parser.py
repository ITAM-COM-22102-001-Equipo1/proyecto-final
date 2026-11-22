"""Bytes de Certificate Transparency → RawEntry → Event.

Formatos:
- Tile (static-ct-api): TileLeaf = TimestampedEntry + [pre_certificate si es precert] + fingerprints de la cadena.
- RFC 6962: leaf_input = MerkleTreeLeaf (versión, leaf_type, TimestampedEntry); el pre_certificate viene en extra_data.

La estructura del log se lee de forma estricta: un tile truncado o con bytes de sobra lanza ValueError
(no es un certificado roto, es una lectura mala, y no debe avanzar el checkpoint). Lo que sí se tolera es un
certificado imposible de parsear: se convierte en un Event con parse_error=True.
"""

import base64
import hashlib
from datetime import datetime, timezone

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from cryptography.x509.oid import ExtensionOID, NameOID

from ingesta.modelo import Event, RawEntry

ENTRADAS_POR_TILE = 256
_TIPOS = {0: "x509", 1: "precert"}
_EXT_LEAF_INDEX = 0

_POLITICAS = {
    "2.23.140.1.2.1": "DV",
    "2.23.140.1.2.2": "OV",
    "2.23.140.1.2.3": "OV",
    "2.23.140.1.1": "EV",
}


class _Lector:
    """Cursor sobre bytes que falla si se pide más de lo que hay."""

    def __init__(self, datos: bytes, pos: int = 0):
        self.datos = datos
        self.pos = pos

    def tomar(self, n: int) -> bytes:
        if self.pos + n > len(self.datos):
            raise ValueError(f"datos truncados: se pedían {n} bytes en la posición {self.pos}")
        trozo = self.datos[self.pos : self.pos + n]
        self.pos += n
        return trozo

    def uint(self, n: int) -> int:
        return int.from_bytes(self.tomar(n), "big")

    def vector(self, bytes_de_largo: int) -> bytes:
        return self.tomar(self.uint(bytes_de_largo))

    def agotado(self) -> bool:
        return self.pos == len(self.datos)


def _timestamped_entry(lector: _Lector) -> tuple[int, str, bytes, bytes | None, bytes]:
    """Lee un TimestampedEntry. Devuelve (timestamp_ms, tipo, cuerpo, tbs, extensiones)."""
    timestamp_ms = lector.uint(8)
    codigo = lector.uint(2)
    if codigo not in _TIPOS:
        raise ValueError(f"entry_type desconocido: {codigo}")
    tipo = _TIPOS[codigo]
    if tipo == "x509":
        cuerpo, tbs = lector.vector(3), None
    else:
        lector.tomar(32)  # issuer_key_hash
        cuerpo, tbs = b"", lector.vector(3)
    extensiones = lector.vector(2)
    return timestamp_ms, tipo, cuerpo, tbs, extensiones


def _leaf_index(extensiones: bytes) -> int | None:
    lector = _Lector(extensiones)
    while not lector.agotado():
        tipo = lector.uint(1)
        valor = lector.vector(2)
        if tipo == _EXT_LEAF_INDEX:
            return int.from_bytes(valor, "big")
    return None


def parse_tile(data: bytes, tile_index: int) -> list[RawEntry]:
    lector = _Lector(data)
    raws = []
    while not lector.agotado():
        idx = tile_index * ENTRADAS_POR_TILE + len(raws)
        timestamp_ms, tipo, cuerpo, tbs, extensiones = _timestamped_entry(lector)
        der = cuerpo if tipo == "x509" else lector.vector(3)  # pre_certificate va después de las extensiones
        lector.vector(2)  # fingerprints de la cadena
        leaf_index = _leaf_index(extensiones)
        if leaf_index is not None and leaf_index != idx:
            raise ValueError(f"leaf_index {leaf_index} no coincide con la posición {idx}")
        raws.append(RawEntry(idx=idx, timestamp_ms=timestamp_ms, entry_type=tipo, der=der, tbs=tbs))
    if len(raws) > ENTRADAS_POR_TILE:
        raise ValueError(f"el tile trae {len(raws)} entradas")
    return raws


def parse_rfc6962(entry: dict, idx: int) -> RawEntry:
    lector = _Lector(base64.b64decode(entry["leaf_input"]))
    lector.tomar(2)  # versión y leaf_type
    timestamp_ms, tipo, cuerpo, tbs, _ = _timestamped_entry(lector)
    if tipo == "x509":
        der = cuerpo
    else:
        der = _Lector(base64.b64decode(entry["extra_data"])).vector(3)
    return RawEntry(idx=idx, timestamp_ms=timestamp_ms, entry_type=tipo, der=der, tbs=tbs)


def _cn(nombre: x509.Name) -> str | None:
    atributos = nombre.get_attributes_for_oid(NameOID.COMMON_NAME)
    return str(atributos[0].value) if atributos else None


def _tipo_de_llave(llave) -> str:
    if isinstance(llave, rsa.RSAPublicKey):
        return "rsa"
    if isinstance(llave, ec.EllipticCurvePublicKey):
        return "ec"
    if isinstance(llave, ed25519.Ed25519PublicKey):
        return "ed25519"
    return "otro"


def _validacion(cert: x509.Certificate) -> str:
    try:
        politicas = cert.extensions.get_extension_for_oid(ExtensionOID.CERTIFICATE_POLICIES).value
    except x509.ExtensionNotFound:
        return "desconocido"
    for politica in politicas:
        tipo = _POLITICAS.get(politica.policy_identifier.dotted_string)
        if tipo:
            return tipo
    return "desconocido"


def _sans(cert: x509.Certificate) -> tuple[str, ...]:
    try:
        ext = cert.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value
    except x509.ExtensionNotFound:
        return ()
    return tuple(ext.get_values_for_type(x509.DNSName))


def _tbs_sha256(raw: RawEntry, cert: x509.Certificate) -> str:
    if raw.tbs is not None:
        tbs = raw.tbs
    else:
        try:
            tbs = cert.tbs_precertificate_bytes  # quita la lista de SCT para que coincida con su precert
        except ValueError:
            tbs = cert.tbs_certificate_bytes
    return hashlib.sha256(tbs).hexdigest()


def to_event(raw: RawEntry, log_id: str, ingest_ts: datetime) -> Event:
    log_timestamp = datetime.fromtimestamp(raw.timestamp_ms / 1000, tz=timezone.utc)
    try:
        cert = x509.load_der_x509_certificate(raw.der)
        llave = cert.public_key()
        spki = llave.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
        return Event(
            log_id=log_id,
            idx=raw.idx,
            log_timestamp=log_timestamp,
            entry_type=raw.entry_type,
            tbs_sha256=_tbs_sha256(raw, cert),
            spki_sha256=hashlib.sha256(spki).hexdigest(),
            serial=format(cert.serial_number, "x"),
            issuer_dn=cert.issuer.rfc4514_string(),
            issuer_cn=_cn(cert.issuer),
            not_before=cert.not_valid_before_utc,
            not_after=cert.not_valid_after_utc,
            subject_cn=_cn(cert.subject),
            sans=_sans(cert),
            key_type=_tipo_de_llave(llave),
            validation_type=_validacion(cert),
            parse_error=False,
            ingest_ts=ingest_ts,
            raw_b64=None,
        )
    except Exception:
        return Event(
            log_id=log_id,
            idx=raw.idx,
            log_timestamp=log_timestamp,
            entry_type=raw.entry_type,
            tbs_sha256=None,
            spki_sha256=None,
            serial=None,
            issuer_dn=None,
            issuer_cn=None,
            not_before=None,
            not_after=None,
            subject_cn=None,
            sans=(),
            key_type=None,
            validation_type="desconocido",
            parse_error=True,
            ingest_ts=ingest_ts,
            raw_b64=base64.b64encode(raw.der).decode(),
        )
