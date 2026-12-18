# Contratar más tecnología no siempre viene con más direcciones web en el registro público

> **Cifras preliminares.** Vienen de una corrida de ensayo, generada el 15 de diciembre de 2026 a las 07:11 UTC. Se van a reemplazar con las de la corrida final, del 16 de diciembre de 2026.

## En corto

Pusimos lado a lado dos cosas de las 71 dependencias federales cuyas direcciones ya revisamos; otras 166 siguen sin revisar. La primera es cuántas direcciones web sacaron o renovaron su candado del 21 de noviembre al 14 de diciembre de 2026. La segunda es cuánto contrató cada una en tecnología de 2023 a 2026. Algunas tienen mucho de una y poco de la otra, y otras tienen de las dos. Ninguna de las dos cifras, sola, dice cómo trabaja una dependencia en internet.

## Qué significa

Uno esperaría que más contratos vinieran con más direcciones. El Instituto Mexicano del Seguro Social (IMSS) tiene el mayor monto publicado entre las que revisamos, y en estas semanas aparece con menos de 5 direcciones con candado nuevo. La Agencia de Transformación Digital y Telecomunicaciones (ATDT) tiene 441 direcciones y menos de 5 contratos. Cuánto dinero suman esos contratos no se publica, así que no sabemos si gasta poco o mucho. Tampoco hay una regla general: el SAT y la SEP tienen montos altos y también decenas de direcciones.

Hay razones sencillas para no sacar conclusiones rápidas. Una dependencia puede sacar un solo candado que sirve para todas sus direcciones, y otra puede sacar uno por cada dirección. La primera parece chica y quizá no lo es. También cuenta la fecha: quien renueva su candado una vez al año pudo hacerlo en otro mes, y aquí no sale. Y un contrato puede comprar computadoras o licencias que nunca producen una dirección; por eso no calculamos cuánto cuesta cada una.

Esto es para quien sigue el gasto público y para las áreas de tecnología del gobierno, que pueden comparar esta lista con la suya.

## Qué no dice

- **Que alguien gaste mal o trabaje mejor.** Son semanas de direcciones frente a años de contratos, y tener pocas direcciones propias no indica ninguna irregularidad.
- **Cuántas direcciones tiene cada dependencia.** Solo vemos las que sacaron o renovaron su candado en estas semanas, en los libros que leímos: dos hasta el 9 de diciembre y cuatro después. Renovar el de una dirección vieja también cuenta.
- **Qué pasa en todo el gobierno federal.** 3,830 de los 5,837 contratos de tecnología son de las dependencias que faltan por revisar.
- **De quién es la mayoría de las direcciones.** De las 9,671 que vimos, 8,428 no tienen todavía dependencia asignada. Son sobre todo de municipios y organismos estatales, y también de dependencias federales sin revisar.

## Análisis técnico

*Palabras de esta sección: un **subdominio** es una dirección web bajo el dominio de una dependencia; un **certificado** es lo que enciende el candado; un **log** es uno de los libros del registro público.*

**Pregunta.** ¿Qué dependencias tienen más subdominios `gob.mx` con certificado nuevo en la ventana, frente a lo que gastan en contratos de TI?

**Método.** Para cada dependencia de la Administración Pública Federal (APF) con dominio revisado a mano se cuentan sus subdominios distintos con un certificado cuya vigencia empezó entre el 21 de noviembre y el 15 de diciembre de 2026 (corte a las 00:00 UTC). Junto van sus contratos de tecnologías de la información (TI) de 2023 a 2026, sus proveedores distintos y el monto en pesos. Un contrato es de TI si cumple dos condiciones: ciertas partidas de gasto y ciertas palabras en el título. El monto solo se publica con 5 o más proveedores con contratos en pesos. Nada de esto son señales: son direcciones oficiales.

Las que más subdominios con certificado nuevo muestran:

| Dependencia | Subdominios | Contratos de TI | Proveedores | Monto en TI (pesos) |
|---|---|---|---|---|
| ATDT | 441 | menos de 5 | menos de 5 | no se publica |
| INBAL | 185 | 29 | 6 | 39,377,616.20 |
| TFJA | 93 | 56 | 25 | 126,456,359.96 |
| INAH | 70 | 7 | 6 | 32,604,277.63 |
| SEMUJERES | 51 | 21 | 12 | 27,257,372.23 |
| SHCP | 41 | 20 | 11 | 257,526,245.50 |
| SEP | 39 | 27 | 18 | 1,014,982,927.21 |
| CECUT | 31 | 21 | menos de 5 | no se publica |
| CULTURA | 31 | 17 | 11 | 128,988,075.50 |
| SAT | 31 | 13 | 6 | 2,427,731,902.79 |

Las de mayor monto publicado en TI:

| Dependencia | Subdominios | Contratos de TI | Proveedores | Monto en TI (pesos) |
|---|---|---|---|---|
| IMSS | menos de 5 | 196 | 68 | 7,953,776,779.71 |
| ISSSTE | menos de 5 | 92 | 44 | 4,326,582,410.80 |
| SAT | 31 | 13 | 6 | 2,427,731,902.79 |
| BANOBRAS | menos de 5 | 36 | 23 | 1,325,844,695.36 |
| SEP | 39 | 27 | 18 | 1,014,982,927.21 |
| CENACE | 7 | 82 | 30 | 831,707,869.24 |

Cuánto queda fuera de la tabla:

| Qué falta | Valor | Frente a |
|---|---|---|
| Subdominios sin dependencia asignada | 8,428 | 9,671 en total |
| Contratos de TI de dependencias sin dominio revisado | 3,830 | 5,837 en total |
| Monto de esos contratos (pesos) | 24,735,569,023.31 | no se publica el total |
| Dependencias sin dominio revisado | 166 | 71 revisadas |

**Lectura.**

- **Los extremos no coinciden.** El IMSS tiene el monto publicado más alto entre las dependencias revisadas, 7,953,776,779.71 pesos en 196 contratos, y menos de 5 subdominios con certificado nuevo en la ventana. La ATDT tiene más subdominios que ninguna otra dependencia revisada, 441, y menos de 5 contratos.
- **El ISSSTE también combina un monto alto,** 4,326,582,410.80 pesos, con menos de 5 subdominios en la ventana.
- **No hay una regla.** El SAT y la SEP combinan montos altos con 31 y 39 subdominios. El Tribunal Federal de Justicia Administrativa (TFJA) tiene 93 subdominios y 56 contratos, aunque no está entre los seis montos más altos. La tabla no muestra una relación clara, y con estos datos no se puede probar ninguna.
- **Los organismos de cultura aparecen arriba en direcciones:** INBAL con 185, INAH con 70, CECUT con 31 y la Secretaría de Cultura con 31.
- **Falta mucho por revisar.** La mayor parte de los subdominios no tiene dependencia asignada y la mayor parte de los contratos es de dependencias cuyos dominios nadie ha revisado.

**Explicación alterna más fuerte.** Contar subdominios en certificados mide la forma de administrar, no la actividad digital. Un certificado comodín (`*.`) cubre todas las direcciones de una dependencia y aquí cuenta como una sola. La ventana es de semanas: un certificado de larga duración emitido antes del 21 de noviembre no se cuenta, aunque la dirección esté en uso. El IMSS y la ATDT pueden diferir solo por estas dos razones. Además, muchas dependencias viven dentro del portal único del gobierno, compran por medio de otra o trabajan con personal propio.

**Incertidumbre.** La ventana no es pareja: hasta el 9 de diciembre se leían dos logs y después cuatro. El filtro de TI deja fuera los contratos con título vago. Un monto puede depender de un solo contrato grande. Varias dependencias, entre ellas la ATDT, no tienen monto publicado; eso no quiere decir «poco dinero»: es la regla de los 5 proveedores. Lo «sin dependencia asignada» es sobre todo de municipios y organismos estatales, pero también de dependencias federales que no hemos revisado. Parte puede ser de las dependencias de la tabla, si usan otro dominio además del revisado; por eso un «menos de 5» puede quedarse corto.

## Interpretación

El segundo objetivo del proyecto era comparar la huella digital de cada dependencia con lo que contrata en tecnología. La comparación se puede hacer y enseña algo, pero no funciona como indicador de desempeño.

- **Para el área de TI o de seguridad de una dependencia:** conviene comparar su inventario con el registro. Quien encuentre ahí direcciones suyas puede preguntar si las reconoce todas.
- **Para la autoridad digital federal:** ya se sabe por dónde empezar. Hay 166 dependencias cuyos dominios no hemos revisado, y una lista oficial de dominios ayudaría a cerrar ese hueco.
- **Para periodistas y organizaciones que siguen el gasto:** aquí hay una pregunta que hacer. El monto por sí solo no dice qué se compró.
- **Para nuestro método como servicio:** el inventario de direcciones es útil sin el dato de gasto. Es la parte que una institución puede comprobar por su cuenta.

## De dónde sale

- **Consulta:** 4 (subdominios `gob.mx` frente a contratos de TI).
- **Bloques del JSON:** `consulta_4`, `ventana_gob_mx`, `regimenes[id=r1].logs`, `kpis[id=subdominios_gobmx]`, `kpis[id=contratos_ti]` y `notas[id=consulta_4]`. Los dos logs de antes del 9 de diciembre están en `analisis/regimenes.yaml`.
- **Motor:** Neo4j. El grafo une dominios, certificados, dependencias, contratos y proveedores. Los certificados llegan de Cassandra (`ct.gob_mx`) y los contratos, de los datos abiertos de CompraNet y ComprasMX.

[Volver a los hallazgos del README](../../README.md#51-hallazgos)
