# Capacidad de la VM durante la tasa base (2026-12-04)

Criterio de la Tarea 4 (Plan 2): el CPU no pasa del p95 de la compuerta de capacidad del 21-nov (37 %) por más de
10 puntos.

- **Muestreo:** `pruebas/carga/muestrear_capacidad.sh 90` desde las 01:29Z, una muestra por minuto. El CPU es us + sy + st
  del host, la misma medida que usó la compuerta del 21-nov.
- **Línea base:** de 01:29Z a 01:34Z (6 muestras), solo con la ingesta.
- **Corrida:** de 01:35Z a 01:57Z (23 muestras), con la ingesta y `deteccion.tasa_base --horas 24 --fraccion 0.25`.
  Leyó 9,992,039 filas de `entradas` en 22.8 minutos.
- **Datos crudos:** `2026-12-04-0129Z-capacidad-host.csv` y `2026-12-04-0129Z-capacidad-contenedores.csv`.

| Medida | Línea base | Corrida | Referencia |
|---|---|---|---|
| CPU p95 | 42 % | 67 % | Tarea 4: ≤ 47 % → **no pasa** |
| CPU mediana | 20 % | 43 % | |
| CPU máximo | 42 % | 68 % | Compuerta del 21-nov: p95 < 75 % → pasa |
| st y wa máximos | 0 % y 1 % | 0 % y 1 % | |
| MemAvailable mínimo | 10,201 MB | 9,846 MB | |
| Lag máximo, elephant2027h1 | 34,527 | 26,680 | El lag no creció |
| Lag máximo, parcelyard2027h1 | 2,901 | 2,635 | |
| Memoria anónima máxima por nodo de Cassandra | | 1.55, 1.53 y 1.55 GiB | Compuerta: < 1.9 GiB. Sin oom_kill ni reinicios |

## Lectura

El exceso de CPU viene de que la corrida es un barrido completo de un día, y se hace una sola vez:

- **Lectura:** 10 millones de filas en 23 minutos, unas 7,300 por segundo. Es cerca de 15 veces el ritmo de la
  ingesta.
- **El propio script:** 88.1 µs por evento son unos 880 s de CPU. Equivale al 64 % de un núcleo, unos 16 puntos de la
  VM de 4 vCPU.

La ingesta no se atrasó y la memoria quedó dentro de la compuerta.

El detector dentro del consumidor, el de la Tarea 6, cuesta del orden de 88 µs × ~470 eventos/s, unos 4 % de un
núcleo. Su compuerta es la de la Tarea 7 (60 minutos con el detector encendido).

Si la tasa base se repite después de la calibración (Tarea 5), conviene correrla con `--fraccion 0.1`, o de noche.
