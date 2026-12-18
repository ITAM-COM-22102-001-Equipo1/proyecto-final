# Ingesta y análisis a la vez: la corrida final (2026-12-18, 05:31 a 05:35 UTC)

Solo conteos. Mientras la ingesta real seguía con sus cuatro consumidores, en la misma VM se cargó el grafo final a Neo4j, corrieron las 37 pruebas de Neo4j, las cinco consultas y el export. Un muestreo cada 10 segundos guardó la memoria disponible (`free -m`), el atraso de cada consumidor (campo `lag` de su último registro) y los reinicios de los siete contenedores ([CSV](2026-12-18-0531Z-cargas-simultaneas.csv)). El atraso de los dos últimos días sale de los registros de los consumidores.

| Paso (UTC) | Inicio | Fin |
|---|---|---|
| Carga del grafo, en escritura ([reporte](2026-12-18-0531Z-carga-neo4j.md)) | 05:31:53 | 05:33:09 |
| Pruebas de Neo4j, en solo lectura ([salida](2026-12-18-0531Z-pruebas-neo4j.txt)) | 05:33:09 | 05:34:17 |
| Consultas y export ([reporte](2026-12-18-consultas.md)) | 05:34:24 | 05:34:37 |

| Medida | Resultado |
|---|---|
| Muestras | 20, de 05:31:32 a 05:34:45 |
| Memoria disponible, mínimo | 7,814 MB |
| Reinicios de contenedores | 0 |
| Atraso máximo durante el análisis, `elephant2027h1` | 20,594 entradas (43,731 en las dos horas anteriores) |
| Atraso máximo durante el análisis, `parcelyard2027h1` | 1,829 entradas (2,010 en las dos horas anteriores) |
| Atraso máximo durante el análisis, `elephant2027h2` | 2,646 entradas (5,474 en las dos horas anteriores) |
| Atraso máximo durante el análisis, `parcelyard2027h2` | 210 entradas (230 en las dos horas anteriores) |
| Errores transitorios durante el análisis | 8, todos de `elephant2027h1` (HTTP 503 del log de Sectigo) |

El atraso de `elephant2027h1` no lo causó el análisis: el log de Sectigo respondía HTTP 503 unas 70 veces por hora desde por lo menos las 22:00 UTC del 17-dic, y el consumidor repetía el bloque. En la columna del CSV sale «NA» cuando el último registro de ese consumidor era uno de esos errores y no un bloque. El verificador no encontró faltantes en la ventana.

Es una muestra de unos tres minutos, no una hora: dice que la carga real del grafo y las consultas caben junto a la ingesta, no cuánto aguantan juntas por más tiempo.
