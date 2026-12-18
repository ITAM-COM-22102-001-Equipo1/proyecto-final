# Limpieza del stream de señales y componentes (2026-12-18 05:42Z)

Plan 3, Tarea 3. Solo conteos: ningún dominio ni certificado. Generado con `python -m procesamiento.campanas --resumen`. Un conteo de 1 a 4 sale «<5» y uno que una resta despejaría sale «x» (`analisis.supresion`).

## Filas de `senales`

| medida | valor |
|---|---|
| filas leídas | 13588 |
| filas con nivel «mencion» | 10261 |
| filas con nivel «senal» | 3327 |
| filas con `detector_version` 0.2.0+efb62258 | 13588 |
| certificados después de colapsar | 13052 |
| duplicados colapsados por certificado | 536 |
| filas con fechas inválidas | 0 |
| SAN descartados | 0 |

## Certificados excluidos de las aristas

Sufijos en `exclusiones_wcc.txt`: 1. Máximo de claves por certificado: 10 (propuesta D37).

| medida | valor |
|---|---|
| motivo plataforma | 248 |
| motivo exclusion | <5 |
| motivo multiinquilino | 141 |

## Cobertura (`conteos_bucket`, todos los buckets completos)

| medida | valor |
|---|---|
| logs | <5 |
| buckets | 15103 |
| esperados | 989691648 |
| faltantes | 48039 |
| parse_errors | 0 |

## Componentes

Tamaño = dominios con señal; los SAN sin señal unen pero no cuentan.

| medida | valor |
|---|---|
| dominios con señal | 1779 |
| componentes | 1741 |
| aristas por certificado | 228 |
| aristas por llave | 13 |
| tamaños mayores (solo de 5 o más) | 1741 de menos de 5 |
| componentes con más de 200 (D32) | 0 |

## Llaves compartidas (para D32/D37)

Tope de dominios por llave: 10 (D32/D37, decidido por André el 13-dic). Umbral de las reglas del catálogo: 4. Una fila «senal» que llega al umbral solo por `llave_repetida` en una llave que pasa del tope cuenta como mención en todo el reporte (las llaves se cuentan sobre lo leído, antes del recuento).

| medida | valor |
|---|---|
| llaves con más de 10 dominios con señal (no unen) | <5 |
| filas «senal» que llegan al umbral solo por una llave compartida (cuentan como mención) | 4197 |
| filas «senal» en un certificado con un SAN de gob.mx (cuentan como mención, probablemente oficial) | 11 |
| dominios con señal en el mayor grupo de una sola llave (antes del recuento) | 3513 |
| componentes unidos solo por aristas por llave | 6 |
| dominios del componente mayor que bajan del umbral sin `llave_repetida` | 0 |
