"""Verificador de cobertura (decisión D11): comprueba que cada índice que un worker confirmó existe en
`entradas` y deja evidencia permanente por bucket en `conteos_bucket`.

    uv run --env-file .env python -m ingesta.verificador --log elephant2027h1 --desde N --hasta M   # huecos
    uv run --env-file .env python -m ingesta.verificador --continuo --log elephant2027h1 --log parcelyard2027h1

Cada bucket completo (todo por debajo del checkpoint) se procesa una sola vez y se escribe con valores
absolutos: reprocesarlo da la misma fila. Debe correr de forma continua: `entradas` caduca con el TTL, y un
bucket que ya caducó no se registra como perdido (se avisa, porque un TTL vencido no es un dato perdido).
"""

import argparse
import functools
import os
import signal
import sys
import threading
import time
from collections import Counter
from datetime import datetime, timezone

from cassandra.query import UNSET_VALUE
from cryptography import x509
from cryptography.x509.oid import NameOID

from ingesta.consumidor import es_transitorio, registrar
from ingesta.store import BUCKET

AVISO_ATRASO_S = 12 * 3600


def huecos(session, log_id: str, desde: int, hasta: int) -> list[int]:
    """Índices de [desde, hasta) que no están en `entradas`, leyendo partición por partición."""
    consulta = session.prepare("SELECT idx FROM ct.entradas WHERE log_id = ? AND bucket = ? AND idx >= ? AND idx < ?")
    faltan: list[int] = []
    if hasta <= desde:
        return faltan
    for bucket in range(desde // BUCKET, (hasta - 1) // BUCKET + 1):
        lo, hi = max(desde, bucket * BUCKET), min(hasta, (bucket + 1) * BUCKET)
        presentes = {fila.idx for fila in session.execute(consulta, (log_id, bucket, lo, hi))}
        faltan.extend(i for i in range(lo, hi) if i not in presentes)
    return faltan


@functools.lru_cache(maxsize=4096)
def organizacion(issuer_dn: str | None) -> str:
    """El O= del emisor (pocas CAs, muchas filas: por eso la caché)."""
    if not issuer_dn:
        return "desconocido"
    try:
        orgs = x509.Name.from_rfc4514_string(issuer_dn).get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
    except ValueError:
        return "desconocido"
    return str(orgs[0].value) if orgs else "desconocido"


def procesar_bucket(session, log_id: str, bucket: int, *, inicio: int | None = None) -> dict:
    """Cuenta un bucket completo y escribe su fila de `conteos_bucket` con valores absolutos."""
    desde = max(bucket * BUCKET, inicio if inicio is not None else bucket * BUCKET)
    hasta = (bucket + 1) * BUCKET
    consulta = session.prepare("SELECT idx, log_timestamp, entry_type, parse_error, issuer_dn FROM ct.entradas "
                               "WHERE log_id = ? AND bucket = ? AND idx >= ? AND idx < ?")
    presentes = x509_ = precert = parse_errors = 0
    ts_min = ts_max = None
    por_emisor: Counter[str] = Counter()
    for fila in session.execute(consulta, (log_id, bucket, desde, hasta)):
        presentes += 1
        x509_ += fila.entry_type == "x509"
        precert += fila.entry_type == "precert"
        parse_errors += bool(fila.parse_error)
        if fila.log_timestamp is not None:
            ts_min = fila.log_timestamp if ts_min is None else min(ts_min, fila.log_timestamp)
            ts_max = fila.log_timestamp if ts_max is None else max(ts_max, fila.log_timestamp)
        por_emisor[f"{organizacion(fila.issuer_dn)}|{fila.entry_type}"] += 1
    conteo = {"esperados": hasta - desde, "presentes": presentes, "faltantes": hasta - desde - presentes,
              "ts_min": ts_min, "ts_max": ts_max, "x509": x509_, "precert": precert, "parse_errors": parse_errors,
              "por_emisor_tipo": dict(por_emisor), "procesado_en": datetime.now(timezone.utc)}
    if presentes:  # un bucket sin filas caducó o se perdió completo: no se escribe evidencia engañosa
        session.execute(
            "INSERT INTO ct.conteos_bucket (log_id, bucket, esperados, presentes, faltantes, ts_min, ts_max, x509, "
            "precert, parse_errors, por_emisor_tipo, procesado_en) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (log_id, bucket, conteo["esperados"], presentes, conteo["faltantes"], ts_min or UNSET_VALUE,
             ts_max or UNSET_VALUE, x509_, precert, parse_errors, conteo["por_emisor_tipo"], conteo["procesado_en"]))
    return conteo


def procesar_pendientes(session, log_id: str) -> list[int]:
    """Procesa una sola vez cada bucket que ya quedó por debajo del checkpoint. Devuelve los procesados."""
    cp = session.execute("SELECT next_index, inicio FROM ct.checkpoints WHERE log_id = %s", (log_id,)).one()
    if cp is None or cp.inicio is None:
        return []
    hechos = {f.bucket for f in session.execute("SELECT bucket FROM ct.conteos_bucket WHERE log_id = %s", (log_id,))}
    procesados = []
    for bucket in range(cp.inicio // BUCKET, cp.next_index // BUCKET):  # completo si next_index ≥ (bucket+1)·BUCKET
        if bucket in hechos:
            continue
        conteo = procesar_bucket(session, log_id, bucket, inicio=cp.inicio)
        if conteo["presentes"] == 0:
            registrar("WARN", "bucket_sin_filas", log_id=log_id, bucket=bucket,
                      detalle="caducó o se perdió completo; revisar y releer el log si hace falta")
            continue
        nivel = "WARN" if conteo["faltantes"] else "INFO"
        registrar(nivel, "bucket_verificado", log_id=log_id, bucket=bucket, esperados=conteo["esperados"],
                  presentes=conteo["presentes"], faltantes=conteo["faltantes"], parse_errors=conteo["parse_errors"])
        procesados.append(bucket)
    return procesados


def _sesion():
    from ingesta.conexion import conectar

    usuario = os.environ.get("CASS_USUARIO", "ingestor")
    return conectar(usuario, os.environ.get("CASS_PASSWORD") or os.environ["CASS_INGESTOR_PASS"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verificador de cobertura de la ingesta")
    parser.add_argument("--log", action="append", required=True, help="id del log (se puede repetir)")
    parser.add_argument("--desde", type=int)
    parser.add_argument("--hasta", type=int)
    parser.add_argument("--continuo", action="store_true", help="procesa cada bucket completo, sin parar")
    parser.add_argument("--intervalo", type=float, default=60, help="segundos entre pasadas en modo continuo")
    args = parser.parse_args(argv)
    sesion = _sesion()

    if args.desde is not None or args.hasta is not None:
        if args.desde is None or args.hasta is None or len(args.log) != 1:
            parser.error("--desde y --hasta van juntos y con un solo --log")
        faltan = huecos(sesion, args.log[0], args.desde, args.hasta)
        registrar("WARN" if faltan else "INFO", "huecos", log_id=args.log[0], desde=args.desde, hasta=args.hasta,
                  entradas=args.hasta - args.desde, huecos=len(faltan), primeros=faltan[:20])
        return 1 if faltan else 0

    stop = threading.Event()
    for senal in (signal.SIGTERM, signal.SIGINT):
        signal.signal(senal, lambda *_: stop.set())
    ultimo_exito = {log: time.monotonic() for log in args.log}
    while True:
        for log in args.log:
            try:
                procesar_pendientes(sesion, log)
                ultimo_exito[log] = time.monotonic()
            except Exception as e:  # noqa: BLE001 - se registra y se reintenta en la siguiente pasada
                registrar("WARN" if es_transitorio(e) else "ERROR", "error_verificador", log_id=log,
                          tipo=type(e).__name__, detalle=str(e)[:300])
                if time.monotonic() - ultimo_exito[log] >= AVISO_ATRASO_S:
                    registrar("WARN", "verificador_atrasado", log_id=log,
                              detalle="más de 12 h sin verificar; entradas caduca a las 24 h")
        if not args.continuo or stop.wait(args.intervalo):
            return 0


if __name__ == "__main__":
    sys.exit(main())
