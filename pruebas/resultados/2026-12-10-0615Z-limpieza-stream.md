# Limpieza del stream de señales y componentes (2026-12-10 06:15Z)

Plan 3, Tarea 3. Solo conteos: ningún dominio ni certificado. Generado con `python -m procesamiento.campanas --resumen`. Un conteo de 1 a 4 sale «<5» y uno que una resta despejaría sale «x» (`analisis.supresion`).

## Filas de `senales`

| medida | valor |
|---|---|
| filas leídas | 803 |
| filas con nivel «mencion» | 449 |
| filas con nivel «senal» | 354 |
| filas con `detector_version` 0.2.0+efb62258 | 803 |
| certificados después de colapsar | 777 |
| duplicados colapsados por certificado | 26 |
| filas con fechas inválidas | 0 |
| SAN descartados | 0 |

## Certificados excluidos de las aristas

Sufijos en `exclusiones_wcc.txt`: 1. Máximo de claves por certificado: 10 (propuesta D37).

| medida | valor |
|---|---|
| motivo plataforma | 13 |
| motivo exclusion | 0 |
| motivo multiinquilino | <5 |

## Cobertura (`conteos_bucket`, todos los buckets completos)

| medida | valor |
|---|---|
| logs | <5 |
| buckets | 10691 |
| esperados | 700546816 |
| faltantes | 0 |
| parse_errors | 0 |

## Componentes

Tamaño = dominios con señal; los SAN sin señal unen pero no cuentan.

| medida | valor |
|---|---|
| dominios con señal | 241 |
| componentes | 102 |
| aristas por certificado | 20 |
| aristas por llave | 137 |
| tamaños mayores (solo de 5 o más) | 138; 101 de menos de 5 |
| componentes con más de 200 (D32) | 0 |

## Llaves compartidas (para D32/D37)

Tope de dominios por llave: ninguno, cualquier llave une a todos sus dominios (pendiente de André). Umbral de las reglas del catálogo: 4.

| medida | valor |
|---|---|
| dominios con señal en el mayor grupo de una sola llave | 138 |
| componentes unidos solo por aristas por llave | <5 |
| dominios del componente mayor que bajan del umbral sin `llave_repetida` | 131 |
