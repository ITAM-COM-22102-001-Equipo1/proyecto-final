# Limpieza del stream de señales y componentes (2026-12-10 05:36Z)

Plan 3, Tarea 3. Solo conteos: ningún dominio ni certificado. Generado con `python -m procesamiento.campanas --resumen`.

## Filas de `senales`

| medida | valor |
|---|---|
| filas leídas | 757 |
| filas con nivel «mencion» | 431 |
| filas con nivel «senal» | 326 |
| filas con `detector_version` 0.2.0+efb62258 | 757 |
| duplicados colapsados por certificado | 26 |
| certificados después de colapsar | 731 |
| SAN descartados | 0 |
| filas con fechas inválidas | 0 |

## Certificados excluidos de las aristas

Sufijos en `exclusiones_wcc.txt`: 1. Máximo de claves por certificado: 10 (propuesta D37).

| medida | valor |
|---|---|
| motivo plataforma | 13 |
| motivo exclusion | 0 |
| motivo multiinquilino | 4 |

## Cobertura (`conteos_bucket`, todos los buckets completos)

| medida | valor |
|---|---|
| logs | 4 |
| buckets | 10675 |
| esperados | 699498240 |
| faltantes | 0 |
| parse_errors | 0 |

## Componentes

Tamaño = dominios con señal; los SAN sin señal unen pero no cuentan.

| medida | valor |
|---|---|
| dominios con señal | 215 |
| componentes | 99 |
| aristas por certificado | 19 |
| aristas por llave | 114 |
| 5 tamaños mayores | 115, 2, 2, 1, 1 |
| componentes con más de 200 (D32) | 0 |
