"""Resume la compuerta de capacidad y aplica los criterios del cambio [11] de la revisión.

    uv run python pruebas/carga/resumir_capacidad.py pruebas/resultados/<inicio>-capacidad

Lee <base>-contenedores.csv, <base>-host.csv, <base>-oom.log y, si existe, <base>-bloques.csv (de
muestrear_capacidad.sh) y escribe <base>-resumen.md. Se aprueba si:
- hay 0 eventos oom (docker events y memory.events) y RestartCount no cambia en ningún contenedor;
- la memoria anon de cada nodo de Cassandra queda por debajo de ~1.9 GiB;
- MemAvailable del host nunca baja de 500 MB y no se usa swap;
- el p95 de la CPU del host (us + sy + st) es menor al 75 %;
- el lag mínimo de cada consumidor en los últimos 10 minutos es como máximo el mínimo de los minutos 1 a 10
  más 1,000 (criterio del lag cambiado el 21-nov-2026 por decisión de André; ver NOTA_LAG);
- cada consumidor pasa menos de la mitad del tiempo drenando (de <base>-bloques.csv; agregado el 21-nov-2026
  por decisión de André, después de la revisión que mostró el límite del criterio del lag). La fracción solo vale
  si el consumidor escribió líneas durante toda la ventana: ningún silencio de más de 5 min al inicio, a media
  ventana ni al final.
"""

import csv
import statistics
import sys
from datetime import datetime, timedelta
from pathlib import Path

ANON_MAX = int(1.9 * 2**30)
MEM_DISPONIBLE_MIN_MB = 500
CPU_P95_MAX = 75.0
LAG_MARGEN = 1_000
VENTANA_LAG = 10        # minutos al inicio y al final que se comparan
UMBRAL_DRENADO = 256    # un tile: por debajo, el consumidor ya alcanzó al log
FRACCION_DRENANDO_MAX = 0.5   # menos de la mitad del tiempo drenando: le sobra al menos el doble de capacidad
SILENCIO_MAX_S = 300          # el mismo margen de ultimo_lag: 5 min > 184 s, el mayor hueco entre checkpoints medido
CAUSA_SILENCIO = ("el consumidor dejó de reportar o el log no publicó (buscar log_congelado en sus líneas); "
                  "la fracción no cubre la ventana")
LOGS = ("elephant2027h1", "parcelyard2027h1")

NOTA_LAG = (
    "**Nota sobre el criterio del lag (cambiado el 21-nov-2026, decisión de André).** El criterio original "
    "comparaba el lag del último minuto contra el del minuto 10. En la primera compuerta en Azure "
    "(2026-11-21-2146Z) no pasó con elephant2027h1 aunque el consumidor iba al día: ese log publica a saltos "
    "(un checkpoint cada ~2 min con decenas de miles de entradas) y el consumidor los drena en segundos, así que su "
    "lag es un serrucho y comparar dos instantes depende de dónde cae la muestra. El criterio nuevo compara el "
    "mínimo de los primeros y de los últimos 10 minutos. **Límite conocido** (revisión del 21-nov): el consumidor "
    "solo vuelve a leer el tamaño del log cuando terminó lo anterior, así que su lag regresa a 0 al final de cada "
    "ciclo aunque se atrase, y el mínimo puede no verlo. Por eso André agregó ese día el criterio de la fracción "
    "del tiempo que pasa drenando: menos de 0.5. Cerca de 1 significa que casi no descansa, porque va al límite "
    "de su capacidad o se atrasa. La columna Detalle conserva el "
    "resultado del criterio original."
)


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
        criterios.append(_criterio_lag(log_id, [(int(f["minuto"]), _entero(f[f"lag_{log_id}"])) for f in host]))
    return criterios


def _criterio_lag(log_id: str, serie: list[tuple[int, int | None]]) -> tuple[str, bool, str]:
    nombre = f"lag de {log_id}: mínimo de los últimos 10 min <= mínimo de los minutos 1-10 + 1,000"
    if len(serie) < 2 * VENTANA_LAG:
        return nombre, False, f"serie corta: {len(serie)} minutos (hacen falta {2 * VENTANA_LAG})"
    inicio = [v for _, v in serie[:VENTANA_LAG] if v is not None]
    fin = [v for _, v in serie[-VENTANA_LAG:] if v is not None]
    vacias = (f"muestras vacías: {VENTANA_LAG - len(inicio)} de {VENTANA_LAG} al inicio, "
              f"{VENTANA_LAG - len(fin)} de {VENTANA_LAG} al final")
    if not inicio or not fin:
        return nombre, False, f"sin datos de lag en la ventana inicial o en la final ({vacias})"
    ok = min(fin) <= min(inicio) + LAG_MARGEN

    validos = [(m, v) for m, v in serie if v is not None]
    en_10 = next((v for m, v in validos if m >= VENTANA_LAG), None)
    final = validos[-1][1]
    original = en_10 is not None and final <= en_10 + LAG_MARGEN
    return nombre, ok, (
        f"mínimo en los minutos 1-10: {min(inicio)}; mínimo en los últimos 10: {min(fin)}; "
        f"máximo: {max(v for _, v in validos)}; {vacias}. Criterio original (final <= minuto 10 + 1,000): "
        f"minuto 10: {en_10}, final: {final}, {'pasaba' if original else 'no pasaba'}"
    )


def saltos_y_drenado(bloques: list[dict], logs: tuple[str, ...] = LOGS, desde: datetime | None = None,
                     hasta: datetime | None = None) -> dict[str, dict]:
    """Por log: saltos de tree_size, cuánto tarda el consumidor en drenarlos y qué fracción del tiempo drena.

    Un salto es un cambio de tree_size entre dos líneas "bloque" seguidas. Se drena cuando el lag baja a
    UMBRAL_DRENADO o menos; los segundos se cuentan desde el primer bloque que ve el nuevo tamaño. El consumidor
    solo vuelve a leer tree_size cuando terminó lo anterior, así que todo salto anterior al último ya se drenó:
    lo que distingue a un consumidor que va al día de uno que se atrasa es fraccion_drenando (tiempo drenando
    entre duración de la ventana; cerca de 1 = casi no descansa: va al límite o se atrasa). Con `desde` y
    `hasta`, la ventana es la de la corrida: un drenado sin terminar cuenta hasta `hasta` y silencio_final_s dice
    cuánto lleva el consumidor sin escribir líneas (un consumidor colgado deja de escribirlas). Los logs de `logs`
    sin líneas salen con filas 0."""
    resultado = {}
    for log_id in sorted({*logs, *(b["log_id"] for b in bloques)}):
        filas = [b for b in bloques if b["log_id"] == log_id]
        saltos: list[datetime] = []
        tamanos: list[int] = []
        drenados: list[float] = []
        ocupado = 0.0
        pendiente = None   # hora en que empezó el drenado que todavía no termina
        for previa, b in zip([None, *filas], filas):
            hora, tree_size, lag = datetime.fromisoformat(b["ts"]), int(b["tree_size"]), int(b["lag"])
            if previa is None and lag > UMBRAL_DRENADO:
                pendiente = hora                      # la ventana empezó a media ráfaga
            if previa is not None and tree_size != int(previa["tree_size"]):
                saltos.append(hora)
                tamanos.append(tree_size - int(previa["tree_size"]))
                if pendiente is None:
                    pendiente = hora
            if pendiente is not None and lag <= UMBRAL_DRENADO:
                segundos = (hora - pendiente).total_seconds()
                if saltos and saltos[-1] >= pendiente:
                    drenados.append((hora - saltos[-1]).total_seconds())
                ocupado += segundos
                pendiente = None
        en_curso = pendiente is not None
        ultima = datetime.fromisoformat(filas[-1]["ts"]) if filas else None
        final = hasta or ultima
        if en_curso:
            ocupado += (final - pendiente).total_seconds()
        inicial = desde or (datetime.fromisoformat(filas[0]["ts"]) if filas else None)
        duracion = (final - inicial).total_seconds() if final and inicial else 0.0
        entre = [(b - a).total_seconds() for a, b in zip(saltos, saltos[1:])]
        resultado[log_id] = {
            "filas": len(filas),
            "saltos": len(saltos),
            "en_curso": en_curso,
            "drenado_mediana_s": statistics.median(drenados) if drenados else None,
            "drenado_max_s": max(drenados) if drenados else None,
            "entre_saltos_mediana_s": statistics.median(entre) if entre else None,
            "entradas_por_salto_mediana": statistics.median(tamanos) if tamanos else None,
            "fraccion_drenando": round(ocupado / duracion, 3) if duracion else None,
            "silencio_inicial_s": ((datetime.fromisoformat(filas[0]["ts"]) - desde).total_seconds()
                                   if desde and filas else None),
            "silencio_final_s": (hasta - ultima).total_seconds() if hasta and ultima else None,
            "hueco_max_s": max(((datetime.fromisoformat(b["ts"]) - datetime.fromisoformat(a["ts"])).total_seconds()
                                for a, b in zip(filas, filas[1:])), default=None),
        }
    return resultado


def criterios_drenado(por_log: dict[str, dict] | None) -> list[tuple[str, bool, str]]:
    """Un criterio por log: fracción del tiempo drenando < FRACCION_DRENANDO_MAX. Sin líneas "bloque" (o sin
    <base>-bloques.csv) no pasa: una fracción de 0 por no haber hecho nada no es estar al día. Tampoco si pasaron
    más de SILENCIO_MAX_S sin líneas al inicio, entre dos líneas o al final de la ventana: ese tiempo contaría como
    descanso y diluiría la fracción. El consumidor solo escribe líneas cuando escribe bloques, así que el silencio
    puede ser suyo (muerto, colgado, recreado) o del log (no publicó); los dos casos piden repetir la compuerta."""
    criterios = []
    for log_id in LOGS:
        nombre = f"{log_id}: fracción del tiempo drenando < {FRACCION_DRENANDO_MAX}"
        r = (por_log or {}).get(log_id)
        if por_log is None:
            criterios.append((nombre, False, "falta <base>-bloques.csv"))
        elif not r or not r["filas"] or r["fraccion_drenando"] is None:
            criterios.append((nombre, False, "sin líneas \"bloque\" del consumidor en la ventana"))
        elif (r.get("silencio_inicial_s") or 0) > SILENCIO_MAX_S:
            criterios.append((nombre, False, f"sin líneas en los primeros {r['silencio_inicial_s']:.0f} s: "
                                             f"{CAUSA_SILENCIO}"))
        elif (r.get("hueco_max_s") or 0) > SILENCIO_MAX_S:
            criterios.append((nombre, False, f"sin líneas durante {r['hueco_max_s']:.0f} s a media ventana: "
                                             f"{CAUSA_SILENCIO}"))
        elif (r.get("silencio_final_s") or 0) > SILENCIO_MAX_S:
            criterios.append((nombre, False, f"sin líneas en los últimos {r['silencio_final_s']:.0f} s: "
                                             f"{CAUSA_SILENCIO}"))
        else:
            criterios.append((nombre, r["fraccion_drenando"] < FRACCION_DRENANDO_MAX,
                              f"{r['fraccion_drenando']} ({r['saltos']} saltos)"))
    return criterios


def main(argv: list[str]) -> None:
    base = Path(argv[1])
    with open(f"{base}-contenedores.csv", newline="") as f:
        contenedores = list(csv.DictReader(f))
    with open(f"{base}-host.csv", newline="") as f:
        host = list(csv.DictReader(f))
    eventos_oom = [l for l in Path(f"{base}-oom.log").read_text().splitlines() if l.strip()]
    ruta_bloques = Path(f"{base}-bloques.csv")
    por_log = None
    if ruta_bloques.exists():
        with open(ruta_bloques, newline="") as f:
            desde = datetime.fromisoformat(host[0]["ts"].replace("Z", "+00:00"))
            hasta = datetime.fromisoformat(host[-1]["ts"].replace("Z", "+00:00")) + timedelta(seconds=60)
            por_log = saltos_y_drenado(list(csv.DictReader(f)), desde=desde, hasta=hasta)
    criterios = evaluar(contenedores, host, eventos_oom) + criterios_drenado(por_log)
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
        "",
        NOTA_LAG,
    ]
    if por_log is not None:
        lineas += [
            "",
            "## Saltos del log y drenado",
            "",
            f"De `{ruta_bloques.name}` (las líneas \"bloque\" de cada consumidor). Un salto es un cambio de "
            f"`tree_size`; se drena cuando el lag baja a {UMBRAL_DRENADO} o menos (un tile). Los segundos se "
            "cuentan desde el primer bloque que ve el nuevo tamaño. La fracción del tiempo drenando decide uno de "
            f"los criterios (< {FRACCION_DRENANDO_MAX}): cerca de 1 significa que el consumidor casi no descansa, "
            "porque va al límite o se atrasa. La fracción solo vale si hubo líneas durante toda la ventana: con más de "
            f"{SILENCIO_MAX_S} s sin líneas al inicio, a media ventana o al final, el criterio no pasa (el mayor hueco "
            "entre checkpoints medido es ~3 min en elephant).",
            "",
            "| Log | Líneas | Saltos | Drenado: mediana / máximo (s) | Entre saltos: mediana (s) "
            "| Entradas por salto: mediana | Fracción del tiempo drenando | Sin líneas: al inicio / mayor hueco / al terminar (s) |",
            "|---|---|---|---|---|---|---|---|",
            *[f"| {log_id} | {r['filas']} | {r['saltos']}{' (drenando al terminar)' if r['en_curso'] else ''} "
              f"| {r['drenado_mediana_s']} / {r['drenado_max_s']} | {r['entre_saltos_mediana_s']} "
              f"| {r['entradas_por_salto_mediana']} | {r['fraccion_drenando']} "
              f"| {r['silencio_inicial_s']} / {r['hueco_max_s']} / {r['silencio_final_s']} |"
              for log_id, r in por_log.items()],
        ]
    Path(f"{base}-resumen.md").write_text("\n".join(lineas) + "\n")
    print("\n".join(lineas))


if __name__ == "__main__":
    main(sys.argv)
