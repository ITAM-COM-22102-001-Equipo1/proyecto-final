"""Latencia de las 3 consultas puntuales del spec §5.5 (etapa 3): p50, p95, p99 y máximo.

    uv run --env-file .env python -m pruebas.carga.latencia_puntual --n 1000 \\
        --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-latencia-puntual.md

Se conecta como `analista` (solo SELECT, LOCAL_QUORUM). Las consultas:
- `por_dominio`: certificados recientes de un dominio oficial del catálogo (nunca uno del stream ni de `senales`).
- `entradas`: una fila por (log, idx), con idx al azar en las últimas 20 h de cada log (dentro del TTL de 24 h).
- `checkpoints`: el estado de cada log.

Cada consulta se prepara una vez, se calienta y luego se mide n veces de forma secuencial. El reporte solo
lleva percentiles y conteos: ningún dominio.
"""

import argparse
import os
import random
import statistics
import sys
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter

from ingesta.store import BUCKET

HORAS_RECIENTES = 20
SEMILLA = 20261212
POR_DOMINIO = "SELECT not_before, tbs_sha256, fqdns FROM ct.por_dominio WHERE dominio_registrado = ? LIMIT 20"
ENTRADAS = "SELECT * FROM ct.entradas WHERE log_id = ? AND bucket = ? AND idx = ?"
CHECKPOINTS = "SELECT * FROM ct.checkpoints WHERE log_id = ?"


def percentiles(ms: Sequence[float]) -> dict[str, float]:
    q = statistics.quantiles(ms, n=100, method="inclusive")
    return {"p50": q[49], "p95": q[94], "p99": q[98], "max": max(ms)}


def medir(sesion, consultas: dict, n: int = 1000, calentamiento: int = 50) -> dict[str, dict[str, float]]:
    """Para cada consulta, `calentamiento` lecturas que no cuentan y luego `n` cronometradas (en ms).

    `consultas` va de nombre a (sentencia preparada, lista de parámetros); los parámetros se recorren en orden.
    El tiempo incluye leer las filas. `con_filas` cuenta las lecturas que trajeron algo y `filas`, cuántas: leer
    una partición vacía es más barato, así que el reporte lo dice.
    """
    resultados = {}
    for nombre, (sentencia, parametros) in consultas.items():
        tiempos, con_filas, total = [], 0, 0
        for i in range(calentamiento + n):
            inicio = perf_counter()
            filas = len(list(sesion.execute(sentencia, parametros[i % len(parametros)]) or ()))
            if i >= calentamiento:
                tiempos.append((perf_counter() - inicio) * 1000)
                con_filas, total = con_filas + (filas > 0), total + filas
        resultados[nombre] = {**percentiles(tiempos), "n": len(tiempos), "con_filas": con_filas, "filas": total}
    return resultados


def _utc(valor: datetime | None) -> datetime | None:
    """El driver devuelve fechas sin zona (en UTC)."""
    return valor.replace(tzinfo=timezone.utc) if valor is not None and valor.tzinfo is None else valor


def indices_recientes(sesion, log_id: str, horas: int = HORAS_RECIENTES, ahora: datetime | None = None) -> tuple[int, int]:
    """[desde, hasta) de los índices de las últimas `horas` de un log.

    `hasta` es el checkpoint. `desde` es el inicio del bucket completo más viejo cuyo ts_max cae en la ventana
    (de `conteos_bucket`); si no hay ninguno, el inicio del bucket en curso. Nunca antes de `inicio`.
    """
    cp = next(iter(sesion.execute("SELECT next_index, inicio FROM ct.checkpoints WHERE log_id = %s", (log_id,))))
    limite = (ahora or datetime.now(timezone.utc)) - timedelta(hours=horas)
    filas = sesion.execute("SELECT bucket, ts_max FROM ct.conteos_bucket WHERE log_id = %s", (log_id,))
    en_ventana = [f.bucket for f in filas if f.ts_max is not None and _utc(f.ts_max) >= limite]
    bucket = min(en_ventana) if en_ventana else cp.next_index // BUCKET
    return max(bucket * BUCKET, cp.inicio or 0), cp.next_index


def _reporte(res: dict, n: int, logs: int, dominios: int, inicio: datetime, fin: datetime) -> str:
    lineas = [
        f"# Latencia de las consultas puntuales: {inicio:%Y-%m-%d %H:%M} a {fin:%H:%M} UTC",
        "",
        f"Método: como `analista`, con `LOCAL_QUORUM`, sentencias preparadas y lecturas secuenciales. Cada consulta "
        f"se calienta y luego se mide {n} veces con `perf_counter` en el cliente. `por_dominio` usa {dominios} "
        f"dominios oficiales del catálogo (`LIMIT 20`); `entradas` y `checkpoints`, los {logs} logs de "
        f"`checkpoints`, con idx al azar en las últimas {HORAS_RECIENTES} h. Percentiles con "
        "`statistics.quantiles(n=100, method=\"inclusive\")`.",
        "",
        "| Consulta | Lecturas | Con filas | Filas | p50 (ms) | p95 (ms) | p99 (ms) | Máximo (ms) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for nombre, r in res.items():
        lineas.append(f"| `{nombre}` | {r['n']} | {r['con_filas']} | {r['filas']} | {r['p50']:.2f} | {r['p95']:.2f} | "
                      f"{r['p99']:.2f} | {r['max']:.2f} |")
    lentas = [nombre for nombre, r in res.items() if r["p99"] > 100]
    lineas += ["", f"**p99 sobre 100 ms en: {', '.join(lentas)}.**" if lentas else "Ningún p99 pasa de 100 ms.", ""]
    return "\n".join(lineas)


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description="Latencia p50/p95/p99 de las consultas puntuales")
    args.add_argument("--n", type=int, default=1000)
    args.add_argument("--calentamiento", type=int, default=50)
    args.add_argument("--reporte", type=Path, required=True)
    opciones = args.parse_args(argv)

    from deteccion.catalogo import cargar_catalogo
    from ingesta.conexion import conectar

    sesion = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
    azar = random.Random(SEMILLA)
    logs = sorted(f.log_id for f in sesion.execute("SELECT log_id FROM ct.checkpoints"))
    if not logs:
        print("checkpoints está vacío: no hay logs que medir", file=sys.stderr)
        return 1
    oficiales = sorted(cargar_catalogo().oficiales)
    por_log = -(-opciones.n // len(logs))
    claves = []
    for log in logs:
        desde, hasta = indices_recientes(sesion, log)
        for idx in (azar.randrange(desde, hasta) for _ in range(por_log)) if hasta > desde else ():
            claves.append((log, idx // BUCKET, idx))
    if not claves:
        print("ningún log tiene índices recientes", file=sys.stderr)
        return 1
    azar.shuffle(claves)
    azar.shuffle(oficiales)
    consultas = {
        "por_dominio": (sesion.prepare(POR_DOMINIO), [(d,) for d in oficiales]),
        "entradas": (sesion.prepare(ENTRADAS), claves),
        "checkpoints": (sesion.prepare(CHECKPOINTS), [(log,) for log in logs]),
    }
    inicio = datetime.now(timezone.utc)
    res = medir(sesion, consultas, opciones.n, opciones.calentamiento)
    fin = datetime.now(timezone.utc)
    opciones.reporte.parent.mkdir(parents=True, exist_ok=True)
    opciones.reporte.write_text(_reporte(res, opciones.n, len(logs), len(oficiales), inicio, fin))
    for nombre, r in res.items():
        print(f"{nombre}: p50 {r['p50']:.2f} ms, p95 {r['p95']:.2f} ms, p99 {r['p99']:.2f} ms")
    print(f"→ {opciones.reporte}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
