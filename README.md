# La huella digital del dinero público

**Riesgos de fraude y de opacidad alrededor del dinero público, vistos desde los logs de Certificate Transparency**

Proyecto final · Bases de Datos No Relacionales · COM-22102-001 · ITAM · Otoño 2026

| Integrante | Clave Única |
|---|---|
| José Roberto Uribe Clemente | 214129 |
| Emiliano Sebastián Millán Giffard | 214360 |
| Gerardo André Butrón Ramírez | 217582 |

## En pocas palabras

Casi siempre que un sitio web estrena certificado (el candado del navegador), la emisión queda anotada en registros públicos. Este proyecto lee cuatro de esos registros en vivo y marca los nombres que se parecen a los del SAT, los bancos o `gob.mx`. También estudia los contratos públicos junto con la lista 69-B. Ahí el SAT publica a los contribuyentes que presume que facturan operaciones que no existieron, y en qué etapa va cada caso.

Una **señal** dice que un nombre se parece al de una marca. No dice qué hay en el sitio ni acusa a nadie.

- **No se perdió nada de lo revisado.** Al 10 de diciembre, un programa aparte había revisado 700,546,816 entradas de esos registros y no faltaba ninguna ([cobertura](pruebas/resultados/2026-12-10-0615Z-limpieza-stream.md)). En los ocho días del análisis, del 10 al 17 de diciembre, revisó 292,225,024 y tampoco faltó ninguna ([consultas](pruebas/resultados/2026-12-18-consultas.md)).
- **Una sola llave inflaba el conteo.** El primer día medido, 357 de las 616 señales (58 %) lo eran solo porque compartían la misma llave criptográfica. Eso puede venir de un servicio de *hosting* y no de un solo autor. Por eso dejamos de contarlo como pista suficiente ([medición](pruebas/resultados/2026-12-10-senales-24h.md)). En los ocho días del análisis pasó lo mismo: 4,096 de 7,113 filas (58 %) bajaron a mención por esa razón ([consultas](pruebas/resultados/2026-12-18-consultas.md)).

**Los seis hallazgos.** 

1. [En ocho días contamos 1,692 nombres de sitio que se parecen a los de bancos, empresas y trámites que se usan en México](#hallazgo-1-en-ocho-días-contamos-1692-nombres-de-sitio-que-se-parecen-a-los-de-bancos-empresas-y-trámites-que-se-usan-en-méxico)
2. [Con nuestras reglas encontramos 7 grupos de nombres parecidos que comparten piezas técnicas](#hallazgo-2-con-nuestras-reglas-encontramos-7-grupos-de-nombres-parecidos-que-comparten-piezas-técnicas)
3. [El candado del navegador no dice de quién es un sitio](#hallazgo-3-el-candado-del-navegador-no-dice-de-quién-es-un-sitio)
4. [Contratar más tecnología no siempre viene con más direcciones web en el registro público](#hallazgo-4-contratar-más-tecnología-no-siempre-viene-con-más-direcciones-web-en-el-registro-público)
5. [No encontramos contratos federales de tecnología con empresas que el SAT tenga como definitivas o presuntas en la lista 69-B](#hallazgo-5-no-encontramos-contratos-federales-de-tecnología-con-empresas-que-el-sat-tenga-como-definitivas-o-presuntas-en-la-lista-69-b)
6. [Con nuestras reglas, casi ninguno de los 1,692 nombres parecidos apunta a un gobierno estatal](#hallazgo-6-con-nuestras-reglas-casi-ninguno-de-los-1692-nombres-parecidos-apunta-a-un-gobierno-estatal)

> En noviembre de 2026 el proyecto cambió de stream: de GDELT y Bluesky a Certificate Transparency. La etapa 1 original quedó en la etiqueta [`entrega-1`](https://github.com/ITAM-COM-22102-001-Equipo1/proyecto-final/tree/entrega-1).

## Contenido

- [Qué pide la rúbrica y dónde está](#qué-pide-la-rúbrica-y-dónde-está)
- [Etapa 1. El stream](#etapa-1-el-stream): [1.1 Planteamiento](#11-planteamiento) · [1.2 Selección del stream](#12-selección-del-stream) · [1.3 Enlaces](#13-enlaces-a-las-apis-y-a-la-documentación) · [1.4 Resumen del stream](#14-resumen-del-stream) · [1.5 Origen y autoría](#15-origen-y-autoría) · [1.6 Diccionario de datos](#16-diccionario-de-datos) · [1.7 Variables cuantitativas](#17-variables-cuantitativas) · [1.8 Variables cualitativas](#18-variables-cualitativas) · [1.9 Texto no estructurado](#19-texto-no-estructurado) · [1.10 Series temporales](#110-series-temporales) · [1.11 Consideraciones éticas](#111-consideraciones-éticas) · [1.12 Caudal medido](#112-caudal-medido)
- [Etapa 2. Arquitectura](#etapa-2-arquitectura): [2.1 Vista general](#21-vista-general) · [2.2 Cassandra](#22-la-base-de-ingesta-cassandra) · [2.3 Replicación y sharding](#23-replicación-y-sharding) · [2.4 Alta disponibilidad](#24-alta-disponibilidad) · [2.5 Control de accesos](#25-control-de-accesos) · [2.6 Motor OLAP](#26-motor-olap-y-procesamiento-distribuido) · [2.7 Teorema CAP](#27-teorema-cap) · [2.8 Cómo probarlo](#28-cómo-probarlo-en-una-mac)
- [Etapa 3. Ingesta](#etapa-3-ingesta): [3.1 El camino de un evento](#31-el-camino-de-un-evento) · [3.2 Qué pasa cuando algo falla](#32-qué-pasa-cuando-algo-falla) · [3.3 Cómo sabemos que no falta nada](#33-cómo-sabemos-que-no-falta-nada) · [3.4 Las tres consultas puntuales](#34-las-tres-consultas-puntuales) · [3.5 Cuánto volumen aguanta](#35-cuánto-volumen-aguanta) · [3.6 El detector corre dentro de la ingesta](#36-el-detector-corre-dentro-de-la-ingesta) · [3.7 Las pruebas de falla](#37-las-pruebas-de-falla) · [3.8 Qué caduca y qué no se probó](#38-qué-caduca-qué-no-se-probó-y-cómo-repetirlo)
- [Etapa 4. Limpieza, cruces y grafo](#etapa-4-limpieza-cruces-y-grafo): [4.1 Limpieza del stream](#41-limpieza-del-stream) · [4.2 El recuento](#42-el-recuento-una-llave-muy-compartida-no-es-evidencia) · [4.3 Las fuentes estáticas](#43-las-fuentes-estáticas) · [4.4 Cruces](#44-cruces) · [4.5 Reglas de negocio](#45-reglas-de-negocio) · [4.6 El modelo del grafo](#46-el-modelo-del-grafo) · [4.7 Candidatos a campaña](#47-candidatos-a-campaña-componentes-conexos-con-exclusiones) · [4.8 Neo4j en solo lectura](#48-neo4j-se-abre-para-cargar-y-se-cierra-para-consultar) · [4.9 Qué está distribuido](#49-qué-está-distribuido-y-qué-no) · [4.10 Ética](#410-ética-la-69-b-y-los-datos-de-personas)
- [Etapa 5. Análisis](#etapa-5-análisis): [5.1 Hallazgos](#51-hallazgos) · [5.2 Las cinco consultas](#52-las-cinco-consultas) · [5.3 Mapa por estado](#53-mapa-por-estado) · [5.4 Supresión de celdas chicas](#54-supresión-de-celdas-chicas) · [5.5 Trazabilidad](#55-trazabilidad-del-log-de-ct-al-json) · [5.6 Cómo reproducirlo](#56-cómo-reproducirlo) · [5.7 Publicación en Datos México](#57-publicación-en-datos-méxico)
- [Limitaciones conocidas](#limitaciones-conocidas)
- [Referencias](#referencias)

## Qué pide la rúbrica y dónde está

| Etapa | Requisito | Sección | Evidencia |
|---|---|---|---|
| 1 | Stream con datos reales | [sección 1.2](#12-selección-del-stream) | [`ingesta/config.yaml`](ingesta/config.yaml) |
| 1 | Al menos 10 atributos por evento | [sección 1.6](#16-diccionario-de-datos) | 17 atributos, en [`modelo.py`](ingesta/modelo.py) |
| 1 | Al menos 1 evento por segundo | [sección 1.12](#112-caudal-medido) | [472.5 por segundo](pruebas/resultados/2026-11-17-2223Z-tasa-resumen.md) y [496.1 por segundo](pruebas/resultados/2026-11-18-0900Z-tasa-resumen.md) |
| 1 | Enlaces a las APIs y a su documentación | [sección 1.3](#13-enlaces-a-las-apis-y-a-la-documentación) | [Enlaces del stream y de los datos estáticos](#13-enlaces-a-las-apis-y-a-la-documentación) |
| 1 | Resumen, origen y autoría | [sección 1.4](#14-resumen-del-stream) y [sección 1.5](#15-origen-y-autoría) | [Referencias](#referencias) |
| 1 | Diccionario, variables cuantitativas y cualitativas, texto no estructurado y series temporales | [sección 1.6](#16-diccionario-de-datos) a [sección 1.10](#110-series-temporales) | [Archivo de muestra](pruebas/fixtures/parcelyard2027h1_tile_3214213.bin), con 256 entradas seguidas de un log |
| 1 | Consideraciones éticas y sesgos | [sección 1.11](#111-consideraciones-éticas) y [sección 4.10](#410-ética-la-69-b-y-los-datos-de-personas) | [`fugas.py`](analisis/fugas.py), la revisión de fuga: busca datos privados antes de publicar |
| 2 | Base NoSQL de ingesta, optimizada para escritura rápida | [sección 2.2](#22-la-base-de-ingesta-cassandra) | [`001_ingesta.cql`](infra/cql/001_ingesta.cql), [`002_senales.cql`](infra/cql/002_senales.cql) |
| 2 | Replicación y sharding | [sección 2.3](#23-replicación-y-sharding) | [Demostración con 2 réplicas](pruebas/resultados/2026-11-22-0049Z-sharding.md) |
| 2 | Alta disponibilidad | [sección 2.4](#24-alta-disponibilidad) | [Caída de un nodo](pruebas/resultados/2026-11-22-0335Z-caida-nodo.md) |
| 2 | Control de accesos | [sección 2.5](#25-control-de-accesos) | [7 pruebas en Cassandra](pruebas/resultados/2026-11-22-0406Z-roles.txt) y [11 en Neo4j](pruebas/resultados/2026-11-22-0018Z-neo4j-acceso.txt) |
| 2 | Motor OLAP y procesamiento distribuido | [sección 2.6](#26-motor-olap-y-procesamiento-distribuido) y [sección 4.9](#49-qué-está-distribuido-y-qué-no) | [Una hora de ingesta real con Neo4j prendido](pruebas/resultados/2026-11-21-2146Z-capacidad-resumen.md) y [la carga del grafo real y las cinco consultas, con la ingesta corriendo](pruebas/resultados/2026-12-18-0531Z-cargas-simultaneas.md) |
| 2 | Justificación con el teorema CAP | [sección 2.7](#27-teorema-cap) | [`docs/arquitectura.md`](docs/arquitectura.md#7-teorema-cap) |
| 2 | Diagramas y scripts | [sección 2.1](#21-vista-general) y [sección 2.8](#28-cómo-probarlo-en-una-mac) | [`infra/`](infra/), [`docs/arquitectura.md`](docs/arquitectura.md) |
| 3 | Consumidor que inserta directo en la base de ingesta | [sección 3.1](#31-el-camino-de-un-evento) | [`consumidor.py`](ingesta/consumidor.py), [`store.py`](ingesta/store.py) |
| 3 | Consultas puntuales de baja latencia | [sección 3.4](#34-las-tres-consultas-puntuales) | [Percentiles de 3,000 lecturas](pruebas/resultados/2026-12-10-0524Z-latencia-puntual.md) |
| 3 | Recibir el volumen sin perder mensajes | [sección 3.3](#33-cómo-sabemos-que-no-falta-nada) | [0 faltantes al 10-dic](pruebas/resultados/2026-12-10-0615Z-limpieza-stream.md) y [0 en los ocho días del análisis](pruebas/resultados/2026-12-18-consultas.md) |
| 3 | Pruebas de carga | [sección 3.5](#35-cuánto-volumen-aguanta) | [Una hora a ritmo real con dos logs](pruebas/resultados/2026-12-09-1643Z-capacidad-detector.md); la carga máxima no se midió |
| 3 | Recuperarse solo ante fallas | [sección 3.2](#32-qué-pasa-cuando-algo-falla) y [sección 3.7](#37-las-pruebas-de-falla) | Muerte del consumidor en producción: [elephant](pruebas/resultados/2026-11-22-1732Z-caos-elephant2027h1.md) y [parcelyard](pruebas/resultados/2026-11-22-1736Z-caos-parcelyard2027h1.md) |
| 4 | Limpieza | [sección 4.1](#41-limpieza-del-stream) a [sección 4.3](#43-las-fuentes-estáticas) | Reportes del [stream](pruebas/resultados/2026-12-18-0542Z-limpieza-stream.md) y de las [fuentes](pruebas/resultados/2026-12-18-0530Z-limpieza.md), de la corrida final |
| 4 | Cruce con datasets estáticos | [sección 4.4](#44-cruces) | [`dependencias_gobmx.csv`](datos/estaticos/dependencias_gobmx.csv), [`emisores.csv`](datos/estaticos/emisores.csv) |
| 4 | Transformación con lógica de negocio | [sección 4.5](#45-reglas-de-negocio) a [sección 4.7](#47-candidatos-a-campaña-componentes-conexos-con-exclusiones) | [Carga del grafo](pruebas/resultados/2026-12-18-0531Z-carga-neo4j.md) |
| 5 | Al menos 5 consultas complejas | [sección 5.2](#52-las-cinco-consultas) | [`consultas.cypher`](analisis/consultas.cypher), [`consultas.cql`](analisis/consultas.cql). Resultados en los [hallazgos](#51-hallazgos) y en [`agregados.json`](publico/agregados.json) ([sha256](publico/agregados.json.sha256)) |
| 5 | Trazabilidad de un dato | [sección 5.5](#55-trazabilidad-del-log-de-ct-al-json) | [Un certificado de `gob.mx`, 6 de 6 pasos](pruebas/resultados/2026-12-18-trazabilidad.md) y [una señal, con la cadena recortada](pruebas/resultados/2026-12-18-trazabilidad-senal.md) |
| 5 | Hallazgos documentados y su impacto | [sección 5.1](#51-hallazgos) | Seis hallazgos, completos en [`docs/hallazgos/`](docs/hallazgos/). Las cifras son de la corrida final del 18-dic, en [`agregados.json`](publico/agregados.json) ([sha256](publico/agregados.json.sha256)) |
| 5 | Gráficas | [sección 5.1](#51-hallazgos) | Seis, en [`publico/graficas/`](publico/graficas/). [El programa](analisis/graficas.py) las dibuja desde el archivo público |

## Etapa 1. El stream

### 1.1 Planteamiento

El proyecto lee en vivo los registros públicos de Certificate Transparency y los estudia junto con datos abiertos, para entender riesgos de fraude y de opacidad alrededor del dinero público. Son tres frentes y un solo pipeline:

1. **Suplantación.** ¿Qué dominios recién certificados imitan al SAT, a los bancos, a los programas sociales o a `gob.mx`, y cuáles forman candidatos a campaña? Lo responden las consultas 1 a 3.
2. **La huella digital del Estado.** ¿Qué dependencias tienen más subdominios `gob.mx` con certificado nuevo, frente a lo que contratan en tecnología? Lo responde la consulta 4.
3. **Proveedores de riesgo.** ¿Cuánto gasto fue a proveedores de la lista 69-B del SAT? Lo responde la consulta 5. Este frente usa solo datos estáticos, no el stream.

No se promete detectar corrupción con certificados: una señal no es un fraude. El resultado público es un tablero de solo agregados ([sección 5.7](#57-publicación-en-datos-méxico)).

### 1.2 Selección del stream

El stream son los registros públicos (*logs*) de **Certificate Transparency (CT)**. CT se creó para que cualquiera pueda ver qué certificados se emitieron y encontrar uno que no debió emitirse (Laurie et al., 2013). Cuando una autoridad certificadora (CA) emite un certificado TLS de confianza pública, lo registra en logs de CT y recibe a cambio una prueba firmada (SCT). Chrome rechaza los certificados que no traen SCT de logs de operadores distintos (Google, s. f.-b), así que casi todo sitio nuevo con HTTPS deja huella en CT, en tiempo casi real.

Eso sirve al proyecto porque un sitio que se hace pasar por el SAT, por un banco o por un programa social casi siempre necesita HTTPS: su certificado aparece en CT antes o poco después de que el sitio entre en operación.

CT cumple los tres requisitos del stream. Los datos son reales, porque salen de logs en producción. Cada evento trae 17 atributos ([sección 1.6](#16-diccionario-de-datos)). Y llegan cientos de eventos por segundo ([sección 1.12](#112-caudal-medido)).

**Logs elegidos.** Son cuatro, de dos operadores. Cada log recibe los certificados que vencen en un semestre: 2027h1 es de enero a junio de 2027 y 2027h2, de julio a diciembre.

| Log | Operador | Protocolo | Se lee desde (UTC) |
|---|---|---|---|
| `elephant2027h1` | Sectigo | RFC 6962 (`get-sth` y `get-entries`) | 21-nov, 21:43 |
| `parcelyard2027h1` | Google | static-ct-api (*tiles* de 256 entradas) | 21-nov, 21:43 |
| `elephant2027h2` | Sectigo | RFC 6962 | 9-dic, hacia las 17:45 |
| `parcelyard2027h2` | Google | static-ct-api | 9-dic, hacia las 17:45 |

- **Por qué dos protocolos.** RFC 6962 es la API clásica de CT. Google y Let's Encrypt ya solo publican logs *tiled*. Con un operador de cada tipo se prueban los dos adaptadores.
- **Por qué se agregaron los de 2027h2.** Desde el 13-dic, los certificados de 200 días vencen a partir del 1 de julio de 2027 y caen ahí. Se leyeron desde su primera entrada: el 9-dic apenas tenían 34,918 y 12,206 ([`config.yaml`](ingesta/config.yaml)).
- **El respaldo.** Monument2027h1 (Sectigo, static-ct-api) reemplaza a Elephant si pasa a solo lectura. Se leyó con nuestro código el 16-nov. El cambio está descrito en el [documento de diseño](docs/superpowers/specs/2026-11-15-huella-digital-design.md) (el "spec"), sección 5.1.
- **El descartado.** Wyvern, otro log público, entrega sus entradas más despacio de lo que crece, así que quien lo lee nunca lo alcanza. Lo descartamos al diseñar el proyecto y no guardamos la medición ([diseño, sección 5.1](docs/superpowers/specs/2026-11-15-huella-digital-design.md#51-stream-lector-de-ct)).

Las fechas salen de la [medición del 22-nov](pruebas/resultados/2026-11-22-1816Z-particion-por-dominio.md) y de la [revisión de 24 horas del 10-dic](pruebas/resultados/2026-12-10-senales-24h.md).

### 1.3 Enlaces a las APIs y a la documentación

**Del stream:**

- Lista oficial de logs (Google, v3): https://www.gstatic.com/ct/log_list/v3/log_list.json
- RFC 6962, *Certificate Transparency*: https://www.rfc-editor.org/rfc/rfc6962
- static-ct-api, la API de los logs *tiled*: https://c2sp.org/static-ct-api
- Política de CT de Chrome: https://googlechrome.github.io/CertificateTransparency/ct_policy.html
- Política de logs de Chrome (obligaciones de los operadores): https://googlechrome.github.io/CertificateTransparency/log_policy.html
- Elephant: https://elephant2027h1.ct.sectigo.com/ y https://elephant2027h2.ct.sectigo.com/ (la cabeza firmada está en `ct/v1/get-sth`)
- ParcelYard 2027h1: https://storage.googleapis.com/parcelyard2027h1.prod.certificate.transparency.goog/checkpoint (la cabeza firmada; la raíz del log no abre en el navegador)
- ParcelYard 2027h2: https://storage.googleapis.com/parcelyard2027h2.prod.certificate.transparency.goog/checkpoint
- Monument 2027h1 (respaldo): https://monument2027h1.mon.ct.sectigo.com/checkpoint
- Configuración de los logs en este repo: [`ingesta/config.yaml`](ingesta/config.yaml)

**De los datos estáticos** (qué se usa de cada uno está en la [sección 4.3](#43-las-fuentes-estáticas)):

- Lista 69-B del SAT: [página](https://www.sat.gob.mx/minisitio/DatosAbiertos/contribuyentes_publicados.html) y [CSV](https://wu1agsprosta001.blob.core.windows.net/agsc-publicaciones/Datos_abiertos/Documents_AGAFF/Listado_completo_69-B.csv)
- Contratos de CompraNet y ComprasMX: [página](https://comprasmx.buengobierno.gob.mx/datos-abiertos) y archivos de [2023](https://upcp-cnetservicios.buengobierno.gob.mx/norah/documentos/recursos/lck/expedientes/obtener/Contratos_CompraNet_2023.csv), [2024](https://upcp-cnetservicios.buengobierno.gob.mx/norah/documentos/recursos/lck/expedientes/obtener/Contratos_CompraNet_2024.csv), [2025](https://upcp-cnetservicios.buengobierno.gob.mx/norah/documentos/recursos/lck/expedientes/obtener/Contratos_ComprasMX_2025.csv) y [2026](https://upcp-cnetservicios.buengobierno.gob.mx/norah/documentos/recursos/lck/expedientes/obtener/Contratos_ComprasMX_2026.csv)
- INEGI, Censo de Población y Vivienda 2020: [página](https://www.inegi.org.mx/programas/ccpv/2020/) y [tabulado](https://www.inegi.org.mx/contenidos/programas/ccpv/2020/tabulados/cpv2020_b_eum_01_poblacion.xlsx)
- Directorio de gob.mx: https://www.gob.mx/gobierno/
- El programa que los descarga: [`procesamiento/descargas.py`](procesamiento/descargas.py)

### 1.4 Resumen del stream

Cada evento es una entrada de un log de CT: un certificado final (`x509`) o un precertificado (`precert`) que una CA envió al log. El log le asigna un índice consecutivo y una hora firmada. Un consumidor por log lee las entradas en bloques de hasta 256, interpreta el certificado y produce un evento de 17 atributos que se guarda en Cassandra.

El mismo certificado suele aparecer varias veces: como precertificado y como certificado final, y en varios logs. Por eso el evento se identifica por `(log_id, idx)` y el certificado por `tbs_sha256`, que es igual para un precertificado y su certificado final.

### 1.5 Origen y autoría

- **Para qué existe.** CT permite vigilar a las CA: cualquiera puede ver qué certificados emitieron y encontrar uno que no debió emitirse (Laurie et al., 2013).
- **Operadores de los logs.** Sectigo opera Elephant y Monument; Google opera ParcelYard. Cada operador firma cada entrada (SCT) y la cabeza del árbol (STH en RFC 6962, *checkpoint* en los logs *tiled*), así que cualquiera puede comprobar que el log no se alteró (Laurie et al., 2013).
- **Autores del contenido.** Las CAs emiten los certificados a petición de quien controla cada dominio. Un *tile* es un archivo con 256 entradas seguidas del log. En un [tile de muestra de ParcelYard](pruebas/fixtures/parcelyard2027h1_tile_3214213.bin), del 15-nov-2026, los emisores fueron Let's Encrypt (129), Google Trust Services (97), GoDaddy (19), Sectigo (2) y otros (9).
- **Términos de uso.** Los logs son públicos por diseño, para que cualquiera los audite (Laurie et al., 2013). Ni Sectigo ni Google publican términos específicos para leerlos (revisado por el equipo el 17-nov-2026; no guardamos nota), y los términos generales del sitio web de Sectigo no mencionan los logs. A los dos les aplica la política de logs de Chrome: un log incluido no puede poner condiciones para obtener ni compartir sus datos, y sus límites de tasa deben dejar que un cliente bien portado lea más rápido de lo que crece el log (Google, s. f.-c). Sectigo publicó sus límites en julio de 2025: ninguno por IP y 3,000 peticiones por segundo por shard (Sectigo, 2025). Google no publica sus cuotas. El consumidor lee en serie, se identifica con un `User-Agent` descriptivo y, ante HTTP 429 o 5xx, reintenta con espera exponencial.
- **Lo que el proyecto no hace.** No redistribuye certificados ni publica dominios: guarda metadatos y publica solo agregados ([sección 5.7](#57-publicación-en-datos-méxico)).

### 1.6 Diccionario de datos

Origen: **hoja** es la envoltura que pone el log; **certificado** sale del certificado X.509; **calculado** lo produce el consumidor.

Antes de la tabla, tres términos:

- Un **precertificado** es el aviso que la CA manda al log antes de emitir el certificado final.
- El **TBS** es el contenido del certificado sin la firma.
- **DV, OV y EV** dicen qué comprobó la CA: solo el dominio, también la organización, o la organización con más requisitos.

| Atributo | Tipo | Origen | Descripción | Ejemplo ilustrativo |
|---|---|---|---|---|
| `log_id` | texto | configuración | Identificador del log en `ingesta/config.yaml` | `parcelyard2027h1` |
| `idx` | entero | hoja | Posición de la entrada en el log; con `log_id` identifica el evento | `822838600` |
| `log_timestamp` | fecha y hora UTC | hoja | Hora en que el log incorporó la entrada, firmada por el log | `2026-11-15T21:00:59.304Z` |
| `entry_type` | categórica | hoja | `x509` (certificado final) o `precert` (precertificado) | `precert` |
| `tbs_sha256` | texto hex | calculado | SHA-256 del TBS sin las extensiones *poison* ni SCT; igual para un precertificado y su certificado final | `9c1e…` (64 caracteres) |
| `spki_sha256` | texto hex | calculado | SHA-256 de la llave pública (SubjectPublicKeyInfo) | `4b7a…` (64 caracteres) |
| `serial` | texto hex | certificado | Número de serie que asigna la CA | `3f2a…` |
| `issuer_dn` | texto | certificado | Nombre distinguido del emisor (RFC 4514) | `CN=YR2,O=Let's Encrypt,C=US` |
| `issuer_cn` | texto | certificado | Nombre común del emisor | `YR2` |
| `not_before` | fecha y hora UTC | certificado | Inicio de la vigencia, lo declara la CA | `2026-11-15T20:02:28Z` |
| `not_after` | fecha y hora UTC | certificado | Fin de la vigencia | `2027-02-13T20:02:27Z` |
| `subject_cn` | texto | certificado | Nombre común del sujeto; puede faltar | `portal-pagos.example` |
| `sans` | lista de texto | certificado | Nombres DNS de la extensión SubjectAltName | `["portal-pagos.example", "www.portal-pagos.example"]` |
| `key_type` | categórica | certificado | `rsa`, `ec`, `ed25519` u `otro` | `ec` |
| `validation_type` | categórica | calculado | `DV`, `OV`, `EV` o `desconocido`, según el OID de política del CA/Browser Forum | `DV` |
| `parse_error` | booleano | calculado | `true` si el certificado no se pudo leer; el evento se guarda igual | `false` |
| `ingest_ts` | fecha y hora UTC | calculado | Hora en que el consumidor procesó la entrada | `2026-11-15T21:01:12Z` |

Si `parse_error` es `true`, el evento lleva además `raw_b64`, el certificado completo en base64, para no perderlo. Los ejemplos usan un dominio ficticio (`.example` está reservado por el RFC 2606) y valores con la forma real. Las columnas que se usan de los datos estáticos están en la [sección 4.3](#43-las-fuentes-estáticas).

### 1.7 Variables cuantitativas

El tile de muestra es [el mismo de la sección 1.5](pruebas/fixtures/parcelyard2027h1_tile_3214213.bin).

| Variable | Cómo se obtiene | En el tile de muestra |
|---|---|---|
| Nombres por certificado | número de elementos de `sans` | mediana 2, máximo 8 |
| Vigencia en días | `not_after − not_before` | mínimo 85, mediana 90, máximo 199 |
| Retraso de registro | `log_timestamp − not_before` | mediana de 59 minutos. En los 129 certificados de Let's Encrypt va de 58.5 a 58.6: su CA declara una fecha de inicio casi una hora anterior a la del log |
| Latencia de la ingesta | `ingest_ts − log_timestamp` | no se midió; se mide el atraso en entradas ([sección 3.5](#35-cuánto-volumen-aguanta)) |
| Eventos por segundo por log | diferencias de `idx` (o del tamaño del árbol) entre cabezas firmadas | [sección 1.12](#112-caudal-medido) |
| Puntos de una señal | suma de las reglas del detector | [sección 3.6](#36-el-detector-corre-dentro-de-la-ingesta) |
| Conteos por marca, emisor o dependencia | agregados de los eventos en una ventana de tiempo | [sección 5.2](#52-las-cinco-consultas) |

### 1.8 Variables cualitativas

| Variable | Valores | En el tile de muestra |
|---|---|---|
| `log_id` | `elephant2027h1`, `parcelyard2027h1`, `elephant2027h2`, `parcelyard2027h2` | un solo log |
| `entry_type` | `x509`, `precert` | 158 `x509` y 98 `precert` |
| `validation_type` | `DV`, `OV`, `EV`, `desconocido` | 251 `DV` y 5 `OV` |
| `key_type` | `rsa`, `ec`, `ed25519`, `otro` | 172 `ec` y 84 `rsa` |
| `issuer_cn` e `issuer_dn` | la CA intermedia que firmó | ver la [sección 1.5](#15-origen-y-autoría) |
| `parse_error` | `true`, `false` | 0 errores |
| Derivadas | dominio registrado, TLD (`.mx`, `.gob.mx`), plataforma de *hosting* (`vercel.app`, `github.io`…), marca imitada, nivel (señal o mención) | las calculan el consumidor y el detector ([sección 3.6](#36-el-detector-corre-dentro-de-la-ingesta)) |

### 1.9 Texto no estructurado

Los nombres de dominio (`subject_cn` y `sans`) son texto libre que elige quien registra el dominio, dentro de las reglas del DNS. Ahí está la señal de suplantación:

- **Tokens.** El nombre se parte por puntos y guiones: `sat-pagos-mx.example` da `sat`, `pagos`, `mx` y `example`.
- **Punycode.** Los nombres con caracteres fuera de ASCII llegan codificados como `xn--…` y se decodifican antes de compararlos.
- **Homoglifos.** Las letras de otros alfabetos que se ven iguales, como la `а` cirílica y la `a` latina, se normalizan con una tabla de confusables.
- **Comodines y plataformas.** `*.` cubre todos los subdominios. En las plataformas de *hosting* gratuito la marca se busca en el subdominio (Nowak et al., 2026).

`issuer_dn` es texto semiestructurado: pares `CN=…`, `O=…` y `C=…`. El detector que usa todo esto está en la [sección 3.6](#36-el-detector-corre-dentro-de-la-ingesta).

### 1.10 Series temporales

Cada evento trae tres relojes:

| Reloj | Quién lo pone | Para qué sirve |
|---|---|---|
| `log_timestamp` | el log, con su firma | Base de las tasas: es el orden real de llegada |
| `not_before` | la CA | Cuándo empieza a valer el certificado; es la fecha de las series de señales |
| `ingest_ts` | el consumidor | Cuándo lo procesó nuestro sistema |

Con ellos se construyen los eventos por segundo de cada log ([sección 1.12](#112-caudal-medido)), los dominios con señal por marca y por día (consulta 2) y los subdominios `gob.mx` con certificado en la ventana (consulta 4). Un log tiene hasta 24 horas para incorporar un certificado (*maximum merge delay*), así que las últimas 24 horas de cualquier serie pueden estar incompletas.

### 1.11 Consideraciones éticas

- Del stream solo se usan metadatos de certificados. Un nombre de dominio también puede contener el nombre de una persona.
- Nunca se visitan los sitios detectados, y se habla de "señales de suplantación", no de fraude confirmado.
- El tablero público muestra solo agregados, nunca listas de dominios activos ni acusaciones contra proveedores concretos.
- Para la lista 69-B se respeta la situación de cada contribuyente ("presunto" no es "definitivo"). El detalle está en la [sección 4.10](#410-ética-la-69-b-y-los-datos-de-personas).
- Los RFC de personas físicas son datos personales y no se publican. Se quitan al limpiar.
- No se versionan dominios activos con señal ni los feeds de phishing.
- Las tablas `entradas` y `por_dominio` caducan a las 24 horas.

El equipo todavía no ha fijado dos cosas: cuánto tiempo se conservan las tablas que no caducan solas y cómo se avisa a las marcas o a las autoridades (divulgación responsable).

**Sesgos.** Lo que medimos no representa a todo internet:

- **Qué logs leemos.** Son solo cuatro, de dos operadores. Un certificado que solo esté en otros logs no se ve.
- **Qué marcas buscamos.** Son solo las 24 que eligió el equipo ([`marcas.yaml`](datos/estaticos/marcas.yaml)). Que una marca no salga no quiere decir que nadie la imite.
- **Una regla puede llenar el conteo.** En las 24 horas medidas, 386 de las 616 señales (63 %) estaban bajo `.ph`, el dominio de Filipinas, y 337 de ellas solo contaban por la regla de la llave compartida ([medición](pruebas/resultados/2026-12-10-senales-24h.md)).
- **Qué dependencias revisamos.** De los 103 dominios de `gob.mx` revisados a mano, 72 son federales ([`dependencias_gobmx.csv`](datos/estaticos/dependencias_gobmx.csv)). Lo estatal está menos visto.

### 1.12 Caudal medido

Cada cierto tiempo el log publica su tamaño y la hora, firmados. A eso se le llama **cabeza**. La tasa es cuánto creció el tamaño entre dos cabezas, dividido entre los segundos que pasaron. Se usan ventanas de al menos 120 segundos ([`medir_tasa.py`](pruebas/carga/medir_tasa.py)). El reloj local no sirve: Elephant publica una cabeza nueva cada ~2 minutos y daría ventanas de 0 eventos. Se midieron los dos logs de 2027h1, dos veces durante 60 minutos. Con los cuatro logs no se ha vuelto a medir.

| Log | Medición | Media | Mediana | p95 | Mínimo | Ventanas |
|---|---|---|---|---|---|---|
| `elephant2027h1` | tarde | 226.0 | 223.2 | 268.6 | 183.4 | 24 |
| `parcelyard2027h1` | tarde | 246.5 | 246.0 | 284.0 | 210.2 | 30 |
| **Total** | **tarde** | **472.5** | | | | |
| `elephant2027h1` | madrugada | 239.2 | 237.4 | 275.5 | 192.3 | 30 |
| `parcelyard2027h1` | madrugada | 256.9 | 254.2 | 282.9 | 229.6 | 30 |
| **Total** | **madrugada** | **496.1** | | | | |

Las cifras son eventos por segundo. Cada total es la suma de las dos medias.

- **Tarde:** martes 17 de noviembre, de 16:23 a 17:26, hora del centro de México (22:23 a 23:26 UTC) ([resumen](pruebas/resultados/2026-11-17-2223Z-tasa-resumen.md)).
- **Madrugada:** miércoles 18 de noviembre, de 03:00 a 04:02, hora del centro de México (09:00 a 10:02 UTC) ([resumen](pruebas/resultados/2026-11-18-0900Z-tasa-resumen.md)).
- En las dos llegaron las 121 lecturas esperadas de cada log, sin ninguna fallida.

La madrugada en México no fue la hora más tranquila: el total salió 5 % arriba del de la tarde. Los logs reciben certificados de todo el mundo, y las 09:00 UTC son media mañana en Europa.

El mínimo de la rúbrica es 1 evento por segundo en promedio. Hasta la ventana más lenta de las dos mediciones (183.4 eventos por segundo, en Elephant, en la tarde) lo rebasa por mucho. Las lecturas crudas y las ventanas están en CSV en [`pruebas/resultados/`](pruebas/resultados/).

## Etapa 2. Arquitectura

### 2.1 Vista general

```mermaid
flowchart LR
  L["4 logs de CT"] --> C["Consumidores<br>uno por log, con detector"]
  C --> K[("Cassandra 5.0.9<br>3 nodos, RF 3")]
  K --> V["Verificador<br>de cobertura"]
  V --> K
  K --> P["Limpieza, cruces<br>y carga"]
  F["Contratos, 69-B<br>y Censo 2020"] --> P
  P --> N[("Neo4j + GDS<br>bajo demanda")]
  N --> Q["Cinco consultas<br>y export"]
  K --> Q
  P --> Q
  Q --> A["agregados.json"]
  A --> T["Tablero y gráficas"]
```

Cassandra recibe todo el stream. Neo4j recibe solo lo que el análisis necesita: señales, dominios de `gob.mx`, contratos y la situación en la 69-B. El tablero vive en otro repositorio y lee solo el JSON.

**Producción.** Una VM de Azure for Students (`Standard_B4ps_v2`: 4 vCPU ARM64 y 16 GB) corre todo en Docker Compose: los 3 nodos de Cassandra, los cuatro consumidores, el verificador y Neo4j bajo demanda. La ingesta real corre desde el 21-nov. La guía para crearla y operarla está en [`infra/azure.md`](infra/azure.md), y el detalle de esta etapa, en [`docs/arquitectura.md`](docs/arquitectura.md).

### 2.2 La base de ingesta: Cassandra

Cassandra 5.0.9 tiene 3 nodos y guarda 3 copias de cada fila (factor de replicación, RF, 3). Cada tabla contesta una pregunta:

| Tabla | Se parte por | Caduca | Para qué |
|---|---|---|---|
| `entradas` | log y grupo de 65,536 índices | 24 h | Una entrada exacta, y saber si falta alguna |
| `por_dominio` | dominio registrado | 24 h | Certificados recientes de un dominio |
| `gob_mx` | dominio registrado | no | Certificados de nombres bajo `gob.mx` |
| `senales` | marca | no | Nombres que se parecen a los de una marca |
| `llaves_senal` | llave pública | no | Saber si una llave ya apareció en otra señal |
| `conteos_bucket` | log | no | Evidencia de cobertura: esperados, presentes y faltantes |
| `checkpoints` | log | no | Hasta dónde va cada consumidor |

**Por qué escribe rápido:**

- **No lee antes de escribir.** Cassandra anota cada fila en un registro secuencial y en memoria, y la pasa a disco después. Las excepciones son pocas. Una es crear el checkpoint, una vez por log. La otra es el detector: cuando un nombre se parece a una marca, revisa si la señal o su llave ya se habían guardado y si el dominio ya tenía un certificado anterior.
- **Un bloque, una partición.** Cada bloque de hasta 256 entradas va a `entradas` como un solo lote de una sola partición ([`store.py`](ingesta/store.py)).
- **Sin índices secundarios ni borrados.** Toda escritura lleva una clave fija: si la fila ya existe, la nueva cae encima (*upsert*). Lo que caduca se guarda por hora y se borra por archivos completos. Cassandra llama TWCS a esa forma de ordenar los archivos.

**La partición más cargada aguanta.** En `por_dominio`, la partición más grande midió como mucho 7.0 MB en una hora, en producción. En un día serían como mucho unos 168 MB, repartidos en 24 ventanas. Cassandra procesa cada ventana por separado, y el umbral que fijamos para ese pedazo es de ~100 MB. La partición completa del dominio más cargado (344,576 filas) se lee en menos de 6 segundos ([medición](pruebas/resultados/2026-11-22-1816Z-particion-por-dominio.md)).

### 2.3 Replicación y sharding

Cassandra calcula un número (token) con la clave de cada partición, y ese número decide en qué nodos vive. Con 3 copias en 3 nodos, cada nodo guarda todo y el reparto no se ve.

Para mostrarlo se creó `demo`, un keyspace (un grupo de tablas con su propio número de copias) con 2 copias y 10,000 dominios reales. Cada dominio vive en exactamente 2 nodos. El reparto de los tokens entre los nodos se llama anillo, y cada nodo guarda la parte que le toca: 64.7, 59.3 y 76.0 %. El anillo y `nodetool status` dan lo mismo. Lo que quedó en el disco de cada nodo coincide con menos de 1 % de diferencia; `tablestats`, el comando que lo estima, falla de 1 a 2 % ([resultado](pruebas/resultados/2026-11-22-0049Z-sharding.md)).

### 2.4 Alta disponibilidad

Se lee y se escribe con `LOCAL_QUORUM`: basta con que respondan 2 de las 3 copias. Por eso el sistema sigue con un nodo caído. Se comprobó matando un nodo durante 10.3 minutos con la ingesta real corriendo. La ingesta no se detuvo, no hubo errores y no faltó ninguna de las entradas revisadas. La prueba completa está en la [sección 3.7](#37-las-pruebas-de-falla).

Cada consumidor guarda su avance solo después de que Cassandra confirmó las escrituras, y otro programa cuenta si falta algo ([sección 3.3](#33-cómo-sabemos-que-no-falta-nada)).

El límite: los tres nodos corren en una sola máquina. Esto protege de la caída de un proceso, no de la caída del servidor.

### 2.5 Control de accesos

**En Cassandra hay roles separados** ([`init_db.py`](infra/init_db.py)):

| Rol | Qué puede hacer | Quién lo usa |
|---|---|---|
| `ingestor` | Leer y escribir en `ct` | Los consumidores y el verificador |
| `analista` | Solo leer `ct` | El análisis y las mediciones |
| `ct_admin` | Todo dentro de `ct`, sin ser superusuario | Nadie todavía |
| `admin_huella` | Superusuario | La creación de roles y tablas, y la demostración de sharding |

El usuario de fábrica (`cassandra`) está desactivado. En producción pasaron las 7 pruebas de roles ([resultado](pruebas/resultados/2026-11-22-0406Z-roles.txt)).

**Neo4j Community no tiene roles** (`SHOW ROLES` responde "Unsupported administration command"), así que el control es del servidor: contraseña obligatoria, puertos que solo escuchan en la propia VM y la base en solo lectura. Solo se abre al reiniciar Neo4j para cargar. En solo lectura fallan `CREATE`, `MERGE`, `SET`, `DELETE`, `CREATE INDEX` y `gds.wcc.write`. GDS (*Graph Data Science*, la biblioteca de algoritmos de Neo4j) sí corre en modos `stream` y `mutate`, que trabajan en memoria. Lo prueban 11 pruebas contra el Neo4j de producción ([resultado](pruebas/resultados/2026-11-22-0018Z-neo4j-acceso.txt)).

### 2.6 Motor OLAP y procesamiento distribuido

- **El motor de análisis es Neo4j** Community 5.26 con GDS 2.13.15, fijado por checksum en la imagen. La pregunta principal es de conexiones: qué dominios comparten certificado o llave. Para eso sirve un grafo.
- **Lo distribuido es la ingesta en Cassandra.** Ahí está el volumen: con el caudal medido son de 40.8 a 42.9 millones de filas al día. Neo4j corre en una sola instancia, porque el grafo es chico: 27,609 nodos en la [carga final del 18-dic](pruebas/resultados/2026-12-18-0531Z-carga-neo4j.md). El desglose está en la [sección 4.9](#49-qué-está-distribuido-y-qué-no).
- **Por qué no Spark.** Un grafo de ese tamaño no necesita cómputo distribuido, y no agregamos piezas que no hacen falta.
- **Cargas simultáneas: ingesta y análisis a la vez.** Se corrió una hora de ingesta real con Neo4j prendido y dos corridas de WCC sobre un grafo sintético. WCC es el algoritmo que junta en un grupo todo lo que está conectado. No hubo reinicios ni falta de memoria, y quedaron al menos 9,116 MB libres ([resultado](pruebas/resultados/2026-11-21-2146Z-capacidad-resumen.md)). En la corrida final, la carga del grafo real, las 37 pruebas de Neo4j y las cinco consultas corrieron junto a la ingesta, del 18-dic a las 05:31 a las 05:35 UTC. Hubo 0 reinicios, quedaron al menos 7,814 MB libres y el atraso de los consumidores no pasó del que ya traían en las dos horas anteriores ([resultado](pruebas/resultados/2026-12-18-0531Z-cargas-simultaneas.md)). Fueron unos tres minutos, no una hora.

### 2.7 Teorema CAP

Cuando la red se parte, una base distribuida tiene que escoger entre seguir respondiendo (disponibilidad) y responder siempre lo último escrito (consistencia). La tolerancia a particiones no es opcional.

- **Cassandra es AP con consistencia ajustable.** Aquí se ajustó con quórum: 3 copias, y 2 tienen que confirmar cada lectura y cada escritura. Como 2 + 2 es más que 3, toda lectura toca al menos una copia con lo último escrito.
- **Con 1 de 3 nodos caído,** el sistema sigue disponible y consistente. Se probó.
- **Con 2 nodos caídos,** se prefiere la consistencia: Cassandra rechaza la operación y la ingesta espera. No se pierden entradas, porque el log conserva las suyas y el consumidor retoma desde su checkpoint. Este caso no se probó.
- **Neo4j, en una sola instancia, es CP en la práctica:** sus transacciones son ACID y, si el servidor cae, no está disponible. La ingesta no depende de él.

La justificación completa, con la evidencia de cada mecanismo, está en [`docs/arquitectura.md`](docs/arquitectura.md#7-teorema-cap).

### 2.8 Cómo probarlo en una Mac

Requisitos: una Mac con Apple Silicon (es donde se probó), [uv](https://docs.astral.sh/uv/) y Docker Desktop prendido, con al menos 3 GB de memoria para Docker y el puerto 9042 libre. `uv` instala solo la versión de Python. Los comandos se corren desde la raíz del repo, recién clonado.

```bash
infra/generar_env.sh                                              # crea .env con contraseñas aleatorias
uv run pytest                                                     # pruebas sin red ni bases de datos: 865 pasan (18-dic)
docker compose up -d --build --wait --wait-timeout 300 cassandra  # Cassandra de desarrollo
uv run --env-file .env python infra/init_db.py --rf 1 --ttl 7200 --gc-grace 3600  # roles, keyspace y tablas (solo en la Mac)
uv run --env-file .env pytest -m 'not neo4j'                      # agrega las pruebas con Cassandra (las de Neo4j corren en la VM)
docker compose down -v                                            # al terminar: apaga Cassandra y borra los datos de prueba
```

Cómo reproducir el análisis está en la [sección 5.6](#56-cómo-reproducirlo).

## Etapa 3. Ingesta

<!-- REVISAR ANTES DEL COMMIT: 10 correcciones de redacción de esta etapa esperan la decisión de André. La 2 y la 5 ya
están aplicadas. Lista en pendientes-miercoles.md, sección 1. Borrar este comentario al decidir. -->

La capa de ingesta copia a Cassandra cada entrada nueva de cuatro logs de CT. Anota hasta dónde va, se recupera sola cuando algo falla y cuenta aparte si faltó algo. Cassandra es la fuente operacional de verdad: lo que entró en las últimas 24 horas se consulta ahí, entrada por entrada, y el grafo y los agregados salen de ahí.

| Qué pide la etapa | Con qué lo demostramos | Evidencia |
|---|---|---|
| Una fuente operacional de verdad | La tabla `entradas` guarda una fila por cada índice de cada log durante 24 horas. Las señales se escriben en el mismo envío que el bloque | [`001_ingesta.cql`](infra/cql/001_ingesta.cql), [`store.py`](ingesta/store.py) |
| Consultas puntuales con latencia mínima | Tres consultas, 1,000 lecturas de cada una: la mediana va de 1.57 a 2.59 ms y el p99 más alto es de 41.83 ms | [latencia, 10-dic](pruebas/resultados/2026-12-10-0524Z-latencia-puntual.md) |
| Recibir el volumen sin perder mensajes | 700,546,816 entradas esperadas y 0 faltantes al 10-dic | [cobertura, 10-dic](pruebas/resultados/2026-12-10-0615Z-limpieza-stream.md) |
| Pruebas de carga | Una hora de tráfico real con el detector prendido: sin reinicios ni falta de memoria, y sin atraso acumulado. **La carga máxima no se ha medido** ([sección 3.5](#35-cuánto-volumen-aguanta)) | [capacidad, 9-dic](pruebas/resultados/2026-12-09-1643Z-capacidad-detector.md) |
| Alta disponibilidad | Un nodo de Cassandra muerto durante 10.3 minutos: la ingesta confirmó 292,617 entradas mientras tanto y no faltó ninguna | [caída de un nodo, 22-nov](pruebas/resultados/2026-11-22-0335Z-caida-nodo.md) |
| Recuperación automática | Se mató al consumidor de los dos logs 2027h1 a mitad de un bloque: Docker los reinició solo, retomaron donde iban y hubo 0 huecos | [elephant](pruebas/resultados/2026-11-22-1732Z-caos-elephant2027h1.md), [parcelyard](pruebas/resultados/2026-11-22-1736Z-caos-parcelyard2027h1.md) |
| Código, pruebas y diagramas | Las rutas y los comandos están en la [sección 3.8](#38-qué-caduca-qué-no-se-probó-y-cómo-repetirlo) | [`ingesta/`](ingesta/), [`pruebas/`](pruebas/) |

Los cuatro logs, sus operadores y desde cuándo se leen están en la [sección 1.2](#12-selección-del-stream).

### 3.1 El camino de un evento

```mermaid
flowchart TB
  L["Log de CT"] -->|"bloque de hasta 256 entradas, por índice"| A["Adaptador<br>RFC 6962 o tiled"]
  A --> P["Parser<br>evento de 17 atributos"]
  P --> D["Detector<br>compara los nombres con las marcas"]
  D --> B["Escritura del bloque<br>todas las filas en paralelo"]
  B --> E[("entradas<br>24 h")]
  B --> O[("por_dominio<br>24 h")]
  B --> G[("gob_mx<br>sin caducidad")]
  B --> S[("senales y llaves_senal<br>sin caducidad")]
  B ==>|"solo si todo quedó confirmado"| C[("checkpoints<br>sin caducidad")]
  C -.->|"al reiniciar, de aquí retoma"| A
  E --> V["Verificador"]
  C --> V
  V --> N[("conteos_bucket<br>sin caducidad")]
```

1. **Pedir.** El consumidor pregunta cuánto mide el log y pide el bloque que sigue, por número de índice. Hay un adaptador por protocolo, y los dos entregan lo mismo al resto del programa ([`logs.py`](ingesta/logs.py)).
2. **Interpretar.** El parser saca los 17 atributos del certificado. Si un certificado no se puede leer, no se tira: se guarda con `parse_error = true` y el original en base64 ([`parser.py`](ingesta/parser.py)).
3. **Revisar los nombres.** El detector compara los nombres del certificado con la lista de marcas ([sección 3.6](#36-el-detector-corre-dentro-de-la-ingesta)).
4. **Escribir.** Las filas del bloque salen en paralelo. Cada escritura cuenta como hecha cuando la confirman 2 de las 3 réplicas (`LOCAL_QUORUM`, [`conexion.py`](ingesta/conexion.py)).
5. **Anotar el avance.** Al final, y solo entonces, se guarda el checkpoint: el índice de la siguiente entrada por leer ([`consumidor.py`](ingesta/consumidor.py)).

**Por qué el checkpoint va después de las escrituras.** Si se guardara antes y el proceso muriera a media escritura, al volver seguiría con el bloque siguiente y el hueco quedaría sin aviso. Guardado después, lo peor que pasa es repetir un bloque. Repetirlo no duplica nada, porque cada fila tiene una clave fija y la segunda escritura cae sobre la primera. A esto se le llama entrega *al menos una vez* con escrituras idempotentes. No es *exactamente una vez*.

Por la misma razón, el consumidor nunca salta un índice, y sin checkpoint no arranca: empezar en silencio por la punta del log dejaría un hueco que nadie vería.

### 3.2 Qué pasa cuando algo falla

| Falla | Qué hace el sistema |
|---|---|
| La red se corta, el log responde HTTP 429 o 5xx, o Cassandra tarda o no junta 2 réplicas | El consumidor espera y repite el mismo bloque. La espera se duplica en cada intento, desde 1 segundo hasta un tope de 60, con hasta 25 % de azar (*backoff* exponencial) |
| Un error que no se arregla esperando | Lo registra como `ERROR` con el rango del bloque, espera 60 segundos y lo vuelve a intentar. No se lo salta |
| El detector falla con un certificado | El bloque se guarda igual. Se cuenta en `errores_detector` y sale un aviso |
| El proceso del consumidor muere | Docker lo vuelve a levantar (`restart: unless-stopped`, [`compose.yml`](infra/compose.yml)) y retoma desde su checkpoint |
| Un nodo de Cassandra cae | Las otras dos réplicas bastan para leer y escribir |
| El log no crece en 30 minutos, o el checkpoint no avanza en 15 minutos con entradas pendientes | Aviso `log_congelado` o `worker_atascado` |

Esto ya pasó con fallas reales. En las 24 horas que se revisaron el 10-dic, `elephant2027h1` dio 91 errores transitorios (82 veces HTTP 503, 8 lecturas vencidas y 1 desconexión) y 3 veces HTTP 409. `parcelyard2027h1` dio 1 error transitorio. Los consumidores siguieron, con 0 reinicios, y el verificador no encontró faltantes ([revisión de 24 horas](pruebas/resultados/2026-12-10-senales-24h.md)).

### 3.3 Cómo sabemos que no falta nada

El consumidor no se califica a sí mismo. Otro proceso, el verificador ([`verificador.py`](ingesta/verificador.py)), lee lo que quedó en `entradas` y lo compara con los índices que el log ya entregó. Lo que cuenta lo escribe en `conteos_bucket`, una tabla que no caduca.

Cada log se parte en *buckets*, grupos de 65,536 índices seguidos. Cuando el consumidor ya pasó de un bucket completo, el verificador cuenta cuántos de esos índices están en `entradas` y cuántos faltan.

**Hubo una falsa alarma.** El primer bucket de cada log 2027h2 tardó más de 24 horas en llenarse. Cuando el verificador los contó, parte de sus filas ya había caducado, y 48,039 entradas salieron como faltantes. Los registros de los consumidores muestran que sí se leyeron completos y sin huecos ([conteo de los dos buckets](pruebas/resultados/2026-12-18-buckets-2027h2.md)). Aun así, esos dos buckets no entran al análisis, y tampoco están en los cortes de la tabla de abajo. La razón y el inicio real de cada uno están en [`inicios_buckets.yaml`](analisis/inicios_buckets.yaml) ([cambio en el código](https://github.com/ITAM-COM-22102-001-Equipo1/proyecto-final/commit/d6cf6c272cb3112301beb171592faeab442f31e0)).

| Corte (UTC) | Buckets completos | Entradas esperadas | Faltantes | Evidencia |
|---|---|---|---|---|
| 22-nov, 04:06 | 155 | 10,059,520 | 0 | [conteo](pruebas/resultados/2026-11-22-0406Z-conteos-bucket.csv) |
| 10-dic, 06:15 | 10,691 | 700,546,816 | 0 | [cobertura](pruebas/resultados/2026-12-10-0615Z-limpieza-stream.md) |
| 18-dic, 05:34; solo la ventana del análisis, sin contar 2 buckets | 4,459 | 292,225,024 | 0 | [consultas](pruebas/resultados/2026-12-18-consultas.md) |

La última fila no es un corte acumulado. Cuenta solo los buckets completos que empezaron dentro de la ventana del análisis, del 10-dic a las 00:00 al 18-dic a las 00:00 UTC, así que no se suma con las de arriba.

El conteo tiene dos límites. Solo cubre `entradas`: las demás tablas dependen de que el bloque completo se confirme antes de mover el checkpoint. Y si un bucket caduca entero antes de contarse, el verificador avisa (`bucket_sin_filas`) pero no escribe una fila.

### 3.4 Las tres consultas puntuales

Cada consulta da la clave de partición completa, así que Cassandra lee una sola partición y no recorre la tabla.

```sql
-- Certificados recientes de un dominio
SELECT not_before, tbs_sha256, fqdns FROM ct.por_dominio WHERE dominio_registrado = ? LIMIT 20;

-- Una entrada exacta de un log (bucket = idx // 65536)
SELECT * FROM ct.entradas WHERE log_id = ? AND bucket = ? AND idx = ?;

-- Hasta dónde va el consumidor de un log
SELECT * FROM ct.checkpoints WHERE log_id = ?;
```

Se midieron el 10-dic a las 05:24 UTC, con los cuatro consumidores trabajando ([resultado](pruebas/resultados/2026-12-10-0524Z-latencia-puntual.md), [script](pruebas/carga/latencia_puntual.py)). Tiempos en milisegundos:

| Consulta | Lecturas | Con resultado | p50 | p95 | p99 | Máximo |
|---|---|---|---|---|---|---|
| `por_dominio` | 1,000 | 252 | 1.57 | 5.93 | 41.83 | 104.18 |
| `entradas` | 1,000 | 1,000 | 2.59 | 8.69 | 14.12 | 45.34 |
| `checkpoints` | 1,000 | 1,000 | 1.82 | 9.20 | 13.07 | 23.47 |

Son lecturas una tras otra, como `analista` y con `LOCAL_QUORUM`. En `por_dominio` se preguntó por 176 dominios oficiales, y 748 de las 1,000 lecturas no trajeron filas porque ese dominio no tuvo certificados en las últimas 24 horas. Leer una partición vacía cuesta menos, así que esa mediana es optimista. El dominio más cargado se midió aparte: su primera página de 100 filas tardó 6.9 ms de mediana en 15 lecturas ([partición caliente, 22-nov](pruebas/resultados/2026-11-22-1816Z-particion-por-dominio.md)). No se midieron lecturas simultáneas.

### 3.5 Cuánto volumen aguanta

**Lo que llega.** Los dos logs 2027h1 sumaron 472.5 eventos por segundo el 17-nov y 496.1 el 18-nov ([sección 1.12](#112-caudal-medido)). Con los cuatro logs no se ha vuelto a medir.

**Una hora con tráfico real.** La compuerta de capacidad es la prueba que dice si la VM aguanta: la mide cada minuto durante 60 minutos. Se corrió dos veces, con los dos logs 2027h1:

| Medida | 21-nov, sin detector y con Neo4j prendido | 9-dic, con detector y con Neo4j apagado |
|---|---|---|
| Reinicios y muertes por falta de memoria | 0 | 0 |
| CPU de la VM, p95 | 37.0 % | 48.0 % |
| Memoria disponible, mínimo | 9,116 MB | 10,170 MB |
| Tiempo que `elephant2027h1` pasó poniéndose al día | 21.5 % | 25.3 % |
| Tiempo que `parcelyard2027h1` pasó poniéndose al día | 19.8 % | 31.0 % |
| Veredicto | aprobada ([resumen](pruebas/resultados/2026-11-21-2146Z-capacidad-resumen.md)) | aprobada ([resumen](pruebas/resultados/2026-12-09-1643Z-capacidad-detector.md)) |

El resto del tiempo el consumidor espera entradas nuevas. El límite para aprobar era 50 %: cerca de 100 % querría decir que ya no alcanza al log.

<!-- MIE-CARGA-MAXIMA: resultado de pruebas/carga/carga_maxima.py. Al llenarlo, quitar también los tres textos que dicen
que no se ha medido (tabla del inicio de esta etapa, párrafo que sigue y lista de la sección 3.8).

**La carga máxima.** Un consumidor extra arrancó 3,000,000 de entradas atrás de la punta de Elephant y escribió sin pausa hasta alcanzarla, en un keyspace aparte, con los cuatro consumidores reales trabajando.

| Medida | Resultado |
|---|---|
| Fecha y duración | |
| Entradas escritas | |
| Entradas por segundo, sostenidas | |
| Faltantes del consumidor de prueba | |
| Faltantes de la ingesta real mientras tanto, según su verificador | |
| CPU de la VM, mediana y máximo | |
| Errores y reintentos | |
-->

El techo de escritura no está medido. Lo más alto que se ha visto con tráfico real son 48,243 entradas en 60 segundos entre los dos consumidores, unas 804 por segundo. Es el minuto más cargado del 21-nov, antes de poner el detector, calculado con los avances de `next_index` en [`capacidad-bloques.csv`](pruebas/resultados/2026-11-21-2146Z-capacidad-bloques.csv). Es un piso, no un techo.

### 3.6 El detector corre dentro de la ingesta

El detector vive en el mismo proceso que el consumidor. Así no hace falta otro programa que relea todo, y las señales se guardan con la misma garantía que el resto del bloque. También tiene que ser ahí por tiempo: a las 24 horas la entrada original ya no está.

- **Cuesta poco.** Con las reglas 0.2.0, las que corren hoy, tardó 95.9 µs por evento sobre 3,604,480 eventos reales ([medición](pruebas/resultados/2026-12-08-0017Z-tasa-base-reglas-020.md)). Con las primeras, las 0.1.0, fueron unos 88 µs en la VM, cerca del 4 % de un núcleo al ritmo real ([estimación](pruebas/resultados/2026-12-04-0129Z-capacidad-tasa-base.md)). En la Mac, también con las 0.1.0, fueron 53.9 µs en promedio y 163.2 µs en el p95 ([medición](pruebas/resultados/2026-12-02-costo-detector.md)).
- **No detiene la ingesta.** En las 24 horas que se revisaron el 10-dic procesó unos 151 mil bloques con 0 errores ([revisión](pruebas/resultados/2026-12-10-senales-24h.md)).
- **Repetir un bloque no cambia las señales.** Una señal ya escrita no se reescribe ([`test_senales.py`](pruebas/integracion/test_senales.py)).

**Cómo decide.** Suma puntos por cada pista ([`reglas.yaml`](datos/estaticos/reglas.yaml)). Con 4 puntos o más, el nombre es una **señal**. Con 3, es una **mención**: se guarda y se cuenta aparte.

| Pista | Puntos |
|---|---|
| La marca aparece en el nombre como palabra completa | 3 |
| El nombre junta un estado con un servicio estatal, como predial o placas | 3 |
| El nombre está a una o dos letras de un dominio oficial | 4 |
| Usa letras de otro alfabeto que se ven iguales | 4 |
| Imita la forma de `gob.mx` sin serlo | 4 |
| Coincide con un dominio oficial que no existe | 4 |
| Trae palabras de engaño, como `login` o `pago` | 1 por palabra, hasta 2 |
| Termina en un TLD muy usado para phishing | 1 |
| Su llave pública ya apareció en otra señal | 2 |

Las tres últimas solo suman si ya hay una de las primeras: sin marca no hay señal. La marca sola nunca alcanza. Los dominios oficiales del [catálogo](datos/estaticos/marcas.yaml) no generan señales.

Una señal dice que un nombre se parece al de una marca. No dice qué hay en el sitio.

### 3.7 Las pruebas de falla

**Matar al consumidor.** El [script](pruebas/recuperacion/caos_consumidor.sh) espera a que el consumidor tenga al menos 1,024 entradas pendientes y mata el proceso con SIGKILL desde dentro del contenedor. Se hace así porque Docker toma `docker kill` como una parada manual y no reiniciaría nada. Nadie lo levanta a mano. Dos minutos después se cuentan los huecos.

| Log | Dónde y cuándo | Se reinició solo | Entradas revisadas | Huecos |
|---|---|---|---|---|
| `elephant2027h1` | desarrollo, 16-nov | sí | [113,920](pruebas/resultados/2026-11-16-caos-elephant2027h1.md) | 0 |
| `parcelyard2027h1` | desarrollo, 16-nov | sí | [50,432](pruebas/resultados/2026-11-16-caos-parcelyard2027h1.md) | 0 |
| `elephant2027h1` | producción, 22-nov | sí | [37,489](pruebas/resultados/2026-11-22-1732Z-caos-elephant2027h1.md) | 0 |
| `parcelyard2027h1` | producción, 22-nov | sí | [52,224](pruebas/resultados/2026-11-22-1736Z-caos-parcelyard2027h1.md) | 0 |

En las dos corridas de producción quedó comprobado que el proceso murió a mitad de un bloque. Las de desarrollo no revisaban ese punto.

**Matar un nodo de Cassandra.** Con la ingesta real corriendo, se mató `cassandra-2` con SIGKILL y se dejó caído 10.3 minutos ([reporte](pruebas/resultados/2026-11-22-0335Z-caida-nodo.md), [script](pruebas/recuperacion/caida_nodo.py)).

| Qué se midió | Resultado |
|---|---|
| Entradas confirmadas con el nodo caído | 292,617 (137,737 de `elephant2027h1` y 154,880 de `parcelyard2027h1`) |
| Errores o reintentos | ninguno |
| Cuándo notaron la caída los otros dos nodos | a los 18.7 y 19.3 segundos |
| Escrituras que los otros nodos le guardaron (*hints*) | 115.2 y 36.5 MiB en el pico |
| Cuándo terminaron de entregárselas | 881 segundos después del SIGKILL; el nodo ya estaba sano a los 657 |
| Índices de `entradas` leídos en las 3 réplicas | 655,360 de 655,360 |
| Faltantes según el verificador | 0 |

Aquí el nodo lo volvió a prender el script, porque la prueba era tenerlo caído un rato. Lo automático fue lo demás: la ingesta siguió y el nodo recibió lo que se perdió.

### 3.8 Qué caduca, qué no se probó y cómo repetirlo

**Lo crudo dura 24 horas.** `entradas` y `por_dominio` tienen un TTL de 24 horas: Cassandra borra sola cada fila al cumplirlas. Los logs entregan más de 40 millones de entradas al día (472.5 por segundo durante 86,400 segundos), y guardar todo no cabe en el plan de una sola VM. Lo que el análisis necesita por más tiempo va a tablas sin TTL: `senales`, `llaves_senal`, `gob_mx` y `conteos_bucket`. Esto tiene tres consecuencias:

- Las consultas por dominio y por índice solo alcanzan el último día.
- Lo que no se extrajo a tiempo hay que releerlo del log. ParcelYard se puede releer; Elephant, en la práctica, solo hasta unos 5 días atrás ([diseño, sección 5.2](docs/superpowers/specs/2026-11-15-huella-digital-design.md#52-ingesta-cassandra-509-ap)).
- El verificador tiene que correr todo el tiempo, porque después ya no hay qué contar.

**Lo que no se probó o no se midió.**

- La carga máxima de escritura. El programa está escrito y probado sin bases de datos ([plan](docs/investigacion/2026-12-15-plan-carga-maxima.md)), pero no se ha corrido.
- La compuerta de capacidad con los cuatro consumidores. Las dos corridas fueron con dos logs. Con cuatro solo hay la revisión de 24 horas del 10-dic: 0 reinicios y 0 muertes por falta de memoria.
- Matar al consumidor con el detector prendido, y matar a los de 2027h2. Las pruebas son del 22-nov.
- La caída de dos nodos a la vez. Sin 2 réplicas la ingesta se detendría y reintentaría hasta que vuelvan.
- Que Docker levante solo a un nodo de Cassandra. Está configurado igual que en los consumidores, pero no se probó.
- La caída de la VM. Los tres nodos comparten servidor y disco, así que ahí se cae todo.
- Cuántos segundos pasan desde que el log firma una entrada hasta que se puede consultar. Se mide el atraso en entradas, no en segundos.

**Código y pruebas.**

| Qué | Dónde |
|---|---|
| Consumidor, adaptadores, parser, escritura y verificador | [`ingesta/`](ingesta/) |
| Tablas | [`001_ingesta.cql`](infra/cql/001_ingesta.cql), [`002_senales.cql`](infra/cql/002_senales.cql) |
| Contenedores de producción y guía de operación | [`compose.yml`](infra/compose.yml), [`azure.md`](infra/azure.md) |
| Pruebas sin red: reintentos, checkpoint, adaptadores, parser | [`test_consumidor.py`](pruebas/unit/test_consumidor.py), [`test_logs.py`](pruebas/unit/test_logs.py), [`test_parser.py`](pruebas/unit/test_parser.py), [`test_store_sin_red.py`](pruebas/unit/test_store_sin_red.py) |
| Pruebas con Cassandra: escrituras repetidas, huecos, señales, roles | [`pruebas/integracion/`](pruebas/integracion/) |
| Pruebas de carga y de falla | [`pruebas/carga/`](pruebas/carga/), [`pruebas/recuperacion/`](pruebas/recuperacion/) |
| Diagramas de despliegue y de escritura, tablas y CAP | [`docs/arquitectura.md`](docs/arquitectura.md) |

```bash
uv run pytest pruebas/unit/test_consumidor.py pruebas/unit/test_logs.py pruebas/unit/test_parser.py pruebas/unit/test_store_sin_red.py   # sin red: 48 pasan

# En la VM, desde la raíz del repo
pruebas/recuperacion/caos_consumidor.sh elephant2027h1            # mata al consumidor y cuenta huecos (antes, un ensayo con CAOS_ENSAYO=1)
uv run --env-file .env python -m pruebas.carga.latencia_puntual --n 1000 --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-latencia-puntual.md
```

## Etapa 4. Limpieza, cruces y grafo

Esta etapa convierte dos tipos de datos en un solo grafo. Del stream salen los certificados que se parecen a una marca o a una dependencia. De cuatro fuentes públicas salen los contratos, la lista 69-B, la población y los nombres de las dependencias.

| Paso | Qué hace | Código |
|---|---|---|
| 1. Limpiar el stream | Quita certificados repetidos y fechas imposibles | [`procesamiento/senales.py`](procesamiento/senales.py) |
| 2. Recontar | Baja a «mención» lo que no alcanza como señal | [`procesamiento/campanas.py`](procesamiento/campanas.py) |
| 3. Bajar las fuentes | Descarga de sitios oficiales y guarda el hash de cada archivo | [`procesamiento/descargas.py`](procesamiento/descargas.py) |
| 4. Limpiar las fuentes | Filtra contratos de TI y quita a las personas físicas | [`procesamiento/limpieza.py`](procesamiento/limpieza.py) |
| 5. Cruzar | Une dominio con dependencia, emisor con CA y proveedor con la 69-B | [`procesamiento/emisores.py`](procesamiento/emisores.py), [`procesamiento/estaticos.py`](procesamiento/estaticos.py) |
| 6. Cargar el grafo | Escribe nodos y relaciones en Neo4j y lo deja en solo lectura | [`procesamiento/cargar_neo4j.py`](procesamiento/cargar_neo4j.py) |

Reportes de limpieza de la corrida final, del 18-dic: [stream](pruebas/resultados/2026-12-18-0542Z-limpieza-stream.md) y [fuentes estáticas](pruebas/resultados/2026-12-18-0530Z-limpieza.md). Los primeros, del 10-dic, se conservan: [stream](pruebas/resultados/2026-12-10-0615Z-limpieza-stream.md) y [fuentes](pruebas/resultados/2026-12-10-0629Z-limpieza.md). Solo traen conteos.

### 4.1 Limpieza del stream

El detector corre dentro de los consumidores y escribe cada coincidencia en la tabla `senales`. Una fila es **señal** o **mención** según sus puntos ([sección 3.6](#36-el-detector-corre-dentro-de-la-ingesta)). Las menciones se guardan, pero nunca entran al grafo ni a un conteo de señales.

Al leer la tabla se aplican cuatro reglas:

- **Duplicados.** El mismo certificado puede salir en dos marcas o con dos dominios. Se junta por `tbs_sha256`, la huella de su contenido. Si una fila es señal y otra mención, se queda la señal.
- **Fechas.** Se quita la fila cuyo certificado termina antes de empezar.
- **Nombres.** Se quitan los SAN que no son un nombre DNS válido.
- **Errores de lectura.** Un certificado que no se pudo interpretar no se pierde: queda en `entradas` con su contenido crudo y se cuenta aparte.

La limpieza final leyó todo lo que había en `senales` el 18-dic a las 05:42 UTC, sin recortar a la ventana del análisis ([reporte](pruebas/resultados/2026-12-18-0542Z-limpieza-stream.md)). La primera, del 10-dic a las 06:15 UTC, había leído 803 filas ([reporte](pruebas/resultados/2026-12-10-0615Z-limpieza-stream.md)).

| Medida | 10-dic, 06:15 | 18-dic, 05:42 |
|---|---|---|
| Filas leídas | 803 | 13,588 |
| Señales / menciones | 354 / 449, sin recuento | 3,327 / 10,261, ya con el recuento de la [sección 4.2](#42-el-recuento-una-llave-muy-compartida-no-es-evidencia) |
| Certificados distintos | 777 | 13,052 |
| Duplicados juntados | 26 | 536 |
| Filas con fechas inválidas | 0 | 0 |
| SAN descartados | 0 | 0 |

El reporte del 18-dic también cuenta todos los buckets completos, y ahí salen 48,039 faltantes: son los dos buckets de la falsa alarma de la [sección 3.3](#33-cómo-sabemos-que-no-falta-nada). Dentro de la ventana del análisis faltan 0 de 292,225,024 entradas, con 0 errores de lectura.

La carga del grafo lee solo la ventana, del 10-dic al 18-dic a las 00:00 UTC: 12,308 filas, de las que 3,006 quedan como señal después del recuento ([carga](pruebas/resultados/2026-12-18-0531Z-carga-neo4j.md)). La medición de 24 horas de la sección 4.2 cuenta otra cosa: pares de dominio y marca.

### 4.2 El recuento: una llave muy compartida no es evidencia

Una regla del detector suma 2 puntos cuando la llave pública de un certificado ya apareció en otra señal. La idea es que quien prepara varios dominios puede reutilizar la llave. El problema apareció al medir 24 horas, del 9 al 10-dic. Ahí, una señal es un par de dominio y marca. 357 de las 616 señales (58 %) llegaban al umbral solo por esa regla, y todas compartían **una sola llave** ([medición](pruebas/resultados/2026-12-10-senales-24h.md)). No sabemos si esa llave es de un solo autor o de un proveedor de *hosting* que la comparte entre sus clientes. Ante la duda, no cuenta como evidencia.

Por eso, antes de contar, se aplican dos reglas en este orden:

1. **Llave compartida.** Si una llave aparece en más de 10 dominios con señal, sus 2 puntos no cuentan. La fila que solo pasaba el umbral gracias a ellos cuenta como mención.
2. **Certificado con un nombre de `gob.mx`.** Si el certificado también cubre un nombre bajo `gob.mx`, es probable que sea oficial. Cuenta como mención.

Las llaves se cuentan una sola vez, sobre lo leído y antes de bajar ninguna fila. Así el orden no cambia el resultado. El recuento no modifica `senales`: lo que escribió el detector se conserva. El equipo decidió las dos reglas el 13-dic; están en la función `aplicar_recuento` de [`campanas.py`](procesamiento/campanas.py).

### 4.3 Las fuentes estáticas

Para la corrida final se bajaron el 18-dic a las 05:29 UTC de sus sitios oficiales, una por una y sin reintentos. La primera descarga fue el 10-dic. El [manifiesto](datos/estaticos/descargas.json) guarda la dirección, los bytes, la fecha y el sha256 de cada archivo, y la limpieza no empieza si el hash no coincide. La medición de cada archivo de la primera descarga está en [las notas de fuentes](docs/investigacion/2026-12-10-fuentes-etapa-4.md). El censo y el directorio no cambiaron entre las dos: tienen el mismo hash.

| Fuente | Filas | Codificación | Corte | Licencia o términos |
|---|---|---|---|---|
| [Lista 69-B del SAT](https://www.sat.gob.mx/minisitio/DatosAbiertos/contribuyentes_publicados.html) ([CSV](https://wu1agsprosta001.blob.core.windows.net/agsc-publicaciones/Datos_abiertos/Documents_AGAFF/Listado_completo_69-B.csv)) | 15,400 | cp1252, sin errores | 30-nov-2026, según el propio archivo | Datos abiertos del SAT |
| [Contratos de CompraNet y ComprasMX](https://comprasmx.buengobierno.gob.mx/datos-abiertos), 2023 a 2026 | 169,835 + 146,524 + 129,328 + 98,742 | cp1252; entre 6 y 26 bytes ilegibles por archivo | Día de la descarga | Información pública de libre uso con cita de la fuente (LGTAIP, art. 3) |
| [INEGI, Censo 2020](https://www.inegi.org.mx/programas/ccpv/2020/) ([tabulado](https://www.inegi.org.mx/contenidos/programas/ccpv/2020/tabulados/cpv2020_b_eum_01_poblacion.xlsx)) | 32 entidades | xlsx | 2020 | Términos de libre uso del INEGI |
| [Directorio de gob.mx](https://www.gob.mx/gobierno/) | Solo los enlaces | JavaScript | Día de la descarga | No se republica |

Los cuatro archivos de contratos salen de la carpeta de descargas de ComprasMX; la ruta completa de cada uno está en [`FUENTES.md`](datos/estaticos/FUENTES.md). Los archivos crudos de la 69-B y de los contratos viven solo en la VM, fuera de git.

**Lista 69-B.** El artículo 69-B del Código Fiscal permite al SAT publicar a los contribuyentes que presume que emiten comprobantes de operaciones que no existieron.

- *Qué se usa:* el RFC, la situación y las fechas de publicación de cada etapa. El nombre no se guarda.
- *Situaciones, de las 15,400 filas del archivo:* Definitivo 12,340; Sentencia Favorable 1,689; Presunto 1,031; Desvirtuado 340.
- *Qué se quita:* 3,495 filas de personas físicas y 91 RFC que el SAT ya publica suprimidos. Quedan 11,814 personas morales.

**Contratos.** Cada archivo trae 73 columnas, dos de ellas con el nombre repetido.

- *Qué se usa:* orden de gobierno, institución (clave, siglas y nombre), unidad compradora, partida, tipo de procedimiento, código, título, fechas de firma y de inicio, importe, moneda, RFC y nombre del proveedor.
- *Qué se queda:* los contratos de la Administración Pública Federal (APF) que son de tecnologías de la información (TI): 5,857 en total.
- *Repetidos:* si un código de contrato sale en dos archivos, gana el más reciente. No hubo ninguno.

| Año del archivo | Contratos APF | De TI | Proporción |
|---|---|---|---|
| 2023 | 159,216 | 1,411 | 0.9 % |
| 2024 | 136,761 | 1,234 | 0.9 % |
| 2025 | 119,539 | 1,579 | 1.3 % |
| 2026 | 90,773 | 1,633 | 1.8 % |

**Población.** Es la fila «Población, Total» de cada entidad, transcrita a [`poblacion_censo2020.csv`](datos/estaticos/poblacion_censo2020.csv). Las 32 suman 126,014,024, igual que la fila nacional del INEGI.

**Directorio de gob.mx.** Solo sirve para proponer qué dependencia opera cada dominio. Una persona del equipo confirma cada fila antes de que cuente.

### 4.4 Cruces

| Cruce | Regla | Resultado |
|---|---|---|
| Dominio `gob.mx` → dependencia | Mismo dominio registrado, confirmado a mano | [`dependencias_gobmx.csv`](datos/estaticos/dependencias_gobmx.csv): 1,814 dominios, 103 revisados (72 federales y 31 estatales). En el grafo, 103 relaciones `OPERA`, una por dominio revisado ([carga](pruebas/resultados/2026-12-18-0531Z-carga-neo4j.md)) |
| Emisor del certificado → CA | Mismo nombre del emisor | [`emisores.csv`](datos/estaticos/emisores.csv): 205 emisores que corresponden a 60 CA |
| Proveedor → 69-B | Mismo RFC, exacto. Nunca por nombre, para no confundir homónimos | En la corrida final, 0 contratos de TI con proveedores definitivos o presuntos. Fuera de TI, 9 proveedores definitivos con 13 contratos, todos anteriores a su publicación como definitivos; y de los presuntos, 31 contratos antes de la presunción y 23 después ([consultas](pruebas/resultados/2026-12-18-consultas.md), [hallazgo 5](#51-hallazgos)) |
| Señal → estado | El nombre imita el portal de un estado, o trae el estado y un servicio estatal ([`estados.yaml`](datos/estaticos/estados.yaml)) | Solo Guanajuato y Jalisco, los dos por imitar el portal estatal. Jalisco tiene menos de 5; Guanajuato se oculta para que no se despeje Jalisco. Ninguna señal trae un servicio estatal ([sección 5.3](#53-mapa-por-estado)) |
| Estado → habitantes | Misma clave INEGI; da la tasa por cada 100,000 habitantes | Las 32 entidades cruzan. Las 30 sin señales dan 0; la tasa de Guanajuato y Jalisco no se publica, porque su conteo está oculto o es menor que 5 |

Los 103 dominios revisados concentran 1,600 de los 6,898 certificados de ese catálogo (23.2 %). El resto son sobre todo municipios y organismos sin revisar. Salen juntos como «Sin dependencia asignada», nunca repartidos por adivinanza. La hoja de revisión está en [`docs/revision/`](docs/revision/2026-12-13-catalogo-gobmx.md).

### 4.5 Reglas de negocio

- **Contrato de TI.** Tiene una de 8 partidas de gasto de TI **y** una palabra de TI en el título ([`contratos_ti.yaml`](datos/estaticos/contratos_ti.yaml)). La partida sola trae demasiado ruido.
- **Fecha del contrato.** Es la de firma. Si viene vacía o ilegible, es la de inicio: pasó en 1,065 de 5,857 contratos (18.2 %).
- **Otra moneda.** Los contratos en dólares, euros o libras se cuentan, pero no se suman ni se convierten. Hay 577 en dólares.
- **Situación en la 69-B.** Si un RFC tiene alguna fila Desvirtuado o Sentencia Favorable, no cuenta. Definitivo y Presunto van siempre separados.
- **Antes o después.** Un contrato es «después» si su fecha es igual o posterior a la fecha de listado. Para un Definitivo, esa fecha es la de su publicación como definitivo en el DOF o, si falta, en la página del SAT. Para un Presunto, la de su presunción.

### 4.6 El modelo del grafo

Un grafo guarda cosas (nodos) y cómo se conectan (relaciones). Aquí sirve porque la pregunta principal es de conexiones: qué dominios comparten certificado o llave.

```mermaid
flowchart LR
  subgraph S1["Del stream de CT"]
    D(["Dominio"]) -- EN_CERT --> C(["Certificado"])
    D -- IMITA --> M(["Marca"])
    C -- EMITIDO_POR --> CA(["CA"])
    C -- USA_LLAVE --> L(["Llave"])
  end
  subgraph S2["De los datos estáticos"]
    P(["Proveedor"]) -- GANO --> K(["Contrato"])
    K -- DE --> DEP(["Dependencia"])
    P -- EN_69B --> B(["Lista69B"])
  end
  DEP -- OPERA --> D
```

`OPERA` es el puente entre las dos mitades: dice qué dependencia opera un dominio de `gob.mx`. Solo existe para las filas revisadas a mano. El grafo no conecta dominios con proveedores, porque CT no dice quién contrató un certificado.

| Nodo | Se identifica por | Qué más guarda | Carga final, 18-dic |
|---|---|---|---|
| `Dominio` | `nombre` | si tiene señal, si es de `gob.mx` | 5,858 |
| `Certificado` | `tbs_sha256` | vigencia, tipo de validación, si es de una plataforma | 12,085 |
| `CA` | `nombre` | | 19 |
| `Marca` | `nombre` | | 21 |
| `Llave` | `spki_sha256` | si la comparten más de 10 dominios con señal | 2,356 |
| `Dependencia` | `clave` | siglas, nombre, orden de gobierno | 268 |
| `Proveedor` | `rfc` | situación y fecha en la 69-B; nunca su nombre | 1,143 |
| `Contrato` | `id` | importe, moneda, fecha, partidas | 5,857 |
| `Lista69B` | `corte` | | 1 |

Cada tipo de nodo tiene una restricción de unicidad en [`esquema.cypher`](infra/neo4j/esquema.cypher), así que un mismo dominio o contrato no puede quedar dos veces. Si ya hay un grafo cargado, la carga se detiene, salvo que se le pida reemplazarlo. Hay un nodo más, `Carga`, sin relaciones: guarda con qué archivos, reglas y ventana se cargó el grafo. Las consultas no corren si esa configuración no coincide con la suya.

Los conteos son de la [carga final, del 18-dic a las 05:32 UTC](pruebas/resultados/2026-12-18-0531Z-carga-neo4j.md). Leyó 12,308 filas de `senales`, de las que 3,006 quedaron como señal después del recuento, y 16,471 filas de `gob_mx`. Con el nodo `Carga` son 27,609 nodos. Las relaciones más numerosas son `EN_CERT` (16,025), `EMITIDO_POR` (12,085), `DE` (5,857) y `GANO` (5,447); `OPERA` tiene 103, una por dominio revisado. La [carga del 13-dic](pruebas/resultados/2026-12-13-2140Z-carga-neo4j.md), anterior al recuento y a la revisión de dependencias, tenía 26,473 nodos y ningún `OPERA`.

La carga manda lotes de 1,000 filas con `UNWIND` y `MERGE` (`CREATE` en `EN_69B`, que es una relación por fila). Al terminar, compara los nodos y relaciones que el servidor dice haber creado con los que se mandaron, y falla si no son iguales.

### 4.7 Candidatos a campaña: componentes conexos con exclusiones

Para agrupar dominios se usa WCC (*weakly connected components*). El algoritmo pone en el mismo grupo a todo lo que se puede alcanzar siguiendo relaciones. Aquí, dos dominios quedan juntos si comparten un certificado o una llave.

WCC es frágil: un solo certificado que sirva a muchos clientes une a cientos de dominios que no tienen nada que ver. Por eso tres tipos de certificado no unen a nadie, y una llave muy compartida tampoco:

| Qué no une | Regla | En la limpieza final, 18-dic |
|---|---|---|
| Certificado de una plataforma de *hosting* | Alguno de sus nombres está en la lista de [126 plataformas](datos/estaticos/plataformas.txt) (Nowak et al., 2026) | 248 certificados |
| Certificado de una red de distribución de contenido | Alguno de sus nombres está en [`exclusiones_wcc.txt`](datos/estaticos/exclusiones_wcc.txt) | menos de 5 |
| Certificado de muchos clientes | Cubre más de 10 dominios distintos | 141 certificados |
| Llave compartida | Aparece en más de 10 dominios con señal | menos de 5 llaves |

El caso que obligó a poner el tope por llave está medido. Sin él, el grupo más grande tenía 138 dominios, y 131 de ellos bajaban del umbral al quitar los puntos de la llave ([reporte](pruebas/resultados/2026-12-10-0615Z-limpieza-stream.md)). En la limpieza final, la llave más compartida aparecía en 3,513 dominios con señal. Con el tope no une a nadie, y los 1,741 grupos que quedan tienen menos de 5 dominios con señal cada uno ([reporte](pruebas/resultados/2026-12-18-0542Z-limpieza-stream.md)). Esta limpieza lee todo `senales`, sin recortar a la ventana; los conteos de la ventana están en la [consulta 1](#consulta-1-candidatos-a-campaña).

Si un grupo pasa de 200 dominios, el export se detiene hasta que alguien del equipo lo revise.

### 4.8 Neo4j se abre para cargar y se cierra para consultar

Neo4j Community no tiene usuarios de solo lectura. Por eso el candado está en el servidor completo: la base se prende en solo lectura por omisión, se reinicia en escritura solo para cargar y vuelve a solo lectura antes de consultar.

```mermaid
flowchart LR
  A["Se prende en<br>escritura"] --> B["Esquema<br>y carga"] --> C["Reinicia en<br>solo lectura"] --> D["Pruebas de<br>integración"] --> E["Las consultas"] --> F["Se apaga"]
```

Los programas lo comprueban: la carga se niega a correr si la base está en solo lectura, y las consultas se niegan si está en escritura. Once pruebas contra el Neo4j de producción confirman que en solo lectura fallan las escrituras y que GDS sí funciona en memoria ([resultado](pruebas/resultados/2026-11-22-0018Z-neo4j-acceso.txt)). Los comandos están en [`infra/azure.md`](infra/azure.md).

Neo4j se apaga al terminar porque comparte la VM con Cassandra. Tiene un límite de 2.5 GB de memoria en [`compose.yml`](infra/compose.yml).

### 4.9 Qué está distribuido y qué no

| Pieza | ¿Distribuida? | Detalle |
|---|---|---|
| Ingesta en Cassandra | Sí | El token de cada partición decide sus nodos. Cada escritura va a 3 réplicas y espera a 2 |
| Lectura para limpiar | En parte | Se lee partición por partición, pero la procesa un solo programa de Python |
| Limpieza, recuento y cruces | No | Un proceso de Python en la VM |
| Grafo y WCC en Neo4j | No | Una sola instancia |

No usamos Spark ni un clúster de Neo4j. La razón es el tamaño: el grafo final, del 18-dic, tiene 27,609 nodos. En una prueba con 50,000 nodos y 100,000 relaciones sintéticas (GDS las cuenta en los dos sentidos: 200,000), WCC tardó entre 30 y 109 ms ([uno](pruebas/resultados/2026-11-21-2146Z-capacidad-neo4j-min20.txt), [dos](pruebas/resultados/2026-11-21-2146Z-capacidad-neo4j-min40.txt)). La reducción grande ocurre antes, en la ingesta: de cientos de millones de entradas quedan unos miles de filas en `senales`.

Los 3 nodos de Cassandra corren en una sola VM. Con 3 réplicas en 3 nodos, cada nodo guarda todo. El reparto se ve aparte, en la demostración con 2 réplicas ([sección 2.3](#23-replicación-y-sharding)). La justificación completa está en [`docs/arquitectura.md`](docs/arquitectura.md#8-motor-olap-y-procesamiento-distribuido).

### 4.10 Ética: la 69-B y los datos de personas

**Estar en la lista no es una condena.** La 69-B es un procedimiento con etapas. «Presunto» quiere decir que el SAT abrió el procedimiento y la empresa todavía puede defenderse. «Definitivo» quiere decir que el SAT terminó el procedimiento y la empresa no aclaró los hechos. «Desvirtuado» es quien sí los aclaró ante el SAT, y «Sentencia Favorable» es quien ganó en tribunales. Por eso:

- Presunto y Definitivo nunca se suman.
- Quien aclaró los hechos o ganó en tribunales no aparece en ningún resultado.
- Un contrato «antes» del listado no dice que la dependencia hizo algo mal. Si la empresa es Definitivo, en esa fecha todavía no estaba publicada como definitiva; puede que ya apareciera como presunta. Si es Presunto, todavía no estaba en la lista.
- Solo se publica la cifra nacional, nunca por dependencia.

**Se guarda lo mínimo.** Cada dato personal que no hace falta se quita lo antes posible:

- El RFC de una persona física tiene 13 caracteres y el de una empresa 12. Solo se conserva el que tiene la forma completa de empresa; cualquier otro se descarta.
- Sus contratos siguen contando, pero sin RFC ni nombre, y el título se limpia de los dos. Fueron 410 de 5,857 (7.0 %).
- El nombre del proveedor no entra al grafo. El RFC de las empresas sí, y solo vive en la VM.
- Los archivos limpios no salen de la VM. Antes de copiar algo a otra máquina, una [revisión de fuga](analisis/fugas.py) busca RFC, nombres de proveedores y dominios con señal en los archivos del repo.
- Ningún dominio con señal se publica ni se visita.

## Etapa 5. Análisis

Cinco preguntas se contestan con los datos limpios de la etapa 4. El resultado es un solo archivo, [`publico/agregados.json`](publico/agregados.json), que solo trae conteos. El tablero y las gráficas leen ese archivo y nada más. El de la corrida final se generó el 18-dic a las 05:34 UTC con el código del commit [`c2ae808`](https://github.com/ITAM-COM-22102-001-Equipo1/proyecto-final/commit/c2ae808060ef0e0ed68a9a432c2f3100ec1832f4); su hash está en la [sección 5.7](#57-publicación-en-datos-méxico).

```mermaid
flowchart LR
  K[("Cassandra")] --> Q["Consultas<br>(analisis.consultas)"]
  N[("Neo4j + GDS<br>solo lectura")] --> Q
  F["Contratos y 69-B<br>limpios"] --> Q
  Q --> P["Resultado completo<br>privado, en la VM"]
  P --> X["Export: suprime,<br>valida y escribe"]
  X --> A["agregados.json"]
  A --> T["Tablero"]
  A --> G["Gráficas SVG"]
```

### 5.1 Hallazgos

Cada hallazgo va en corto, con su gráfica y su impacto. La versión completa, en lenguaje llano y con su análisis técnico, está en [`docs/hallazgos/`](docs/hallazgos/). Los hallazgos 1, 2, 3 y 6 son del frente de suplantación de la [sección 1.1](#11-planteamiento); el 4, de la huella digital del Estado; el 5, de los proveedores de riesgo.

#### Hallazgo 1. En ocho días contamos 1,692 nombres de sitio que se parecen a los de bancos, empresas y trámites que se usan en México

Casi siempre que un sitio web saca o renueva el candado del navegador (su nombre técnico es *certificado*), su nombre queda anotado en un registro que cualquiera puede leer. Leímos parte de ese registro y, entre las anotaciones que empezaron a valer del 10 al 17 de diciembre de 2026, contamos 1,692 nombres que se parecen a los de marcas e instituciones que operan en México. Una dirección parecida puede confundirse con la buena. Pero un parecido es solo una pista: todavía no medimos cuántos de estos nombres imitan a una marca y cuántos se parecen por casualidad.

![Dominios con señal por marca y día](publico/graficas/consulta_2.svg)

**Qué impacto tiene**

El primer objetivo del proyecto era saber si el registro público de certificados alcanza para ver nombres parecidos a los de marcas e instituciones que operan en México. Alcanza: en ocho días dio material todos los días y para marcas de varios sectores, sin visitar un solo sitio. Todavía no sabemos qué parte de ese material vale la pena.

- **Para el equipo de protección de marca de un banco, una tienda o una telefónica:** conviene incluir estos registros entre lo que se vigila, todos los días. Hubo nombres con señal los ocho, también el sábado y el domingo. Los datos no dicen que el fin de semana haya más.
- **Para atención a clientes:** nombres parecidos aparecen todos los días, y eso basta para dar un aviso sencillo: «escribe tú la dirección». La cuenta no mide el tamaño del problema, no da nombres ni dice qué sitio bloquear.
- **Para nuestro método como servicio:** el siguiente gasto debe ser revisar a mano una muestra. Sin esa medida solo se puede ofrecer una lista de nombres por revisar.

Completo, con la explicación llana y el análisis técnico: [`docs/hallazgos/1-nombres-parecidos.md`](docs/hallazgos/1-nombres-parecidos.md).

#### Hallazgo 2. Con nuestras reglas encontramos 7 grupos de nombres parecidos que comparten piezas técnicas

Buscamos grupos de 3 o más nombres parecidos que compartieran piezas técnicas, como el mismo certificado o la misma llave digital, porque eso puede ser pista de un origen común. Salieron 7, de 3 o 4 nombres cada uno. Los pares no entran en esa cuenta. Nuestras reglas también dejan fuera las piezas que comparten muchos nombres, así que un grupo muy grande, unido por una sola pieza, no se vería aquí. El dato le sirve a quien atiende reportes: le dice qué nombres conviene revisar juntos.

![Candidatos a campaña por rango de tamaño](publico/graficas/consulta_1.svg)

**Qué impacto tiene**

El objetivo era saber si los dominios con señal se agrupan. Con certificado y llave como únicos lazos, y con nuestros topes, hallamos pocos grupos de 3 o más. No sabemos cuánto se debe a los topes.

- **Para el equipo de respuesta de un banco o una plataforma de pagos:** agrupar puede ahorrar trabajo. Señala 3 o 4 nombres que conviene revisar juntos, y la revisión dirá si de verdad son un solo caso. Ocho días no bastan para decidir si hace falta una herramienta de redes.
- **Para quien diseñe la siguiente versión del método:** hacen falta más lazos, como las fechas, el proveedor o el patrón del nombre, y medir cuánto cambia el resultado al mover el tope de 10.
- **Para el proyecto:** Neo4j contesta la pregunta, y la respuesta es que, con estas reglas y en ocho días, vimos pocos lazos.

Completo, con la explicación llana y el análisis técnico: [`docs/hallazgos/2-grupos-chicos.md`](docs/hallazgos/2-grupos-chicos.md).

#### Hallazgo 3. El candado del navegador no dice de quién es un sitio

El candado quiere decir que nadie puede leer en el camino lo que escribes (la conexión va cifrada). No quiere decir que el sitio sea de quien aparenta ser. Cada candado queda anotado en un registro público, y de ahí sacamos los 1,692 nombres parecidos. Como un sitio puede sacar varios candados, contamos 2,938 para esos nombres. Let's Encrypt, un emisor gratuito y automático que también usan muchísimos sitios legítimos, dio 2,025 de ellos. Emitir mucho y en automático no quiere decir actuar mal.

![Certificados con señal por millón, por autoridad certificadora](publico/graficas/consulta_3.svg)

**Qué impacto tiene**

La tabla no sirve para calificar a ninguna autoridad. Que el candado no diga de quién es un sitio no lo demostramos nosotros: así funciona la validación más común, que solo comprueba quién controla la dirección. Nuestros datos ponen el ejemplo: 1,692 nombres parecidos a los de marcas conocidas tienen certificado, y no sabemos cuántos son legítimos.

- **Para quien enseña seguridad digital:** conviene dejar de enseñar «busca el candado» como prueba de autenticidad. Lo que hay que revisar es la dirección completa.
- **Para el equipo de protección de marca:** el emisor no sirve para decidir qué revisar primero. 2,025 de los 2,938 certificados con señal son de un solo emisor, pero varios pueden ser del mismo sitio.
- **Para el equipo de seguridad de una empresa:** no conviene bloquear por autoridad. Bloquear Let's Encrypt dejaría fuera una parte enorme de la web legítima.
- **Para nuestro método:** el emisor no debe sumar puntos en el detector. Quien tiene más certificados con señal también atiende a muchísimos sitios legítimos.

Completo, con la explicación llana y el análisis técnico: [`docs/hallazgos/3-el-candado.md`](docs/hallazgos/3-el-candado.md).

#### Hallazgo 4. Contratar más tecnología no siempre viene con más direcciones web en el registro público

Pusimos lado a lado dos cosas de las 71 dependencias federales cuyas direcciones ya revisamos; otras 166 siguen sin revisar. La primera es cuántas direcciones web sacaron o renovaron su candado del 21 de noviembre al 17 de diciembre de 2026. La segunda es cuánto contrató cada una en tecnología de 2023 a 2026. Algunas tienen mucho de una y poco de la otra, y otras tienen de las dos. Ninguna de las dos cifras, sola, dice cómo trabaja una dependencia en internet.

![Subdominios nuevos de gob.mx por dependencia](publico/graficas/consulta_4.svg)

**Qué impacto tiene**

El segundo objetivo del proyecto era comparar la huella digital de cada dependencia con lo que contrata en tecnología. La comparación se puede hacer y enseña algo, pero no funciona como indicador de desempeño.

- **Para el área de TI o de seguridad de una dependencia:** conviene comparar su inventario con el registro. Quien encuentre ahí direcciones suyas puede preguntar si las reconoce todas.
- **Para la autoridad digital federal:** ya se sabe por dónde empezar. Hay 166 dependencias cuyos dominios no hemos revisado, y una lista oficial de dominios ayudaría a cerrar ese hueco.
- **Para periodistas y organizaciones que siguen el gasto:** aquí hay una pregunta que hacer. El monto por sí solo no dice qué se compró.
- **Para nuestro método como servicio:** el inventario de direcciones es útil sin el dato de gasto. Es la parte que una institución puede comprobar por su cuenta.

Completo, con la explicación llana y el análisis técnico: [`docs/hallazgos/4-gobierno-y-tecnologia.md`](docs/hallazgos/4-gobierno-y-tecnologia.md).

#### Hallazgo 5. No encontramos contratos federales de tecnología con empresas que el SAT tenga como definitivas o presuntas en la lista 69-B

La lista 69-B es donde el SAT publica a los contribuyentes cuyas facturas, según la autoridad, amparan operaciones que presume inexistentes (*presuntos*) o que no lograron desvirtuar esa presunción (*definitivos*). Se puede impugnar. La comparamos con los 5,857 contratos federales de tecnología de 2023 a 2026 y no hubo coincidencias con ninguno de los dos grupos. De esos contratos, 410 no se pudieron revisar, porque no traen el RFC de una empresa. La lista también incluye a empresas que ya aclararon su situación o ganaron en tribunales; a esas no las contamos.

![Contratos con proveedores de la 69-B, por situación y momento](publico/graficas/consulta_5.svg)

**Qué impacto tiene**

El tercer objetivo era saber qué parte del gasto en tecnología fue a proveedores de la lista. Con el alcance de este cruce, no encontramos gasto con empresas definitivas o presuntas. Lo que más sirve está en las fechas de los demás contratos.

- **Para un órgano interno de control o un área de compras:** conviene repetir la consulta mientras el contrato siga abierto. Revisar la lista solo el día del contrato no habría mostrado la resolución definitiva en ninguno de los 13 casos, aunque en alguno sí la presunción.
- **Para el área de cumplimiento de una empresa privada:** vale lo mismo con sus proveedores. La lista cambia y la revisión tiene que repetirse.
- **Para quien audita:** hay 23 contratos con fecha posterior a una presunción, un número que se puede revisar expediente por expediente en la fuente oficial. La presunción admite prueba en contrario, así que sirven como lista de lectura y no prueban nada por sí solos.
- **Para nuestro método como servicio:** estas fechas sugieren probar un aviso cuando cambia la situación de un proveedor, además de la revisión de un solo día. Todavía no lo hemos probado.

Completo, con la explicación llana y el análisis técnico: [`docs/hallazgos/5-lista-69b.md`](docs/hallazgos/5-lista-69b.md).

#### Hallazgo 6. Con nuestras reglas, casi ninguno de los 1,692 nombres parecidos apunta a un gobierno estatal

Buscamos nombres parecidos al sitio de un gobierno estatal o a un trámite local, como la tenencia o el predial. Con nuestras reglas casi no encontramos: solo salieron Guanajuato y Jalisco, los dos porque el nombre trae escrita la dirección oficial de su gobierno. Jalisco tiene menos de 5; el número de Guanajuato no se publica, porque con él se podría despejar el de Jalisco. Un nombre que junta un estado con un trámite, sin otra pista, no llega a contarse aquí. Lo decimos porque un cero se puede leer como «aquí no pasa nada», y eso no es lo que medimos.

![Señales por cada 100 mil habitantes, por estado](publico/graficas/estados.svg)

**Qué impacto tiene**

El mapa debía mostrar a qué gobiernos estatales se parecen los nombres con señal. Con estas reglas y en esta ventana no da para un mapa, en parte porque el catálogo es sobre todo de marcas de alcance nacional.

- **Para los gobiernos cuyo sitio se parece a alguno de estos nombres (Guanajuato y Jalisco):** son pocos nombres y se pueden revisar uno por uno. No dice nada malo de esos estados.
- **Para las secretarías de finanzas estatales:** conviene repetir la medición en la temporada de pago de cada estado. Este resultado no es razón para bajar la guardia.
- **Para nuestro tablero:** el mapa no debe ser la pieza principal. Una frase y una lista lo explican mejor, y la capa de direcciones oficiales va en un mapa aparte, para que nadie lea una dirección oficial como si fuera una señal.
- **Para el método:** conviene publicar cuántas menciones nombran un estado y un servicio. Hoy el JSON no lo trae, y es justo el dato que ayudaría a entender el cero.

Completo, con la explicación llana y el análisis técnico: [`docs/hallazgos/6-estados.md`](docs/hallazgos/6-estados.md).

#### Qué midió la primera corrida, del 10 de diciembre

Antes de los seis hallazgos hubo una medición de 24 horas que cambió el método. Las cifras son de 24 horas, del 9 al 10-dic, y de antes del recuento de la [sección 4.2](#42-el-recuento-una-llave-muy-compartida-no-es-evidencia). Una señal es un par de dominio y marca ([medición](pruebas/resultados/2026-12-10-senales-24h.md)).

- **No hubo señales del SAT.** Eso no prueba que nadie lo imite: solo vemos cuatro logs, y solo lo que alcanzan las reglas del detector. Las marcas con más señales fueron Santander (124), BBVA (104) y HSBC (98).
- **Una sola llave inflaba el conteo.** Hubo 616 señales, y 357 (58 %) llegaban al umbral solo porque compartían una misma llave. No sabemos si es de un solo autor o de un proveedor de *hosting*. Desde entonces esa pista no basta.
- **La mayoría estaba bajo `.ph`, el dominio de Filipinas.** Fueron 386 de las 616 (63 %).
- **Las señales casi nunca nombran un estado.** Menos de 5 dominios tuvieron estado, y ninguno llegó a señal.

### 5.2 Las cinco consultas

Los resultados están en los [hallazgos](#51-hallazgos) y, con todas sus cifras ya suprimidas, en el [reporte de las consultas](pruebas/resultados/2026-12-18-consultas.md). Son de la corrida final, del 18-dic a las 05:34 UTC.

Las preguntas están en [`analisis/preguntas.yaml`](analisis/preguntas.yaml). Las de Neo4j están en [`consultas.cypher`](analisis/consultas.cypher) y la de Cassandra en [`consultas.cql`](analisis/consultas.cql). El programa que las corre es [`consultas.py`](analisis/consultas.py). Cada una tiene una parte que calcula el motor y otra que calcula el programa:

| | Motor | Qué calcula el motor | Qué calcula el programa |
|---|---|---|---|
| 1. Candidatos a campaña | Neo4j + GDS | Proyecta el grafo y encuentra los grupos (WCC) | Cuenta grupos por tamaño y por marca, y su duración |
| 2. Señales por día | Cassandra | Filtra por marca y por fechas | Aplica el recuento y cuenta dominios distintos por día |
| 3. Autoridades certificadoras | Neo4j y Cassandra | Neo4j cuenta certificados con señal por CA; Cassandra entrega los conteos por bucket | Suma los buckets y calcula la tasa por millón |
| 4. Subdominios y contratos | Neo4j | Todo: subdominios, contratos, proveedores y monto por dependencia | Solo arma los renglones |
| 5. Proveedores en la 69-B | Neo4j | Los contratos de TI, por situación y momento | Los contratos que no son de TI, desde el archivo limpio |

Las consultas 1 a 3 y el mapa cubren la misma ventana: desde el 10-dic-2026 a las 00:00 UTC, el primer día completo con los cuatro logs y una sola versión del detector. A esa combinación le llamamos **régimen** y está en [`regimenes.yaml`](analisis/regimenes.yaml). La consulta 4 usa otra ventana, porque los certificados de `gob.mx` se guardan desde el 21-nov. La consulta 5 no usa el stream. En la corrida final, las dos ventanas terminan el 18-dic a las 00:00 UTC: la de las señales tiene ocho días completos, del 10 al 17-dic, y la de `gob.mx` tiene 27.

Ninguna consulta escribe. Si Neo4j no está en solo lectura, o si el grafo se cargó con otros archivos, otras reglas u otra ventana, el programa se detiene sin dar resultados.

#### Consulta 1. Candidatos a campaña

> ¿Cuántos candidatos a campaña (grupos de 3 o más dominios con señal que comparten certificado o llave) hubo por marca, de qué tamaño y cuánto duraron?

**Motor: Neo4j con GDS.**

1. Neo4j copia a memoria solo lo que une: dominios, certificados con señal y llaves. Deja fuera lo que no debe unir: los certificados de plataformas o de muchos clientes y las llaves compartidas por más de 10 dominios.
2. GDS corre WCC sobre esa copia y devuelve a qué grupo pertenece cada dominio. La copia se borra al terminar.
3. El programa vuelve a pedir la marca y las fechas de cada dominio. Se queda con los grupos de 3 o más dominios con señal y los separa en rangos: 3-4, 5-9, 10-49, 50-199 y 200 o más.

La duración es el número de días entre el primer y el último certificado del grupo, así que nunca puede ser mayor que la ventana. Si GDS fallara, hay un plan B en Python que encuentra los grupos con otro algoritmo (*union-find*). Una [prueba de integración](pruebas/integracion_neo4j/test_consultas_neo4j.py) compara los dos, grupo por grupo, sin tope por llave y con el tope de 10. En la corrida final coincidieron en las tres variantes de la prueba ([salida de las 37 pruebas de Neo4j](pruebas/resultados/2026-12-18-0531Z-pruebas-neo4j.txt)).

<details>
<summary>Texto completo de la consulta 1 (Cypher)</summary>

Copiar a memoria. `$max_por_llave` va en `null` y `$excluir_llaves_de_excluidos` en `false`: el tope por llave ya se aplicó al cargar.

```cypher
CALL () {
  MATCH (d:Dominio {senal: true})
  RETURN d AS origen, null AS destino
  UNION
  MATCH (d:Dominio)-[:EN_CERT]->(c:Certificado {con_senal: true, plataforma: false})
  RETURN d AS origen, c AS destino
  UNION
  MATCH (l:Llave)<-[:USA_LLAVE]-(c:Certificado {con_senal: true, plataforma: false})
  WHERE NOT coalesce(l.compartida, false)
    AND NOT ($excluir_llaves_de_excluidos
             AND EXISTS { (l)<-[:USA_LLAVE]-(:Certificado {con_senal: true, plataforma: true}) })
  OPTIONAL MATCH (c)<-[:EN_CERT]-(d:Dominio {senal: true})
  WITH l, collect(DISTINCT c) AS certs, count(DISTINCT d) AS senales
  WHERE $max_por_llave IS NULL OR senales <= $max_por_llave
  UNWIND certs AS c
  RETURN c AS origen, l AS destino
}
WITH gds.graph.project($nombre, origen, destino, {}, {undirectedRelationshipTypes: ['*']}) AS g
RETURN g.nodeCount AS nodos, g.relationshipCount AS relaciones
```

Encontrar los grupos:

```cypher
CALL gds.wcc.stream($nombre) YIELD nodeId, componentId
WITH gds.util.asNode(nodeId) AS n, componentId
WHERE n:Dominio
RETURN componentId AS componente,
       collect(CASE WHEN n.senal THEN n.nombre END) AS senal,
       sum(CASE WHEN n.senal THEN 0 ELSE 1 END) AS acompanantes
```

Pedir la marca y las fechas de cada dominio:

```cypher
UNWIND $dominios AS nombre
MATCH (d:Dominio {nombre: nombre})
OPTIONAL MATCH (d)-[:IMITA]->(m:Marca)
WITH d, collect(DISTINCT m.nombre) AS marcas
OPTIONAL MATCH (d)-[:EN_CERT]->(c:Certificado {con_senal: true})
RETURN d.nombre AS dominio, marcas,
       collect(DISTINCT CASE WHEN c IS NULL THEN null
                             ELSE {cert: c.tbs_sha256, not_before: c.not_before, plataforma: c.plataforma} END) AS certs
```

Borrar la copia:

```cypher
CALL gds.graph.drop($nombre, false) YIELD graphName
RETURN graphName
```

Plan B en Python, con tres lecturas:

```cypher
MATCH (d:Dominio {senal: true})
RETURN d.nombre AS dominio
```

```cypher
MATCH (d:Dominio)-[:EN_CERT]->(c:Certificado {con_senal: true, plataforma: false})
RETURN c.tbs_sha256 AS cert, collect(DISTINCT d.nombre) AS dominios
```

```cypher
MATCH (l:Llave)<-[:USA_LLAVE]-(c:Certificado {con_senal: true, plataforma: false})
WITH l, collect(DISTINCT c.tbs_sha256) AS certs
RETURN l.spki_sha256 AS llave, certs,
       EXISTS { (l)<-[:USA_LLAVE]-(:Certificado {con_senal: true, plataforma: true}) } AS de_excluido,
       coalesce(l.compartida, false) AS compartida
```

</details>

La gráfica y lo que dice están en el [hallazgo 2](#51-hallazgos).

#### Consulta 2. Señales por día y por marca

> ¿Cómo cambia, día a día y dentro de cada régimen del detector, el número de dominios con señal por marca?

**Motor: Cassandra.** La lectura es simple. Lo complejo es lo que hay que juntar después:

1. Se leen 24 particiones, una por cada marca del [catálogo](datos/estaticos/marcas.yaml). La tabla `senales` está partida por marca y ordenada por fecha, así que cada lectura toca una sola partición.
2. Se cuenta en cuántos dominios aparece cada llave, entre todas las marcas.
3. Se aplica el recuento ([sección 4.2](#42-el-recuento-una-llave-muy-compartida-no-es-evidencia)): lo que no alcanza sin la llave compartida baja a mención.
4. Se cuentan dominios distintos por día UTC. CQL no tiene `COUNT(DISTINCT …)`, así que lo hace el programa.
5. Se arma una serie por cada versión del detector, para no comparar días medidos con reglas distintas.

Un dominio con dos marcas cuenta en las dos, y por eso las series no se suman.

<details>
<summary>Texto completo de la consulta 2 (CQL)</summary>

```sql
SELECT dominio, detectado_en, nivel, spki_sha256, score, evidencia, sans FROM ct.senales
WHERE marca = %s AND detectado_en >= %s AND detectado_en < %s
```

</details>

La gráfica y lo que dice están en el [hallazgo 1](#51-hallazgos).

#### Consulta 3. Señales por autoridad certificadora

> ¿Qué autoridades certificadoras emiten más certificados con señal por millón de certificados emitidos?

**Motores: Neo4j para el numerador y Cassandra para el denominador.**

- *Numerador:* certificados distintos con señal de cada CA. Lo cuenta Neo4j.
- *Denominador:* cuántos certificados registró esa CA, aproximado. Sale de `conteos_bucket`, una tabla que el verificador llena mientras corre la ingesta. Así no hay que recorrer cientos de millones de entradas, que además caducan a las 24 horas.

Un mismo certificado puede llegar a los dos operadores, Sectigo y Google, y a cada uno como precertificado y como final. Para no contarlo varias veces, el programa hace cuatro conteos por CA, uno por operador y por tipo, juntando los logs de 2027h1 y 2027h2. Se queda con el mayor. Con menos de 100,000 entradas no calcula la tasa.

Es una aproximación. En una muestra del 15-dic contamos los certificados distintos de verdad: son entre 0.78 (GoDaddy) y 1.39 (DigiCert) por cada uno que cuenta el denominador. Más de 1 quiere decir que la tasa sale alta, y pasa en siete de las nueve CA medidas. La muestra es corta: cuatro horas y solo los logs 2027h1. El detalle por CA está en la [medición](pruebas/resultados/2026-12-15-0747Z-traslape-operadores.md). En la corrida final, Let's Encrypt (26.94 por millón), Sectigo (26.69) y DigiCert (25.04) quedan a menos de dos puntos entre sí, y cinco de las nueve CA tienen menos de 30 certificados con señal. Por eso **el orden entre tasas parecidas no es firme**.

La tasa habla del volumen de emisión automática de cada CA, no de su conducta. Una CA no revisa el contenido del sitio.

<details>
<summary>Texto completo de la consulta 3 (Cypher y CQL)</summary>

Numerador, en Neo4j:

```cypher
MATCH (c:Certificado {con_senal: true})-[:EMITIDO_POR]->(ca:CA)
WHERE c.not_before >= $desde AND c.not_before < $hasta
RETURN ca.nombre AS ca, count(DISTINCT c) AS senales
```

Denominador, en Cassandra, una vez por log ([`procesamiento/senales.py`](procesamiento/senales.py)). El programa suma solo los buckets que empezaron dentro del régimen:

```sql
SELECT log_id, bucket, esperados, faltantes, parse_errors, ts_min, por_emisor_tipo
FROM ct.conteos_bucket
WHERE log_id = %s
```

</details>

La gráfica y lo que dice están en el [hallazgo 3](#51-hallazgos).

#### Consulta 4. Subdominios `gob.mx` frente a contratos de TI

> ¿Qué dependencias tienen más subdominios gob.mx con certificado nuevo en la ventana, frente a lo que gastan en contratos de TI?

**Motor: Neo4j, que hace todo el cálculo.** Para cada dependencia federal cuenta dos cosas por separado: los subdominios con certificado en la ventana y los contratos de TI de 2023 a 2026. Cada cuenta va en su propia subconsulta. Si fueran juntas, cada contrato se multiplicaría por cada subdominio.

- Solo salen con nombre las dependencias con al menos un dominio revisado a mano. Las demás van juntas en «Dependencias sin dominio revisado», y sus subdominios dicen «no revisado», no 0.
- Los dominios de `gob.mx` sin fila revisada van en «Sin dependencia asignada».
- Las dos cifras van lado a lado y nunca se dividen. Cubren periodos distintos: años de contratos contra semanas de certificados.
- Tener pocos subdominios no indica ninguna irregularidad.

Una [prueba de integración](pruebas/integracion_neo4j/test_consultas_neo4j.py) compara el resultado de Cypher con el mismo cálculo hecho en Python. En la corrida final coincidieron ([salida](pruebas/resultados/2026-12-18-0531Z-pruebas-neo4j.txt)).

<details>
<summary>Texto completo de la consulta 4 (Cypher)</summary>

```cypher
MATCH (dep:Dependencia {orden: "APF"})
CALL (dep) {
  OPTIONAL MATCH (dep)-[:OPERA]->(d:Dominio)
  RETURN count(DISTINCT d) AS dominios_revisados
}
CALL (dep) {
  OPTIONAL MATCH (dep)-[:OPERA]->(:Dominio)-[r:EN_CERT]->(c:Certificado)
  WHERE r.fqdns IS NOT NULL AND c.not_before >= $desde AND c.not_before < $hasta
  UNWIND coalesce(r.fqdns, []) + [null] AS f
  RETURN count(DISTINCT f) AS subdominios, count(DISTINCT c) AS certificados
}
CALL (dep) {
  OPTIONAL MATCH (c:Contrato)-[:DE]->(dep)
  OPTIONAL MATCH (p:Proveedor)-[:GANO]->(c)
  RETURN count(DISTINCT c) AS contratos_ti, count(DISTINCT p) AS proveedores_ti,
         count(DISTINCT CASE WHEN c.importe_mxn IS NOT NULL THEN p END) AS proveedores_ti_mxn,
         sum(c.importe_mxn) AS monto_ti_mxn
}
RETURN dep.clave AS clave, coalesce(dep.siglas, "") AS siglas, coalesce(dep.nombre, "") AS dependencia,
       subdominios, certificados, contratos_ti, proveedores_ti, proveedores_ti_mxn, monto_ti_mxn, dominios_revisados
UNION ALL
OPTIONAL MATCH (d:Dominio)-[r:EN_CERT]->(c:Certificado)
WHERE r.fqdns IS NOT NULL AND c.not_before >= $desde AND c.not_before < $hasta
  AND NOT EXISTS { (:Dependencia)-[:OPERA]->(d) }
UNWIND coalesce(r.fqdns, []) + [null] AS f
RETURN $sin_clave AS clave, "" AS siglas, $sin_nombre AS dependencia, count(DISTINCT f) AS subdominios,
       count(DISTINCT c) AS certificados, 0 AS contratos_ti, 0 AS proveedores_ti, 0 AS proveedores_ti_mxn,
       0 AS monto_ti_mxn, 0 AS dominios_revisados
```

</details>

La gráfica y lo que dice están en el [hallazgo 4](#51-hallazgos).

#### Consulta 5. Gasto con proveedores en la 69-B

> ¿Cuánto gasto fue a proveedores (personas morales) listados en la 69-B, por situación y por momento?

**Motor: Neo4j para los contratos de TI.** Cypher junta cada contrato con la situación de su proveedor y lo clasifica: antes del listado, después, o sin fecha. El cruce es solo por RFC exacto.

Los contratos que **no** son de TI forman un segundo conjunto. No están en el grafo, así que los cuenta el programa desde el archivo limpio. El segundo conjunto existe porque el primero salió vacío: en el [conteo previo del 10-dic](pruebas/resultados/2026-12-10-0629Z-limpieza-d40.md) ningún proveedor definitivo tenía contratos de TI, y 9 proveedores definitivos tenían 13 contratos fuera de TI. Los 13 son anteriores a su publicación como definitivos. La corrida final da lo mismo: 0, 9 y 13. Con los presuntos tampoco hay contratos de TI; fuera de TI hay 31 contratos de 13 proveedores antes de la presunción y 23 después, de menos de 5 proveedores.

- La respuesta es siempre nacional. Nunca se publica por dependencia ni por proveedor.
- Los dos conjuntos no se traslapan y no se suman.
- Definitivo y Presunto van en renglones separados. Un 0 también se publica.
- «Antes» y «después» describen fechas, no una falta de nadie.

<details>
<summary>Texto completo de la consulta 5 (Cypher)</summary>

```cypher
MATCH (todos:Contrato)
WITH sum(todos.importe_mxn) AS gasto_ti
OPTIONAL MATCH (p:Proveedor)-[:GANO]->(c:Contrato)
WHERE p.situacion_69b IN ["Definitivo", "Presunto"]
WITH gasto_ti, p, c,
     CASE WHEN p IS NULL THEN null
          WHEN p.fecha_lista IS NULL THEN "sin_fecha"
          WHEN c.fecha >= p.fecha_lista THEN "despues"
          ELSE "antes" END AS momento
RETURN toLower(p.situacion_69b) AS situacion, momento, count(c) AS contratos, count(DISTINCT p) AS proveedores,
       count(DISTINCT CASE WHEN c.importe_mxn IS NOT NULL THEN p END) AS proveedores_mxn,
       sum(c.importe_mxn) AS monto_mxn, gasto_ti
```

</details>

La gráfica y lo que dice están en el [hallazgo 5](#51-hallazgos).

### 5.3 Mapa por estado

El mapa es un sexto análisis, además de las cinco consultas. Dice a qué estado **apuntan** las señales. No dice desde dónde operan ni dónde hay personas afectadas. Cada dominio con señal cuenta una sola vez ([`analisis/estados.py`](analisis/estados.py)):

| Nivel | Cuándo se asigna un estado |
|---|---|
| 1 | El dominio imita el portal oficial de un gobierno estatal |
| 2 | El nombre trae un estado junto con un servicio estatal, como predial, tenencia o placas |
| Sin estado | Todo lo demás |

La tasa es por cada 100,000 habitantes, con el Censo 2020 del INEGI. Los subdominios oficiales de los gobiernos estatales van en una capa aparte, porque no son señales.

Es una capa con muy pocos casos. En las 24 horas medidas del 9 al 10-dic, menos de 5 dominios tuvieron estado, y ninguno llegó a señal ([medición](pruebas/resultados/2026-12-10-senales-24h.md)). Casi todas las señales imitan marcas nacionales. En los ocho días de la corrida final pasó lo mismo: solo Guanajuato y Jalisco tienen señales, las dos de nivel 1. Jalisco tiene menos de 5, y Guanajuato se oculta para que una resta no despeje a Jalisco. Ninguna señal llegó por un servicio estatal. La capa oficial tiene 956 subdominios estatales de `gob.mx` con certificado en su ventana.

La gráfica y lo que dice están en el [hallazgo 6](#51-hallazgos).

### 5.4 Supresión de celdas chicas

Con una marca, un día y un conteo de 1, alguien podría encontrar el dominio exacto en los buscadores públicos de CT. Para evitarlo, ninguna cifra chica se publica ([`analisis/supresion.py`](analisis/supresion.py)):

| Se ve | Qué quiere decir |
|---|---|
| `0` | No hubo casos |
| `"<5"` | Hubo de 1 a 4 |
| `"x"` | Se oculta porque una resta revelaría otra celda. Casi siempre es 5 o más; en un total puede ser menos |
| `null` en un monto | Hay menos de 5 proveedores distintos con contratos en pesos |
| `null` en una tasa o mediana | Su conteo está oculto o es menor que 5 |

El caso de la `"x"` se entiende con un ejemplo inventado. Si el total es 20 y los renglones son 17 y `"<5"`, la resta dice que el oculto es 3. Entonces el 17 sale como `"x"`.

Antes de escribir el archivo, el export busca cualquier combinación de restas que deje leer una celda oculta. También busca dominios, RFC, nombres de proveedores y palabras de acusación. Si encuentra algo, se detiene y no escribe nada. El resultado sin suprimir solo vive en la VM.

La regla cubre el archivo público y el tablero. Los reportes de medición de este repositorio, que es privado, sí llevan algunos conteos de 1 a 4.

El formato completo está en la [sección 5.7](#57-publicación-en-datos-méxico).

### 5.5 Trazabilidad: del log de CT al JSON

Para comprobar que una cifra viene de datos reales se sigue un certificado paso a paso ([`analisis/trazabilidad.py`](analisis/trazabilidad.py)):

| Paso | Dónde se busca | Qué se comprueba |
|---|---|---|
| 1 | Log público de CT | Se vuelve a pedir la entrada original y se compara su huella (`tbs_sha256`) con la guardada |
| 2 | Tabla `entradas` | La entrada está, con su índice y su fecha |
| 3 | Tabla `por_dominio` | El certificado aparece al buscar por su dominio |
| 4 | Tabla `senales` o `gob_mx` | Quedó clasificado |
| 5 | Neo4j | Existe su nodo, conectado a su marca o a su dependencia |
| 6 | `agregados.json` | El bloque y la celda donde cuenta |

Los pasos 2 y 3 solo se encuentran el mismo día, porque esas tablas guardan 24 horas. Después, «no encontrado (caducó)» es lo normal. Los dos buscan por la clave de su tabla. El 10-dic, 99 de cada 100 lecturas de ese tipo tardaron menos de 15 ms en `entradas` y menos de 42 ms en `por_dominio` ([latencias](pruebas/resultados/2026-12-10-0524Z-latencia-puntual.md)).

Se siguen dos casos:

- **Un certificado de `gob.mx`**, con la cadena completa a la vista. Son dominios oficiales, así que se pueden mostrar. El programa exige que todos sus nombres terminen en `.gob.mx` y que no esté en `senales`, ni como señal ni como mención.
- **Una señal**, con la cadena recortada. El reporte público solo dice la tabla, si se encontró, la marca, el día y el bloque. Con un hash o un índice, cualquiera llegaría al dominio.

En la corrida final se siguieron los dos casos el 18-dic, minutos después de la carga del grafo. Los dos encontraron los seis pasos ([`gob.mx`](pruebas/resultados/2026-12-18-trazabilidad.md), [señal](pruebas/resultados/2026-12-18-trazabilidad-senal.md)). El de `gob.mx` es un certificado de un subdominio de `atdt.gob.mx`:

| Paso | Qué se encontró |
|---|---|
| 1 | La entrada 1,468,669,869 de `parcelyard2027h1`, releída del log, tiene la misma huella que la guardada |
| 2 | Está en `entradas`, bucket 22,410, registrada en el log el 17-dic a las 23:20 UTC |
| 3 | Está en `por_dominio`, bajo `atdt.gob.mx`, con inicio de vigencia el 17-dic a las 22:22 UTC |
| 4 | Está en `gob_mx`, con validación DV |
| 5 | En Neo4j, la Agencia de Transformación Digital y Telecomunicaciones `OPERA` el dominio, y el dominio está `EN_CERT` del certificado |
| 6 | En `agregados.json` cuenta en el bloque `consulta_4`, entre los 453 subdominios de esa agencia |

La señal es de la marca `programas-sociales`, con inicio de vigencia el 17-dic, y cuenta en el bloque `marcas_por_dia`.

### 5.6 Cómo reproducirlo

**En cualquier máquina**, sin bases de datos ni contraseñas:

```bash
uv run pytest                                                      # pruebas sin red ni bases de datos
uv run python -m procesamiento.descargas --todas                   # baja las fuentes a datos/privado/descargas/
uv run python -m procesamiento.limpieza --descargas datos/privado/descargas \
  --salida datos/privado/limpios --reporte pruebas/resultados/AAAA-MM-DD-limpieza.md
```

La descarga pesa unos 636 MB. Las fuentes cambian con el tiempo: una descarga nueva da otro hash, y los conteos pueden no coincidir con los de aquí.

**En la VM**, con Cassandra corriendo, las contraseñas en `.env` y al menos 4 GB de memoria libre. `HASTA` es la misma hora UTC en la carga y en las consultas. Los cuatro primeros pasos van el mismo día, porque el seguimiento del certificado necesita filas de menos de 24 horas:

```bash
export HASTA=AAAA-MM-DDTHH:MMZ

# 1. Abrir Neo4j en escritura, crear el esquema, cargar y volver a solo lectura
uv run --env-file .env python -m procesamiento.emisores &&
NEO4J_SOLO_LECTURA= docker compose --profile analisis up -d --wait neo4j &&
docker compose exec -T neo4j sh -c 'cypher-shell -u neo4j -p "${NEO4J_AUTH#neo4j/}" --format plain' < infra/neo4j/esquema.cypher &&
uv run --env-file .env python -m procesamiento.cargar_neo4j --limpios datos/privado/limpios --reemplazar \
  --desde 2026-12-10T00:00Z --hasta "$HASTA" --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-carga-neo4j.md &&
docker compose --profile analisis up -d --wait neo4j &&
uv run --env-file .env pytest -m neo4j pruebas/integracion_neo4j -v

# 2. Correr las cinco consultas (resultado privado)
uv run --env-file .env python -m analisis.consultas --regimenes analisis/regimenes.yaml \
  --desde-gobmx 2026-11-21 --hasta "$HASTA" --privado datos/privado/consultas.json

# 3. Suprimir, validar y escribir el archivo público con su hash
#    VERSION_CODIGO guarda el commit del código que se copió a la VM. Se crea en la Mac, antes de copiarlo:
#    git rev-parse HEAD > VERSION_CODIGO
uv run --env-file .env python -m analisis.exportar_agregados --privado datos/privado/consultas.json \
  --limpios datos/privado/limpios --commit "$(cat VERSION_CODIGO)" --salida publico/agregados.json

# 4. Seguir un certificado de gob.mx
uv run --env-file .env python -m analisis.trazabilidad --log LOG --idx INDICE --publicable \
  --reporte pruebas/resultados/AAAA-MM-DD-trazabilidad.md

# 5. Apagar Neo4j y revisar que nada privado se escape
docker compose --profile analisis stop neo4j
uv run --env-file .env python -m analisis.fugas --raiz . --limpios datos/privado/limpios --senales
```

**Comprobar el archivo publicado** (en cualquier máquina). El primer comando revisa el hash (en Linux, `sha256sum -c`), el segundo imprime `[]` si cumple el contrato y el tercero dibuja las gráficas:

```bash
(cd publico && shasum -a 256 -c agregados.json.sha256)
uv run python -c "from analisis.contrato import validar; import json; print(validar(json.load(open('publico/agregados.json'))))"
uv run python -m analisis.graficas --entrada publico/agregados.json --salida publico/graficas
```

### 5.7 Publicación en Datos México

El resultado público es un tablero de **solo agregados** en datosmexico.org, el observatorio de datos abiertos creado por integrantes de este equipo. El tablero vive en otro repositorio y lee una copia de `agregados.json`. Nunca se conecta a Cassandra ni a Neo4j.

- **Qué trae el archivo.** Los conteos de las cinco consultas, las series por marca y por día, el mapa por estado, la ventana, las fuentes con su fecha de corte y su hash, y el commit del código que lo generó.
- **Qué nunca trae.** Dominios, RFC ni nombres de proveedores. Tampoco conteos de 1 a 4 ([sección 5.4](#54-supresión-de-celdas-chicas)).
- **El contrato.** [`publico/CONTRATO.md`](publico/CONTRATO.md), versión 3.0.0, explica cada campo. Lo acompañan un [esquema](publico/agregados.schema.json) y un [ejemplo con datos inventados](publico/agregados.ejemplo.json).
- **El archivo real** es [`publico/agregados.json`](publico/agregados.json), de la corrida final del 18-dic a las 05:34 UTC: contrato 3.0.0, código del commit [`c2ae808`](https://github.com/ITAM-COM-22102-001-Equipo1/proyecto-final/commit/c2ae808060ef0e0ed68a9a432c2f3100ec1832f4) y sha256 `8e916a1204f40bc8a334cac4304638b857496b77a5bc819c9d2c4ca8185c934e` ([archivo del hash](publico/agregados.json.sha256)). El tablero no publica un archivo marcado como ejemplo.

## Limitaciones conocidas

### Del stream

- **Es una muestra, no un censo.** Se leen 4 logs de 2 operadores: los de 2027h1 y 2027h2 de Elephant (Sectigo) y ParcelYard (Google) ([configuración](ingesta/config.yaml)). Cada certificado público va a varios logs, pero no necesariamente a estos.
- **Solo se ven los certificados que vencen en 2027.** Cada log recibe un semestre de vencimientos. Los de 2027h1 se leen desde el 21-nov y los de 2027h2 desde el 9-dic. Un certificado muy corto, que vence antes de enero de 2027, no aparece.
- **La ventana es corta.** Las señales cubren días, no semanas: empiezan el 10-dic, cuando ya corrían los cuatro logs con una sola versión del detector. Los certificados de `gob.mx` se guardan desde el 21-nov. La corrida final cubre ocho días completos de señales y 27 de `gob.mx`. Con una ventana así se puede describir, no hablar de tendencias.
- **Las últimas 24 horas están incompletas.** Un log tiene hasta un día para incorporar un certificado, y algunos tardan más en llegar: en una muestra del 10-dic, el 3.4 % entró más de 24 horas después de su inicio de vigencia ([medición](pruebas/resultados/2026-12-10-senales-24h.md)).
- **La verificación de faltantes no cubre todo.** Revisa solo `entradas`, en grupos de 65,536 posiciones ya completos. Dos grupos de 2027h2 tardaron más de 24 horas en llenarse y quedan fuera ([revisión](analisis/inicios_buckets.yaml)). `por_dominio` y `gob_mx` no tienen verificación propia.
- **Elephant puede pasar a solo lectura.** Si pasa, se cambia a Monument con el procedimiento del [diseño](docs/superpowers/specs/2026-11-15-huella-digital-design.md), sección 5.1.

### Del detector

- **Una señal no es una acusación.** CT dice que existe un certificado, no qué contiene el sitio. Los sitios nunca se visitan.
- **No hemos medido cuántas señales aciertan.** Falta una muestra etiquetada a mano.
- **La fecha de una señal es la del certificado.** `detectado_en` guarda `not_before`, el inicio de vigencia que declara la CA. No es la hora en que el sistema lo vio. Por eso un día pasado puede ganar señales después.
- **Se puede perder un certificado casi idéntico.** `senales` identifica cada fila por marca, inicio de vigencia y dominio. Si dos certificados distintos coinciden en los tres, solo se guarda el primero ([`store.py`](ingesta/store.py)). Los demás nombres y la llave del segundo no llegan al grafo, y un grupo puede salir más chico. No medimos cuántas veces pasa.
- **Las series no cruzan cambios del detector.** Un cambio de reglas o de número de logs abre otro régimen. Hoy solo hay uno ([`regimenes.yaml`](analisis/regimenes.yaml)).

### De las consultas

- **Consulta 1: la duración tiene un tope.** Un grupo no puede durar más que la ventana, y quizá empezó antes o sigue después. Compartir certificado o llave tampoco prueba que haya una sola persona detrás.
- **Consulta 3: la tasa es aproximada.** El denominador es el mayor de cuatro conteos, no el número de certificados distintos. En una muestra corta del 15-dic se desvió de 0.78 a 1.39 veces, según la CA ([medición](pruebas/resultados/2026-12-15-0747Z-traslape-operadores.md)). El orden entre tasas parecidas no es firme: en la corrida final, las tres más altas quedan a menos de dos puntos entre sí.
- **Consulta 4: «nuevo» quiere decir «con certificado en la ventana».** Una renovación también cuenta. No es una lista de sitios estrenados.
- **Consulta 4: falta revisar casi todo el catálogo.** De 1,814 dominios de `gob.mx`, 103 tienen dependencia confirmada a mano ([`dependencias_gobmx.csv`](datos/estaticos/dependencias_gobmx.csv)). Los demás salen juntos, sin nombre.
- **Consulta 5: la fecha del contrato no siempre es la de firma.** En 1,065 de los 5,857 contratos de TI (18.2 %) venía vacía o ilegible y se usó la de inicio ([limpieza](pruebas/resultados/2026-12-18-0530Z-limpieza.md)). Eso puede mover un contrato de «antes» a «después».
- **Consultas 4 y 5: «contrato de TI» depende de un filtro.** Usa la partida y palabras del título ([`contratos_ti.yaml`](datos/estaticos/contratos_ti.yaml)). No medimos cuántos deja fuera ni cuántos mete de más.
- **Consultas 4 y 5: solo se suman pesos.** Hay 577 contratos en dólares que se cuentan, pero no entran al monto.
- **Consulta 5: solo empresas.** 410 contratos de TI (7.0 %) no tienen un RFC de empresa, y esos no se pueden cruzar con la lista. El SAT también publica 91 registros con el RFC suprimido.
- **Consulta 5: no se compara con otros estudios.** El cruce por RFC y la separación entre antes y después siguen el método de Santiago et al. (2025), de Quinto Elemento Lab. Sus datos cubren 2002 a 2022 y los nuestros 2023 a 2026, así que las cifras no se pueden comparar. Su base no declara una licencia, y por eso tampoco se incluye aquí.
- **Mapa: la población es de 2020.** La tasa usa el Censo 2020 del INEGI, que tiene seis años, y no las proyecciones de CONAPO para 2026. No medimos cuánto cambiaría la tasa.
- **Las celdas chicas no se ven.** Un conteo de 1 a 4 sale como «<5», y a veces hay que ocultar otra celda con él. En los bloques con pocos casos se pierde mucho detalle. El JSON dice qué porcentaje de las celdas de cada bloque quedó oculto. En la corrida final fue 80 % en la consulta 1, 29 % en la 4, 10.4 % en la 2 y en la serie por día, 9.5 % en el mapa, 9.1 % en la 3 y 7.4 % en la 5.

### De la infraestructura

- **La carga máxima no está medida.** Tampoco la caída de dos nodos ni la ingesta de una hora con los cuatro consumidores. La lista completa está en la [sección 3.8](#38-qué-caduca-qué-no-se-probó-y-cómo-repetirlo).
- **Tres nodos en un solo servidor.** Demuestran replicación y sharding, no tolerancia a la caída del servidor físico.
- **El detalle del stream dura 24 horas.** `entradas` y `por_dominio` caducan. Un certificado más viejo solo se puede comprobar contra el log público de CT, no contra nuestra copia.
- **Neo4j Community no separa permisos.** Cualquier usuario autenticado puede administrar usuarios. Por eso solo existe `neo4j`, su contraseña vive en el `.env` de la VM, el puerto solo escucha en la propia VM y la base se queda en solo lectura. Enterprise daría roles de solo lectura por usuario.
- **El análisis corre a mano.** No hay un ciclo diario que cargue el grafo y publique el JSON.
- **Quedaron tres pendientes de operación.** No hay reparación periódica de Cassandra, ni métricas continuas de disco, ni una prueba de una hora con ingesta y análisis reales al mismo tiempo. Lo más cercano a la última son la [compuerta de capacidad](pruebas/resultados/2026-11-21-2146Z-capacidad-resumen.md), una hora con un grafo sintético, y los [tres minutos de la corrida final](pruebas/resultados/2026-12-18-0531Z-cargas-simultaneas.md), con el grafo y las consultas reales.

## Referencias

C2SP. (s. f.). *Static CT API*. https://c2sp.org/static-ct-api

Eastlake, D. y Panitz, A. (1999). *Reserved Top Level DNS Names* (RFC 2606). Internet Engineering Task Force. https://www.rfc-editor.org/rfc/rfc2606

Google. (s. f.-a). *Certificate Transparency log list (v3)*. https://www.gstatic.com/ct/log_list/v3/log_list.json

Google. (s. f.-b). *Chrome Certificate Transparency Policy*. https://googlechrome.github.io/CertificateTransparency/ct_policy.html

Google. (s. f.-c). *Certificate Transparency Log Policy*. https://googlechrome.github.io/CertificateTransparency/log_policy.html

Instituto Nacional de Estadística y Geografía. (s. f.). *Censo de Población y Vivienda 2020*. https://www.inegi.org.mx/programas/ccpv/2020/

Laurie, B., Langley, A. y Kasper, E. (2013). *Certificate Transparency* (RFC 6962). Internet Engineering Task Force. https://www.rfc-editor.org/rfc/rfc6962

Nowak, M., Mazurczyk, W. y Syta, E. (2026). *Phishing in the noise: Analysis of CT-based phishing detection performance on free hosting platforms* (Cryptology ePrint Archive, Paper 2026/1501). https://eprint.iacr.org/2026/1501

Santiago, V., Valencia, R., Morales, F., Durón, E. y Cárdenas, P. (2025, 28 de abril). *Fantasmas del Erario: Cuatro sexenios de destinar recursos públicos a empresas inexistentes*. Quinto Elemento Lab; Observatorio de la Corrupción e Impunidad, IIJ-UNAM. https://quintoelab.org/project/fantasmas-del-erario/

Sectigo. (2025, 9 de julio). *Improving Sectigo's RFC6962 logs and introducing CF_CTile* [Publicación en foro]. Grupo ct-policy de Chromium. https://groups.google.com/a/chromium.org/g/ct-policy/c/-N1YTYNeVl4

Secretaría Anticorrupción y Buen Gobierno. (s. f.). *Datos abiertos de ComprasMX*. https://comprasmx.buengobierno.gob.mx/datos-abiertos

Servicio de Administración Tributaria. (s. f.). *Contribuyentes publicados* [Datos abiertos]. https://www.sat.gob.mx/minisitio/DatosAbiertos/contribuyentes_publicados.html
