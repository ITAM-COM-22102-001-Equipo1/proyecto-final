# Costo del detector por evento (2026-12-02)

`uv run python -m pruebas.carga.medir_detector --rondas 20` en la Mac de desarrollo, catálogo `0.1.0+8a0dd942`.
Entrada: 260 certificados reales de los fixtures (tile de ParcelYard y entradas de Elephant), 541 SANs en total, 20 rondas.

| Métrica | µs por evento |
|---|---|
| media | 53.9 |
| p50 | 34.0 |
| p95 | 163.2 |
| máximo | 3990.9 |

Presupuesto del plan: ≤ 300 µs por evento → **dentro** del presupuesto (p95).
Candidatos por ronda: 0 (solo el conteo; los dominios no se reportan).
