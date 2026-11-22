"""Mide cuántos eventos por segundo entrega cada log (rúbrica, etapa 1).

Usa la hora firmada de cada cabeza del log (el STH de RFC 6962 o la firma del checkpoint), no el reloj
local: Elephant publica un STH nuevo cada ~2 minutos, así que leerlo cada minuto con el reloj daría
"0, 0, 550…". Las tasas se calculan en ventanas de al menos 120 s entre cabezas distintas.

    caffeinate -i uv run python -m pruebas.carga.medir_tasa --minutos 60
"""

import argparse
import csv
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from ingesta.logs import CTLog, cargar_logs

RESULTADOS = Path(__file__).parents[1] / "resultados"


def medir(logs: dict[str, CTLog], lecturas: int, intervalo_s: float = 30, dormir=time.sleep) -> list[dict]:
    """Lecturas crudas: una por log cada `intervalo_s` segundos. Una lectura fallida se reporta y se omite."""
    filas = []
    for i in range(lecturas):
        for log_id, log in logs.items():
            try:
                tree_size, sth_ms = log.cabeza()
            except (httpx.HTTPError, ValueError) as e:
                print(f"{log_id}: lectura fallida ({e})", file=sys.stderr)
                continue
            leido_en = datetime.now(timezone.utc).isoformat(timespec="seconds")
            filas.append({"log_id": log_id, "leido_en": leido_en, "tree_size": tree_size, "sth_ms": sth_ms})
        if i < lecturas - 1:
            dormir(intervalo_s)
    return filas


def ventanas(lecturas: list[dict], minimo_s: float = 120) -> list[dict]:
    """Tasas entre cabezas distintas separadas al menos `minimo_s`. Un STH repetido no cuenta como 0."""
    cabezas: dict[str, dict[int, int]] = {}
    for f in lecturas:
        cabezas.setdefault(f["log_id"], {})[f["sth_ms"]] = f["tree_size"]
    filas = []
    for log_id, por_ms in cabezas.items():
        orden = sorted(por_ms.items())
        inicio_ms, inicio_size = orden[0]
        for ms, size in orden[1:]:
            segundos = (ms - inicio_ms) / 1000
            if segundos >= minimo_s:
                entradas = size - inicio_size
                filas.append({"log_id": log_id, "desde_ms": inicio_ms, "hasta_ms": ms, "segundos": segundos,
                              "entradas": entradas, "eventos_por_segundo": entradas / segundos})
                inicio_ms, inicio_size = ms, size
    return filas


def resumen(ventanas_: list[dict]) -> dict[str, dict]:
    tasas: dict[str, list[float]] = {}
    for v in ventanas_:
        tasas.setdefault(v["log_id"], []).append(v["eventos_por_segundo"])
    salida = {}
    for log_id, t in tasas.items():
        p95 = statistics.quantiles(t, n=20, method="inclusive")[18] if len(t) > 1 else t[0]
        salida[log_id] = {"media": statistics.fmean(t), "mediana": statistics.median(t), "p95": p95,
                          "minimo": min(t), "ventanas": len(t)}
    return salida


def cobertura(lecturas: list[dict], esperadas: int, log_ids: list[str]) -> dict[str, dict]:
    """Lecturas exitosas de cada log contra las esperadas, y de qué hora a qué hora hubo datos (UTC).

    Un log sin ninguna lectura aparece con 0: si no, desaparecería del resumen sin aviso.
    """
    horas: dict[str, list[str]] = {log_id: [] for log_id in log_ids}
    for f in lecturas:
        horas.setdefault(f["log_id"], []).append(f["leido_en"])
    return {
        log_id: {"exitosas": len(h), "esperadas": esperadas,
                 "desde": min(h)[11:16] if h else None, "hasta": max(h)[11:16] if h else None}
        for log_id, h in horas.items()
    }


def _escribir(filas: list[dict], ruta: Path) -> None:
    with ruta.open("w", newline="") as f:
        escritor = csv.DictWriter(f, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)


def _markdown(res: dict[str, dict], cob: dict[str, dict], inicio: datetime, fin: datetime, minutos: int) -> str:
    lineas = [
        f"# Tasa del stream: {inicio:%Y-%m-%d %H:%M} a {fin:%H:%M} UTC ({minutos} min)",
        "",
        "Método: hora firmada de cada cabeza del log (STH o checkpoint), ventanas de al menos 120 s.",
        "",
        "| Log | Media (ev/s) | Mediana | p95 | Mínimo | Ventanas |",
        "|---|---|---|---|---|---|",
    ]
    for log_id, r in sorted(res.items()):
        lineas.append(f"| `{log_id}` | {r['media']:.1f} | {r['mediana']:.1f} | {r['p95']:.1f} | {r['minimo']:.1f} | {r['ventanas']} |")
    lineas += ["", f"**Total (suma de medias): {sum(r['media'] for r in res.values()):.1f} eventos por segundo.**", "",
               "Cobertura: lecturas exitosas contra las esperadas, y el periodo con datos (UTC).", "",
               "| Log | Lecturas | Periodo con datos |", "|---|---|---|"]
    for log_id, c in sorted(cob.items()):
        periodo = f"{c['desde']} a {c['hasta']}" if c["exitosas"] else "sin datos"
        lineas.append(f"| `{log_id}` | {c['exitosas']} de {c['esperadas']} | {periodo} |")
    if any(c["exitosas"] < 0.9 * c["esperadas"] for c in cob.values()):
        lineas += ["", "**Corrida incompleta: algún log tiene menos del 90 % de las lecturas esperadas. "
                       "No usar como medición oficial.**"]
    lineas.append("")
    return "\n".join(lineas)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Mide eventos por segundo de cada log de CT")
    parser.add_argument("--minutos", type=int, default=60)
    parser.add_argument("--intervalo", type=float, default=30, help="segundos entre lecturas")
    parser.add_argument("--salida", type=Path, default=RESULTADOS)
    args = parser.parse_args(argv)

    logs = cargar_logs()
    esperadas = int(args.minutos * 60 / args.intervalo) + 1
    inicio = datetime.now(timezone.utc)
    lecturas = medir(logs, lecturas=esperadas, intervalo_s=args.intervalo)
    fin = datetime.now(timezone.utc)
    v = ventanas(lecturas)
    if not v:
        sys.exit("No hubo dos cabezas separadas al menos 120 s: mide más tiempo.")
    res = resumen(v)
    args.salida.mkdir(parents=True, exist_ok=True)
    prefijo = args.salida / f"{inicio:%Y-%m-%d-%H%M}Z-tasa"
    _escribir(lecturas, prefijo.with_name(prefijo.name + "-lecturas.csv"))
    _escribir(v, prefijo.with_name(prefijo.name + "-ventanas.csv"))
    texto = _markdown(res, cobertura(lecturas, esperadas, list(logs)), inicio, fin, args.minutos)
    prefijo.with_name(prefijo.name + "-resumen.md").write_text(texto)
    print(texto)


if __name__ == "__main__":
    main()
