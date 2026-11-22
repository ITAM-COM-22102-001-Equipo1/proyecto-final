# Partición más grande de `por_dominio` (D8): producción en la VM (2026-11-22, 18:16 a 18:25 UTC)

Clúster de producción: 3 nodos de Cassandra 5.0.9 con RF 3, TTL de 24 h y TWCS de 1 hora. La ingesta real de los dos logs corría desde el 21-nov a las 21:43 UTC (~20.5 h; la partición de un día todavía no está completa porque nada ha caducado). Primero `nodetool flush ct por_dominio` y luego `nodetool tablehistograms ct por_dominio` y `nodetool tablestats ct.por_dominio` en los 3 nodos. Las lecturas se hicieron como `analista`, con `LOCAL_QUORUM`.

| Medida | Valor |
|---|---|
| Fragmento más grande de una partición en una SSTable (Max; ~1 h de TWCS) | ≤ 7,007,506 B (6.7 MiB), ≤ 219,342 celdas; igual en los 3 nodos |
| Partición de un día, estimada (Max × 24) | ≤ ~168 MB (160 MiB) |
| Tamaño de partición: mediana / p99 | 179 B / 642 B |
| Particiones (estimado de Cassandra, por nodo) | ~9.26 millones |
| Espacio de `por_dominio` por nodo | ~2.09 GB |
| SSTables de `por_dominio` por nodo | 22 a 24 |

Los valores de `tablehistograms` son el límite superior de la cubeta del histograma, no el tamaño exacto.

## El dominio caliente

`nodetool toppartitions` (30 s de escrituras en cassandra-1) dio como dominio más escrito uno de un proveedor de hosting: 565 escrituras, 10 veces más que el segundo. No se publica el nombre. Lo que mide su partición:

| Medida | Dominio caliente | Comparación (5.º más escrito) |
|---|---|---|
| Filas en la partición (~20.5 h de ingesta) | 344,576 | 63,166 |
| Filas en una franja de 1 h de `not_before` (hace 3 a 2 h) | 16,353 en 0.17 s | 4,028 en 0.22 s |
| `LIMIT 100`, 15 lecturas: mediana / p90 / máximo | 6.9 / 16.4 / 18.7 ms | 3.0 / 4.0 / 5.7 ms |
| Leer la partición completa, de 5,000 en 5,000 | 5.7 s (60,540 filas/s) | 0.9 s |
| SSTables que la contienen (cassandra-1 / 2 / 3) | 24 / 22 / 22 | |

~16,800 filas por hora × ~415 B por fila da ~7 MB por hora, consistente con el Max: probablemente el fragmento más grande es de este dominio. En un día completo serían ~400,000 filas.

Nota de una primera corrida: la franja de la última hora de `not_before` salió vacía para el dominio caliente porque su emisor fecha `not_before` una hora antes de emitir; por eso la franja medida es la de hace 3 a 2 h. En esa misma corrida una lectura `LIMIT 100` del dominio de comparación tardó 1.5 s una sola vez; no se repitió en las 15 lecturas siguientes.

## Resultado

**Por debajo del umbral.** Según D8b, el umbral de ~100 MB se compara con el fragmento de una hora, y ≤ 7.0 MB queda unas 14 veces abajo (en dev fueron 14.5 MB con un solo nodo y 79 minutos de datos, ver `2026-11-18-particion-por-dominio.md`). Las lecturas del dominio caliente no son lentas: la primera página tarda ~7 ms aunque cada lectura combine ~22 SSTables (TWCS reparte la partición en una ventana por hora), y la partición completa de un día se lee en ~6 s. No hace falta la migración `002` (partir `por_dominio` por hora).
