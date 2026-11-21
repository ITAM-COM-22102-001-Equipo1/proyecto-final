"""Resume la compuerta de capacidad y aplica los criterios del cambio [11] de la revisión.

    uv run python pruebas/carga/resumir_capacidad.py pruebas/resultados/<inicio>-capacidad

Lee <base>-contenedores.csv, <base>-host.csv y <base>-oom.log (de muestrear_capacidad.sh) y escribe
<base>-resumen.md. Se aprueba si:
- hay 0 eventos oom (docker events y memory.events) y RestartCount no cambia en ningún contenedor;
- la memoria anon de cada nodo de Cassandra queda por debajo de ~1.9 GiB;
- MemAvailable del host nunca baja de 500 MB y no se usa swap;
- el p95 de la CPU del host (us + sy + st) es menor al 75 %;
- el lag de cada consumidor en el último minuto es como máximo el del minuto 10 más 1,000.
"""

import csv
import statistics
import sys
from pathlib import Path

ANON_MAX = int(1.9 * 2**30)
MEM_DISPONIBLE_MIN_MB = 500
CPU_P95_MAX = 75.0
LAG_MARGEN = 1_000
LOGS = ("elephant2027h1", "parcelyard2027h1")


def _entero(valor: str) -> int | None:
    return int(valor) if valor and valor.strip().isdigit() else None


def p95(valores: list[float]) -> float:
    return statistics.quantiles(valores, n=20, method="inclusive")[-1] if len(valores) > 1 else valores[0]


def evaluar(contenedores: list[dict], host: list[dict], eventos_oom: list[str]) -> list[tuple[str, bool, str]]:
    criterios = []

    por_contenedor: dict[str, list[dict]] = {}
    for fila in contenedores:
        por_contenedor.setdefault(fila["contenedor"], []).append(fila)
    oom_cgroup = {
        nombre: max((_entero(f["oom_kill"]) or 0) for f in filas) for nombre, filas in por_contenedor.items()
    }
    reinicios = {
        nombre: (_entero(filas[0]["reinicios"]) or 0, _entero(filas[-1]["reinicios"]) or 0)
        for nombre, filas in por_contenedor.items()
    }
    cambiaron = {n: r for n, r in reinicios.items() if r[0] != r[1]}
    con_oom = {n: k for n, k in oom_cgroup.items() if k}
    criterios.append((
        "0 eventos oom y RestartCount sin cambios",
        not eventos_oom and not con_oom and not cambiaron,
        f"docker events: {len(eventos_oom)}; oom_kill en cgroups: {con_oom or 'ninguno'}; "
        f"reinicios que cambiaron: {cambiaron or 'ninguno'}",
    ))

    anon_max = {
        nombre: max((_entero(f["anon_bytes"]) or 0) for f in filas)
        for nombre, filas in por_contenedor.items() if "cassandra" in nombre
    }
    criterios.append((
        "anon de cada nodo de Cassandra < 1.9 GiB",
        bool(anon_max) and all(v < ANON_MAX for v in anon_max.values()),
        ", ".join(f"{n}: {v / 2**30:.2f} GiB" for n, v in sorted(anon_max.items())) or "sin nodos",
    ))

    disponible = [int(f["mem_available_mb"]) for f in host]
    swap = [int(f["swap_usado_mb"] or 0) for f in host]
    criterios.append((
        "MemAvailable >= 500 MB y sin swap",
        min(disponible) >= MEM_DISPONIBLE_MIN_MB and max(swap) == 0,
        f"mínimo {min(disponible)} MB; swap máximo {max(swap)} MB",
    ))

    cpu = [float(f["us"]) + float(f["sy"]) + float(f["st"]) for f in host]
    criterios.append((
        "p95 de CPU (us + sy + st) < 75 %",
        p95(cpu) < CPU_P95_MAX,
        f"p95 {p95(cpu):.1f} %; mediana {statistics.median(cpu):.1f} %; máximo {max(cpu):.1f} %; "
        f"st máximo {max(float(f['st']) for f in host):.0f} %",
    ))

    for log_id in LOGS:
        columna = f"lag_{log_id}"
        serie = [(int(f["minuto"]), _entero(f[columna])) for f in host]
        serie = [(m, v) for m, v in serie if v is not None]
        en_10 = next((v for m, v in serie if m >= 10), None)
        final = serie[-1][1] if serie else None
        ok = en_10 is not None and final is not None and final <= en_10 + LAG_MARGEN
        criterios.append((
            f"lag de {log_id}: final <= minuto 10 + 1,000",
            ok,
            f"minuto 10: {en_10}; final: {final}; máximo: {max((v for _, v in serie), default=None)}",
        ))
    return criterios


def main(argv: list[str]) -> None:
    base = Path(argv[1])
    with open(f"{base}-contenedores.csv", newline="") as f:
        contenedores = list(csv.DictReader(f))
    with open(f"{base}-host.csv", newline="") as f:
        host = list(csv.DictReader(f))
    eventos_oom = [l for l in Path(f"{base}-oom.log").read_text().splitlines() if l.strip()]
    criterios = evaluar(contenedores, host, eventos_oom)
    aprobada = all(ok for _, ok, _ in criterios)
    lineas = [
        f"# Compuerta de capacidad: {base.name}",
        "",
        f"Minutos muestreados: {len(host)}. Del {host[0]['ts']} al {host[-1]['ts']} (UTC).",
        "",
        "| Criterio | Resultado | Detalle |",
        "|---|---|---|",
        *[f"| {c} | {'pasa' if ok else '**no pasa**'} | {d} |" for c, ok, d in criterios],
        "",
        f"**Veredicto: {'aprobada' if aprobada else 'no aprobada'}.**",
    ]
    Path(f"{base}-resumen.md").write_text("\n".join(lineas) + "\n")
    print("\n".join(lineas))


if __name__ == "__main__":
    main(sys.argv)
