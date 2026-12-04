"""Worker de un log: lee bloques por índice, los escribe en Cassandra y solo entonces mueve el checkpoint.

    uv run --env-file .env python -m ingesta.consumidor --log parcelyard2027h1 --crear-checkpoint punta   # una vez
    uv run --env-file .env python -m ingesta.consumidor --log parcelyard2027h1

Garantía: al menos una vez. El checkpoint avanza solo después de que todas las escrituras del bloque se
confirmaron, y toda escritura es un upsert con clave determinista, así que repetir un bloque no duplica.
Sin checkpoint el worker no arranca: saltar en silencio a la punta del log dejaría huecos invisibles.
"""

import argparse
import json
import os
import random
import signal
import sys
import threading
import time
from datetime import datetime, timezone

import httpx
from cassandra import OperationTimedOut, ReadTimeout, Unavailable, WriteTimeout
from cassandra.cluster import NoHostAvailable

from ingesta.logs import CTLog, cargar_logs
from ingesta.parser import ENTRADAS_POR_TILE, to_event

TRANSITORIOS_CASSANDRA = (WriteTimeout, ReadTimeout, Unavailable, OperationTimedOut, NoHostAvailable)


class SinCheckpoint(Exception):
    """El log no tiene checkpoint: hay que crearlo a propósito con --crear-checkpoint."""


def es_transitorio(error: Exception) -> bool:
    """Errores que se arreglan solos con el tiempo: red, saturación del log o de Cassandra."""
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code == 429 or error.response.status_code >= 500
    return isinstance(error, (httpx.TransportError, *TRANSITORIOS_CASSANDRA))


def registrar(nivel: str, evento: str, **campos) -> None:
    linea = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "nivel": nivel, "evento": evento}
    print(json.dumps({**linea, **campos}, ensure_ascii=False), flush=True)


class Worker:
    def __init__(self, log: CTLog, store, *, poll_seconds: float = 5, backoff_max: float = 60,
                 aviso_congelado_s: float = 1800, aviso_atascado_s: float = 900, reloj=time.monotonic):
        self.log = log
        self.store = store
        self.poll_seconds = poll_seconds
        self.backoff_max = backoff_max
        self.aviso_congelado_s = aviso_congelado_s
        self.aviso_atascado_s = aviso_atascado_s
        self.reloj = reloj
        self._siguiente: int | None = None  # next_index confirmado
        self._tree_size = 0  # último tamaño conocido del log
        self._consultar_cabeza = True  # pedir tree_size en la próxima vuelta
        self._en_curso: tuple[int, int] | None = None  # rango del bloque que se está escribiendo
        self._ultimo_avance = self._ultimo_cambio_tree = reloj()
        self._avisado_congelado: float | None = None
        self._avisado_atascado: float | None = None

    @property
    def lag(self) -> int:
        return max(0, self._tree_size - (self._siguiente or 0))

    def _cargar_checkpoint(self) -> None:
        cp = self.store.get_checkpoint(self.log.log_id)
        if cp is None:
            raise SinCheckpoint(f"{self.log.log_id} no tiene checkpoint: créalo con --crear-checkpoint punta|N")
        self._siguiente, self._tree_size = cp[0], cp[1] or 0

    def _refrescar_tree_size(self) -> None:
        nuevo = self.log.tree_size()
        ahora = self.reloj()
        if nuevo != self._tree_size:
            self._ultimo_cambio_tree = ahora
            self._avisado_congelado = None
        self._tree_size = nuevo
        self._consultar_cabeza = False
        quieto = ahora - self._ultimo_cambio_tree
        if quieto >= self.aviso_congelado_s and (
                self._avisado_congelado is None or ahora - self._avisado_congelado >= self.aviso_congelado_s):
            self._avisado_congelado = ahora
            registrar("WARN", "log_congelado", log_id=self.log.log_id, tree_size=nuevo, segundos_sin_cambio=round(quieto))

    def run_once(self) -> int:
        """Procesa como máximo un bloque. Devuelve cuántas entradas quedaron confirmadas."""
        if self._siguiente is None:
            self._cargar_checkpoint()
        if self._consultar_cabeza or self._siguiente >= self._tree_size:
            self._refrescar_tree_size()
        if self._siguiente >= self._tree_size:
            return 0
        inicio = self.reloj()
        raws = self.log.fetch(self._siguiente, self._tree_size)
        contiguos = []
        for i, r in enumerate(raws):
            if r.idx != self._siguiente + i:
                break  # nunca se salta un índice: lo que falte se pide en la siguiente vuelta
            contiguos.append(r)
        if not contiguos:
            self._consultar_cabeza = True  # p. ej. el último tile todavía está incompleto
            return 0
        desde, hasta = self._siguiente, self._siguiente + len(contiguos)
        self._en_curso = (desde, hasta)
        ingest_ts = datetime.now(timezone.utc)
        eventos = [to_event(r, self.log.log_id, ingest_ts) for r in contiguos]
        conteos = self.store.write_block(eventos)
        self.store.save_checkpoint(self.log.log_id, hasta, self._tree_size)
        self._siguiente, self._en_curso = hasta, None
        self._ultimo_avance = self.reloj()
        self._avisado_atascado = None
        registrar("INFO", "bloque", log_id=self.log.log_id, next_index=hasta, tree_size=self._tree_size,
                  lag=self.lag, parse_errors=sum(e.parse_error for e in eventos),
                  segundos=round(self.reloj() - inicio, 3), **conteos)
        if conteos.get("errores_detector"):  # el bloque ya quedó escrito; solo faltan sus señales
            registrar("WARN", "errores_detector", log_id=self.log.log_id, errores=conteos["errores_detector"],
                      primer_idx=conteos.get("primer_idx_error_detector"),
                     detalle=conteos.get("detalle_error_detector"), desde=desde, hasta=hasta)
        return len(contiguos)

    def _revisar_atascado(self) -> None:
        ahora = self.reloj()
        sin_avance = ahora - self._ultimo_avance
        if self.lag > 0 and sin_avance >= self.aviso_atascado_s and (
                self._avisado_atascado is None or ahora - self._avisado_atascado >= self.aviso_atascado_s):
            self._avisado_atascado = ahora
            registrar("WARN", "worker_atascado", log_id=self.log.log_id, next_index=self._siguiente,
                      lag=self.lag, segundos_sin_avance=round(sin_avance))

    def run_forever(self, stop) -> None:
        errores = 0
        while not stop.is_set():
            try:
                procesadas = self.run_once()
                errores = 0
            except SinCheckpoint:
                raise
            except Exception as e:  # noqa: BLE001 - se clasifica y se registra; nunca se salta el bloque
                errores += 1
                detalle = str(e)[:300]
                if es_transitorio(e):
                    espera = min(self.backoff_max, 2 ** (errores - 1) * (1 + random.uniform(0, 0.25)))
                    registrar("WARN", "error_transitorio", log_id=self.log.log_id, tipo=type(e).__name__,
                              detalle=detalle, errores_consecutivos=errores)
                else:
                    espera = self.backoff_max
                    desde, hasta = self._en_curso or (self._siguiente, None)
                    registrar("ERROR", "error_determinista", log_id=self.log.log_id, tipo=type(e).__name__,
                              detalle=detalle, desde=desde, hasta=hasta, errores_consecutivos=errores)
                self._en_curso = None
                self._revisar_atascado()
                stop.wait(espera)
                continue
            self._revisar_atascado()
            if procesadas == 0:
                stop.wait(self.poll_seconds)


def _store_real():
    from deteccion.detector import cargar_detector
    from ingesta.conexion import conectar
    from ingesta.store import Store

    usuario = os.environ.get("CASS_USUARIO", "ingestor")
    password = os.environ.get("CASS_PASSWORD") or os.environ["CASS_INGESTOR_PASS"]
    detector = cargar_detector()  # un catálogo inválido detiene el arranque, antes de leer el log
    registrar("INFO", "detector_cargado", detector_version=detector.version)
    return Store(conectar(usuario, password), detector=detector)


def main(argv: list[str] | None = None, *, logs: dict[str, CTLog] | None = None, store=None) -> int:
    parser = argparse.ArgumentParser(description="Consumidor de un log de Certificate Transparency")
    parser.add_argument("--log", required=True, help="id del log en ingesta/config.yaml")
    parser.add_argument("--crear-checkpoint", metavar="punta|N",
                        help="crea el checkpoint una sola vez (punta = último bloque completo); nunca pisa uno existente")
    args = parser.parse_args(argv)
    logs = logs if logs is not None else cargar_logs()
    if args.log not in logs:
        parser.error(f"log desconocido: {args.log}")
    log = logs[args.log]
    store = store if store is not None else _store_real()

    if args.crear_checkpoint is not None:
        tree_size = log.tree_size()
        if args.crear_checkpoint == "punta":
            inicio = tree_size - tree_size % ENTRADAS_POR_TILE
        else:
            inicio = int(args.crear_checkpoint)
        if not 0 <= inicio <= tree_size:
            parser.error(f"el inicio debe estar entre 0 y {tree_size}")
        if not store.crear_checkpoint(log.log_id, inicio, tree_size):
            registrar("ERROR", "checkpoint_existente", log_id=log.log_id, detalle="ya existe un checkpoint; no se pisa")
            return 1
        registrar("INFO", "checkpoint_creado", log_id=log.log_id, next_index=inicio, tree_size=tree_size)
        return 0

    stop = threading.Event()
    for senal in (signal.SIGTERM, signal.SIGINT):
        signal.signal(senal, lambda *_: stop.set())  # termina el bloque en curso y sale
    try:
        Worker(log, store).run_forever(stop)
    except SinCheckpoint as e:
        registrar("ERROR", "sin_checkpoint", log_id=log.log_id, detalle=str(e))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
