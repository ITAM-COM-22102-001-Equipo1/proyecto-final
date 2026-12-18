# El candado del navegador no dice de quién es un sitio

## En corto

El candado quiere decir que nadie puede leer en el camino lo que escribes (la conexión va cifrada). No quiere decir que el sitio sea de quien aparenta ser. Cada candado queda anotado en un registro público, y de ahí sacamos los 1,692 nombres parecidos. Como un sitio puede sacar varios candados, contamos 2,938 para esos nombres. Let's Encrypt, un emisor gratuito y automático que también usan muchísimos sitios legítimos, dio 2,025 de ellos. Emitir mucho y en automático no quiere decir actuar mal.

## Qué significa

El candado lo da una empresa, que aquí llamamos emisor. Hay varias: unas cobran y otras lo dan gratis, con una máquina. Para el candado más común basta demostrar que controlas la dirección; revisar lo que pondrás en el sitio no es parte de ese trámite.

Un emisor que da muchos candados junta muchas anotaciones de todo tipo, y entre ellas puede haber nombres parecidos. Let's Encrypt es el que más anotaciones tiene en lo que leímos, y por eso también es el que más nombres parecidos junta. Visto por cada millón de anotaciones suyas, deja de destacar: son 26.94, prácticamente lo mismo que los 26.69 de Sectigo, un número muy movedizo porque sale de pocos casos, y que los 25.04 de DigiCert. Con diferencias tan chicas y una cuenta aproximada, no se puede decir cuál va primero. También ojo con la cuenta: un mismo sitio puede sacar varios candados en pocos días, y cada uno cuenta.

No te fíes del candado: lee la dirección completa.

## Qué no dice

- **Que ese emisor haga mal su trabajo.** Su tarea es comprobar que quien pide el candado controla la dirección.
- **Nada malo de un sitio por tener ese candado.** Casi cualquier sitio chico y honesto puede tener el mismo.
- **Cómo se comportan estos emisores en todo el mundo.** Solo vemos lo que quedó anotado en los libros que leímos.

**Límites de estos datos.** Son ocho días y cuatro libros del registro, no todos los que existen. Nunca entramos a los sitios, no hemos medido qué tan seguido acertamos, y la fecha es el día en que la anotación empieza a valer, no el día en que nació el sitio.

## Análisis técnico

*Palabras de esta sección:* un **dominio** es el nombre de un sitio; una **señal**, un nombre parecido que pasó nuestras reglas; una **mención**, uno que no alcanzó; un **certificado**, lo que enciende el candado; y un **log**, uno de los libros del registro público. Una **autoridad certificadora** (CA) es el emisor.

**Pregunta.** ¿Qué autoridades certificadoras (CA) emiten más certificados con señal por millón de certificados emitidos?

**Método.** Arriba de la división va cuántos certificados distintos con señal dio cada CA, en los cuatro logs. Abajo va una aproximación de cuántos certificados distintos suyos leímos. El mismo certificado puede estar anotado con dos operadores de logs, y dos veces con cada uno: como precertificado (la versión que se registra antes de emitirlo) y como certificado final. Por eso no sumamos esos conteos: tomamos el mayor. La tasa no se publica con menos de 100 mil entradas. La unidad es el certificado, no el dominio: por eso el total es 2,938, aunque los dominios con señal sean 1,692.

| Autoridad | Certificados con señal | Entradas en el denominador | Por millón |
|---|---|---|---|
| Amazon | 23 | 9,119,856 | 2.52 |
| DigiCert | 47 | 1,877,224 | 25.04 |
| GoDaddy | 54 | 8,039,320 | 6.72 |
| Google Trust Services | 650 | 39,184,643 | 16.59 |
| Let's Encrypt | 2,025 | 75,168,390 | 26.94 |
| Microsoft | 21 | 1,914,336 | 10.97 |
| Sectigo | 19 | 711,906 | 26.69 |
| SSL | 28 | 1,463,369 | 19.13 |
| ZeroSSL | 21 | 2,106,572 | 9.97 |
| Otras | 10 | 256,461 | no se publica |
| Sin nombre público | 40 | 0 | no se publica |

Van en orden alfabético. «Otras» junta las autoridades con menos de 5 certificados con señal.

**Lectura.**

- **El primer lugar de Let's Encrypt es sobre todo volumen.** Tiene el conteo más alto y también el denominador más grande (75,168,390). Su tasa, 26.94 por cada millón, queda empatada en la práctica con las de Sectigo y DigiCert.
- **El volumen no lo explica todo.** Google Trust Services tiene el segundo denominador (39,184,643) y su tasa es de 16.59. La diferencia con Let's Encrypt puede venir de cómo emite cada una, de quiénes son sus clientes y de cómo contamos (ver abajo); no habla de su conducta.
- **La tasa más baja entre las publicadas es la de Amazon:** 2.52, con 23 certificados con señal.
- **El orden entre tasas parecidas no es un hallazgo.** Las tres tasas más altas, de Let's Encrypt, Sectigo (26.69) y DigiCert, están a menos de dos puntos entre sí, y la de Sectigo sale de solo 19 certificados.

**Explicación alterna más fuerte.** La tasa puede reflejar cómo se emite y cómo contamos, y no a quién prefieren quienes imitan marcas.

1. Donde todo es automático y la vigencia es corta, un mismo dominio saca varios certificados y eso infla el numerador.
2. El denominador es una aproximación. En una muestra corta del 15 de diciembre contamos los certificados distintos de cada CA. El de Let's Encrypt quedó casi exacto; el de otras se quedó corto, y sus tasas salen algo altas (la de DigiCert es la que más), y el de GoDaddy se pasó. Esa misma muestra nos hizo corregir la regla: antes contábamos solo precertificados, y Let's Encrypt manda casi todo como certificado final, así que su tasa salía unas cinco veces más alta.
3. Quien emite para sitios chicos ve más nombres raros que quien emite para grandes empresas.

**Incertidumbre.** Amazon, Microsoft, ZeroSSL, Sectigo y SSL tienen menos de 30 certificados con señal cada una: unos cuantos más cambian su lugar. Let's Encrypt y Google Trust Services tienen conteos más grandes, pero no sabemos de cuántos dominios salen, así que tampoco ahí podemos decir cuánto pesa el azar. Los sesgos de arriba no se corrigen con más datos. No damos margen de error porque los certificados de un mismo dominio no son casos independientes. Son ocho días y cuatro logs, la precisión de las señales no está medida y nunca entramos a ningún sitio. La fecha es el inicio de vigencia del certificado, no el día en que nació el sitio.

## Interpretación

La tabla no sirve para calificar a ninguna autoridad. Que el candado no diga de quién es un sitio no lo demostramos nosotros: así funciona la validación más común, que solo comprueba quién controla la dirección. Nuestros datos ponen el ejemplo: 1,692 nombres parecidos a los de marcas conocidas tienen certificado, y no sabemos cuántos son legítimos.

- **Para quien enseña seguridad digital:** conviene dejar de enseñar «busca el candado» como prueba de autenticidad. Lo que hay que revisar es la dirección completa.
- **Para el equipo de protección de marca:** el emisor no sirve para decidir qué revisar primero. 2,025 de los 2,938 certificados con señal son de un solo emisor, pero varios pueden ser del mismo sitio.
- **Para el equipo de seguridad de una empresa:** no conviene bloquear por autoridad. Bloquear Let's Encrypt dejaría fuera una parte enorme de la web legítima.
- **Para nuestro método:** el emisor no debe sumar puntos en el detector. Quien tiene más certificados con señal también atiende a muchísimos sitios legítimos.

## De dónde sale

- **Consulta:** 3 (señales por autoridad certificadora).
- **Bloques del JSON:** `consulta_3`, `regimenes[id=r1]` (certificados con señal y logs), `kpis[id=senales]`, `validacion` y `notas[id=consulta_3]`. La muestra del 15 de diciembre está en `pruebas/resultados/2026-12-15-0747Z-traslape-operadores.md`.
- **Motores:** Neo4j para el numerador y Cassandra (`ct.conteos_bucket`) para el denominador. Se leen en momentos un poco distintos, y esa es otra razón para tomar la tasa como aproximada.

[Volver a los hallazgos del README](../../README.md#51-hallazgos)
