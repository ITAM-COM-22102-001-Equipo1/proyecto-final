"""Demostración de sharding (decisión D13): keyspace `demo` con RF 2 y ~10,000 dominios reales de ct.por_dominio.

Con RF = N = 3, cada nodo de `ct` guarda todo (`nodetool status ct` marca 100 %) y el reparto no se ve. Con RF 2
cada dominio vive en 2 de los 3 nodos y cada nodo guarda ~2/3. Se corre EN LA VM, desde la raíz del repo:

    ~/.local/bin/uv run --env-file .env python infra/demo_sharding.py

Escribe pruebas/resultados/<inicio>-sharding.md (resumen) y <inicio>-sharding-nodetool.txt (salidas crudas).
Compara tres fuentes: el anillo (`describering` + Murmur3, lo que debería pasar), `nodetool status demo` y lo que
quedó en el disco de cada nodo (`tablestats` después de `flush`).

- Los dominios se muestrean uno por tramo, en tantos tramos equidistantes del anillo como dominios: un SELECT
  DISTINCT simple devuelve particiones en orden de token, así que las primeras 10,000 caerían en una franja estrecha
  que vive en solo 2 nodos, y 100 dominios contiguos por tramo serían en realidad 100 puntos del anillo.
- demo.por_dominio caduca en 24 h, igual que ct.por_dominio: para mostrarlo otra vez se vuelve a correr (muestrea,
  vacía la tabla, borra el snapshot que deja el TRUNCATE y la llena de nuevo; tarda menos de un minuto). Sin el
  `clearsnapshot`, cada corrida dejaría en disco los dominios de la anterior, sin TTL.
- Los dominios reales no salen en el reporte (el proyecto no publica dominios): los ejemplos de getendpoints usan
  dominios reservados (RFC 2606), que se ubican en el anillo igual que cualquier otra clave.
"""

import argparse
import math
import os
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))  # se corre como script, igual que init_db.py: así encuentra el paquete `ingesta`

from cassandra.concurrent import execute_concurrent_with_args  # noqa: E402
from cassandra.metadata import Murmur3Token  # noqa: E402
from cassandra.query import SimpleStatement  # noqa: E402

from ingesta.conexion import conectar  # noqa: E402

TOKEN_MIN = -(2**63)
ANILLO = 2**64
NODOS = {"cassandra-1": "10.77.0.11", "cassandra-2": "10.77.0.12", "cassandra-3": "10.77.0.13"}  # infra/compose.yml
EJEMPLOS = ("example.com", "example.org", "example.net")
COLUMNAS = "dominio_registrado, not_before, tbs_sha256, fqdns, log_id, idx, log_timestamp"

DDL = (
    "CREATE KEYSPACE IF NOT EXISTS demo WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': 2}",
    """CREATE TABLE IF NOT EXISTS demo.por_dominio (
        dominio_registrado text,
        not_before         timestamp,
        tbs_sha256         blob,
        fqdns              frozen<list<text>>,
        log_id             text,
        idx                bigint,
        log_timestamp      timestamp,
        PRIMARY KEY ((dominio_registrado), not_before, tbs_sha256)
    ) WITH CLUSTERING ORDER BY (not_before DESC, tbs_sha256 ASC)
      AND default_time_to_live = 86400
      AND gc_grace_seconds = 10800""",
)


# --- Funciones puras (pruebas/unit/test_demo_sharding.py) ----------------------------------------------------

def tokens_de_muestreo(tramos: int) -> list[int]:
    """`tramos` tokens equidistantes en todo el anillo, empezando en el mínimo."""
    paso = ANILLO // tramos
    return [TOKEN_MIN + i * paso for i in range(tramos)]


def validar_tramos(dominios: int, tramos: int | None) -> int:
    """Por omisión, un tramo por dominio. Si no, los tramos deben dividir a los dominios: el recorte al final de una
    lista en orden del anillo dejaría sin muestrear su última parte."""
    tramos = dominios if tramos is None else tramos
    if tramos <= 0 or tramos > dominios or dominios % tramos:
        raise ValueError(f"--tramos ({tramos}) debe dividir a --dominios ({dominios})")
    return tramos


def token_de(clave: str) -> int:
    """El token Murmur3 que Cassandra le asigna a una clave de partición de texto."""
    return Murmur3Token.from_key(clave.encode("utf-8")).value


def parsear_status(texto: str) -> dict[str, tuple[str, float]]:
    """`nodetool status <keyspace>` -> {ip: (estado, owns efectivo en %)}."""
    nodos = {}
    for linea in texto.splitlines():
        m = re.match(r"^([UD][NLJM])\s+(\d+\.\d+\.\d+\.\d+)\s+.*?\s(\d+(?:\.\d+)?)%", linea)
        if m:
            nodos[m.group(2)] = (m.group(1), float(m.group(3)))
    return nodos


def parsear_tablestats(texto: str) -> dict[str, int]:
    particiones = re.search(r"Number of partitions \(estimate\): (\d+)", texto)
    espacio = re.search(r"Space used \(live\): (\d+)", texto)
    if not particiones or not espacio:
        raise ValueError("tablestats sin 'Number of partitions (estimate)' o 'Space used (live)'")
    return {"particiones": int(particiones.group(1)), "espacio_bytes": int(espacio.group(1))}


def parsear_describering(texto: str) -> list[tuple[int, int, tuple[str, ...]]]:
    """`nodetool describering <keyspace>` -> [(inicio, fin, réplicas)]; cada rango es (inicio, fin]."""
    patron = re.compile(r"TokenRange\(start_token:(-?\d+), end_token:(-?\d+), endpoints:\[([^\]]*)\]")
    return [(int(a), int(b), tuple(e.strip() for e in eps.split(","))) for a, b, eps in patron.findall(texto)]


def _ancho(inicio: int, fin: int) -> int:
    return (fin - inicio) % ANILLO or ANILLO


def fraccion_del_anillo(rangos: list[tuple[int, int, tuple[str, ...]]]) -> dict[str, float]:
    """Qué fracción del anillo replica cada nodo (suma = RF). Es lo que `status` llama Owns (effective)."""
    por_nodo: Counter = Counter()
    for inicio, fin, replicas in rangos:
        for nodo in replicas:
            por_nodo[nodo] += _ancho(inicio, fin)
    return {nodo: ancho / ANILLO for nodo, ancho in sorted(por_nodo.items())}


def replicas_de(token: int, rangos: list[tuple[int, int, tuple[str, ...]]]) -> tuple[str, ...]:
    for inicio, fin, replicas in rangos:
        if (inicio < token <= fin) if inicio < fin else (token > inicio or token <= fin):
            return replicas
    raise ValueError(f"el token {token} no cae en ningún rango: describering incompleto")


# --- Contra el clúster ----------------------------------------------------------------------------------------

def nodetool(servicio: str, *args: str) -> str:
    salida = subprocess.run(["docker", "compose", "exec", "-T", servicio, "nodetool", *args],
                            capture_output=True, text=True, check=True)
    return salida.stdout


def muestrear_dominios(sesion, n: int, tramos: int) -> list[str]:
    consulta = sesion.prepare("SELECT DISTINCT dominio_registrado FROM ct.por_dominio "
                              "WHERE token(dominio_registrado) >= ? LIMIT ?")
    por_tramo = math.ceil(n / tramos)
    resultados = execute_concurrent_with_args(
        sesion, consulta, [(token, por_tramo) for token in tokens_de_muestreo(tramos)], concurrency=64)
    dominios: dict[str, None] = {}   # sin repetidos y en orden del anillo
    for resultado in resultados:
        for fila in resultado.result_or_exc:
            dominios.setdefault(fila.dominio_registrado, None)
    return list(dominios)[:n]


def copiar(sesion, dominios: list[str]) -> list[str]:
    """Copia la fila más reciente de cada dominio a demo.por_dominio. Devuelve los dominios copiados (los que
    caducaron entre el muestreo y la copia se quedan fuera)."""
    leer = sesion.prepare(f"SELECT {COLUMNAS} FROM ct.por_dominio WHERE dominio_registrado = ? LIMIT 1")
    escribir = sesion.prepare(f"INSERT INTO demo.por_dominio ({COLUMNAS}) VALUES (?, ?, ?, ?, ?, ?, ?)")
    leidas = execute_concurrent_with_args(sesion, leer, [(d,) for d in dominios], concurrency=64)
    filas = [tuple(r.result_or_exc.one()) for r in leidas if r.result_or_exc.current_rows]
    execute_concurrent_with_args(sesion, escribir, filas, concurrency=64)
    return [fila[0] for fila in filas]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dominios", type=int, default=10_000)
    parser.add_argument("--tramos", type=int, default=None, help="por omisión, uno por dominio; debe dividir a --dominios")
    args = parser.parse_args(argv)
    try:
        args.tramos = validar_tramos(args.dominios, args.tramos)
    except ValueError as error:
        parser.error(str(error))
    inicio = datetime.now(timezone.utc)
    base = Path("pruebas/resultados") / f"{inicio:%Y-%m-%d-%H%MZ}-sharding"
    crudo: list[str] = []

    def nt(servicio: str, *a: str) -> str:
        salida = nodetool(servicio, *a)
        crudo.append(f"##### {servicio}: nodetool {' '.join(a)}\n{salida}")
        return salida

    sesion = conectar("admin_huella", os.environ["CASS_ADMIN_PASS"])
    t0 = time.monotonic()
    dominios = muestrear_dominios(sesion, args.dominios, args.tramos)   # antes de tocar demo
    if not dominios:
        sesion.cluster.shutdown()
        sys.exit("ct.por_dominio no tiene dominios vivos (¿la ingesta lleva más de 24 h parada?); demo no se tocó")
    for sentencia in DDL:
        sesion.execute(sentencia)
    sesion.execute(SimpleStatement("TRUNCATE demo.por_dominio"), timeout=120)
    for servicio in NODOS:
        nt(servicio, "clearsnapshot", "--all", "--", "demo")   # solo el keyspace demo
    copiados = copiar(sesion, dominios)
    if not copiados:
        sesion.cluster.shutdown()
        sys.exit("Todos los dominios muestreados caducaron antes de copiarse: ct.por_dominio se está vaciando "
                 "(¿la ingesta está parada?). demo quedó vacía; vuelve a correr cuando la ingesta esté al día.")
    segundos = time.monotonic() - t0
    en_demo = sesion.execute(SimpleStatement("SELECT COUNT(*) FROM demo.por_dominio", fetch_size=1000),
                             timeout=120).one()[0]
    sesion.cluster.shutdown()

    for servicio in NODOS:
        nt(servicio, "flush", "demo", "por_dominio")
    owns_demo = parsear_status(nt("cassandra-1", "status", "demo"))
    owns_ct = parsear_status(nt("cassandra-1", "status", "ct"))
    rangos = parsear_describering(nt("cassandra-1", "describering", "demo"))
    nt("cassandra-1", "ring", "demo")   # la misma información que describering, en la vista clásica (solo al crudo)
    anillo = fraccion_del_anillo(rangos)
    en_disco = {ip: parsear_tablestats(nt(servicio, "tablestats", "demo.por_dominio")) for servicio, ip in NODOS.items()}

    replicas = [replicas_de(token_de(d), rangos) for d in copiados]
    por_nodo = Counter(ip for r in replicas for ip in r)
    en_dos = sum(len(r) == 2 and len(set(r)) == 2 for r in replicas)
    ejemplos = []
    for d in EJEMPLOS:
        reales = tuple(nt("cassandra-1", "getendpoints", "demo", "por_dominio", d).split())
        prediccion = replicas_de(token_de(d), rangos)
        ejemplos.append((d, token_de(d), reales, prediccion))
    pares = Counter(tuple(sorted(r)) for _, _, r in rangos)

    lineas = [
        "# Sharding con RF 2: keyspace `demo` (D13)",
        "",
        f"Corrida: {inicio:%Y-%m-%d %H:%M} UTC, en la VM de producción (3 nodos de Cassandra 5.0.9, 16 tokens por "
        f"nodo). `ct` usa RF 3: cada nodo guarda todo. `demo` usa RF 2 con la misma tabla `por_dominio` y "
        f"{len(dominios):,} dominios reales de `ct.por_dominio`, muestreados en {args.tramos:,} tramos equidistantes "
        f"del anillo ({math.ceil(args.dominios / args.tramos)} por tramo) y copiados con su fila más reciente. Los dominios no se listan aquí; los ejemplos usan dominios "
        "reservados (RFC 2606).",
        "",
        "| Nodo | Owns de `ct` (status) | Owns de `demo` (status) | Anillo de `demo` (describering) "
        "| Dominios que le tocan según el anillo | Particiones en su disco (tablestats, estimado) | Espacio en disco |",
        "|---|---|---|---|---|---|---|",
    ]
    for servicio, ip in NODOS.items():
        lineas.append(
            f"| {servicio} ({ip}) | {owns_ct.get(ip, ('?', float('nan')))[1]:.1f} % "
            f"| {owns_demo.get(ip, ('?', float('nan')))[1]:.1f} % | {anillo.get(ip, 0) * 100:.1f} % "
            f"| {por_nodo[ip]:,} ({por_nodo[ip] / len(copiados) * 100:.1f} %) "
            f"| {en_disco[ip]['particiones']:,} | {en_disco[ip]['espacio_bytes'] / 2**20:.2f} MiB |")
    lineas += [
        f"| **Total** | {sum(v[1] for v in owns_ct.values()):.0f} % | {sum(v[1] for v in owns_demo.values()):.0f} % "
        f"| {sum(anillo.values()) * 100:.0f} % | {sum(por_nodo.values()):,} | "
        f"{sum(v['particiones'] for v in en_disco.values()):,} | |",
        "",
        f"- **Cada dominio vive en exactamente 2 nodos:** {en_dos:,} de {len(copiados):,}, según el anillo. "
        f"La suma de particiones en disco ({sum(v['particiones'] for v in en_disco.values()):,}) es ~2 × "
        f"{en_demo:,} filas en `demo`; `tablestats` estima las particiones con HyperLogLog, así que puede diferir "
        "en ~1-2 % del conteo exacto.",
        f"- **Copia:** {len(dominios):,} dominios muestreados, {len(copiados):,} copiados "
        f"({len(dominios) - len(copiados)} ya habían caducado), "
        f"{en_demo:,} filas en `demo.por_dominio` (`SELECT COUNT(*)`); muestreo, vaciado y copia en {segundos:.1f} s.",
        f"- **Anillo de `demo`:** {len(rangos)} rangos de tokens, cada uno con "
        f"{', '.join(sorted({str(len(r)) for _, _, r in rangos}))} réplicas. Por par de nodos: "
        + ", ".join(f"{a} + {b}: {n} rangos" for (a, b), n in sorted(pares.items())) + ".",
        "",
        "Ejemplos con `nodetool getendpoints demo por_dominio <dominio>` contra la predicción con Murmur3 y "
        "`describering`:",
        "",
        "| Dominio | Token | getendpoints | Predicción | ¿Coinciden? |",
        "|---|---|---|---|---|",
        *[f"| {d} | {t} | {', '.join(r)} | {', '.join(p)} | {'sí' if set(r) == set(p) else '**no**'} |"
          for d, t, r, p in ejemplos],
        "",
        f"Salidas crudas: `{base.name}-nodetool.txt`. `demo.por_dominio` caduca en 24 h; para mostrarlo otra vez: "
        "`~/.local/bin/uv run --env-file .env python infra/demo_sharding.py` en la VM.",
    ]
    base.with_name(base.name + ".md").write_text("\n".join(lineas) + "\n")
    base.with_name(base.name + "-nodetool.txt").write_text("\n".join(crudo))
    print("\n".join(lineas))


if __name__ == "__main__":
    main()
