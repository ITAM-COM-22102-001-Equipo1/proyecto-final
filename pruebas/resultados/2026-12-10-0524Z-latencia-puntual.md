# Latencia de las consultas puntuales: 2026-12-10 05:24 a 05:24 UTC

Método: como `analista`, con `LOCAL_QUORUM`, sentencias preparadas y lecturas secuenciales. Cada consulta se calienta y luego se mide 1000 veces con `perf_counter` en el cliente. `por_dominio` usa 176 dominios oficiales del catálogo (`LIMIT 20`); `entradas` y `checkpoints`, los 4 logs de `checkpoints`, con idx al azar en las últimas 20 h. Percentiles con `statistics.quantiles(n=100, method="inclusive")`.

| Consulta | Lecturas | Con filas | Filas | p50 (ms) | p95 (ms) | p99 (ms) | Máximo (ms) |
|---|---|---|---|---|---|---|---|
| `por_dominio` | 1000 | 252 | 889 | 1.57 | 5.93 | 41.83 | 104.18 |
| `entradas` | 1000 | 1000 | 1000 | 2.59 | 8.69 | 14.12 | 45.34 |
| `checkpoints` | 1000 | 1000 | 1000 | 1.82 | 9.20 | 13.07 | 23.47 |

Ningún p99 pasa de 100 ms.
