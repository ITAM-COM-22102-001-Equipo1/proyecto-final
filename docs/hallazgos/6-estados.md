# Con nuestras reglas, casi ninguno de los 1,692 nombres parecidos apunta a un gobierno estatal

## En corto

Buscamos nombres parecidos al sitio de un gobierno estatal o a un trámite local, como la tenencia o el predial. Con nuestras reglas casi no encontramos: solo salieron Guanajuato y Jalisco, los dos porque el nombre trae escrita la dirección oficial de su gobierno. Jalisco tiene menos de 5; el número de Guanajuato no se publica, porque con él se podría despejar el de Jalisco. Un nombre que junta un estado con un trámite, sin otra pista, no llega a contarse aquí. Lo decimos porque un cero se puede leer como «aquí no pasa nada», y eso no es lo que medimos.

## Qué significa

Lo hicimos en dos pasos. Primero, un nombre tiene que entrar a la cuenta de los 1,692. Traer solo el nombre de un estado y el de un trámite no alcanza para entrar: esos van a una lista aparte, y todavía no publicamos cuántos son. Después, a los que sí entraron les buscamos estado. Para asignarlo pedimos una de dos cosas: que el nombre traiga escrita la dirección oficial de ese gobierno, o que junte el nombre del estado con un trámite local.

A casi todos no les encontramos ninguna de las dos. Era de esperarse, porque nuestro catálogo trae sobre todo marcas y trámites que operan en todo el país. Un cero también puede querer decir que nuestra regla no supo dónde poner el nombre.

Esto le sirve sobre todo a los gobiernos estatales y a nosotros, para saber qué le falta al método.

## Qué no dice

- **Que los estados en cero estén a salvo.** Nuestras reglas son estrictas y dejan nombres fuera.
- **Dónde hay víctimas ni desde dónde opera nadie.** Solo dice a qué gobierno se parece un nombre.
- **Que Guanajuato y Jalisco sean los más afectados.** Son muy pocos casos para compararlos entre sí o con los demás.

**Límites de estos datos.** Son ocho días y cuatro libros del registro, no todos los que existen. Nunca entramos a los sitios, no hemos medido qué tan seguido acertamos, y la fecha es el día en que la anotación empieza a valer, no el día en que nació el sitio.

## Análisis técnico

*Palabras de esta sección:* un **dominio** es el nombre de un sitio; una **señal**, un nombre parecido que pasó nuestras reglas; una **mención**, uno que no alcanzó; un **certificado**, lo que enciende el candado; y un **log**, uno de los libros del registro público.

**Pregunta.** ¿A qué entidad federativa apuntan las señales? Es el mapa del tablero y complementa las cinco consultas.

**Método.** Cada dominio con señal se cuenta una vez y se le asigna estado por dos caminos. *Nivel 1*: el nombre trae escrita la dirección oficial de un gobierno estatal dentro de otro dominio. *Nivel 2*: trae el nombre de un estado junto con uno de siete servicios. Lo demás va a `sin_estado`. Con menos de 5 casos no se publica la tasa por 100 mil habitantes. Cuando una cifra chica se podría despejar restando del total, se oculta también otra («oculto»).

| Señales | Valor |
|---|---|
| Dominios con señal | 1,692 |
| Sin estado | oculto (5 o más) |
| Guanajuato, nivel 1 | oculto (5 o más) |
| Jalisco, nivel 1 | menos de 5 |
| Cada una de las demás entidades | 0 |
| Nivel 2, en cada entidad | 0 |
| Con servicio estatal (predial, tenencia, placas, licencia, agua, refrendo o multas) | 0 |

Aparte, y sin mezclarse con lo anterior, se cuentan los subdominios **oficiales** de los gobiernos estatales bajo `gob.mx` con certificado nuevo entre el 21 de noviembre y el 18 de diciembre de 2026 (corte a las 00:00 UTC). Son 956 en total. Los valores más altos:

| Entidad | Subdominios oficiales |
|---|---|
| Ciudad de México | 234 |
| Chiapas | 197 |
| Estado de México | 85 |
| Quintana Roo | 78 |
| Guanajuato | 47 |
| Jalisco | 43 |
| Nayarit | 39 |
| Campeche | 31 |
| Veracruz | 25 |
| Colima | 22 |
| Tabasco | 22 |

**Lectura.**

- **El resultado es casi nulo, y así se reporta.** No hubo señales de nivel 2 ni con servicio estatal.
- **En la capa oficial, Ciudad de México y Chiapas van arriba,** con 234 y 197. Tener muchas direcciones oficiales no indica nada malo, y tampoco dice que un gobierno sea más digital que otro: un comodín o una renovación cambian el conteo.
- **Guerrero y Oaxaca no tienen conteo en la capa oficial, y eso engaña.** El JSON trae 0 para Guerrero y 0 para Oaxaca, porque nuestro catálogo revisado no tiene ningún dominio estatal de esas dos entidades. Debe leerse como «sin dominio revisado».

**Explicación alterna más fuerte.** El cero sale en buena parte de nuestras reglas. Estado más servicio suma lo mismo que una marca sola: no alcanza el umbral, se queda en mención, y las menciones no entran al mapa. Un nombre con la palabra «pago» y una ciudad tampoco se atribuye. Las abreviaturas de estados que también son palabras comunes se dejaron fuera para no confundir. En sentido contrario, un proveedor técnico del propio gobierno también puede usar nombres con la dirección oficial escrita dentro.

**Incertidumbre.** Son ocho días y cuatro logs, y diciembre puede no ser la temporada de estos trámites; eso es una sospecha que no hemos medido. La precisión de las señales no está medida y no se visitó ningún sitio. La fecha es el inicio de vigencia del certificado, no el día en que nació el sitio. En la capa oficial, un certificado comodín esconde direcciones y una renovación cuenta como nueva.

## Interpretación

El mapa debía mostrar a qué gobiernos estatales se parecen los nombres con señal. Con estas reglas y en esta ventana no da para un mapa, en parte porque el catálogo es sobre todo de marcas de alcance nacional.

- **Para los gobiernos cuyo sitio se parece a alguno de estos nombres (Guanajuato y Jalisco):** son pocos nombres y se pueden revisar uno por uno. No dice nada malo de esos estados.
- **Para las secretarías de finanzas estatales:** conviene repetir la medición en la temporada de pago de cada estado. Este resultado no es razón para bajar la guardia.
- **Para nuestro tablero:** el mapa no debe ser la pieza principal. Una frase y una lista lo explican mejor, y la capa de direcciones oficiales va en un mapa aparte, para que nadie lea una dirección oficial como si fuera una señal.
- **Para el método:** conviene publicar cuántas menciones nombran un estado y un servicio. Hoy el JSON no lo trae, y es justo el dato que ayudaría a entender el cero.

## De dónde sale

- **Consulta:** ninguna de las cinco; es el mapa por estado, que usa las mismas señales de la consulta 2.
- **Bloques del JSON:** `estados`, `kpis[id=senales]`, `kpis[id=senales_con_servicio]`, `kpis[id=subdominios_gobmx_estatal]`, `ventana_gob_mx`, `regimenes[id=r1].logs`, `validacion` y `notas[id=estados]`.
- **Motor:** Cassandra (`ct.senales` y `ct.gob_mx`). Python asigna el estado y cuenta, en `analisis/estados.py`.

[Volver a los hallazgos del README](../../README.md#51-hallazgos)
