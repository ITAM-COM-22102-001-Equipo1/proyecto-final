Actúa como arquitecto de datos senior con experiencia en sistemas de streaming, bases de datos NoSQL (Cassandra, Neo4j) y proyectos de datos abiertos para el sector público. Necesito una revisión crítica de la arquitectura de un proyecto. No me des una arquitectura genérica: critica la que propongo, señala riesgos concretos y propone cambios solo si los justificas con números o con una falla clara.

## Contexto

Proyecto final de la materia Bases de Datos No Relacionales (universidad en México, otoño 2026). El proyecto continuará después del curso y se publicará como un tablero dentro de un observatorio de datos abiertos de México. Lo construye una sola persona, apoyada por un asistente de código. Plazo: unas 3 semanas.

**Nombre:** "La huella digital del dinero público". Se trata de riesgos de fraude y de opacidad alrededor del dinero público en México.

## Qué vamos a construir

Un pipeline que consume en tiempo casi real los logs públicos de Certificate Transparency (CT), donde queda registrado cada certificado TLS emitido en el mundo. Esos datos se cruzan con datos públicos mexicanos para producir tres entregables:

1. **Suplantación** (prioridad máxima). Detecta dominios recién certificados que imitan al SAT, a los bancos mexicanos, a los programas sociales, a portales gob.mx o a la plataforma de compras públicas, y los agrupa en campañas: dominios que comparten certificado, detectados con componentes conexos en un grafo.
2. **Huella digital del Estado.** Mide qué dependencias de gobierno estrenan subdominios `*.gob.mx` y lo compara con lo que contratan en TI según los contratos públicos federales.
3. **Proveedores de riesgo.** Calcula qué parte del gasto en TI de cada dependencia fue a proveedores que están en la lista 69-B del SAT (empresas que facturan operaciones simuladas). Usa solo datos estáticos.

**Extra en evaluación:** un mapa coroplético por estado que muestre a qué estados o servicios estatales apuntan las señales (por ejemplo, dominios que imitan el pago de predial o de tenencia de un estado) y los subdominios nuevos de gobiernos estatales, normalizado por población.

**Salida pública:** solo agregados (conteos, tendencias, campañas por marca y por estado), en un JSON estático regenerado periódicamente que consume un sitio en Next.js. Nunca listas de dominios activos, RFC ni nombres de proveedores. Nunca se visitan los sitios detectados; solo se usan los metadatos de los certificados.

## Requisitos duros de la materia

- Stream real con al menos 10 atributos por evento y un promedio de al menos 1 evento por segundo.
- Base NoSQL de ingesta con replicación y sharding, optimizada para escritura, que sea la "verdad operativa", con consultas puntuales de baja latencia.
- Un motor de análisis (Spark, OpenSearch o Neo4j).
- Control de accesos y justificación con el teorema CAP.
- Pruebas de carga que demuestren que no se pierden mensajes y que el sistema se recupera solo ante fallos.
- Jobs de limpieza (duplicados, tipos) y cruce con datasets estáticos.
- Al menos 5 consultas analíticas complejas y la trazabilidad de un dato desde el evento crudo hasta el indicador publicado.

## Arquitectura propuesta

**Fuente (medida el 15 de noviembre de 2026)**
- Dos logs de CT: Sectigo Elephant2027h1, que usa la API RFC 6962 `get-entries` (bloques de 256), y Google ParcelYard2027h1, que es un log "tiled" (static-ct-api, tiles inmutables de 256 entradas).
- Cada uno crece entre 170 y 250 entradas por segundo, así que en total entran unos 420 eventos por segundo.
- Los dos se leen por índice, de modo que cualquier entrada se puede volver a pedir.
- No se usa CertStream (WebSocket), porque no permite reprocesar.

**Consumidor (Python 3.12)**
- Un worker por log, con un adaptador para cada API.
- Guarda `next_index` por log en Cassandra solo después de escribir el bloque completo. Es entrega al menos una vez, con escrituras idempotentes (upsert con clave determinista).
- Parsea con `cryptography`, a unos 40 µs por certificado.
- Extrae 15 atributos: log, índice, timestamp, tipo cert o precert, `tbs_sha256` para quitar duplicados, serial, emisor, vigencia, CN, SANs, tipo de llave y `parse_error`, entre otros.
- Calcula el score de suplantación dentro del consumidor. El dominio se trata como texto: tokens, punycode y homoglifos, distancia de edición contra los dominios oficiales y palabras de engaño, todo combinado en reglas con pesos y un umbral.

**Ingesta: Cassandra 5.0.9 con 3 nodos (RF 3, LOCAL_QUORUM)**
- Tablas:
  - `entries`, con clave `(log, bucket)` + `idx` y TTL de 24 h.
  - `certificates`, con clave `tbs_sha256` y TTL de 24 h.
  - `por_dominio`, con TTL de 24 h.
  - `senales`, sin TTL, con todos los SANs.
  - `gob_mx`, sin TTL.
  - `agregados_hora`, con conteos por hora escritos por un job idempotente, sin TTL.
  - `checkpoints`.
- Compactación TWCS con ventanas de 1 h para los datos con TTL.
- Roles: `ingestor` (escritura), `analista` (solo lectura) y administrador.
- Volumen estimado: unos 36 millones de filas al día en `entries`, unos 45 GB con las 3 copias antes de comprimir.

**Análisis: Neo4j 5.26 Community + Graph Data Science**
- Carga solo las señales, los certificados `gob.mx`, los contratos y la lista 69-B: miles de nodos, no el stream completo.
- Modelo: Dominio–Certificado–CA, Dominio–IMITA–Marca, Dependencia–OPERA–Dominio, Proveedor–GANÓ–Contrato–DE–Dependencia y Proveedor–EN_69B.
- Las campañas se detectan con WCC (y opcionalmente Louvain).
- Community no tiene roles. El control de accesos es a nivel servidor: se carga en modo escritura y luego se reinicia en solo lectura.

**Datos estáticos**
- Lista 69-B del SAT: unos 15,000 RFC en CSV.
- Contratos de CompraNet 2023–2025 (CSV de 73 columnas) y de ComprasMX 2026 (descarga manual).
- Una lista curada de unas 20 marcas con sus dominios oficiales.
- Feeds de phishing (OpenPhish, PhishTank y Phishing.Database) solo para validar el detector.

**Infraestructura**
- Una sola VM gratuita de Oracle Cloud (ARM Ampere, **2 OCPU, 12 GB de RAM y 200 GB de disco**) con Docker Compose.
- Los 3 nodos de Cassandra tienen 1 GB de heap cada uno (1.8 GB de límite por contenedor). Neo4j tiene 2 GB de heap y 512 MB de pagecache.
- Hay un perfil de desarrollo con 1 nodo para una laptop de 8 GB.
- Sin Kafka, sin Kubernetes y sin Spark.

**Pruebas**
- Carga máxima: arrancar desde un índice atrasado y medir cuánto tarda en alcanzar al log.
- Matar el consumidor a la mitad de un bloque y verificar que no quedan huecos de índice.
- Detener un nodo de Cassandra durante la ingesta (hints + repair).
- Cortar la red hacia el log (reintentos con espera exponencial).

**Prioridades:** simplicidad > robustez > mantenibilidad > funciones nuevas.

## Lo que quiero de ti

1. **Riesgos de la arquitectura,** ordenados por probabilidad × impacto. En particular:
   - ¿Caben 3 nodos de Cassandra + Neo4j + el consumidor en 12 GB y 2 OCPU con unos 420 escrituras por segundo (más las copias)?
   - ¿Qué se rompe primero?
2. **Modelo de datos en Cassandra:** ¿las claves de partición y el bucketing son correctos para las consultas planteadas? ¿Hay particiones calientes o tombstones problemáticos por el TTL?
3. **Garantía de no pérdida:** ¿el esquema checkpoint + idempotencia tiene algún hueco? Por ejemplo, el orden de las escrituras, los reintentos parciales o qué pasa si el log reordena o se cae.
4. **Neo4j:** ¿es buena elección como motor de análisis para estas preguntas, frente a Spark u OpenSearch con estos recursos? ¿Es defendible el control de accesos a nivel servidor?
5. **Detector de suplantación:** qué señales o técnicas faltan, cómo calibrar el umbral con pocos positivos y qué tasa de falsos positivos esperar.
6. **Mapa por estado:** ¿cómo atribuirías una señal a un estado de forma defendible solo con el nombre de dominio y los datos públicos?
7. **Qué quitarías** para terminar a tiempo sin perder calificación, y qué agregarías que dé mucho valor con poco costo.
8. **Las 5 consultas analíticas:** propón las que mejor demostrarían el valor del sistema, cada una con su pregunta de negocio.

Responde con secciones numeradas igual que estas preguntas. Sé concreto y cuantitativo cuando puedas, y di explícitamente cuándo estás adivinando.
