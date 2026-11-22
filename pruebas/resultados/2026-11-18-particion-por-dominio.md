# Partición más grande de `por_dominio` (D8): dev en la Mac (2026-11-18, 00:56 a 02:15 UTC)

Los consumidores de los dos logs corrieron 79 minutos desde la punta (el 17-nov de 18:56 a 20:15, hora del centro de México) contra Cassandra 5.0.9 de un nodo, con el TTL de dev de 7200 s y TWCS de 1 hora. Al final se corrieron `nodetool flush ct por_dominio` y `nodetool tablehistograms ct por_dominio`.

| Medida | Valor |
|---|---|
| Fragmento más grande de una partición en una SSTable (Max; ~1 h de TWCS) | 14,530,764 B (13.9 MiB), 152,321 celdas |
| Partición de un día, estimada (Max × 24) | ~349 MB (332.6 MiB) |
| Tamaño de partición: mediana / p99 | 179 B / 535 B |
| Particiones (estimado de Cassandra) | 739,091 |
| Escrituras en `por_dominio` | 1,915,449 |
| Reinicios de los consumidores | 0 y 0 |

Resultado: **por debajo del umbral**. Según D8b, el umbral de ~100 MB se compara con el fragmento de una hora, y 14.5 MB queda unas 7 veces abajo. No hace falta la migración `002` (partir `por_dominio` por hora). El tamaño de un día solo se documenta. En la Tarea 7 se repite la medición en la VM.

Salvedad: los consumidores no se mantuvieron siempre en la punta.

- Elephant procesó el 97 % de lo que creció su log (840,448 de 865,463 entradas) y ParcelYard el 87 % (992,256 de 1,135,587). Al cerrar iban 25,463 y 143,781 entradas atrás.
- Hubo errores transitorios del lado de los logs: 504 y lecturas lentas en Elephant, y conexiones cortadas en ParcelYard. Cassandra dio un `WriteTimeout` al cambiar de ventana de TWCS (02:00 UTC). La red de la Mac también la usaba otra tarea de 01:30 a 02:07 UTC.
- Aun corrigiendo por el 13 % que faltó, el fragmento quedaría en ~17 MB, muy por debajo de 100 MB.
