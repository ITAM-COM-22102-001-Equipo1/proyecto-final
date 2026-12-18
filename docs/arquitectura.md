# Arquitectura (etapa 2)

Estado al 18 de diciembre de 2026, después de la corrida final. Cada medición lleva su propia fecha.

Detalle de la [etapa 2 del README](../README.md#etapa-2-arquitectura). Responde a la rúbrica de la etapa 2: base NoSQL de ingesta configurada para alta disponibilidad mediante replicación y sharding, optimizada para escritura rápida; motor OLAP; control de accesos; justificación con el teorema CAP; diagramas y scripts en el repo.

## Resumen

- **Existe hoy y corre en producción.** Cuatro consumidores leen cuatro logs de Certificate Transparency (CT), revisan los nombres con el detector y escriben en Cassandra 5.0.9, con 3 nodos y factor de replicación (RF) 3. La ingesta real corre desde el 21-nov-2026 con dos logs y desde el 9-dic con cuatro ([plan, Tarea 7](superpowers/plans/2026-11-15-plan-1-infra-ingesta-avance.md)).
- **Sin huecos en `entradas`.** El 10-dic a las 06:15 UTC el verificador llevaba 10,691 buckets (700,546,816 índices) con 0 faltantes ([cobertura](../pruebas/resultados/2026-12-10-0615Z-limpieza-stream.md)). En la ventana del análisis, del 10 al 18-dic a las 00:00 UTC, fueron 4,459 buckets (292,225,024 índices), también con 0 faltantes ([consultas](../pruebas/resultados/2026-12-18-consultas.md)). Dos buckets de 2027h2 quedan fuera (sección 9).
- **Probado en producción.** Roles, sharding, caída de un nodo, muerte del consumidor a mitad de un bloque, capacidad con Neo4j prendido y con el detector, latencia de las consultas puntuales y la partición más caliente (sección 10).
- **Neo4j Community con GDS tiene el grafo final.** Se prende bajo demanda (perfil `analisis` de Compose). La carga final, del 18-dic, dejó 27,609 nodos ([reporte](../pruebas/resultados/2026-12-18-0531Z-carga-neo4j.md)), y las 37 pruebas de Neo4j pasaron en solo lectura ([salida](../pruebas/resultados/2026-12-18-0531Z-pruebas-neo4j.txt)).
- **Corrida final hecha.** Las 5 consultas y el export corrieron el 18-dic a las 05:34 UTC y dejaron [`publico/agregados.json`](../publico/agregados.json) con su [sha256](../publico/agregados.json.sha256). Un certificado de `gob.mx` se siguió del log al JSON en 6 de 6 pasos ([trazabilidad](../pruebas/resultados/2026-12-18-trazabilidad.md)). El tablero vive en otro repositorio.
- **Límite principal.** Los 3 nodos corren en una sola VM: se demuestra el mecanismo de replicación, no tolerancia a fallas de hardware (sección 9).

## 1. Flujo de datos

```mermaid
flowchart TB
  L[Logs de CT<br>4 logs públicos]
  C[Consumidores<br>uno por log, con detector]
  K[(Cassandra 5.0.9<br>3 nodos, RF 3)]
  V[Verificador<br>de cobertura]
  N[(Neo4j Community + GDS<br>bajo demanda)]
  S[Datasets estáticos<br>contratos, 69-B y Censo 2020]
  J[Jobs por lote<br>limpieza, cruce y carga]
  E[Las 5 consultas<br>y el export]
  A[agregados.json]
  T[Tablero público<br>fuera de este repo]

  L --> C
  C --> K
  K --> V
  V --> K
  K --> J
  S --> J
  J --> N
  J --> E
  N --> E
  K --> E
  E --> A
  A --> T
```

- Los consumidores leen por índice, en bloques de hasta 256 entradas, y producen eventos de 17 atributos ([`consumidor.py`](../ingesta/consumidor.py), [`modelo.py`](../ingesta/modelo.py)). Leer por índice permite volver a pedir una entrada perdida; en Elephant, en la práctica, solo hasta ~5 días atrás ([spec, sección 5.2](superpowers/specs/2026-11-15-huella-digital-design.md#52-ingesta-cassandra-509-ap)).
- El detector corre dentro del consumidor ([`detector.py`](../deteccion/detector.py)). Los nombres que se parecen a una marca van a `senales`.
- Neo4j recibe solo señales, `gob_mx`, contratos y la lista 69-B: miles de nodos, nunca el stream completo ([spec, sección 5.2](superpowers/specs/2026-11-15-huella-digital-design.md#52-ingesta-cassandra-509-ap)). Por eso puede prenderse solo para cargar y analizar.
- El tablero lee solo `agregados.json` y nunca se conecta a las bases ([README, sección 5.7](../README.md#57-publicación-en-datos-méxico)).

## 2. Despliegue

Todo corre con Docker Compose ([`infra/compose.yml`](../infra/compose.yml)) en una VM de Azure for Students ([`infra/azure.md`](../infra/azure.md)).

```mermaid
flowchart LR
  CT[Logs de CT<br>HTTPS de salida]
  EQ[Equipo<br>túnel SSH, puerto 22]
  subgraph VM[VM de Azure Standard_B4ps_v2 con 4 vCPU ARM64 y 16 GB]
    W[4 consumidores<br>384m cada uno]
    VE[Verificador<br>256m]
    subgraph CAS[Cassandra 5.0.9 con RF 3 y 2304m por nodo]
      C1[(cassandra-1<br>9042 solo local)]
      C2[(cassandra-2)]
      C3[(cassandra-3)]
    end
    N4[(neo4j, 2.5g<br>perfil analisis<br>7474 y 7687 locales<br>bajo demanda)]
  end
  CT --> W
  W --> CAS
  VE --> CAS
  EQ --> C1
  EQ --> N4
  CAS -.-> N4
```

La flecha punteada es la carga del grafo: un programa en la VM lee Cassandra y escribe en Neo4j, solo cuando se analiza. La cifra de cada caja es su `mem_limit`.

- **Imágenes.** `cassandra:5.0.9` con ajustes ([`infra/cassandra/Dockerfile`](../infra/cassandra/Dockerfile)), `python:3.12-slim` para los consumidores y el verificador ([`infra/consumidor/Dockerfile`](../infra/consumidor/Dockerfile)) y `neo4j:5.26.33-community` con GDS 2.13.15 fijado por checksum ([`infra/neo4j/Dockerfile`](../infra/neo4j/Dockerfile)).
- **Volúmenes.** Uno por nodo (`cassandra-1-datos`, `cassandra-2-datos` y `cassandra-3-datos`) y `neo4j-datos` para Neo4j.
- **Memoria.** Los límites suman 11 GiB de los 16 GB (3 × `2304m` + 4 × `384m` + `256m` + `2.5g`). Cada nodo de Cassandra usa heap de `1024M`, el único perfil medido con margen: con 1200M y 2 GB un nodo murió por OOM ([spec, sección 5.2](superpowers/specs/2026-11-15-huella-digital-design.md#52-ingesta-cassandra-509-ap)). Neo4j usa heap de `1g` y pagecache de `512m`. No hay swap: un OOM se ve y no se esconde.
- **Puertos.** Las bases solo se publican en la interfaz local de la VM. Se entra por túnel SSH, y a internet solo se abre el puerto 22, desde una sola IP ([`infra/azure.md`](../infra/azure.md)).
- **Arranque.** Los nodos arrancan uno tras otro, porque dos que se unen a la vez chocan al repartir tokens. Todos los servicios se reinician solos (`restart: unless-stopped`), menos Neo4j, que se prende a mano.
- **Desarrollo.** En la Mac corre [`infra/compose.dev.yml`](../infra/compose.dev.yml), con 1 nodo, y `init_db.py` se aplica con RF 1 y TTL de 2 h.

## 3. Modelo de tablas

Keyspace `ct`, con `NetworkTopologyStrategy` y RF 3 en `dc1`. Las cinco primeras tablas están en [`infra/cql/001_ingesta.cql`](../infra/cql/001_ingesta.cql), y `senales` y `llaves_senal`, en [`infra/cql/002_senales.cql`](../infra/cql/002_senales.cql). Las aplica [`infra/init_db.py`](../infra/init_db.py), que también crea `migraciones`.

| Tabla | Clave de partición | Clustering | TTL | Compactación | Consulta a la que sirve |
|---|---|---|---|---|---|
| `entradas` | `(log_id, bucket)`, con `bucket = idx // 65536` | `idx ASC` | 24 h | TWCS, ventana de 1 h | Una entrada por `(log, idx)` y el rango de índices de un bucket, para detectar huecos |
| `por_dominio` | `dominio_registrado` | `not_before DESC`, `tbs_sha256` | 24 h | TWCS, ventana de 1 h | Certificados recientes de un dominio, por ejemplo `portal-pagos.example` |
| `gob_mx` | `dominio_registrado` | `fqdn`, `tbs_sha256` | sin TTL | UCS | Certificados bajo `*.gob.mx` de un dominio registrado |
| `conteos_bucket` | `log_id` | `bucket` | sin TTL | UCS | Cobertura por bucket: esperados, presentes y faltantes |
| `checkpoints` | `log_id` | ninguno | sin TTL | por defecto | Hasta dónde va cada consumidor (`next_index`) |
| `migraciones` | `nombre` | ninguno | sin TTL | por defecto | Qué archivos CQL ya se aplicaron |
| `senales` | `marca` | `detectado_en DESC`, `dominio` | sin TTL | UCS | Señales y menciones de una marca, por fecha |
| `llaves_senal` | `spki_sha256` | `dominio`, `tbs_sha256` | sin TTL | UCS | Si una llave pública ya apareció en otra señal |

Por qué está hecha para escribir:

- **El motor.** Cassandra escribe en un commit log secuencial y en una memtable, y después vuelca SSTables inmutables que compacta en segundo plano (árbol LSM): un `INSERT` no lee antes de escribir. Hay dos excepciones: el `IF NOT EXISTS` que crea cada checkpoint, una vez por log, y el detector, que consulta `senales`, `llaves_senal` y `por_dominio` antes de guardar un nombre parecido a una marca. En `por_dominio` busca si ese dominio ya tenía un certificado anterior.
- **Una tabla por consulta.** No hay índices secundarios ni vistas materializadas.
- **Un bloque, una partición.** Los bloques son de 256 y los buckets de 65,536, múltiplo de 256. Cada bloque entra a `entradas` como un lote `UNLOGGED` de una sola partición: una mutación, sin batchlog ([`store.py`](../ingesta/store.py)).
- **Sin lápidas al escribir.** Toda escritura es un upsert, los valores vacíos van como `UNSET` y las colecciones son `frozen`: escribir no deja lápidas por nulos, colecciones ni borrados. Las únicas lápidas son las de las filas que caducan por TTL en `entradas` y `por_dominio`. TWCS guarda cada hora en sus propios SSTables y borra el archivo completo cuando todo su contenido caducó y pasó `gc_grace_seconds` (retención efectiva de ~28 h; [spec, sección 5.2](superpowers/specs/2026-11-15-huella-digital-design.md#52-ingesta-cassandra-509-ap)). Por eso la regla es leer `por_dominio` con rango y `LIMIT`.
- **Lo crudo caduca solo.** Solo `entradas` y `por_dominio` tienen TTL. Como no hay borrados explícitos, su `gc_grace_seconds` baja a 3 h.
- **Carga real absorbida.** Los dos logs 2027h1 entregan de 472.5 a 496.1 eventos por segundo ([README, sección 1.12](../README.md#112-caudal-medido)): es lo que crecen, no el techo de Cassandra, que no se midió. En la hora medida el 21-nov, sin detector, los consumidores estuvieron poniéndose al día con su log el 21.5 % y el 19.8 % del tiempo ([resumen](../pruebas/resultados/2026-11-21-2146Z-capacidad-resumen.md)). El 9-dic, ya con el detector, fueron el 25.3 % y el 31 % ([resumen](../pruebas/resultados/2026-12-09-1643Z-capacidad-detector.md)). El resto del tiempo esperan entradas nuevas. La compuerta no se ha corrido con cuatro consumidores.

**Partición caliente.** En `por_dominio`, el fragmento más grande de una partición midió como mucho 7.0 MB por ventana de 1 h. El umbral de ~100 MB se compara con ese fragmento, que es lo que Cassandra procesa de una vez, y no con el día completo (como mucho ~168 MB, en 24 ventanas). La primera página del dominio más caliente se lee en 6.9 ms de mediana, y su partición completa (344,576 filas) en 5.7 s ([medición](../pruebas/resultados/2026-11-22-1816Z-particion-por-dominio.md)). Su nombre no se publica.

## 4. Camino de una escritura

```mermaid
sequenceDiagram
  participant L as Log de CT
  participant W as Consumidor
  participant K as Cassandra, 3 réplicas
  W->>K: Al arrancar lee su checkpoint, next_index
  W->>L: Pide el bloque que sigue, hasta 256 entradas
  L-->>W: Entradas con su índice
  W->>W: Revisa los nombres con el detector
  W->>K: En paralelo, lote UNLOGGED en entradas<br>e inserciones en las demás tablas
  K-->>W: Confirmación de 2 de 3 réplicas en cada escritura
  W->>K: Guarda el checkpoint, next_index avanza
  Note over W,K: Si muere antes de guardar el checkpoint, al reiniciar repite el bloque
```

El código está en [`consumidor.py`](../ingesta/consumidor.py) (`run_once`) y [`store.py`](../ingesta/store.py) (`write_block`).

- **Al menos una vez, con escrituras idempotentes.** No es "exactamente una vez". El checkpoint avanza solo después de que Cassandra confirmó todas las escrituras del bloque. Si el proceso muere antes, al reiniciar repite el bloque. No duplica: cada fila tiene clave determinista y la escritura es un upsert.
- **Nunca salta un índice.** Solo acepta entradas contiguas a `next_index`, y sin checkpoint no arranca.
- **Errores.** Los transitorios (red, HTTP 429 o 5xx, timeouts, `Unavailable`) se reintentan con espera exponencial. Uno determinista se registra y el bloque no se salta. Un certificado ilegible se guarda con `parse_error = true`.
- **Comprobación aparte.** El verificador cuenta cada bucket completo de `entradas` y escribe valores absolutos en `conteos_bucket` ([`verificador.py`](../ingesta/verificador.py)).
- **Evidencia.** En producción se mató al consumidor con SIGKILL a mitad de un bloque. Docker lo reinició solo y hubo 0 huecos en 37,489 y 52,224 entradas ([elephant](../pruebas/resultados/2026-11-22-1732Z-caos-elephant2027h1.md), [parcelyard](../pruebas/resultados/2026-11-22-1736Z-caos-parcelyard2027h1.md)).

## 5. Replicación y sharding

- **Cómo reparte Cassandra.** Calcula el token (Murmur3) de la clave de partición. Cada nodo tiene 16 tokens del anillo, y cada partición vive en los RF nodos que le tocan. El driver es *token-aware*: manda cada escritura a una réplica ([`conexion.py`](../ingesta/conexion.py)).
- **Por qué hizo falta una demo.** Con RF 3 en 3 nodos, cada nodo guarda todo: `nodetool status` marca 100 % y el reparto no se ve.
- **Qué mostró.** Un keyspace `demo` con RF 2 y 10,000 dominios reales de `ct.por_dominio`. Según el anillo, cada uno vive en exactamente 2 nodos; en disco, `tablestats` estima 19,945 particiones entre los 3 nodos (≈ 2 × 10,000; su estimador falla ~1-2 %). Los nodos guardan 64.7, 59.3 y 76.0 % del anillo, en 48 rangos de tokens. `nodetool status` da lo mismo, y `getendpoints` coincide con la predicción en 3 dominios de ejemplo reservados ([resultado](../pruebas/resultados/2026-11-22-0049Z-sharding.md), [`demo_sharding.py`](../infra/demo_sharding.py)).

## 6. Control de accesos

**Cassandra.** La imagen activa `PasswordAuthenticator` y `CassandraAuthorizer` ([Dockerfile](../infra/cassandra/Dockerfile)). Los roles los crea [`init_db.py`](../infra/init_db.py).

| Rol | Permisos | Quién lo usa |
|---|---|---|
| `ingestor` | `MODIFY` y `SELECT` sobre el keyspace `ct` | Los consumidores y el verificador |
| `analista` | `SELECT` sobre `ct` | Lecturas y mediciones |
| `ct_admin` | `ALL PERMISSIONS` sobre `ct`, sin ser superusuario | Nadie todavía: queda para administrar el keyspace sin usar el superusuario |
| `admin_huella` | Superusuario | `init_db.py` y la demo de sharding |
| `cassandra` (el de fábrica) | Desactivado: sin login y sin superusuario | Nadie |

`MODIFY` incluye `DELETE` y `TRUNCATE`: `ingestor` podría borrar filas de `ct`, aunque el código de ingesta nunca lo hace. No tiene permisos sobre el esquema, los roles ni otros keyspaces.

Cada contenedor recibe solo su secreto, y las contraseñas viven en el `.env` de cada máquina ([`generar_env.sh`](../infra/generar_env.sh)). En producción pasan los 7 tests de roles ([resultado](../pruebas/resultados/2026-11-22-0406Z-roles.txt), [`test_roles.py`](../pruebas/integracion/test_roles.py)).

**Neo4j.** Community no tiene roles: `SHOW ROLES` responde "Unsupported administration command". El control es del servidor ([`infra/compose.yml`](../infra/compose.yml)): contraseña obligatoria (`NEO4J_AUTH`), un solo usuario (`neo4j`), puertos solo locales y la base en solo lectura (`server.databases.read_only`), que solo se abre al recrear el contenedor para cargar.

En solo lectura fallan `CREATE`, `MERGE`, `SET`, `DELETE`, `CREATE INDEX` y `gds.wcc.write`. GDS sí corre en modos `stream` y `mutate`, que trabajan en memoria. Lo prueban 11 tests contra el Neo4j de producción ([resultado](../pruebas/resultados/2026-11-22-0018Z-neo4j-acceso.txt), [`test_neo4j_acceso.py`](../pruebas/integracion_neo4j/test_neo4j_acceso.py)).

## 7. Teorema CAP

Texto base, del [spec, sección 5.2](superpowers/specs/2026-11-15-huella-digital-design.md#52-ingesta-cassandra-509-ap):

> Cassandra replica cada partición en RF nodos según el anillo de tokens y prioriza disponibilidad y tolerancia a particiones (AP). El nivel de consistencia se elige por operación. Con ONE, una escritura procede mientras quede una réplica viva. Con R + W > RF (QUORUM/QUORUM y RF = 3), una lectura ve lo último escrito. La convergencia se apoya en hinted handoff, read repair y anti-entropy repair.

**Prioridad.** Tolerancia a particiones siempre. Cassandra es AP con consistencia ajustable, y aquí se ajustó con quórum: con 1 de 3 nodos caído el sistema sigue disponible y consistente; con 2, se prefiere consistencia a disponibilidad.

**Lo que elegimos.** RF 3, con lecturas y escrituras en `LOCAL_QUORUM`, fijado en un `ExecutionProfile` ([`conexion.py`](../ingesta/conexion.py)). Son 2 de 3 réplicas: R + W = 4 > 3. El consumidor lee su checkpoint al reiniciar y el verificador cuenta lo confirmado: los dos necesitan ver lo último escrito.

**Lo que se cede.** Con 2 nodos caídos no hay quórum: Cassandra responde `Unavailable` y la ingesta se detiene. No se pierden entradas: el consumidor reintenta y retoma desde su checkpoint. Este caso no se probó: es lo previsto en la [revisión del 16-nov](investigacion/2026-11-16-revision-pre-ejecucion.md), cambio [30].

**Evidencia medida** ([caída de un nodo](../pruebas/resultados/2026-11-22-0335Z-caida-nodo.md), [`caida_nodo.py`](../pruebas/recuperacion/caida_nodo.py)):

| Mecanismo | Qué se midió |
|---|---|
| Disponibilidad con 2 de 3 réplicas | `cassandra-2` muerto con SIGKILL durante 10.3 min: los consumidores confirmaron 292,617 entradas, sin errores ni reintentos |
| Detección de la falla | Los otros dos nodos lo marcaron DOWN a los 18.7 y 19.3 s |
| Hinted handoff | Los otros dos guardaron 115.2 y 36.5 MiB de hints y los entregaron unos 4 min después de que el nodo volvió |
| Convergencia | Solo sobre `entradas` (5 buckets por log): `repair --preview` dio 10 de 10 particiones iguales en las 3 réplicas, la lectura en `ALL` 655,360 de 655,360 índices y el verificador 0 faltantes. `por_dominio` y `gob_mx` no se compararon |

**Neo4j.** En una sola instancia es CP en la práctica: sus transacciones son ACID y, si el servidor cae, no está disponible ([spec, sección 5.4](superpowers/specs/2026-11-15-huella-digital-design.md#54-procesamiento-y-grafo-neo4j-community--gds-etapa-4), que enlaza las fuentes). La ingesta no depende de él.

## 8. Motor OLAP y procesamiento distribuido

- **El motor OLAP es Neo4j.** La rúbrica pone entre sus ejemplos de motor OLAP "Neo4j para análisis de relaciones" (junto a Spark y OpenSearch), y el análisis principal es justo eso: componentes conexos (WCC) sobre dominios que comparten certificado o llave pública ([spec, sección 5.4](superpowers/specs/2026-11-15-huella-digital-design.md#54-procesamiento-y-grafo-neo4j-community--gds-etapa-4)).
- **Lo distribuido es Cassandra.** Cada escritura se enruta por token y se replica en los 3 nodos, y la ingesta sigue con un nodo caído. En `ct`, con RF 3 en 3 nodos, eso son 3 copias completas y no un reparto: el reparto entre nodos solo se ve en la demo con RF 2 (sección 5). Ahí está el volumen: entre 38 y 43 millones de filas al día en `entradas` (38 es la estimación del [spec, sección 5.2](superpowers/specs/2026-11-15-huella-digital-design.md#52-ingesta-cassandra-509-ap); el caudal medido da de 40.8 a 42.9).
- **Neo4j es una sola instancia.** GDS en Community limita `concurrency` a 4 ([revisión del 16-nov](investigacion/2026-11-16-revision-pre-ejecucion.md)), y la VM tiene 4 vCPU. El grafo de la [carga final del 18-dic](../pruebas/resultados/2026-12-18-0531Z-carga-neo4j.md) tiene 27,609 nodos. En la compuerta, WCC sobre un grafo sintético de 50,000 nodos y 100,000 relaciones (200,000 en la proyección no dirigida de GDS, que cuenta cada una en los dos sentidos) tardó de 30 a 109 ms de cómputo ([minuto 20](../pruebas/resultados/2026-11-21-2146Z-capacidad-neo4j-min20.txt), [minuto 40](../pruebas/resultados/2026-11-21-2146Z-capacidad-neo4j-min40.txt)).
- **Por qué no Spark.** Quedó fuera del alcance a propósito: no se agregan piezas "por si acaso" ([spec, sección 2](superpowers/specs/2026-11-15-huella-digital-design.md#2-metas-no-metas-y-anti-metas)). Un grafo de ese tamaño no necesita cómputo distribuido.
- **Cargas simultáneas.** La prueba mixta (ingesta y análisis reales a la vez, durante 60 min) no se hizo: es el pospuesto C06 de la [revisión](investigacion/2026-11-16-revision-pre-ejecucion.md). Lo más cercano ya medido es la compuerta de capacidad: 60 minutos de ingesta real con Neo4j prendido y dos corridas de WCC, sin OOM ni reinicios, con p95 de CPU de la VM de 37 % y al menos 9,116 MB de memoria disponible ([resumen](../pruebas/resultados/2026-11-21-2146Z-capacidad-resumen.md)). No la sustituye: el grafo era sintético y las corridas, cortas. En la corrida final del 18-dic, la carga del grafo real, sus pruebas y las cinco consultas corrieron junto a la ingesta durante unos tres minutos, con 0 reinicios y al menos 7,814 MB libres ([resultado](../pruebas/resultados/2026-12-18-0531Z-cargas-simultaneas.md)). Tampoco es la hora completa.
- **En qué motor corre cada consulta.** Las consultas 1 y 4 corren en Neo4j. La 5 cuenta ahí los contratos de TI, y los demás los cuenta el programa desde el archivo limpio. La 2 corre en Cassandra, que está partida por marca y ordenada por fecha. La 3 usa los dos: Neo4j cuenta los certificados con señal de cada CA y Cassandra da el denominador aproximado ([README, sección 5.2](../README.md#52-las-cinco-consultas)).

## 9. Honestidad técnica

- **Tres nodos, un solo servidor.** Comparten host, disco y red. La replicación demuestra el mecanismo y protege de la caída de un proceso. No protege de la caída de la VM ni de su disco: ahí se cae todo. Las latencias medidas tampoco representan un clúster de 3 máquinas. La configuración (RF 3 y `LOCAL_QUORUM`) da alta disponibilidad ante la caída de un nodo (sección 7), no ante la caída del servidor físico, que quedó fuera del alcance ([spec, sección 2](superpowers/specs/2026-11-15-huella-digital-design.md#2-metas-no-metas-y-anti-metas)).
- **El sharding solo se ve en la demo.** En `ct` cada nodo guarda el 100 %; el reparto se mostró en `demo`, con RF 2 y 10,000 filas.
- **Lo que no se probó.** Una partición de red (la prueba mató un proceso), la caída de 2 nodos y agregar o quitar nodos. Tampoco la carga máxima de escritura: el programa está escrito, pero no se ha corrido ([plan](investigacion/2026-12-15-plan-carga-maxima.md)). Lo medido es indirecto: con el caudal real de dos logs, los consumidores pasan menos de la tercera parte del tiempo poniéndose al día.
- **La latencia se midió con lecturas una tras otra.** El 10-dic, el p99 de las tres consultas puntuales fue de 13.07 a 41.83 ms ([resultado](../pruebas/resultados/2026-12-10-0524Z-latencia-puntual.md)). No se midieron lecturas simultáneas.
- **VM con CPU limitada.** Garantiza ~40 % de CPU; si la ingesta lo rebasa de forma sostenida, la VM se frena. En la compuerta del 21-nov, la mediana fue de 15 % y el p95 de 37 %; en la del 9-dic, con el detector, de 21 % y 48 %. La suscripción ya está en pago por uso, así que acabarse el crédito de Azure for Students no apaga la VM ([`infra/azure.md`](../infra/azure.md#1-cuenta-y-suscripción)).
- **Evidencia con fecha de corte.** Los "0 faltantes" valen para los buckets contados hasta el 18-dic a las 05:34 UTC. Si un bucket caduca completo antes de verificarse, el verificador solo avisa.
- **Dos buckets quedan fuera del análisis.** El primer bucket de cada log 2027h2 tardó más de 24 horas en llenarse: parte de sus filas caducó antes del conteo y salía como faltante aunque sí se leyó. El inicio real de cada uno está en [`inicios_buckets.yaml`](../analisis/inicios_buckets.yaml), y los registros de los consumidores muestran que se leyeron completos ([conteo](../pruebas/resultados/2026-12-18-buckets-2027h2.md)).
- **El verificador solo cubre `entradas`.** `por_dominio` y `gob_mx` no tienen verificación propia: dependen de que el bloque completo se confirme antes de mover el checkpoint. Y si falla el cálculo del dominio registrado de un certificado, sus filas de `por_dominio` se omiten sin aviso ([`store.py`](../ingesta/store.py)).
- **Un criterio de la compuerta cambió el día de la corrida.** Elephant publica a saltos y no pasaba el criterio original del lag. El resumen conserva los dos resultados.
- **La partición caliente se midió con ~20.5 h de datos.** El tamaño de un día es una estimación.
- **Reparaciones.** Todavía no corre ningún repair periódico. Las tablas con TTL no entrarán al diario, porque caducan igual en las 3 réplicas ([spec, sección 5.2](superpowers/specs/2026-11-15-huella-digital-design.md#52-ingesta-cassandra-509-ap)). Excepción: si un nodo pasa más de 3 h caído (`max_hint_window`), los otros dejan de guardarle hints y la guía pide `nodetool repair -full ct` ([`infra/azure.md`](../infra/azure.md)). Ese caso no se probó: la caída medida duró 10.3 min. El repair diario de las tablas sin TTL no se hizo: quedó fuera del [Plan 3](superpowers/plans/2026-12-09-plan-3-analisis.md#fuera-de-este-plan).
- **Neo4j Community no separa permisos.** Cualquier usuario autenticado puede administrar usuarios ([README, limitaciones](../README.md#limitaciones-conocidas)).
- **El stream.** Sus limitaciones están en el [README](../README.md#limitaciones-conocidas).

## 10. Evidencia y scripts

| Tarea del plan | Qué se probó | Resultado | Script |
|---|---|---|---|
| 6 y 7 | Cobertura sin huecos en producción | [10-dic](../pruebas/resultados/2026-12-10-0615Z-limpieza-stream.md), [22-nov](../pruebas/resultados/2026-11-22-0406Z-conteos-bucket.csv) | [`verificador.py`](../ingesta/verificador.py) |
| 6 y 7 | Caos: SIGKILL al consumidor | Producción: [elephant](../pruebas/resultados/2026-11-22-1732Z-caos-elephant2027h1.md), [parcelyard](../pruebas/resultados/2026-11-22-1736Z-caos-parcelyard2027h1.md). Desarrollo: [elephant](../pruebas/resultados/2026-11-16-caos-elephant2027h1.md), [parcelyard](../pruebas/resultados/2026-11-16-caos-parcelyard2027h1.md) | [`caos_consumidor.sh`](../pruebas/recuperacion/caos_consumidor.sh) |
| 7 | Roles de Cassandra | [7 tests](../pruebas/resultados/2026-11-22-0406Z-roles.txt) | [`test_roles.py`](../pruebas/integracion/test_roles.py) |
| 7 | Sharding con RF 2 | [resumen](../pruebas/resultados/2026-11-22-0049Z-sharding.md), [salidas de nodetool](../pruebas/resultados/2026-11-22-0049Z-sharding-nodetool.txt) | [`demo_sharding.py`](../infra/demo_sharding.py) |
| 7 | Compuerta de capacidad | [21-nov, con Neo4j](../pruebas/resultados/2026-11-21-2146Z-capacidad-resumen.md), [9-dic, con el detector](../pruebas/resultados/2026-12-09-1643Z-capacidad-detector.md) | [`muestrear_capacidad.sh`](../pruebas/carga/muestrear_capacidad.sh), [`resumir_capacidad.py`](../pruebas/carga/resumir_capacidad.py), [`carga_wcc.cypher`](../infra/neo4j/carga_wcc.cypher) |
| 7 | Caída de un nodo | [reporte](../pruebas/resultados/2026-11-22-0335Z-caida-nodo.md), [muestras](../pruebas/resultados/2026-11-22-0335Z-caida-nodo-muestras.csv) | [`caida_nodo.py`](../pruebas/recuperacion/caida_nodo.py) |
| 4 y 7 | Partición caliente de `por_dominio` | [producción](../pruebas/resultados/2026-11-22-1816Z-particion-por-dominio.md), [desarrollo](../pruebas/resultados/2026-11-18-particion-por-dominio.md) | Comandos de `nodetool`, descritos en el resultado |
| 7b | Neo4j: esquema, GDS y accesos | [esquema](../pruebas/resultados/2026-11-21-2356Z-neo4j-esquema.txt), [11 tests](../pruebas/resultados/2026-11-22-0018Z-neo4j-acceso.txt) | [`esquema.cypher`](../infra/neo4j/esquema.cypher), [`test_neo4j_acceso.py`](../pruebas/integracion_neo4j/test_neo4j_acceso.py) |
| 8 | Caudal del stream | [tarde](../pruebas/resultados/2026-11-17-2223Z-tasa-resumen.md), [madrugada](../pruebas/resultados/2026-11-18-0900Z-tasa-resumen.md) | [`medir_tasa.py`](../pruebas/carga/medir_tasa.py) |
| Plan 2 | Salud y señales de 24 h con cuatro consumidores | [revisión](../pruebas/resultados/2026-12-10-senales-24h.md) | [`tasa_base.py`](../deteccion/tasa_base.py) |
| Plan 3 | Latencia de las consultas puntuales | [percentiles](../pruebas/resultados/2026-12-10-0524Z-latencia-puntual.md) | [`latencia_puntual.py`](../pruebas/carga/latencia_puntual.py) |
| Plan 3 | Carga del grafo real | [reporte](../pruebas/resultados/2026-12-13-2140Z-carga-neo4j.md) | [`cargar_neo4j.py`](../procesamiento/cargar_neo4j.py) |

Las tareas con número están en el [Plan 1](superpowers/plans/2026-11-15-plan-1-infra-ingesta-avance.md). Cómo repetir en la VM los roles, Neo4j, la compuerta, el sharding y la caída de un nodo: [`infra/azure.md`](../infra/azure.md). El caos se repite con `pruebas/recuperacion/caos_consumidor.sh <log_id>` (antes, un ensayo con `CAOS_ENSAYO=1`); la partición caliente y la cobertura, con los comandos descritos en su resultado; y el caudal, que no usa la VM, con `uv run python -m pruebas.carga.medir_tasa --minutos 60`.
