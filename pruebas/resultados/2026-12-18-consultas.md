# Consultas 1 a 5 y mapa por estado (2026-12-18)

Contrato 3.0.0; código c2ae808060ef0e0ed68a9a432c2f3100ec1832f4; generado 2026-12-18T05:34:35Z. Sale del archivo de agregados ya suprimido: «<5» = de 1 a 4; «x» = 5 o más, oculto para que no se despeje otra celda; «—» = no se publica.

## Indicadores

| indicador | valor | unidad |
|---|---|---|
| Dominios con señal | 1692 | dominios |
| Dominios con mención | 5802 | dominios |
| Entradas de CT leídas | 292225024 | entradas |
| Entradas faltantes | 0 | entradas |
| Errores de lectura | 0 | errores |
| Señales con servicio estatal | 0 | dominios |
| Subdominios estatales de gob.mx nuevos | 956 | subdominios |
| Subdominios de gob.mx con certificado nuevo | 10593 | subdominios |
| Contratos de TI de la APF, 2023 a 2026 | 5857 | contratos |
| Celdas ocultas en marcas_por_dia | 10.4 | por_ciento |
| Celdas ocultas en consulta_1 | 80.0 | por_ciento |
| Celdas ocultas en consulta_2 | 10.4 | por_ciento |
| Celdas ocultas en consulta_3 | 9.1 | por_ciento |
| Celdas ocultas en estados | 9.5 | por_ciento |
| Celdas ocultas en consulta_4 | 29.0 | por_ciento |
| Celdas ocultas en consulta_5 | 7.4 | por_ciento |

Cuántos nombres de sitio con señal de suplantación vimos aparecer en los registros públicos de certificados. Una señal es un indicio, no una prueba. Señales: 1692 dominios distintos con nivel señal, cada uno una vez (es el total del mapa). Se leyeron 12308 filas de señales (r1 del 2026-12-10 al 2026-12-18 00:00:00 UTC). Recuento: de 7113 filas que el detector marcó con nivel señal, 4096 se contaron como mención porque llegaban al umbral solo por una llave usada por más de 10 dominios con señal (llaves así: <5; son infraestructura compartida, como un hosting), y 11 porque su certificado también trae un nombre real bajo gob.mx (probablemente oficial). Ninguna de ellas entra al grafo ni a los conteos de señales. Las menciones van aparte y no suman a las señales. Entradas, faltantes y errores de lectura son métricas de operación y no se suprimen. Qué fracción de las señales viene de la regla marca_token con un solo indicio no se midió en esta corrida.

## Candidatos a campaña (pregunta 1)

¿Cuántos candidatos a campaña (grupos de 3 o más dominios con señal que comparten certificado o llave) hubo por marca, de qué tamaño y cuánto duraron?

| total | componente mayor | excluidos por revisión | revisado a mano |
|---|---|---|---|
| 7 | <5 | 0 | no |

| tamaño (dominios con señal) | candidatos |
|---|---|
| 3-4 | 7 |
| 5-9 | 0 |
| 10-49 | 0 |
| 50-199 | 0 |
| 200+ | 0 |

| marca | candidatos | mediana de dominios | mediana de días |
|---|---|---|---|
| banamex | <5 | — | — |
| banorte | <5 | — | — |
| bbva | <5 | — | — |
| coppel | <5 | — | — |
| gobmx | <5 | — | — |
| mercado-pago | <5 | — | — |
| santander | <5 | — | — |
| scotiabank | <5 | — | — |
| telmex | <5 | — | — |

Buscamos sitios con señal que comparten piezas técnicas (el mismo certificado o la misma llave), como pistas de que alguien los montó juntos. Candidatos a campaña: grupos de 3 o más dominios con señal que comparten certificado o llave. La unidad de tamaño es el dominio con señal: los demás nombres del mismo certificado unen pero no cuentan. Una llave usada por más de 10 dominios con señal no une (es infraestructura compartida, no un operador), y un certificado con más de 10 dominios distintos tampoco. Recuento: de 7113 filas que el detector marcó con nivel señal, 4096 se contaron como mención porque llegaban al umbral solo por una llave usada por más de 10 dominios con señal (llaves así: <5; son infraestructura compartida, como un hosting), y 11 porque su certificado también trae un nombre real bajo gob.mx (probablemente oficial). Ninguna de ellas entra al grafo ni a los conteos de señales. Ningún grupo pasó de 200 dominios con señal, así que no hizo falta revisión a mano. Las medianas solo se publican con 5 o más candidatos a campaña en la marca. Un grupo de candidatos a campaña no prueba que haya una sola persona detrás.

## Dominios con señal por marca, día a día (pregunta 2)

¿Cómo cambia, día a día y dentro de cada régimen del detector, el número de dominios con señal por marca?

| serie | 2026-12-10 | 2026-12-11 | 2026-12-12 | 2026-12-13 | 2026-12-14 | 2026-12-15 | 2026-12-16 | 2026-12-17 |
|---|---|---|---|---|---|---|---|---|
| gob.mx / CURP / RENAPO | 37 | 35 | 34 | 12 | 17 | 18 | 25 | 23 |
| BBVA México | 17 | 25 | 43 | 14 | 17 | 8 | 15 | 17 |
| Banorte | 8 | 12 | 37 | 5 | <5 | 15 | 7 | 8 |
| Santander México | 49 | 40 | 32 | 19 | 20 | 22 | 11 | 38 |
| Banamex | 5 | <5 | <5 | <5 | <5 | 5 | 33 | 14 |
| HSBC México | 6 | 8 | <5 | <5 | 8 | 10 | 5 | <5 |
| Scotiabank México | 11 | 5 | 8 | <5 | 10 | <5 | 8 | 16 |
| Coppel / BanCoppel | 44 | 51 | 48 | 43 | 47 | 47 | 52 | 71 |
| Mercado Pago / Mercado Libre | 36 | 30 | 13 | 19 | 23 | 23 | 23 | 27 |
| Telmex | 35 | 47 | 28 | 71 | 31 | 38 | 38 | 25 |
| Telcel | 16 | 22 | 33 | 15 | 18 | 17 | 22 | 26 |
| Otras marcas | 14 | 12 | 18 | 15 | 10 | 15 | 9 | 21 |

Cómo cambia, día por día, el número de sitios con señal por marca. Con tan pocos días todavía no se puede hablar de una tendencia. Dominios con señal por marca y por día UTC, dentro de cada régimen del detector (r1 del 2026-12-10 al 2026-12-18 00:00:00 UTC): 8 días, 8 completos. Un dominio con dos marcas cuenta en las dos, así que las series no suman el total y este bloque no publica total. detectado_en es el inicio de vigencia del certificado, no la fecha en que se vio. Ninguna serie une dos regímenes del detector. Las marcas con menos de 5 dominios en más de la mitad de los días van juntas en Otras marcas. El último día sigue llenándose: entre el inicio de vigencia de un certificado y su registro en el log pasan horas (el 90 % llega en 4 a 17 horas y el 3.4 % tarda más de 24 horas), así que los últimos días cuentan de menos. Sale de Cassandra y cuenta lo mismo que marcas_por_dia. Con 8 días completos en el régimen no alcanza para hablar de tendencia.

## Marcas por día

| serie | 2026-12-10 | 2026-12-11 | 2026-12-12 | 2026-12-13 | 2026-12-14 | 2026-12-15 | 2026-12-16 | 2026-12-17 |
|---|---|---|---|---|---|---|---|---|
| gob.mx / CURP / RENAPO | 37 | 35 | 34 | 12 | 17 | 18 | 25 | 23 |
| BBVA México | 17 | 25 | 43 | 14 | 17 | 8 | 15 | 17 |
| Banorte | 8 | 12 | 37 | 5 | <5 | 15 | 7 | 8 |
| Santander México | 49 | 40 | 32 | 19 | 20 | 22 | 11 | 38 |
| Banamex | 5 | <5 | <5 | <5 | <5 | 5 | 33 | 14 |
| HSBC México | 6 | 8 | <5 | <5 | 8 | 10 | 5 | <5 |
| Scotiabank México | 11 | 5 | 8 | <5 | 10 | <5 | 8 | 16 |
| Coppel / BanCoppel | 44 | 51 | 48 | 43 | 47 | 47 | 52 | 71 |
| Mercado Pago / Mercado Libre | 36 | 30 | 13 | 19 | 23 | 23 | 23 | 27 |
| Telmex | 35 | 47 | 28 | 71 | 31 | 38 | 38 | 25 |
| Telcel | 16 | 22 | 33 | 15 | 18 | 17 | 22 | 26 |
| Otras marcas | 14 | 12 | 18 | 15 | 10 | 15 | 9 | 21 |

Cuántos sitios con señal apuntaron a cada marca, día por día. El último día todavía no termina de llegar. Dominios con señal por marca y por día UTC, dentro de cada régimen del detector (r1 del 2026-12-10 al 2026-12-18 00:00:00 UTC): 8 días, 8 completos. Un dominio con dos marcas cuenta en las dos, así que las series no suman el total y este bloque no publica total. detectado_en es el inicio de vigencia del certificado, no la fecha en que se vio. Ninguna serie une dos regímenes del detector. Las marcas con menos de 5 dominios en más de la mitad de los días van juntas en Otras marcas. El último día sigue llenándose: entre el inicio de vigencia de un certificado y su registro en el log pasan horas (el 90 % llega en 4 a 17 horas y el 3.4 % tarda más de 24 horas), así que los últimos días cuentan de menos.

## Autoridades certificadoras (pregunta 3)

¿Qué autoridades certificadoras emiten más certificados con señal por millón de certificados emitidos?

| régimen | CA | certificados con señal | entradas | por millón |
|---|---|---|---|---|
| r1 | Amazon | 23 | 9119856 | 2.52 |
| r1 | DigiCert | 47 | 1877224 | 25.04 |
| r1 | GoDaddy | 54 | 8039320 | 6.72 |
| r1 | Google Trust Services | 650 | 39184643 | 16.59 |
| r1 | Let's Encrypt | 2025 | 75168390 | 26.94 |
| r1 | Microsoft | 21 | 1914336 | 10.97 |
| r1 | Sectigo | 19 | 711906 | 26.69 |
| r1 | SSL | 28 | 1463369 | 19.13 |
| r1 | ZeroSSL | 21 | 2106572 | 9.97 |
| r1 | Otras | 10 | 256461 | — |
| r1 | sin_mapa | 40 | 0 | — |

| régimen | certificados con señal |
|---|---|
| r1 | 2938 |

Qué autoridades certificadoras emitieron más certificados con señal, en proporción a todo lo que emiten. Emitir mucho en automático no quiere decir actuar mal. Certificados con señal por autoridad certificadora y por millón de entradas de esa autoridad en los logs leídos, en cada régimen (r1 del 2026-12-10 al 2026-12-18 00:00:00 UTC). La tasa es aproximada: el numerador sale del grafo y el denominador de Cassandra, leídos en momentos un poco distintos, y el denominador aproxima los certificados distintos de la autoridad (el conteo mayor entre los dos operadores de log y entre precertificados y certificados finales, sumando los tramos de vencimiento), así que el orden entre tasas parecidas no es firme. La tasa sale null con menos de 100 mil entradas o si su conteo está oculto. Las autoridades con menos de 5 certificados con señal se juntan en Otras; sin_mapa son emisores que todavía no tienen nombre público. Ojo: la tasa refleja el volumen de emisión automática de cada CA, no su conducta; una CA no revisa el contenido del sitio.

## Mapa por estado

| entidad | nivel 1 | nivel 2 | total | por 100 mil |
|---|---|---|---|---|
| Aguascalientes | 0 | 0 | 0 | 0.0 |
| Baja California | 0 | 0 | 0 | 0.0 |
| Baja California Sur | 0 | 0 | 0 | 0.0 |
| Campeche | 0 | 0 | 0 | 0.0 |
| Coahuila | 0 | 0 | 0 | 0.0 |
| Colima | 0 | 0 | 0 | 0.0 |
| Chiapas | 0 | 0 | 0 | 0.0 |
| Chihuahua | 0 | 0 | 0 | 0.0 |
| Ciudad de México | 0 | 0 | 0 | 0.0 |
| Durango | 0 | 0 | 0 | 0.0 |
| Guanajuato | x | 0 | x | — |
| Guerrero | 0 | 0 | 0 | 0.0 |
| Hidalgo | 0 | 0 | 0 | 0.0 |
| Jalisco | <5 | 0 | <5 | — |
| Estado de México | 0 | 0 | 0 | 0.0 |
| Michoacán | 0 | 0 | 0 | 0.0 |
| Morelos | 0 | 0 | 0 | 0.0 |
| Nayarit | 0 | 0 | 0 | 0.0 |
| Nuevo León | 0 | 0 | 0 | 0.0 |
| Oaxaca | 0 | 0 | 0 | 0.0 |
| Puebla | 0 | 0 | 0 | 0.0 |
| Querétaro | 0 | 0 | 0 | 0.0 |
| Quintana Roo | 0 | 0 | 0 | 0.0 |
| San Luis Potosí | 0 | 0 | 0 | 0.0 |
| Sinaloa | 0 | 0 | 0 | 0.0 |
| Sonora | 0 | 0 | 0 | 0.0 |
| Tabasco | 0 | 0 | 0 | 0.0 |
| Tamaulipas | 0 | 0 | 0 | 0.0 |
| Tlaxcala | 0 | 0 | 0 | 0.0 |
| Veracruz | 0 | 0 | 0 | 0.0 |
| Yucatán | 0 | 0 | 0 | 0.0 |
| Zacatecas | 0 | 0 | 0 | 0.0 |

| sin estado |
|---|
| x |

| servicio estatal | señales |
|---|---|
| predial | 0 |
| tenencia | 0 |
| placas | 0 |
| licencia | 0 |
| agua | 0 |
| refrendo | 0 |
| multas | 0 |

| entidad (clave) | subdominios estatales de gob.mx |
|---|---|
| 01 | <5 |
| 02 | 5 |
| 03 | <5 |
| 04 | 31 |
| 05 | 7 |
| 06 | 22 |
| 07 | 197 |
| 08 | 11 |
| 09 | 234 |
| 10 | 18 |
| 11 | 47 |
| 12 | 0 |
| 13 | <5 |
| 14 | 43 |
| 15 | 85 |
| 16 | 21 |
| 17 | 15 |
| 18 | 39 |
| 19 | 7 |
| 20 | 0 |
| 21 | <5 |
| 22 | <5 |
| 23 | 78 |
| 24 | <5 |
| 25 | 10 |
| 26 | <5 |
| 27 | 22 |
| 28 | <5 |
| 29 | 6 |
| 30 | 25 |
| 31 | 14 |
| 32 | <5 |

A qué estado apuntan las señales, por ejemplo un sitio que imita el portal de un gobierno estatal. No dice desde dónde operan ni dónde hay víctimas. El mapa dice a qué estado apuntan las señales, no desde dónde operan ni dónde hay víctimas. Nivel 1: la señal imita un dominio oficial estatal. Nivel 2: el nombre trae un estado junto con un servicio estatal. Las demás (x) quedan sin estado. Cada dominio cuenta una vez. Junto al mapa va el desglose por servicio estatal, que se lee aunque el nivel 1 salga casi vacío. Los subdominios nuevos de gobiernos estatales en gob.mx van en una capa aparte (ventana del 2026-11-21 al 2026-12-18): no son señales y no se suman al mapa. Tasa por 100 mil habitantes; fuente de la población: INEGI, Censo de Población y Vivienda 2020.

## Subdominios de gob.mx y contratos de TI (pregunta 4)

¿Qué dependencias tienen más subdominios gob.mx con certificado nuevo en la ventana, frente a lo que gastan en contratos de TI?

| dependencia | siglas | subdominios | contratos de TI | proveedores | monto (MXN) |
|---|---|---|---|---|---|
| AEROLÍNEA DEL ESTADO MEXICANO, S.A. DE C.V. | AEM | 0 | 8 | 7 | 55737040.95 |
| AGENCIA DE TRANSFORMACIÓN DIGITAL Y TELECOMUNICACIONES | ATDT | 453 | <5 | <5 | — |
| AGENCIA FEDERAL DE AVIACION CIVIL | AFAC | <5 | <5 | 0 | — |
| AGENCIA NACIONAL DE ADUANAS DE MÉXICO | ANAM | <5 | 5 | <5 | — |
| AGENCIA NACIONAL DE SEGURIDAD INDUSTRIAL Y DE PROTECCION AL MEDIO AMBIENTE DEL SECTOR HIDROCARBUROS | ASEA | 12 | 13 | 7 | 5167531.07 |
| AGROASEMEX, S.A. | AGROASEMEX | <5 | 52 | 23 | 48771239.3 |
| ARCHIVO GENERAL DE LA NACION | AGN | 11 | <5 | <5 | — |
| AUTORIDAD EDUCATIVA FEDERAL EN LA CIUDAD DE MÉXICO | AEFCM | <5 | 6 | 5 | 651713462.19 |
| BANCO NACIONAL DE COMERCIO EXTERIOR, S.N.C. | BANCOMEXT | <5 | 57 | 32 | 327533984.57 |
| BANCO NACIONAL DE OBRAS Y SERVICIOS PUBLICOS, S.N.C. | BANOBRAS | <5 | 36 | 23 | 1325844695.36 |
| CAMINOS Y PUENTES FEDERALES DE INGRESOS Y SERVICIOS CONEXOS | CAPUFE | <5 | 54 | 20 | 207064745.7 |
| CENTRO NACIONAL DE CONTROL DE ENERGÍA | CENACE | 7 | 82 | 30 | 831707869.24 |
| CENTROS DE INTEGRACIÓN JUVENIL, A.C. | CIJ | 12 | 20 | 7 | 5046714.97 |
| COMISION EJECUTIVA DE ATENCION A VICTIMAS | CEAV | <5 | 20 | 7 | 84291061.67 |
| COMISIÓN FEDERAL PARA LA PROTECCIÓN CONTRA RIESGOS SANITARIOS | COFEPRIS | <5 | <5 | <5 | — |
| COMISIÓN NACIONAL ANTIMONOPOLIO | CNA | <5 | 42 | 17 | 25760116.73 |
| COMISION NACIONAL DE CULTURA FISICA Y DEPORTE | CONADE | <5 | 11 | 7 | 784841584.78 |
| COMISION NACIONAL DE LIBROS DE TEXTO GRATUITOS | CONALITEG | <5 | 33 | 20 | 26532950.87 |
| COMISION NACIONAL DE SEGUROS Y FIANZAS | CNSF | <5 | 56 | 23 | 127602621.29 |
| COMISION NACIONAL DE VIVIENDA | CONAVI | <5 | 6 | <5 | — |
| COMISION NACIONAL DEL AGUA | CONAGUA | 7 | 25 | 14 | 803484644.23 |
| COMISION NACIONAL DEL SISTEMA DE AHORRO PARA EL RETIRO | CONSAR | <5 | 57 | 24 | 212263273.7 |
| COMISION NACIONAL PARA LA MEJORA CONTINUA DE LA EDUCACION | MEJOREDU | <5 | 15 | 11 | 14038033.33 |
| COMISION NACIONAL PARA LA PROTECCION Y DEFENSA DE LOS USUARIOS DE SERVICIOS FINANCIEROS | CONDUSEF | <5 | 31 | 16 | 81247940.06 |
| COMPAÑÍA OPERADORA DEL CENTRO CULTURAL Y TURISTICO DE TIJUANA, S.A. DE C.V. | CECUT | 31 | 21 | <5 | — |
| CONSEJERIA JURIDICA DEL EJECUTIVO FEDERAL | CJEF | 7 | 8 | <5 | — |
| FIDEICOMISO DE LOS SISTEMAS NORMALIZADO DE COMPETENCIA LABORAL Y DE CERTIFICACION DE COMPETENCIA LABORAL | CONOCER | <5 | 25 | 12 | 42028506.58 |
| FIDEICOMISO FONDO NACIONAL DE FOMENTO EJIDAL | FIFONAFE | <5 | 7 | 5 | 3599150.0 |
| FINANCIERA NACIONAL DE DESARROLLO AGROPECUARIO, RURAL, FORESTAL Y PESQUERO | FND | <5 | <5 | <5 | — |
| FONDO DE GARANTIA Y FOMENTO PARA LA AGRICULTURA, GANADERIA Y AVICULTURA | FIRA | <5 | 54 | 26 | 445681450.21 |
| FONDO NACIONAL DE FOMENTO AL TURISMO | FONATUR | 6 | 9 | 5 | — |
| HOSPITAL GENERAL DE MÉXICO "DR. EDUARDO LICEAGA" | HGM | 5 | 8 | <5 | — |
| IMPRESORA Y ENCUADERNADORA PROGRESO, S.A. DE C.V. | IEPSA | 10 | 14 | 9 | 9748774.87 |
| INSTITUTO DE SEGURIDAD Y SERVICIOS SOCIALES DE LOS TRABAJADORES DEL ESTADO | ISSSTE | <5 | 92 | 44 | 4326582410.8 |
| INSTITUTO MEXICANO DE CINEMATOGRAFIA | IMCINE | 9 | 17 | 10 | 13220315.94 |
| INSTITUTO MEXICANO DE LA PROPIEDAD INDUSTRIAL | IMPI | <5 | 55 | 24 | 315124450.6 |
| INSTITUTO MEXICANO DEL SEGURO SOCIAL | IMSS | <5 | 196 | 68 | 7953776779.71 |
| INSTITUTO NACIONAL DE ANTROPOLOGIA E HISTORIA | INAH | 79 | 7 | 6 | 32604277.63 |
| INSTITUTO NACIONAL DE BELLAS ARTES Y LITERATURA | INBAL | 189 | 29 | 6 | 39377616.2 |
| INSTITUTO NACIONAL DE CANCEROLOGÍA | INCAN | <5 | 12 | <5 | — |
| INSTITUTO NACIONAL DE ENFERMEDADES RESPIRATORIAS ISMAEL COSÍO VILLEGAS | INER | <5 | 17 | 11 | 11433065.95 |
| INSTITUTO NACIONAL DE INVESTIGACIONES FORESTALES, AGRICOLAS Y PECUARIAS | INIFAP | 17 | 16 | 9 | 66975089.11 |
| INSTITUTO NACIONAL DE INVESTIGACIONES NUCLEARES | ININ | <5 | <5 | <5 | — |
| INSTITUTO NACIONAL DE LA ECONOMIA SOCIAL | INAES | <5 | 7 | <5 | — |
| INSTITUTO NACIONAL DE LENGUAS INDIGENAS | INALI | 5 | 13 | 10 | 8218161.23 |
| INSTITUTO NACIONAL DE MIGRACION | INM | <5 | 8 | 5 | 743979052.98 |
| INSTITUTO NACIONAL DE PSIQUIATRÍA RAMÓN DE LA FUENTE MUÑIZ | INPSIQ | 15 | 53 | 15 | 33536729.98 |
| INSTITUTO NACIONAL DE REHABILITACIÓN LUIS GUILLERMO IBARRA IBARRA | INR | <5 | 9 | 5 | 14682493.46 |
| INSTITUTO NACIONAL PARA LA EDUCACION DE LOS ADULTOS | INEA | <5 | 13 | 8 | 10309212.73 |
| LABORATORIOS DE BIOLÓGICOS Y REACTIVOS DE MÉXICO, S.A. DE C.V. | BIRMEX | 9 | 9 | 7 | 72160114.66 |
| NACIONAL FINANCIERA, S.N.C. | NAFIN | 5 | 102 | 40 | 411212258.91 |
| OFICINA DE LA PRESIDENCIA DE LA REPUBLICA | PR | 18 | 9 | 5 | — |
| ORGANISMO PROMOTOR DE INVERSIONES EN TELECOMUNICACIONES (SICT) | PROMTEL | <5 | 8 | <5 | — |
| PROCURADURIA AGRARIA | PA | 5 | 15 | 8 | 23441553.06 |
| PROCURADURIA FEDERAL DE PROTECCION AL AMBIENTE | PROFEPA | <5 | 7 | 5 | — |
| REGISTRO AGRARIO NACIONAL | RAN | 5 | 5 | <5 | — |
| SECRETARIA DE BIENESTAR | BIENESTAR | <5 | 9 | <5 | — |
| SECRETARIA DE CULTURA | CULTURA | 34 | 17 | 11 | 128988075.5 |
| SECRETARIA DE EDUCACION PUBLICA | SEP | 46 | 27 | 18 | 1014982927.21 |
| SECRETARIA DE HACIENDA Y CREDITO PUBLICO | SHCP | 42 | 20 | 11 | 257526245.5 |
| SECRETARÍA DE LAS MUJERES (MUJERES) | SEMUJERES | 51 | 21 | 12 | 27257372.23 |
| SECRETARIA DE MARINA | SEMAR | <5 | 189 | 48 | 377732586.86 |
| SECRETARIA DE MEDIO AMBIENTE Y RECURSOS NATURALES | SEMARNAT | <5 | 29 | 18 | 98481312.49 |
| SECRETARIA DE SEGURIDAD Y PROTECCION CIUDADANA | SSPC | <5 | 20 | 12 | 208952300.9 |
| SECRETARIA DE TURISMO | SECTUR | <5 | 20 | 12 | 58309885.29 |
| SECRETARIA DEL TRABAJO Y PREVISION SOCIAL | STPS | <5 | 12 | 5 | — |
| SERVICIO DE ADMINISTRACION TRIBUTARIA | SAT | 38 | 13 | 6 | 2427731902.79 |
| SERVICIO DE PROTECCION FEDERAL | SPF | <5 | 14 | 5 | — |
| SERVICIOS DE SALUD DEL INSTITUTO MEXICANO DEL SEGURO SOCIAL PARA EL BIENESTAR (IMSS-BIENESTAR) | IMSS-BIENESTAR | <5 | 47 | 20 | 640529133.13 |
| SISTEMA PUBLICO DE RADIODIFUSION DEL ESTADO MEXICANO | SPR | <5 | 31 | 15 | 38806881.55 |
| TRIBUNAL FEDERAL DE JUSTICIA ADMINISTRATIVA | TFJA | 98 | 58 | 25 | 127663920.96 |
| Dependencias sin dominio revisado | — | no revisado | 3840 | 852 | 24790460266.13 |
| Sin dependencia asignada | — | 9283 | 0 | 0 | — |

Cuántas direcciones nuevas bajo gob.mx abrió cada dependencia federal en estas semanas, junto a lo que gastó en tecnología en cuatro años. Solo salen las dependencias cuyos dominios revisamos a mano; de las demás no sabemos cuántas abrieron. Subdominios de gob.mx con certificado nuevo en la ventana (del 2026-11-21 al 2026-12-18), por dependencia de la APF, junto a sus contratos de TI de 2023 a 2026. Las dos cifras van juntas, nunca como cociente: la ventana es de semanas y el gasto, de cuatro años. La tabla trae solo las 71 dependencias de la APF con al menos un dominio revisado: el equipo revisó a mano 103 filas del catálogo de dominios de gob.mx (de la APF y de los gobiernos estatales). Sus subdominios son los de sus dominios revisados, sin el comodín y cada uno una vez. Las dependencias fuera de la tabla no tienen dominio revisado: sus contratos de TI van juntos en Dependencias sin dominio revisado (166 dependencias), con los subdominios en blanco (no revisado), porque nadie buscó sus dominios y un 0 diría que no crearon ninguno. Sin dependencia asignada son los subdominios de dominios de gob.mx sin fila revisada: sobre todo organismos municipales y estatales, y dependencias federales sin revisar; no lleva contratos. Los subdominios de los gobiernos estatales van en la capa aparte del mapa. Proveedores: personas morales distintas (un contrato de persona física no tiene proveedor). El monto, en pesos, solo se publica con 5 o más proveedores con contratos en pesos; los contratos en otra moneda se cuentan pero no se suman. No tener subdominios propios no indica ninguna irregularidad.

## Proveedores en la lista 69-B (pregunta 5)

¿Cuánto gasto fue a proveedores (personas morales) listados en la 69-B, por situación y por momento?

| conjunto | situación | momento | contratos | proveedores | monto (MXN) | proporción del gasto en TI |
|---|---|---|---|---|---|---|
| Contratos APF de TI | definitivo | despues | 0 | 0 | — | — |
| Contratos APF de TI | definitivo | antes | 0 | 0 | — | — |
| Contratos APF de TI | definitivo | sin_fecha | 0 | 0 | — | — |
| Contratos APF de TI | presunto | despues | 0 | 0 | — | — |
| Contratos APF de TI | presunto | antes | 0 | 0 | — | — |
| Contratos APF de TI | presunto | sin_fecha | 0 | 0 | — | — |
| Contratos APF fuera de TI | definitivo | despues | 0 | 0 | — | — |
| Contratos APF fuera de TI | definitivo | antes | 13 | 9 | 200230526.18 | — |
| Contratos APF fuera de TI | definitivo | sin_fecha | 0 | 0 | — | — |
| Contratos APF fuera de TI | presunto | despues | 23 | <5 | — | — |
| Contratos APF fuera de TI | presunto | antes | 31 | 13 | 72590905.62 | — |
| Contratos APF fuera de TI | presunto | sin_fecha | 0 | 0 | — | — |

Cuánto dinero público fue a empresas que aparecen en la lista del artículo 69-B del SAT, separado en compras de tecnología y en el resto. Aparecer como presunto no es lo mismo que aparecer como definitivo. Gasto en contratos de la APF de 2023 a 2026 con proveedores (personas morales) que aparecen en el listado del artículo 69-B del Código Fiscal de la Federación, solo la cifra nacional, en dos conjuntos que no se traslapan: Contratos APF de TI y Contratos APF fuera de TI. En el conjunto de TI no hubo ningún contrato con un proveedor definitivo o presunto del listado: es un resultado nulo, y se publica como tal. Definitivo: el proveedor tiene una publicación como definitivo y ninguna como desvirtuado ni como sentencia favorable; los que tienen Desvirtuado o Sentencia Favorable no cuentan. Presunto va aparte: presunto no es definitivo. Antes y después comparan la fecha del contrato (la de firma o, si falta, la de inicio) con la del listado (para el definitivo, su publicación en el DOF o, si falta, en la página del SAT; para el presunto, la de la presunción): describen fechas, nada más, y el listado puede estar impugnado. Sin fecha: el proveedor no tiene fecha de listado. El cruce es solo por RFC exacto y cubre solo personas morales: 410 contratos de TI no llevan RFC ni nombre (persona física o RFC no válido) y no se cruzan. Proveedores: personas morales distintas en cada renglón. El monto, en pesos, sale solo con 5 o más proveedores con contratos en pesos; si no, menos de 5 proveedores; no se publica el monto. La proporción del gasto en TI (el monto entre todo el gasto en TI de la APF en esos años) solo va en el conjunto de TI y sale en blanco si el monto no se publica.

## Validación del detector

Todavía no revisamos a mano una muestra de señales, así que no sabemos qué tan seguido acierta el detector. Precisión no medida: todavía no hay una muestra de señales etiquetada a mano. Cuando la haya, este bloque dará la precisión en K con su intervalo de Wilson al 95 %.
