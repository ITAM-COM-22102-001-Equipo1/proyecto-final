# Costo del detector por evento (2026-12-02)

`uv run python -m pruebas.carga.medir_detector --rondas 20` en la Mac de desarrollo, catálogo `0.1.0+e4163e6b`.
Entrada: 260 certificados reales de los fixtures (tile de ParcelYard y entradas de Elephant), 541 SANs en total, 20 rondas.

| Métrica | µs por evento |
|---|---|
| media | 29.2 |
| p50 | 22.3 |
| p95 | 99.3 |
| máximo | 133.2 |

Presupuesto del plan: ≤ 300 µs por evento → **dentro** del presupuesto (p95).
Candidatos por ronda: 0 (solo el conteo; los dominios no se reportan).
