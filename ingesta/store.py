"""Escritura de eventos en Cassandra y checkpoints de cada worker.

Reglas (spec, sección 5.2, y decisiones D8 a D11):
- `entradas`: un lote UNLOGGED por partición (log_id, bucket). Es una sola mutación sin batchlog, y un
  lote nunca mezcla particiones (Cassandra rechaza los de varias particiones que pasan de 50 KiB).
- `por_dominio`: una fila por certificado y dominio registrado; el precert, el final y sus copias en los
  dos logs caen en la misma fila. Nunca una clave vacía o nula.
- `gob_mx`: una fila por SAN bajo gob.mx, permanente.
- Los eventos con parse_error solo van a `entradas`. Los valores vacíos van como UNSET, sin lápidas.
- write_block espera la confirmación de todas las escrituras y lanza ante la primera falla: el
  checkpoint solo avanza cuando el bloque completo quedó escrito.
"""

from collections import defaultdict
from datetime import datetime, timezone

from cassandra import ConsistencyLevel
from cassandra.concurrent import execute_concurrent
from cassandra.query import UNSET_VALUE, BatchStatement, BatchType

from ingesta.dominios import dominio_registrado, normalizar_san
from ingesta.modelo import Event

BUCKET = 65536  # índices por partición de `entradas`; múltiplo de 256, así que un bloque cabe en una


def lotes_por_particion(events: list[Event]) -> dict[tuple[str, int], list[Event]]:
    lotes: dict[tuple[str, int], list[Event]] = defaultdict(list)
    for ev in events:
        lotes[(ev.log_id, ev.idx // BUCKET)].append(ev)
    return dict(lotes)


def serial_a_bytes(serial: str | None) -> bytes | None:
    """El serial en hex (puede tener un número impar de dígitos o signo) como los bytes de un INTEGER de DER."""
    if serial is None:
        return None
    n = int(serial, 16)
    return n.to_bytes(n.bit_length() // 8 + 1, "big", signed=True)


def _hex(valor: str | None) -> bytes | None:
    return bytes.fromhex(valor) if valor is not None else None


def _o_unset(valor):
    return UNSET_VALUE if valor is None or valor == () else valor


def _dominios(ev: Event) -> tuple[dict[str, list[str]], int]:
    """Dominio registrado → FQDNs normalizados del certificado, y cuántos SANs no tienen dominio registrado."""
    por_dominio: dict[str, list[str]] = {}
    sin_dominio = 0
    for san in ev.sans:
        fqdn = normalizar_san(san)
        if fqdn is None:
            continue
        dominio = dominio_registrado(fqdn)
        if dominio is None:
            sin_dominio += 1
            continue
        fqdns = por_dominio.setdefault(dominio, [])
        if fqdn not in fqdns:
            fqdns.append(fqdn)
    return por_dominio, sin_dominio


def _sans_gob_mx(ev: Event) -> list[tuple[str, str]]:
    """(dominio_registrado, fqdn con su '*.' si lo trae) de cada SAN bajo gob.mx; el ápice va en 'gob.mx'."""
    filas = []
    for san in ev.sans:
        fqdn = normalizar_san(san)
        if fqdn is None or not (fqdn == "gob.mx" or fqdn.endswith(".gob.mx")):
            continue
        comodin = "*." if san.strip().startswith("*.") else ""
        filas.append((dominio_registrado(fqdn) or "gob.mx", comodin + fqdn))
    return list(dict.fromkeys(filas))


class Store:
    def __init__(self, session, concurrencia: int = 64):
        self.session = session
        self.concurrencia = concurrencia
        self._entrada = session.prepare(
            "INSERT INTO ct.entradas (log_id, bucket, idx, log_timestamp, entry_type, tbs_sha256, spki_sha256, "
            "serial, issuer_dn, issuer_cn, not_before, not_after, subject_cn, sans, key_type, validation_type, "
            "parse_error, ingest_ts, raw_b64) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
        self._por_dominio = session.prepare(
            "INSERT INTO ct.por_dominio (dominio_registrado, not_before, tbs_sha256, fqdns, log_id, idx, "
            "log_timestamp) VALUES (?, ?, ?, ?, ?, ?, ?)")
        self._gob_mx = session.prepare(
            "INSERT INTO ct.gob_mx (dominio_registrado, fqdn, tbs_sha256, sans, not_before, not_after, issuer_dn, "
            "issuer_cn, validation_type, spki_sha256, log_id, idx, log_timestamp) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
        self._leer_checkpoint = session.prepare("SELECT next_index, tree_size FROM ct.checkpoints WHERE log_id = ?")
        self._guardar_checkpoint = session.prepare(
            "INSERT INTO ct.checkpoints (log_id, next_index, tree_size, actualizado) VALUES (?, ?, ?, ?)")
        self._crear_checkpoint = session.prepare(
            "INSERT INTO ct.checkpoints (log_id, next_index, tree_size, actualizado, inicio) "
            "VALUES (?, ?, ?, ?, ?) IF NOT EXISTS")
        self._crear_checkpoint.serial_consistency_level = ConsistencyLevel.LOCAL_SERIAL

    def _valores_entrada(self, ev: Event) -> tuple:
        valores = (ev.log_id, ev.idx // BUCKET, ev.idx, ev.log_timestamp, ev.entry_type, _hex(ev.tbs_sha256),
                   _hex(ev.spki_sha256), serial_a_bytes(ev.serial), ev.issuer_dn, ev.issuer_cn, ev.not_before,
                   ev.not_after, ev.subject_cn, list(ev.sans), ev.key_type, ev.validation_type, ev.parse_error,
                   ev.ingest_ts, ev.raw_b64)
        return tuple(_o_unset(v) for v in valores)

    def write_block(self, events: list[Event]) -> dict[str, int]:
        conteos = {"entradas": 0, "por_dominio": 0, "gob_mx": 0, "sin_dominio_registrado": 0}
        sentencias = []
        for evs in lotes_por_particion(events).values():
            lote = BatchStatement(batch_type=BatchType.UNLOGGED)
            for ev in evs:
                lote.add(self._entrada, self._valores_entrada(ev))
            sentencias.append((lote, None))
            conteos["entradas"] += len(evs)
        for ev in events:
            if ev.parse_error or ev.not_before is None or ev.tbs_sha256 is None:
                continue
            tbs = bytes.fromhex(ev.tbs_sha256)
            try:
                dominios, sin_dominio = _dominios(ev)
            except ValueError:
                dominios, sin_dominio = {}, 0  # solo se pierden sus filas de por_dominio; el evento ya va a entradas
            conteos["sin_dominio_registrado"] += sin_dominio
            for dominio, fqdns in dominios.items():
                sentencias.append((self._por_dominio, (dominio, ev.not_before, tbs, fqdns, ev.log_id, ev.idx,
                                                       ev.log_timestamp)))
                conteos["por_dominio"] += 1
            for dominio, fqdn in _sans_gob_mx(ev):
                valores = (dominio, fqdn, tbs, list(ev.sans), ev.not_before, ev.not_after, ev.issuer_dn,
                           ev.issuer_cn, ev.validation_type, _hex(ev.spki_sha256), ev.log_id, ev.idx, ev.log_timestamp)
                sentencias.append((self._gob_mx, tuple(_o_unset(v) for v in valores)))
                conteos["gob_mx"] += 1
        execute_concurrent(self.session, sentencias, concurrency=self.concurrencia, raise_on_first_error=True)
        return conteos

    def get_checkpoint(self, log_id: str) -> tuple[int, int] | None:
        fila = self.session.execute(self._leer_checkpoint, (log_id,)).one()
        return None if fila is None else (fila.next_index, fila.tree_size)

    def crear_checkpoint(self, log_id: str, next_index: int, tree_size: int) -> bool:
        """Crea el checkpoint de un log con `inicio = next_index`. Nunca pisa uno existente (IF NOT EXISTS)."""
        resultado = self.session.execute(self._crear_checkpoint,
                                         (log_id, next_index, tree_size, datetime.now(timezone.utc), next_index))
        return resultado.was_applied

    def save_checkpoint(self, log_id: str, next_index: int, tree_size: int) -> None:
        self.session.execute(self._guardar_checkpoint, (log_id, next_index, tree_size, datetime.now(timezone.utc)))
