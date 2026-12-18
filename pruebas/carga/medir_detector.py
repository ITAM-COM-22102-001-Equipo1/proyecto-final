"""Mide cuánto CPU gasta `Detector.candidatos` por evento, con certificados reales de los fixtures (Plan 2, Tarea 3).

    uv run python -m pruebas.carga.medir_detector [--rondas 20]

Pasa el tile de ParcelYard y las entradas de Elephant por el detector con el catálogo en uso y escribe la
media y el p95 por evento en pruebas/resultados/. Presupuesto del plan: ≤ 300 µs por evento. El reporte
solo trae agregados: ningún dominio.
"""

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from deteccion.detector import cargar_detector
from ingesta.parser import parse_rfc6962, parse_tile, to_event

FIXTURES = Path(__file__).parents[1] / "fixtures"
RESULTADOS = Path(__file__).parents[1] / "resultados"
PRESUPUESTO_US = 300


def eventos_de_fixtures() -> list:
    ahora = datetime.now(timezone.utc)
    tile = parse_tile((FIXTURES / "parcelyard2027h1_tile_3214213.bin").read_bytes(), 3214213)
    elephant = json.loads((FIXTURES / "elephant2027h1_entries.json").read_text())
    rfc = [parse_rfc6962(e, elephant["start"] + i) for i, e in enumerate(elephant["entries"])]
    return [to_event(r, "parcelyard2027h1", ahora) for r in tile] + [to_event(r, "elephant2027h1", ahora) for r in rfc]


def medir(eventos: list, rondas: int) -> dict:
    detector = cargar_detector()
    for ev in eventos:  # calentamiento: cachés de tldextract y de rapidfuzz
        detector.candidatos(ev)
    tiempos_us, candidatos = [], 0
    for _ in range(rondas):
        for ev in eventos:
            inicio = time.perf_counter_ns()
            cs = detector.candidatos(ev)
            tiempos_us.append((time.perf_counter_ns() - inicio) / 1000)
            candidatos += len(cs)
    tiempos_us.sort()
    return {
        "detector_version": detector.version,
        "eventos": len(eventos),
        "sans": sum(len(ev.sans) for ev in eventos),
        "rondas": rondas,
        "media_us": statistics.fmean(tiempos_us),
        "p50_us": tiempos_us[len(tiempos_us) // 2],
        "p95_us": tiempos_us[int(len(tiempos_us) * 0.95)],
        "max_us": tiempos_us[-1],
        "candidatos_por_ronda": candidatos // rondas,
    }


def reporte(r: dict, fecha: str) -> str:
    veredicto = "dentro" if r["p95_us"] <= PRESUPUESTO_US else "FUERA"
    return "\n".join([
        f"# Costo del detector por evento ({fecha})",
        "",
        f"`uv run python -m pruebas.carga.medir_detector --rondas {r['rondas']}` en la Mac de desarrollo, "
        f"catálogo `{r['detector_version']}`.",
        f"Entrada: {r['eventos']} certificados reales de los fixtures (tile de ParcelYard y entradas de Elephant), "
        f"{r['sans']} SANs en total, {r['rondas']} rondas.",
        "",
        "| Métrica | µs por evento |",
        "|---|---|",
        f"| media | {r['media_us']:.1f} |",
        f"| p50 | {r['p50_us']:.1f} |",
        f"| p95 | {r['p95_us']:.1f} |",
        f"| máximo | {r['max_us']:.1f} |",
        "",
        f"Presupuesto del plan: ≤ {PRESUPUESTO_US} µs por evento → **{veredicto}** del presupuesto (p95).",
        f"Candidatos por ronda: {r['candidatos_por_ronda']} (solo el conteo; los dominios no se reportan).",
        "",
    ])


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--rondas", type=int, default=20)
    opciones = args.parse_args(argv)
    r = medir(eventos_de_fixtures(), opciones.rondas)
    fecha = datetime.now().strftime("%Y-%m-%d")
    RESULTADOS.mkdir(parents=True, exist_ok=True)
    salida = RESULTADOS / f"{fecha}-costo-detector.md"
    salida.write_text(reporte(r, fecha))
    print(f"media {r['media_us']:.1f} µs, p95 {r['p95_us']:.1f} µs, máx {r['max_us']:.1f} µs → {salida}")
    return 0 if r["p95_us"] <= PRESUPUESTO_US else 1


if __name__ == "__main__":
    sys.exit(main())
