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
- Con detector (Plan 2): `senales` y `llaves_senal` se escriben en el mismo envío que el bloque. Un error del
  detector se cuenta en `errores_detector` y nunca detiene el bloque; un error de Cassandra sí, como siempre.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from cassandra import ConsistencyLevel
from cassandra.concurrent import execute_concurrent
from cassandra.query import UNSET_VALUE, BatchStatement, BatchType

from ingesta.dominios import dominio_registrado, normalizar_san
from ingesta.modelo import Event

if TYPE_CHECKING:
    from deteccion.detector import Candidato, Detector

BUCKET = 65536  # índices por partición de `entradas`; múltiplo de 256, así que un bloque cabe en una
FILAS_POR_LLAVE = 1000  # señales leídas por llave para llave_repetida; basta con encontrar una de otro certificado
_NO_ESCRITA = object()  # la fila de senales no existe (una fila de 0.1.0 existe con nivel None)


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
    def __init__(self, session, concurrencia: int = 64, detector: Detector | None = None):
        self.session = session
        self.concurrencia = concurrencia
        self.detector = detector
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
        if detector is not None:
            self._senal = session.prepare(
                "INSERT INTO ct.senales (marca, detectado_en, dominio, tbs_sha256, spki_sha256, score, evidencia, "
                "detector_version, sans, issuer_cn, validation_type, not_before, not_after, log_id, idx, estado, "
                "nivel_atribucion, nivel) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
            self._llave = session.prepare(
                "INSERT INTO ct.llaves_senal (spki_sha256, dominio, tbs_sha256, log_id, idx) VALUES (?, ?, ?, ?, ?)")
            self._senal_escrita = session.prepare(
                "SELECT nivel FROM ct.senales WHERE marca = ? AND detectado_en = ? AND dominio = ?")
            self._certificado_anterior = session.prepare(
                "SELECT not_before FROM ct.por_dominio WHERE dominio_registrado = ? AND not_before < ? LIMIT 1")
            self._senales_de_la_llave = session.prepare(
                "SELECT dominio, tbs_sha256, log_id, idx FROM ct.llaves_senal WHERE spki_sha256 = ? "
                f"LIMIT {FILAS_POR_LLAVE}")

    def _valores_entrada(self, ev: Event) -> tuple:
        valores = (ev.log_id, ev.idx // BUCKET, ev.idx, ev.log_timestamp, ev.entry_type, _hex(ev.tbs_sha256),
                   _hex(ev.spki_sha256), serial_a_bytes(ev.serial), ev.issuer_dn, ev.issuer_cn, ev.not_before,
                   ev.not_after, ev.subject_cn, list(ev.sans), ev.key_type, ev.validation_type, ev.parse_error,
                   ev.ingest_ts, ev.raw_b64)
        return tuple(_o_unset(v) for v in valores)

    def write_block(self, events: list[Event]) -> dict[str, int]:
        conteos = {"entradas": 0, "por_dominio": 0, "gob_mx": 0, "sin_dominio_registrado": 0}
        sentencias = []
        primer_not_before: dict[str, datetime] = {}  # dominio registrado → el certificado más antiguo del bloque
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
                if dominio not in primer_not_before or ev.not_before < primer_not_before[dominio]:
                    primer_not_before[dominio] = ev.not_before
            for dominio, fqdn in _sans_gob_mx(ev):
                valores = (dominio, fqdn, tbs, list(ev.sans), ev.not_before, ev.not_after, ev.issuer_dn,
                           ev.issuer_cn, ev.validation_type, _hex(ev.spki_sha256), ev.log_id, ev.idx, ev.log_timestamp)
                sentencias.append((self._gob_mx, tuple(_o_unset(v) for v in valores)))
                conteos["gob_mx"] += 1
        if self.detector is not None:
            conteos.update(self._senales(events, sentencias, primer_not_before))
        execute_concurrent(self.session, sentencias, concurrency=self.concurrencia, raise_on_first_error=True)
        return conteos

    def _senales(self, events: list[Event], sentencias: list,
                 primer_not_before: dict[str, datetime]) -> dict[str, int | str]:
        """Corre el detector sobre el bloque y agrega a `sentencias` las filas de senales y llaves_senal.

        El resultado es el mismo que si cada certificado llegara solo, en el orden del log, y repetir el bloque
        (el worker lo repite si algo falló a medias) no cambia nada:
        - Una señal ya escrita no se reescribe: la primera evaluación se queda. Otro avistamiento del mismo
          certificado (el final, la copia del otro log) solo la cuenta.
        - no_visto_24h: ningún otro certificado del dominio con not_before anterior, ni en por_dominio ni en el
          bloque. Solo aplica si el dominio de la señal es el registrable; en plataformas fuera de la PSL es falsa.
        - Una mención (nivel «mencion») se escribe en senales, pero su llave no va a llaves_senal: solo las señales
          cuentan para llave_repetida.
        - llave_repetida: la llave ya está en otra señal, de otro certificado y otro dominio, escrita antes en el
          log (las filas de llaves_senal de entradas posteriores del mismo log son de un intento anterior de este
          bloque y no cuentan) o antes en el mismo bloque.
        """
        conteos: dict[str, int | str] = {"candidatos": 0, "senales": 0, "menciones": 0, "errores_detector": 0}
        primer_error: tuple[int, str] | None = None

        def error(ev: Event, e: Exception) -> None:
            nonlocal primer_error
            conteos["errores_detector"] += 1
            if primer_error is None:
                primer_error = (ev.idx, f"{type(e).__name__}: {e}"[:300])

        pares: list[tuple[Event, Candidato]] = []
        for ev in sorted(events, key=lambda e: (e.log_id, e.idx)):
            if ev.parse_error or ev.not_before is None:
                continue
            try:
                pares.extend((ev, c) for c in self.detector.candidatos(ev))
            except Exception as e:  # noqa: BLE001 - un error del detector nunca atasca la ingesta
                error(ev, e)
        conteos["candidatos"] = len(pares)
        if pares:
            escritas, con_anterior, por_llave = self._leer_previos(pares)
            del_bloque: dict[str, list[tuple[str, bytes | None]]] = defaultdict(list)  # llave → (dominio, tbs)
            for ev, c in pares:
                tbs, llave = _hex(ev.tbs_sha256), ev.spki_sha256
                escrita = escritas.get((c.marca, ev.not_before, c.dominio), _NO_ESCRITA)
                if escrita is not _NO_ESCRITA:
                    if escrita == "mencion":
                        conteos["menciones"] += 1
                    else:  # las filas de 0.1.0 no tienen nivel: todas eran señales
                        conteos["senales"] += 1
                        if llave:
                            del_bloque[llave].append((c.dominio, tbs))
                    continue
                no_visto = (c.dominio == c.dominio_registrado
                            and not primer_not_before.get(c.dominio, ev.not_before) < ev.not_before
                            and (c.dominio, ev.not_before) not in con_anterior)
                repetida = bool(llave) and (
                    any(d != c.dominio and t != tbs for d, t in del_bloque[llave])
                    or any(f.dominio != c.dominio and f.tbs_sha256 != tbs
                           and not (f.log_id == ev.log_id and f.idx > ev.idx) for f in por_llave.get(llave, ())))
                try:
                    senal = self.detector.finalizar(c, no_visto_24h=no_visto, llave_repetida=repetida)
                except Exception as e:  # noqa: BLE001
                    error(ev, e)
                    continue
                if senal is None:
                    continue
                valores = (senal.marca, ev.not_before, senal.dominio, tbs, _hex(llave), senal.score,
                           senal.evidencia, senal.detector_version, list(ev.sans), ev.issuer_cn, ev.validation_type,
                           ev.not_before, ev.not_after, ev.log_id, ev.idx, senal.estado, senal.nivel_atribucion,
                           senal.nivel)
                sentencias.append((self._senal, tuple(_o_unset(v) for v in valores)))
                escritas[(senal.marca, ev.not_before, senal.dominio)] = senal.nivel
                if senal.nivel == "mencion":
                    conteos["menciones"] += 1
                    continue
                if llave and tbs is not None:
                    sentencias.append((self._llave, (bytes.fromhex(llave), senal.dominio, tbs, ev.log_id, ev.idx)))
                    del_bloque[llave].append((senal.dominio, tbs))
                conteos["senales"] += 1
        if primer_error is not None:
            conteos["primer_idx_error_detector"], conteos["detalle_error_detector"] = primer_error
        return conteos

    def _leer_previos(self, pares: list[tuple[Event, Candidato]]) -> tuple[dict, set, dict[str, list]]:
        """Lo que la base ya sabe de los candidatos, en una sola tanda de lecturas: qué señales ya están escritas
        (con su nivel),
        qué dominios tienen un certificado anterior a cada not_before y qué señales usan cada llave."""
        claves = list(dict.fromkeys((c.marca, ev.not_before, c.dominio) for ev, c in pares))
        fechas = list(dict.fromkeys((c.dominio, ev.not_before) for ev, c in pares
                                    if c.dominio == c.dominio_registrado))
        llaves = list(dict.fromkeys(ev.spki_sha256 for ev, _ in pares if ev.spki_sha256))
        consultas = ([(self._senal_escrita, k) for k in claves] + [(self._certificado_anterior, f) for f in fechas]
                     + [(self._senales_de_la_llave, (bytes.fromhex(k),)) for k in llaves])
        filas = iter([list(r.result_or_exc) for r in execute_concurrent(
            self.session, consultas, concurrency=self.concurrencia, raise_on_first_error=True)])
        escritas = {k: fila[0].nivel for k in claves if (fila := next(filas))}
        con_anterior = {f for f in fechas if next(filas)}
        por_llave = {k: next(filas) for k in llaves}
        return escritas, con_anterior, por_llave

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
