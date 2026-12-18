# En ocho días contamos 1,692 nombres de sitio que se parecen a los de bancos, empresas y trámites que se usan en México

## En corto

Casi siempre que un sitio web saca o renueva el candado del navegador (su nombre técnico es *certificado*), su nombre queda anotado en un registro que cualquiera puede leer. Leímos parte de ese registro y, entre las anotaciones que empezaron a valer del 10 al 17 de diciembre de 2026, contamos 1,692 nombres que se parecen a los de marcas e instituciones que operan en México. Una dirección parecida puede confundirse con la buena. Pero un parecido es solo una pista: todavía no medimos cuántos de estos nombres imitan a una marca y cuántos se parecen por casualidad.

## Qué significa

Piensa en la oficina de un registro público. Cuando una empresa le da su candado a un sitio, el nombre del sitio queda escrito en un libro abierto al público. Nosotros leímos cuatro de esos libros, renglón por renglón, y apartamos los nombres parecidos: los que cambian una letra de la dirección oficial, los que traen «gob.mx» metido en otra dirección y los que traen el nombre de la marca junto a una pista más, como la palabra «verificar».

Coppel / BanCoppel estuvo entre las marcas más altas los ocho días, siempre entre 43 y 71 nombres por día. Esas cifras no se suman, porque un nombre puede salir en dos días, y la del último día todavía puede subir. Tampoco quieren decir que sea la marca más imitada: hay apellidos y palabras de otros idiomas a una letra de su nombre, y nuestras reglas no pesan igual en todas las marcas.

Ojo: una anotación nueva no siempre es un sitio nuevo. Los sitios renuevan su candado cada cierto tiempo, así que un nombre puede llevar años funcionando y aparecer aquí esta semana.

Si te llega una liga de tu banco, escribe tú la dirección.

## Qué no dice

- **Cuántos de esos nombres imitan a propósito.** Nadie ha revisado a mano una muestra. Un apellido o un negocio legítimo puede parecerse a una marca por casualidad.
- **Que todos tengan que ver con México.** Varias de estas marcas operan en muchos países, y un nombre puede parecerse al de otro país o a una palabra común.
- **Si el asunto crece o baja.** Con ocho días no se puede saber.

**Límites de estos datos.** Son ocho días y cuatro libros del registro, no todos los que existen. Nunca entramos a los sitios, no hemos medido qué tan seguido acertamos, y la fecha es el día en que la anotación empieza a valer, no el día en que nació el sitio.

## Análisis técnico

*Palabras de esta sección:* un **dominio** es el nombre de un sitio; una **señal**, un nombre parecido que pasó nuestras reglas; una **mención**, uno que no alcanzó; un **certificado**, lo que enciende el candado; y un **log**, uno de los libros del registro público.

**Pregunta.** ¿Cómo cambia, día a día, el número de dominios con señal por marca?

**Método.** El detector compara los nombres de cada certificado con un catálogo de marcas y suma puntos con reglas fijas. Un dominio tiene *señal* si llega al umbral: porque es casi idéntico al oficial (una letra de diferencia, dos en los nombres largos, o una letra que se ve igual), porque trae «gob.mx» escrito dentro de otro dominio, o porque trae la marca completa y otro indicio (una palabra de engaño, una terminación de dominio muy usada en suplantación o una llave repetida). Si solo trae la marca, queda como *mención* y se cuenta aparte. Los sitios oficiales del catálogo y todo `gob.mx` quedan fuera. Se cuentan dominios distintos por marca y por día UTC, dentro de un solo régimen (la misma versión del detector y los mismos cuatro logs). Cada día UTC termina a las 6 de la tarde del centro de México, así que «sábado» incluye parte del viernes por la noche.

| Qué se contó | Valor |
|---|---|
| Dominios distintos con señal | 1,692 |
| Dominios con mención, aparte | 5,802 |
| Entradas leídas de los logs | 292,225,024 |
| Entradas faltantes en lo verificado | 0 |
| Errores de lectura | 0 |
| Filas que el detector marcó como señal al principio (un dominio puede ocupar varias) | 7,113 |
| De ellas, bajadas a mención por depender de una llave muy compartida | 4,096 |
| De ellas, bajadas porque su certificado trae un nombre real de `gob.mx` | 11 |

Dominios con señal por marca y por día:

| Marca | jue 10 | vie 11 | sáb 12 | dom 13 | lun 14 | mar 15 | mié 16 | jue 17 (sigue llenándose) |
|---|---|---|---|---|---|---|---|---|
| gob.mx / CURP / RENAPO | 37 | 35 | 34 | 12 | 17 | 18 | 25 | 23 |
| BBVA México | 17 | 25 | 43 | 14 | 17 | 8 | 15 | 17 |
| Banorte | 8 | 12 | 37 | 5 | menos de 5 | 15 | 7 | 8 |
| Santander México | 49 | 40 | 32 | 19 | 20 | 22 | 11 | 38 |
| Banamex | 5 | menos de 5 | menos de 5 | menos de 5 | menos de 5 | 5 | 33 | 14 |
| HSBC México | 6 | 8 | menos de 5 | menos de 5 | 8 | 10 | 5 | menos de 5 |
| Scotiabank México | 11 | 5 | 8 | menos de 5 | 10 | menos de 5 | 8 | 16 |
| Coppel / BanCoppel | 44 | 51 | 48 | 43 | 47 | 47 | 52 | 71 |
| Mercado Pago / Mercado Libre | 36 | 30 | 13 | 19 | 23 | 23 | 23 | 27 |
| Telmex | 35 | 47 | 28 | 71 | 31 | 38 | 38 | 25 |
| Telcel | 16 | 22 | 33 | 15 | 18 | 17 | 22 | 26 |
| Otras marcas | 14 | 12 | 18 | 15 | 10 | 15 | 9 | 21 |

Las series no se suman entre sí ni a lo largo de los días: un dominio con dos marcas cuenta en las dos, y uno que sale en dos días cuenta en los dos.

**Lectura.**

- **Coppel / BanCoppel estuvo arriba todos los días.** Se movió entre 43 y 71, y ninguna otra marca se mantuvo en ese nivel.
- **Telmex tiene la celda más alta, empatada con Coppel / BanCoppel.** Telmex tuvo 71 dominios el domingo 13, contra 28 el día anterior y 31 el siguiente: un salto de un solo día. Es lo primero que conviene revisar a mano. Coppel / BanCoppel llegó a la misma cifra, 71, el jueves 17, el último día, que todavía puede subir.
- **Los días más altos están repartidos.** El jueves 10 lo fue de gob.mx / CURP / RENAPO (37), Santander México (49) y Mercado Pago / Mercado Libre (36); el sábado 12, de BBVA México (43), Banorte (37) y Telcel (33). Con ocho días, que varias coincidan puede ser casualidad.
- **Banamex dio un salto el miércoles 16.** Pasó de 5 el día anterior a 33, y al día siguiente tuvo 14. Los demás días tuvo muy pocos. Es lo segundo que conviene revisar a mano.
- **Santander México bajó y volvió a subir.** Va 49, 40, 32, 19, 20, 22, 11 y 38: bajó del jueves 10 al domingo 13 y el último día volvió a subir. Con ocho días, eso no es una tendencia.
- **El recuento cambió el resultado.** 4,096 de las 7,113 filas marcadas al principio bajaron a mención porque llegaban al umbral solo por una llave que usan más de 10 dominios con señal. Tratamos esas llaves como infraestructura compartida, por ejemplo un servicio de hospedaje; no comprobamos cada una.
- **SAT, IMSS e Infonavit no tienen serie propia**. Tuvieron de 0 a 4 dominios en más de la mitad de los días y van en «Otras marcas». Eso no quiere decir que estén a salvo.

**Explicación alterna más fuerte.** Muchas señales pueden ser parecidos casuales o sitios legítimos. Basta una letra de diferencia con «coppel», «telmex» o «telcel», y ya tuvimos que excluir una palabra común del inglés que chocaba con Coppel. Una serie tan pareja como la de Coppel / BanCoppel también es lo que se vería si fueran coincidencias constantes. Santander también es una ciudad. También puede haber sitios de la propia marca, de sus filiales o de distribuidores autorizados que no están en nuestro catálogo de sitios oficiales. Y los picos pueden ser renovaciones en bloque de un solo proveedor: no lo hemos comprobado.

**Incertidumbre.** La precisión no está medida. Son ocho días y no alcanza para hablar de tendencia. La fecha es el inicio de vigencia del certificado, no el día en que nació el sitio. El último día cuenta de menos: el 90 % de los certificados llega al log entre 4 y 17 horas después de su inicio de vigencia, y el 3.4 % tarda más de 24. HSBC México y Scotiabank México tienen conteos tan chicos que un par de dominios cambia la forma de su línea. Las reglas tampoco pesan igual en todas las marcas, así que la tabla no sirve para decir cuál es la más imitada.

## Interpretación

El primer objetivo del proyecto era saber si el registro público de certificados alcanza para ver nombres parecidos a los de marcas e instituciones que operan en México. Alcanza: en ocho días dio material todos los días y para marcas de varios sectores, sin visitar un solo sitio. Todavía no sabemos qué parte de ese material vale la pena.

- **Para el equipo de protección de marca de un banco, una tienda o una telefónica:** conviene incluir estos registros entre lo que se vigila, todos los días. Hubo nombres con señal los ocho, también el sábado y el domingo. Los datos no dicen que el fin de semana haya más.
- **Para atención a clientes:** nombres parecidos aparecen todos los días, y eso basta para dar un aviso sencillo: «escribe tú la dirección». La cuenta no mide el tamaño del problema, no da nombres ni dice qué sitio bloquear.
- **Para nuestro método como servicio:** el siguiente gasto debe ser revisar a mano una muestra. Sin esa medida solo se puede ofrecer una lista de nombres por revisar.

## De dónde sale

- **Consulta:** 2 (señales por día y por marca).
- **Bloques del JSON:** `kpis`, `consulta_2`, `marcas_por_dia`, `regimenes[id=r1].logs`, `validacion`, `notas[id=kpis]` y `notas[id=marcas_por_dia]` (el retraso de registro).
- **Motor:** Cassandra, tabla `ct.senales`. El programa en Python aplica el recuento y cuenta dominios distintos, porque CQL no tiene `COUNT(DISTINCT …)`. Las entradas leídas y las faltantes salen de `ct.conteos_bucket`.

[Volver a los hallazgos del README](../../README.md#51-hallazgos)
