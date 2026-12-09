# Compuerta de capacidad: 2026-12-09-1643Z-capacidad

Minutos muestreados: 60. Del 2026-12-09T16:43:36Z al 2026-12-09T17:42:36Z (UTC).

| Criterio | Resultado | Detalle |
|---|---|---|
| 0 eventos oom y RestartCount sin cambios | pasa | docker events: 0; oom_kill en cgroups: ninguno; reinicios que cambiaron: ninguno |
| anon de cada nodo de Cassandra < 1.9 GiB | pasa | huella-cassandra-1-1: 1.57 GiB, huella-cassandra-2-1: 1.56 GiB, huella-cassandra-3-1: 1.57 GiB |
| MemAvailable >= 500 MB y sin swap | pasa | mínimo 10170 MB; swap máximo 0 MB |
| p95 de CPU (us + sy + st) < 75 % | pasa | p95 48.0 %; mediana 21.0 %; máximo 51.0 %; st máximo 0 % |
| lag de elephant2027h1: mínimo de los últimos 10 min <= mínimo de los minutos 1-10 + 1,000 | pasa | mínimo en los minutos 1-10: 0; mínimo en los últimos 10: 0; máximo: 35501; muestras vacías: 0 de 10 al inicio, 0 de 10 al final. Criterio original (final <= minuto 10 + 1,000): minuto 10: 0, final: 0, pasaba |
| lag de parcelyard2027h1: mínimo de los últimos 10 min <= mínimo de los minutos 1-10 + 1,000 | pasa | mínimo en los minutos 1-10: 12; mínimo en los últimos 10: 5; máximo: 3773; muestras vacías: 0 de 10 al inicio, 0 de 10 al final. Criterio original (final <= minuto 10 + 1,000): minuto 10: 3557, final: 5, pasaba |
| elephant2027h1: fracción del tiempo drenando < 0.5 | pasa | 0.253 (33 saltos) |
| parcelyard2027h1: fracción del tiempo drenando < 0.5 | pasa | 0.31 (422 saltos) |

**Veredicto: aprobada.**

**Nota sobre el criterio del lag (cambiado el 21-nov-2026, decisión de André).** El criterio original comparaba el lag del último minuto contra el del minuto 10. En la primera compuerta en Azure (2026-11-21-2146Z) no pasó con elephant2027h1 aunque el consumidor iba al día: ese log publica a saltos (un checkpoint cada ~2 min con decenas de miles de entradas) y el consumidor los drena en segundos, así que su lag es un serrucho y comparar dos instantes depende de dónde cae la muestra. El criterio nuevo compara el mínimo de los primeros y de los últimos 10 minutos. **Límite conocido** (revisión del 21-nov): el consumidor solo vuelve a leer el tamaño del log cuando terminó lo anterior, así que su lag regresa a 0 al final de cada ciclo aunque se atrase, y el mínimo puede no verlo. Por eso André agregó ese día el criterio de la fracción del tiempo que pasa drenando: menos de 0.5. Cerca de 1 significa que casi no descansa, porque va al límite de su capacidad o se atrasa. La columna Detalle conserva el resultado del criterio original.

## Saltos del log y drenado

De `2026-12-09-1643Z-capacidad-bloques.csv` (las líneas "bloque" de cada consumidor). Un salto es un cambio de `tree_size`; se drena cuando el lag baja a 256 o menos (un tile). Los segundos se cuentan desde el primer bloque que ve el nuevo tamaño. La fracción del tiempo drenando decide uno de los criterios (< 0.5): cerca de 1 significa que el consumidor casi no descansa, porque va al límite o se atrasa. La fracción solo vale si hubo líneas durante toda la ventana: con más de 300 s sin líneas al inicio, a media ventana o al final, el criterio no pasa (el mayor hueco entre checkpoints medido es ~3 min en elephant).

| Log | Líneas | Saltos | Drenado: mediana / máximo (s) | Entre saltos: mediana (s) | Entradas por salto: mediana | Fracción del tiempo drenando | Sin líneas: al inicio / mayor hueco / al terminar (s) |
|---|---|---|---|---|---|---|---|
| elephant2027h1 | 3206 | 33 | 31.0 / 49.0 | 117.5 | 28777 | 0.253 | 0.0 / 166.0 / 133.0 |
| parcelyard2027h1 | 3370 | 422 | 2.0 / 18.0 | 8.0 | 1825.5 | 0.31 | 3.0 / 7.0 / 2.0 |
