# Con nuestras reglas encontramos 7 grupos de nombres parecidos que comparten piezas técnicas

## En corto

Buscamos grupos de 3 o más nombres parecidos que compartieran piezas técnicas, como el mismo certificado o la misma llave digital, porque eso puede ser pista de un origen común. Salieron 7, de 3 o 4 nombres cada uno. Los pares no entran en esa cuenta. Nuestras reglas también dejan fuera las piezas que comparten muchos nombres, así que un grupo muy grande, unido por una sola pieza, no se vería aquí. El dato le sirve a quien atiende reportes: le dice qué nombres conviene revisar juntos.

## Qué significa

En el registro público hay dos pistas para juntar nombres. Una es que vengan en el mismo certificado. La otra es que dos sitios usen la misma llave digital, como dos locales que abren con la misma llave. Antes de juntar nada, apartamos las llaves que usan más de 10 nombres parecidos. Lo más común es que sean de una empresa que hospeda sitios ajenos, y esas llaves casi nunca dicen algo de sus clientes.

Cambiar de llave no cuesta nada, y los programas automáticos suelen hacer una nueva cada vez. Alguien puede tener muchos sitios sin dejar un solo lazo a la vista.

Esto es para los equipos que reciben reportes en un banco o una plataforma de pagos. Si tú solo recibiste una liga rara, este dato no te dice si es buena o mala.

## Qué no dice

- **Que haya una sola persona detrás de cada grupo.** Compartir una pieza es una pista. También les pasa a dos clientes del mismo proveedor chico.
- **Que no existan grupos grandes.** Si más de 10 nombres comparten una misma llave, nuestra regla no la toma como lazo. Si alguien usara una sola llave en muchos sitios, aquí no lo veríamos.
- **Que los demás nombres no tengan relación entre sí.** Puede haber pares, que no contamos, o lazos que nuestras reglas no ven.
- **Qué marca tiene más grupos ni cuánto duran.** Cada marca tiene menos de 5 grupos; con tan pocos, dar el detalle podría señalar a alguien.

**Límites de estos datos.** Son ocho días y cuatro libros del registro, no todos los que existen. Nunca entramos a los sitios, no hemos medido qué tan seguido acertamos, y la fecha es el día en que la anotación empieza a valer, no el día en que nació el sitio.

## Análisis técnico

*Palabras de esta sección:* un **dominio** es el nombre de un sitio; una **señal**, un nombre parecido que pasó nuestras reglas; una **mención**, uno que no alcanzó; un **certificado**, lo que enciende el candado; y un **log**, uno de los libros del registro público.

**Pregunta.** ¿Cuántos candidatos a campaña (grupos de 3 o más dominios con señal que comparten certificado o llave) hubo por marca, de qué tamaño y cuánto duraron?

**Método.** Se arma un grafo con tres tipos de nodo: dominios, certificados con señal y llaves públicas. El algoritmo WCC (componentes conexos) devuelve qué dominios quedan unidos por algún camino. Solo se cuentan los grupos de 3 o más dominios con señal; los pares no se cuentan ni se publican. Dos topes evitan uniones falsas: una llave usada por más de 10 dominios con señal no une, y un certificado con más de 10 dominios distintos tampoco. El tamaño de un grupo se mide en dominios con señal.

| Tamaño del grupo | Candidatos a campaña |
|---|---|
| 3 a 4 dominios | 7 |
| 5 a 9 | 0 |
| 10 a 49 | 0 |
| 50 a 199 | 0 |
| 200 o más | 0 |
| **Total** | **7** |

| Marca | Candidatos a campaña | Tamaño mediano | Duración mediana |
|---|---|---|---|
| Banamex | menos de 5 | no se publica | no se publica |
| Banorte | menos de 5 | no se publica | no se publica |
| BBVA México | menos de 5 | no se publica | no se publica |
| Coppel / BanCoppel | menos de 5 | no se publica | no se publica |
| gob.mx / CURP / RENAPO | menos de 5 | no se publica | no se publica |
| Mercado Pago / Mercado Libre | menos de 5 | no se publica | no se publica |
| Santander México | menos de 5 | no se publica | no se publica |
| Scotiabank México | menos de 5 | no se publica | no se publica |
| Telmex | menos de 5 | no se publica | no se publica |

Las marcas van en orden alfabético. Un grupo cuenta en cada marca que imitan sus dominios, así que la columna no se suma.

**Lectura.**

- **No hay ningún grupo de 5 dominios o más**. Una parte puede deberse a los topes.
- **Hay más marcas con grupos que grupos.** Los 7 grupos tocan las marcas de la tabla, así que varios mezclan nombres parecidos a más de una marca. Eso puede ser pista de alguien que prueba varias marcas a la vez, o de nombres genéricos que se parecen a varias por casualidad.
- **Telmex aparece en la lista,** y comparte el día más alto de todas las series: 71 dominios el 13 de diciembre. Pero Telmex tiene menos de 5 grupos, de 3 a 4 dominios cada uno, así que la mayoría de los nombres de ese pico no quedó en ningún grupo. También aparece Banorte, que tuvo 37 el 12.
- **Lo que más se repetía eran unas cuantas llaves muy compartidas.** Las 4,096 filas que bajaron a mención colgaban de menos de 5 llaves. Las apartamos porque lo más común es que sean de un servicio con muchos clientes, pero no lo comprobamos.

**Explicación alterna más fuerte.** Los grupos pueden salir chicos porque nuestras reglas cortan los grandes. Un operador que usara una sola llave en muchos sitios pasaría el tope y quedaría fuera. Y quien automatiza suele generar una llave por certificado, lo que borra el lazo. En sentido contrario, dos clientes de un proveedor chico, por debajo del tope, pueden quedar unidos sin conocerse.

**Incertidumbre.** Con 7 casos, uno más o uno menos cambia la historia. La duración no puede pasar de los ocho días leídos y no se publica. Se leyeron cuatro logs, la precisión de las señales no está medida y no se visitó ningún sitio. La fecha es el inicio de vigencia del certificado, no el día en que nació el sitio. No hizo falta revisión a mano, porque ningún grupo pasó de 200 dominios.

## Interpretación

El objetivo era saber si los dominios con señal se agrupan. Con certificado y llave como únicos lazos, y con nuestros topes, hallamos pocos grupos de 3 o más. No sabemos cuánto se debe a los topes.

- **Para el equipo de respuesta de un banco o una plataforma de pagos:** agrupar puede ahorrar trabajo. Señala 3 o 4 nombres que conviene revisar juntos, y la revisión dirá si de verdad son un solo caso. Ocho días no bastan para decidir si hace falta una herramienta de redes.
- **Para quien diseñe la siguiente versión del método:** hacen falta más lazos, como las fechas, el proveedor o el patrón del nombre, y medir cuánto cambia el resultado al mover el tope de 10.
- **Para el proyecto:** Neo4j contesta la pregunta, y la respuesta es que, con estas reglas y en ocho días, vimos pocos lazos.

## De dónde sale

- **Consulta:** 1 (candidatos a campaña).
- **Bloques del JSON:** `consulta_1`, `regimenes[id=r1].logs`, `validacion`, `notas[id=consulta_1]` y `notas[id=kpis]` (las filas que bajaron a mención). Las cifras de Telmex y Banorte vienen de `consulta_2`.
- **Motor:** Neo4j con GDS (`gds.wcc.stream` sobre una proyección en memoria). Python cuenta los grupos por tamaño y por marca.

[Volver a los hallazgos del README](../../README.md#51-hallazgos)
