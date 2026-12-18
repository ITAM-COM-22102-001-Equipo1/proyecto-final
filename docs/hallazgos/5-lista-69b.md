# No encontramos contratos federales de tecnología con empresas que el SAT tenga como definitivas o presuntas en la lista 69-B

> **Cifras preliminares.** Vienen de una corrida de ensayo, generada el 15 de diciembre de 2026 a las 07:11 UTC. Se van a reemplazar con las de la corrida final, del 16 de diciembre de 2026.

## En corto

La lista 69-B es donde el SAT publica a los contribuyentes cuyas facturas, según la autoridad, amparan operaciones que presume inexistentes (*presuntos*) o que no lograron desvirtuar esa presunción (*definitivos*). Se puede impugnar. La comparamos con los 5,837 contratos federales de tecnología de 2023 a 2026 y no hubo coincidencias con ninguno de los dos grupos. De esos contratos, 408 no se pudieron revisar, porque no traen el RFC de una empresa. La lista también incluye a empresas que ya aclararon su situación o ganaron en tribunales; a esas no las contamos.

## Qué significa

Tomamos el RFC de cada empresa contratada y lo buscamos en la lista. En las compras de tecnología, ninguna apareció como definitiva ni como presunta.

En el resto de las compras hubo 13 contratos con empresas que en nuestra copia de la lista están como definitivas, todos con fecha anterior a que el SAT publicara esa resolución. El día del contrato, esas empresas todavía no aparecían como definitivas. Eso no quiere decir que no hubiera ningún aviso: alguna ya podía aparecer como presunta, que es la etapa anterior.

Aparte, porque presunto no es definitivo, hubo 24 contratos con empresas presuntas de antes de que el SAT las publicara así y 22 de después. Una empresa presunta todavía puede aclarar su situación, y las fechas no dicen que alguien haya hecho algo indebido.

Solo encontramos RFC idénticos. Si una empresa abrió otra con distinto RFC, o si el que aparece en la lista es un socio, no lo vemos. Además, nuestra copia de la lista es del 31 de octubre de 2026, y la lista sigue cambiando.

Si trabajas con proveedores, revisa la lista más de una vez.

## Qué no dice

- **Que las compras de tecnología estén libres de este riesgo.** Solo dice que esta búsqueda no encontró casos. No ve a subcontratistas ni a personas físicas.
- **Que alguien haya hecho algo indebido.** Las fechas dicen cuándo pasó cada cosa y nada más.
- **Si el servicio de un contrato se entregó o no.** La lista habla de la empresa, no de ese contrato.

## Análisis técnico

*Palabras de esta sección: el **RFC** es la clave fiscal de cada contribuyente; un **proveedor** es una empresa contratada (persona moral); **TI** son las tecnologías de la información.*

**Pregunta.** ¿Cuánto gasto fue a proveedores (personas morales) listados en la 69-B, por situación y por momento?

**Método.** Se cruza el RFC exacto de cada proveedor con el listado completo del artículo 69-B del Código Fiscal de la Federación, con corte al 31 de octubre de 2026. *Presunto* y *definitivo* son situaciones distintas y nunca se suman. Quien desvirtuó o tiene sentencia favorable no cuenta. «Antes» y «después» comparan la fecha del contrato (la de firma o, si falta, la de inicio) con la de publicación; el mismo día cuenta como después. Los contratos de TI y el resto son dos conjuntos separados que tampoco se suman. El monto solo se publica con 5 o más proveedores.

Contratos de TI:

| Situación | Momento | Contratos | Proveedores | Monto (pesos) |
|---|---|---|---|---|
| definitivo | después | 0 | 0 | sin contratos |
| definitivo | antes | 0 | 0 | sin contratos |
| definitivo | sin fecha | 0 | 0 | sin contratos |
| presunto | después | 0 | 0 | sin contratos |
| presunto | antes | 0 | 0 | sin contratos |
| presunto | sin fecha | 0 | 0 | sin contratos |

Contratos fuera de TI:

| Situación | Momento | Contratos | Proveedores | Monto (pesos) |
|---|---|---|---|---|
| definitivo | después | 0 | 0 | sin contratos |
| definitivo | antes | 13 | 9 | 200,230,526.18 |
| definitivo | sin fecha | 0 | 0 | sin contratos |
| presunto | después | 22 | menos de 5 | no se publica |
| presunto | antes | 24 | 9 | 21,514,520.13 |
| presunto | sin fecha | 0 | 0 | sin contratos |

**Lectura.**

- **En TI, los seis renglones están en cero**. Es un resultado nulo y se publica como tal. De los 5,837 contratos de TI, 408 no traen un RFC de empresa y no se cruzaron. De las empresas con otra situación en la lista (desvirtuado o sentencia favorable) no sabemos si tienen contratos de TI: la consulta las deja fuera.
- **Fuera de TI, los 13 contratos con definitivos son anteriores al listado.** Posteriores: 0. Son 9 proveedores y un monto de 200,230,526.18 pesos.
- **Con presuntos hay de los dos lados.** Antes de la presunción hay 24 contratos con 9 proveedores y un monto de 21,514,520.13 pesos. Después de la presunción hay 22, con menos de 5 proveedores; su monto no se publica.

**Explicación alterna más fuerte.** El cero en TI puede venir del alcance del cruce. El filtro de TI es estrecho: pide ciertas partidas y palabras en el título. El cruce no ve subcontratistas, socios ni personas físicas. Y la lista llega tarde por diseño: entre la presunción y la resolución definitiva corre un procedimiento, así que una empresa contratada en 2026 pudo no haber llegado todavía. Eso también empuja hacia «todos antes».

**Incertidumbre.** Son conteos chicos y no hay total de contratos fuera de TI, así que no se puede calcular una proporción ni decir si son muchos o pocos. «Antes» se mide contra la resolución definitiva. En nuestra revisión del 10 de diciembre, parte de los contratos con definitivos ya era posterior a la presunción; el JSON público no trae ese desglose. Con 9 proveedores, un solo contrato puede explicar casi todo el monto.

## Interpretación

El tercer objetivo era saber qué parte del gasto en tecnología fue a proveedores de la lista. Con el alcance de este cruce, no encontramos gasto con empresas definitivas o presuntas. Lo que más sirve está en las fechas de los demás contratos.

- **Para un órgano interno de control o un área de compras:** conviene repetir la consulta mientras el contrato siga abierto. Revisar la lista solo el día del contrato no habría mostrado la resolución definitiva en ninguno de los 13 casos, aunque en alguno sí la presunción.
- **Para el área de cumplimiento de una empresa privada:** vale lo mismo con sus proveedores. La lista cambia y la revisión tiene que repetirse.
- **Para quien audita:** hay 22 contratos con fecha posterior a una presunción, un número que se puede revisar expediente por expediente en la fuente oficial. La presunción admite prueba en contrario, así que sirven como lista de lectura y no prueban nada por sí solos.
- **Para nuestro método como servicio:** estas fechas sugieren probar un aviso cuando cambia la situación de un proveedor, además de la revisión de un solo día. Todavía no lo hemos probado.

## De dónde sale

- **Consulta:** 5 (proveedores en la lista 69-B).
- **Bloques del JSON:** `consulta_5`, `kpis[id=contratos_ti]`, `fuentes[id=lista69b]` y `notas[id=consulta_5]`. La revisión del 10 de diciembre está en `pruebas/resultados/2026-12-10-0629Z-limpieza-d40.md`.
- **Motores:** Neo4j para los contratos de TI. El resto se calcula en Python desde el archivo limpio de contratos, que no entra al grafo. Este hallazgo usa datos abiertos y no usa Certificate Transparency.

[Volver a los hallazgos del README](../../README.md#51-hallazgos)
