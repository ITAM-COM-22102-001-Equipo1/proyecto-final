# Datos México 2.0

**Observatorio de México en tiempo casi real**

Proyecto final · Bases de Datos No Relacionales · COM-22102-001 · ITAM · Otoño 2026

| Integrante | Clave Única |
|---|---|
| José Roberto Uribe Clemente | 214129 |
| Emiliano Sebastián Millán Giffard | 214360 |
| Gerardo André Butrón Ramírez | 217582 |

---

## 1. Planteamiento

Datos México (datosmexico.org) es un observatorio de datos abiertos del país que fue creado por integrantes de este equipo. Hasta ahora ha trabajado con información que ya estaba publicada, siendo el padrón de servidores públicos de la Ciudad de México, la ENIGH, la ENOE y las series de CONSAR las fuentes principales, datos que cambian poco y que se consultan una vez publicados. Este proyecto lo lleva a otro panorama, el de lo que ocurre hoy.

La pregunta que guía el trabajo es qué está pasando en México en este momento y cómo se relaciona con la situación económica de cada estado. Una consulta sería, por ejemplo, si en los estados donde hay conversación sobre empleo o pensiones se observan niveles distintos de informalidad o de ingreso. Responderla exige datos que lleguen todo el tiempo, y eso cambia por completo la forma de guardarlos y de analizarlos.

### 1.1 Temas que cubre el proyecto

Datos México ya trabaja pensiones con las series de CONSAR, que se mantiene como tema nacional porque esas series no se desagregan por estado. Este proyecto agrega tres temas nuevos. Se eligieron porque el stream los cubre con suficiente volumen, se pueden ubicar por estado y tienen un dato oficial contra el cual compararlos.

| Tema | Qué se captura en GDELT | Qué se captura en Bluesky | Dato oficial para el cruce | Pregunta |
|---|---|---|---|---|
| **1. Empleo y conflicto laboral** | Protestas (CAMEO 14), como huelgas, paros y bloqueos (143 y 144), con actores laborales (`LAB`) o empresariales (`BUS`) | Publicaciones sobre huelgas, despidos, salario mínimo e informalidad | ENOE: informalidad, desocupación y ocupados por sector, por estado y trimestre | ¿Los estados con más conflicto laboral en las noticias y en redes tienen más informalidad o desocupación? |
| **2. Seguridad y violencia** | Conflicto material (`QuadClass` 4): agresiones, enfrentamientos y violencia masiva (CAMEO 18, 19 y 20), con actores criminales (`CRM`), policiales (`COP`) o militares (`MIL`) | Publicaciones sobre inseguridad, balaceras y desapariciones | Incidencia delictiva estatal del SESNSP, que se incorporará como conjunto nuevo de Datos México, y población del Censo 2020 para calcular tasas | ¿La cobertura de violencia de cada estado es proporcional a los delitos registrados, o hay estados sobrecubiertos y otros invisibles? |
| **3. Educación y conflicto magisterial** | Protestas (CAMEO 14) con actores del sector educativo (`EDU`), como paros y marchas de maestros | Publicaciones sobre la CNTE, paros, la SEP y reformas educativas | Censo 2020 (escolaridad promedio) y ANUIES (matrícula de educación superior por estado) | ¿Dónde se concentra el conflicto educativo y cómo se relaciona con el rezago escolar de cada estado? |

Cada tema se define con tres filtros: códigos CAMEO en GDELT, palabras clave y hashtags en Bluesky, y el indicador oficial contra el que se compara. La lista final de códigos y palabras se cerrará en la etapa de procesamiento, después de revisar una muestra real. Como Bluesky solo se puede ubicar por estado cuando el texto menciona un lugar, estos temas también se reportarán a nivel nacional. En seguridad se analizarán únicamente agregados por estado y periodo: no se identificará a víctimas ni se reproducirán publicaciones sobre hechos violentos.

## 2. Selección de los streams

Para elegir la fuente se consideraron cuatro criterios. Los datos tenían que ser reales, tenían que decir algo sobre la sociedad mexicana y no solo sobre un sistema técnico, tenían que traer muchos atributos por evento y tenían que llegar a un ritmo suficiente para trabajarlos como flujo.

Quedaron dos streams que se complementan.

| Stream | Qué aporta | Cómo llega |
|---|---|---|
| **GDELT 2.0**, tablas de eventos y de menciones | Lo que reportan los medios del mundo, con actores, tipo de hecho, tono y lugar | Archivos cada 15 minutos que el proyecto reparte fila por fila como flujo |
| **Bluesky**, publicaciones | De qué habla la gente en una red social pública | Mensajes en vivo, sin necesidad de cuenta |

GDELT responde a qué pasa y Bluesky a qué se dice. Juntos permiten comparar la cobertura de los medios con la conversación de la gente, y ambos se pueden ubicar, con distinta precisión, en un estado del país. 
Como respaldo, queda Wikimedia en caso de que la medición de la sección 5 muestre que el stream no alcanza.

## 3. Enlaces a las APIs y a la documentación

**GDELT 2.0**
- Último bloque publicado: http://data.gdeltproject.org/gdeltv2/lastupdate.txt
- Historial de archivos: http://data.gdeltproject.org/gdeltv2/masterfilelist.txt
- Codebook de eventos: http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf
- Manual de la taxonomía CAMEO: http://data.gdeltproject.org/documentation/CAMEO.Manual.1.1b3.pdf
- Sitio del proyecto: https://www.gdeltproject.org/

**Bluesky**
- Documentación de Jetstream: https://bsky.network/docs/jetstream/
- Servidores recomendados: `wss://jetstream.us-east.bsky.network` y `wss://jetstream.us-west.bsky.network`
- Servidores de respaldo: `wss://jetstream1.us-west.bsky.network` y `wss://jetstream2.us-east.bsky.network`
- Esquema de una publicación: https://github.com/bluesky-social/atproto/blob/main/lexicons/app/bsky/feed/post.json
- Playground: https://playground.bsky.guide/
- Suscripción que usa el proyecto: `wss://jetstream.us-east.bsky.network/xrpc/network.bsky.jetstream.subscribeEvents?collections=app.bsky.feed.post&kinds=commit&kinds=account`

**Wikimedia (respaldo)**
- Stream de cambios recientes: https://stream.wikimedia.org/v2/stream/recentchange
- Documentación: https://wikitech.wikimedia.org/wiki/Event_Platform/EventStreams

**Datos México**
- Sitio: https://datosmexico.org/
- API y documentación: https://api.datosmexico.org/docs
- Especificación: https://api.datosmexico.org/openapi.json
- Repositorio de la API: https://github.com/Datos-Mexico/datos-mexico-api

---

## 4. Descripción de los streams

### 4.1 Resumen

GDELT revisa noticias impresas, de radio, de televisión y de la web en más de cien idiomas, y convierte cada hecho que identifica en un evento codificado. Cada evento dice quién hizo qué a quién, dónde, cuándo y con qué tono, siguiendo la taxonomía CAMEO. La tabla de eventos guarda un registro por hecho y la de menciones guarda uno por cada vez que un documento lo cita, así que un mismo evento puede aparecer muchas veces.

Bluesky es una red social abierta de mensajes cortos. Su servicio Jetstream retransmite en tiempo real lo que ocurre en la red, incluyendo publicaciones, likes y seguimientos. Este proyecto toma las publicaciones, más los eventos de cuenta que avisan cuándo una cuenta se elimina o se suspende, y marca qué publicaciones están declaradas en español.

### 4.2 Origen y autoría

GDELT es un proyecto abierto de monitoreo de medios, a cargo de The GDELT Project, que se encarga de recolectar las notas, codificar los eventos y publicar los archivos (The GDELT Project, 2015). Bluesky Social PBC opera los servidores públicos de Jetstream y las publicaciones pertenecen a sus autores, por lo que se rigen por los términos de uso de la plataforma (Bluesky Protocol Services, s. f.). Los indicadores con los que se enriquecen los eventos provienen de Datos México, que a su vez los toma de fuentes oficiales como INEGI, CONSAR y el Gobierno de la Ciudad de México.

GDELT es de uso libre con la condición de citar a The GDELT Project y enlazar https://www.gdeltproject.org/. Los datos del INEGI se citarán como "Fuente: INEGI, <producto>", indicando las transformaciones aplicadas. Como Datos México fue creado por integrantes de este equipo, se declara ese vínculo, y cada indicador se verifica contra la publicación oficial de su fuente.

### 4.3 Diccionario de datos

Se describen todos los atributos de los eventos. Cuando varios comparten estructura, como los de los dos actores o los de los tres bloques de lugar, se presentan en una misma fila.

#### GDELT, tabla de eventos (61 atributos)

Los archivos llevan extensión `.CSV` pero separan las columnas con tabuladores. Las definiciones siguen el codebook oficial (The GDELT Project, 2015).

| Atributos | Qué describen | Tipo |
|---|---|---|
| `GlobalEventID` | Identificador único del evento | Identificador |
| `Day`, `MonthYear`, `Year`, `FractionDate` | Fecha en que ocurrió el evento, en día, mes, año y en forma decimal dentro del año | Temporal |
| `Actor1Code`, `Actor2Code` | Código completo del actor, que reúne país, grupo, etnia, religión y tipo | Cualitativa |
| `Actor1Name`, `Actor2Name` | Nombre del actor, por ejemplo un líder o una organización | Cualitativa, texto corto |
| `Actor1CountryCode`, `Actor2CountryCode`, `Actor1KnownGroupCode`, `Actor2KnownGroupCode` | País del actor y, si aplica, el organismo, ONG o grupo armado al que pertenece | Cualitativa |
| `Actor1EthnicCode`, `Actor2EthnicCode`, `Actor1Religion1Code`, `Actor2Religion1Code`, `Actor1Religion2Code`, `Actor2Religion2Code` | Grupo étnico y afiliación religiosa del actor, principal y secundaria | Cualitativa |
| `Actor1Type1Code`, `Actor1Type2Code`, `Actor1Type3Code`, `Actor2Type1Code`, `Actor2Type2Code`, `Actor2Type3Code` | Papel del actor, como gobierno, militar o empresa, hasta con tres papeles | Cualitativa |
| `IsRootEvent` | Si el hecho apareció en el encabezado de la primera nota que lo reportó, algo que antes se usaba como indicio de importancia | Cualitativa, binaria |
| `EventCode`, `EventBaseCode`, `EventRootCode` | Acción del Actor 1 hacia el Actor 2, en tres niveles de detalle de la taxonomía CAMEO | Cualitativa, jerárquica |
| `QuadClass` | Clase general del evento, 1 cooperación verbal, 2 cooperación material, 3 conflicto verbal, 4 conflicto material | Cualitativa |
| `GoldsteinScale` | Puntaje de −10 a +10 que estima cuánto puede afectar este tipo de evento la estabilidad de un país | Cuantitativa |
| `NumMentions`, `NumSources`, `NumArticles` | Menciones, fuentes distintas y artículos del evento durante el primer bloque de 15 minutos en que apareció | Cuantitativa |
| `AvgTone` | Tono promedio de los documentos que hablan del evento, de −100 muy negativo a +100 muy positivo | Cuantitativa |
| `Actor1Geo_Type`, `Actor2Geo_Type`, `ActionGeo_Type` | Precisión con la que se ubicó el lugar. 1 país, 2 estado de EUA, 3 ciudad de EUA, 4 ciudad o lugar fuera de EUA, 5 estado o provincia fuera de EUA | Cualitativa, ordinal |
| `*Geo_Fullname` | Nombre del lugar tal como aparece en el texto | Cualitativa, texto corto |
| `*Geo_CountryCode`, `*Geo_ADM1Code`, `*Geo_ADM2Code` | País, estado o provincia y municipio o equivalente, en códigos FIPS 10-4, por ejemplo `MX09` para la Ciudad de México. Coinciden con las claves de entidad del INEGI salvo en cuatro estados (`MX05` Chiapas = INEGI 07, `MX06` Chihuahua = 08, `MX07` Coahuila = 05, `MX08` Colima = 06), que se resuelven con una tabla de equivalencias | Cualitativa |
| `*Geo_Lat`, `*Geo_Long` | Latitud y longitud del lugar. Con los tipos 1, 2 y 5 es el punto central del país o del estado y no un sitio exacto | Cuantitativa |
| `*Geo_FeatureID` | Identificador del lugar en el catálogo geográfico. Queda vacío con los tipos 1, 2 y 5 | Identificador |
| `DATEADDED` | Momento en que el evento entró a la base, en año, mes, día, hora, minuto y segundo, en horario UTC. Sirve para trabajar a intervalos de 15 minutos | Temporal |
| `SOURCEURL` | Dirección de la primera nota que reportó el evento | Texto, identificador |

El prefijo `*Geo_` abarca tres bloques de ocho atributos cada uno, el del Actor 1, el del Actor 2 y el de la Acción, que es el lugar donde ocurrió el hecho. Para el análisis por entidad se usa el de la Acción.

#### GDELT, tabla de menciones (16 atributos)

Hay un registro por cada vez que un documento menciona un evento.

| Atributos | Qué describen | Tipo |
|---|---|---|
| `GlobalEventID` | Evento mencionado, que permite ligar con la tabla de eventos | Identificador |
| `EventTimeDate`, `MentionTimeDate` | Momento en que GDELT registró el evento por primera vez y momento de la actualización en que se registra esta mención | Temporal |
| `MentionType` | Tipo de fuente, 1 web, 2 solo cita, 3 CORE, 4 DTIC, 5 JSTOR, 6 fuente no textual | Cualitativa |
| `MentionSourceName` | Nombre de la fuente, que en la web es el dominio | Cualitativa |
| `MentionIdentifier` | Dirección, cita o DOI del documento | Identificador |
| `SentenceID`, `Actor1CharOffset`, `Actor2CharOffset`, `ActionCharOffset` | Oración y posición dentro del texto donde aparecen el evento, cada actor y la acción | Cuantitativa |
| `InRawText` | 1 si el evento aparece tal cual en el texto original y 0 si hizo falta reescribirlo para identificarlo | Cualitativa, binaria |
| `Confidence` | Confianza, de 10 a 100 por ciento, en que el evento realmente se menciona en ese documento | Cuantitativa |
| `MentionDocLen`, `MentionDocTone` | Longitud del documento en caracteres y su tono, calculado igual que `AvgTone` | Cuantitativa |
| `MentionDocTranslationInfo` | Idioma original y motor de traducción cuando el documento se tradujo de forma automática | Cualitativa, texto corto |
| `Extras` | Reservado por GDELT para uso futuro, hoy vacío | No aplica |

El codebook clasifica `MentionSourceName` y `MentionIdentifier` como enteros, aunque en los archivos contienen texto.

#### Bluesky, publicaciones

Cada mensaje de Jetstream trae primero un bloque con datos del evento y después el contenido de la publicación (Bluesky Protocol Services, s. f.).

| Atributo | Qué describe | Tipo |
|---|---|---|
| `did` | Identificador del autor, que no es su nombre pero sí lo distingue de forma permanente | Identificador, seudónimo |
| `seq` | Número consecutivo del evento, que permite retomar el flujo donde se quedó | Identificador, orden |
| `time` | Momento en que el evento pasó por Jetstream | Temporal |
| `operation` | Si la publicación se creó, se modificó o se borró | Cualitativa |
| `collection` | Tipo de registro, que aquí siempre es una publicación | Cualitativa |
| `rkey`, `rev`, `cid` | Claves que identifican el registro, su revisión y su contenido | Identificador |
| `record` | La publicación en sí. Los eventos de borrado no la traen | Estructura anidada |

Dentro de `record`, el esquema oficial de una publicación define los siguientes atributos (AT Protocol, s. f.).

| Atributo | Qué describe | Tipo |
|---|---|---|
| `text` | Texto de la publicación, de hasta 300 caracteres visibles. Puede quedar vacío cuando solo hay imagen o enlace | Texto no estructurado |
| `createdAt` | Fecha de creación que declara la aplicación del autor, por lo que puede ser inexacta | Temporal |
| `langs` | Hasta tres idiomas que el autor indica para el texto | Cualitativa |
| `facets` | Marcas sobre el texto que señalan menciones a otras cuentas, enlaces y hashtags | Semiestructurada |
| `reply` | Si es respuesta, la publicación de origen del hilo y la que responde de manera directa | Relacional |
| `embed` | Contenido adjunto, que puede ser imágenes, video, galería, enlace externo u otra publicación | Cualitativa |
| `labels` | Etiquetas con las que el autor advierte el tipo de contenido | Cualitativa |
| `tags` | Hasta ocho hashtags adicionales | Cualitativa |
| `entities` | Campo anterior que las `facets` sustituyeron | Semiestructurada |

**Atributos que agrega el proyecto.** Al recibir cada publicación se calcula `es_espanol`, que indica si `langs` incluye el español, además de `n_caracteres`, `n_hashtags` e `ingest_ts`, el momento exacto en que el sistema la recibió. Más adelante se agrega `entidad_detectada`, que surge de buscar nombres de estados y ciudades de México en el texto.

Una publicación nueva trae ocho atributos del primer bloque y, dentro de `record`, al menos `text` y `createdAt`, que son obligatorios, es decir que cada evento tiene al menos diez. Los eventos de borrado no se tratan como publicaciones y solo sirven para eliminar lo ya guardado.

### 4.4 Variables cuantitativas

De GDELT provienen `GoldsteinScale`, `AvgTone`, `NumMentions`, `NumSources`, `NumArticles`, `FractionDate` y las latitudes y longitudes, y de la tabla de menciones `Confidence`, `MentionDocTone`, `MentionDocLen`, `SentenceID` y las tres posiciones dentro del texto. Bluesky aporta muy pocas, apenas `seq` y los atributos que agrega el proyecto, `n_caracteres` y `n_hashtags`. Por eso el análisis de Bluesky se apoyará sobre todo en conteos y tasas por estado y por periodo.

### 4.5 Variables cualitativas

En GDELT son los códigos CAMEO de actores, de eventos y de lugares, `QuadClass`, `IsRootEvent`, `MentionType`, `MentionSourceName`, `InRawText` y `MentionDocTranslationInfo`. En Bluesky son `operation`, `collection`, `langs`, `embed`, `labels` y `tags`.

### 4.6 Texto no estructurado

El atributo más rico de todo el proyecto es el `text` de Bluesky, pues es lenguaje libre y es donde aparece lo que la gente dice y los lugares que menciona. GDELT no entrega el cuerpo de las notas, solo su dirección en `SOURCEURL` y `MentionIdentifier`, aunque sí incluye nombres de actores y de lugares escritos como aparecen en el texto, sin normalizar.

### 4.7 Series temporales

| Stream | Atributos de tiempo | Resolución |
|---|---|---|
| GDELT, eventos | `DATEADDED`, `Day`, `MonthYear`, `Year`, `FractionDate` | 15 minutos para `DATEADDED` y diaria o mayor para el resto |
| GDELT, menciones | `EventTimeDate`, `MentionTimeDate` | 15 minutos |
| Bluesky | `time`, `createdAt` e `ingest_ts` | Segundos |

Con ellos se construirán conteos por estado y por intervalo, el tono promedio con ventanas móviles y la comparación de cada semana contra las anteriores. Como `createdAt` lo declara la aplicación del autor y puede venir con una fecha futura, el análisis temporal de Bluesky se apoyará en `time` y en `ingest_ts`.

### 4.8 Consideraciones éticas

**Datos personales.** El identificador del autor en Bluesky no es un nombre, pero permite seguir a una persona a lo largo del tiempo y, con otros datos, reconocerla. Por eso se conservará completo solo en la capa de datos sin procesar, con acceso restringido, En las capas posteriores se reemplazará por un seudónimo calculado con HMAC y una llave secreta. Un hash simple no basta: como los identificadores son públicos, se podría revertir comparándolo contra ellos. Los resultados que se publiquen serán agregados, con al menos 10 autores distintos por celda. Cuando Jetstream avise que una publicación fue borrada, o que una cuenta se eliminó o se suspendió, ese contenido se borrará de todas las capas. Estos identificadores se tratan como datos personales en términos de la Ley Federal de Protección de Datos Personales en Posesión de los Particulares (DOF, 20 de marzo de 2025), que no prevé una excepción general para proyectos académicos.

**Sesgos de representación.** Los medios que GDELT monitorea cubren más la capital y los hechos violentos que la vida cotidiana de otros estados, y Bluesky tampoco representa a la población mexicana, pues sus usuarios son un grupo particular con acceso a internet y a esa plataforma. Además, que una publicación esté en español no significa que trate de México. Por todo esto los indicadores se normalizarán por población y siempre se presentarán junto con su cobertura.

**Errores de ubicación.** GDELT codifica los eventos de forma automática, de modo que hay falsos positivos y nombres de lugar ambiguos. Cuando el lugar se identifica solo a nivel de país o de estado, las coordenadas son el punto central y no un sitio real, así que esos eventos no se usarán en análisis por municipio. En Bluesky el problema es mayor, ya que nombres como México, Guerrero, Juárez o Mérida pueden referirse a más de un lugar. A cada ubicación detectada se le asignará un nivel de confianza y se reportará qué proporción de las publicaciones logra ubicarse.

**Contenido sensible.** Bluesky admite usuarios desde los 13 años y permite que los autores etiqueten su propio contenido. Las publicaciones con etiquetas de contenido adulto o gráfico (`porn`, `sexual`, `nudity`, `graphic-media`) se excluirán de cualquier muestra que se presente, y ningún texto de una publicación real se reproducirá en el README ni en la presentación.

**Alcance del análisis.** No se estudiará a personas concretas. Las redes de actores de GDELT se limitarán a figuras públicas e instituciones.

**Uso de los datos.** Se citará a Datos México y a la fuente original de cada indicador, y se respetarán sus licencias. El repositorio es privado y no incluirá muestras con identificadores de usuarios de Bluesky ni credenciales.

---

## 5. Caudal esperado

Las cifras disponibles son estimaciones y todavía falta medirlas.

En Bluesky, el informe de transparencia de la plataforma señala que en 2025 los usuarios crearon 1,410 millones de publicaciones (Bluesky, 2026), lo que equivale a un promedio de unas 45 por segundo. Es un promedio anual y la actividad cambia según la hora y los acontecimientos. En GDELT, las estimaciones previas ubican el volumen de la tabla de eventos entre uno y unos pocos eventos por segundo, y la tabla de menciones suma varias filas por cada uno, de modo que el conjunto queda por encima de ese nivel. Cada bloque de 15 minutos llega de golpe, así que el proyecto lo reparte fila por fila para tratarlo como flujo.

Dos datos importantes no existen en fuentes públicas recientes y se medirán antes de cerrar la siguiente fase. Uno es la proporción de publicaciones de Bluesky que están en español, y otro es la proporción de eventos de GDELT ubicados en México. Mientras no se conozcan, se recibe todo el flujo, se marca lo que corresponde y el filtrado se hace después.

La medición durará una hora con los dos streams corriendo a la vez, y se repetirá en un horario de mucha actividad y en otro de poca. Se reportarán el promedio, la mediana, el percentil 95 y el mínimo por minuto en `medicion/resultados_AAAAMMDD.csv`.

> **Medición preliminar.** (Pendiente de completar con los resultados del equipo.)

## 6. Conexión con Datos México

Los eventos se enriquecerán por estado y por periodo con indicadores del observatorio, entre ellos empleo e informalidad de la ENOE, ingreso y gasto de los hogares de la ENIGH 2024, población del Censo 2020, unidades económicas del DENUE y el marco geoestadístico del INEGI. La documentación vigente de cada indicador está en la API de Datos México, enlazada en la sección 3.

La clave de estado no tiene el mismo nombre en todos los conjuntos. Geografía, DENUE y el marco geoestadístico usan `cve_ent`; ENOE, `entidad_clave`; ENIGH y Censo, `entidad`. En todos los casos son los dos dígitos del INEGI (01 a 32), lo que permite unificarlos en una sola llave.

Hay tres límites que se asumen desde ahora. Las series de CONSAR no se desagregan por estado y la información disponible llega hasta 2025, así que solo servirán como contexto nacional y por tema, no para cruces mes a mes con el stream. El padrón de servidores públicos cubre únicamente la Ciudad de México. Y el Censo 2020 registra 2,469 municipios frente a los 2,478 del catálogo actual, de modo que nueve municipios creados después no tendrán datos censales.

## 7. Plan de trabajo

| Fase | Contenido previsto |
|---|---|
| Selección del stream | Este documento |
| Infraestructura | Base de datos distribuida para recibir los eventos, con copias en varios nodos y reparto de la carga, pensada para escribir muy rápido. Se propone Cassandra con tres nodos. Herramienta de análisis por definir entre Spark, ClickHouse y Neo4j. Control de accesos y justificación de las decisiones con el teorema CAP |
| Ingesta | Programa que recibe los streams y los guarda, con pruebas de carga sin pérdida de eventos y pruebas de recuperación ante fallas |
| Procesamiento | Limpieza de duplicados y de errores, ubicación de cada evento en un estado y cruce con los indicadores de Datos México |
| Análisis | Al menos cinco consultas analíticas y el recorrido de un dato desde que llega sin procesar hasta que se vuelve información útil para decidir |

Las decisiones de arquitectura se tomarán y se justificarán en cada fase, incluyendo si hace falta una capa intermedia que reciba los mensajes antes de la base de datos.

## 8. Limitaciones conocidas

Las tasas de ambos streams no están medidas y de ellas depende que el stream sea suficiente. Jetstream es un servicio reciente y su documentación advierte que un mismo mensaje puede llegar más de una vez, por lo que el sistema debe guardarlo sin duplicarlo, usando la dirección única de cada publicación. GDELT llega en bloques y no evento por evento. Por último, las cifras de cobertura de la tabla de eventos, es decir `NumMentions`, `NumSources`, `NumArticles` y `AvgTone`, corresponden solo al primer bloque en que apareció el evento, y para la cobertura acumulada hay que usar la tabla de menciones.

## Referencias

AT Protocol. (s. f.). *Lexicon app.bsky.feed.post*. https://github.com/bluesky-social/atproto/blob/main/lexicons/app/bsky/feed/post.json

Bluesky. (2026, 29 de enero). *2025 Transparency Report Overview*. https://bsky.social/about/blog/01-29-2026-transparency-report-overview

Bluesky Protocol Services. (s. f.). *Jetstream*. https://bsky.network/docs/jetstream/

Ley Federal de Protección de Datos Personales en Posesión de los Particulares. (2025, 20 de marzo). *Diario Oficial de la Federación*.

The GDELT Project. (2015, 19 de febrero). *The GDELT Event Database Data Format Codebook V2.0*. http://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf
