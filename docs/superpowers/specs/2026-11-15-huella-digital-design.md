# Diseño: La huella digital del dinero público

Proyecto final de Bases de Datos No Relacionales (ITAM, COM-22102-001, otoño 2026). Equipo de 3 personas. Repo: `ITAM-COM-22102-001-Equipo1/proyecto-final`.

Estado: **aprobado por André el 15 de noviembre de 2026**, con la opción A de memoria (sección 5.8) y los ajustes de la revisión externa de arquitectura y de la lectura de trabajos previos (`docs/investigacion/`). **Actualizado el 22-nov:** la VM es de Azure for Students, porque Oracle rechazó la tarjeta de André el 18-nov (secciones 2, 3, 5.2, 5.8 y 6). **Actualizado el 15-dic:** las fuentes estáticas y sus direcciones, el modelo del grafo y la estructura del repo (secciones 5.4, 5.6b y 5.9 y Anexo B); lo demás conserva el texto original. Todo lo que dice **(propuesta)** es una decisión de Claude que el equipo puede corregir. Lo demás viene del brief del equipo o de la conversación.

---

## 1. Intención

El equipo cambia el proyecto porque el planteamiento original (GDELT + Bluesky, un observatorio del país) se parecía al de muchos compañeros. El nuevo ángulo es **corrupción y fraude alrededor del dinero público**, visto desde un stream poco usado: los logs públicos de **Certificate Transparency (CT)**, donde queda registrado cada certificado TLS que se emite en el mundo.

El trabajo sirve para dos cosas:
1. **Aprobar el curso**, cumpliendo la rúbrica de las etapas 1 a 5. Se evalúa así: repositorio funcional 40 %, README 30 % y presentación 30 %.
2. **Publicarse en Datos México** (datosmexico.org), el observatorio de datos abiertos de André, como un tablero de **solo agregados**. Este repo es independiente del de Datos México. **El tablero es parte del proyecto (decisión D20 de André, 17-nov): tiene que estar completo, con gráficas y mapa por estado, para la presentación final.**

**Paraguas:** "La huella digital del dinero público", es decir, riesgos de **fraude y de opacidad** alrededor del dinero público. No se promete "detectar corrupción con certificados". El stream mide el fraude directamente; la señal de corrupción sale de los datos estáticos.

**Tres entregables, un solo pipeline:**

| # | Entregable | Prioridad | Pregunta | De dónde sale |
|---|---|---|---|---|
| 1 | **Suplantación** (fraude al ciudadano) | P0, se termina completo primero | ¿Qué dominios recién certificados imitan al SAT, a los bancos, a los programas sociales, a gob.mx o a ComprasMX? ¿Se agrupan en campañas y cómo evolucionan? | Stream de CT |
| 2 | **La huella digital del Estado** (transparencia) | P1 | ¿Qué dependencias estrenan subdominios `*.gob.mx` y cómo se compara con lo que contratan en TI? Se presenta como rendición de cuentas, no como prueba de nada | CT + contratos |
| 3 | **Proveedores de riesgo** (corrupción) | P2 | ¿Qué parte del gasto en TI de cada dependencia fue a proveedores que están en la lista 69-B del SAT? | Contratos ∩ 69-B, solo datos estáticos |

**Por qué el entregable 3 no usa el stream.** Se verificó el 15 de noviembre de 2026 si los certificados con organización mexicana (`C=MX` + `O=`) permitían conectarlo con CT. En 30,720 certificados de ParcelYard y Elephant, solo el 0.8 % traía organización y **ninguno** era mexicano. Inferir el dominio de cada proveedor también se descartó: es adivinar. El entregable 3 se presenta como el cruce de la etapa 4 (enriquecimiento con datasets estáticos), y en el README se dice tal cual.

## 2. Metas, no-metas y anti-metas

**Metas**
- Cumplir cada requisito de la rúbrica de las etapas 1 a 5 (sección 3) con evidencia reproducible en el repo.
- Tener la Lente 1 funcionando de punta a punta: desde el log de CT hasta el JSON de agregados.
- Tener el tablero completo en datosmexico.org, con gráficas y mapa por estado, para la presentación final (~7-dic, por confirmar; D20).
- Un clúster que corra en una VM en la nube sin costo para el equipo (Azure for Students; iba a ser la de Oracle) y una versión reducida que corra en la Mac de André.

**No-metas**
- Alertas públicas en tiempo real o listas de dominios activos.
- Alta disponibilidad real. Los 3 nodos corren en una sola VM: demuestran replicación y sharding, no tolerancia a fallas del servidor físico.
- Kafka, Kubernetes, Spark o cualquier pieza "por si acaso".
- Construir el tablero de Next.js dentro de este repo. Aquí solo se produce el JSON y su contrato.

**Anti-metas** (cosas que harían fracasar el proyecto aunque el código funcione)
- Perder mensajes sin enterarnos. Cada hueco en los índices de un log tiene que poder detectarse.
- Publicar o insinuar acusaciones: nombrar proveedores, llamar "fraude" a una señal o mostrar dominios activos.
- Visitar los sitios detectados. Solo se trabaja con los metadatos de los certificados.
- Que la infraestructura se coma el plazo y no quede tiempo para el análisis.

## 3. Restricciones

**Rúbrica**
- **Stream:** datos reales, al menos 10 atributos por evento y un promedio de al menos 1 evento por segundo.
- **Etapa 1:** reescribir el README para CT, con el resumen, el origen y la autoría, el diccionario de datos, las variables cuantitativas, las cualitativas, el texto no estructurado, las series temporales, las consideraciones éticas, los enlaces y la medición de eventos por segundo.
- **Etapa 2:** base NoSQL de ingesta con replicación y sharding, optimizada para escritura; motor OLAP; control de accesos; justificación con el teorema CAP; diagramas y scripts en el repo.
- **Etapa 3:** consumidor que inserta directo en la base de ingesta, con consultas puntuales de baja latencia y pruebas de carga y de recuperación.
- **Etapa 4:** limpieza, cruce con datasets estáticos y transformación con lógica de negocio.
- **Etapa 5:** al menos 5 consultas complejas, la trazabilidad de un dato y hallazgos documentados en el README.

**Recursos**
- **Servidor:** VM de Azure for Students `Standard_B4ps_v2` en `northcentralus`: ARM64, 4 vCPU *burstable* con ~40 % de base, **16 GB de RAM** y disco de 256 GB, con Ubuntu 24.04. La paga el crédito de la cuenta del ITAM (US$100 hasta el 21-nov-2027, sin tarjeta): cuesta ~US$4 al día, así que prendida todo el tiempo alcanza hasta mediados de diciembre. Los detalles están en `infra/azure.md`.
  - **El plan original era Oracle Cloud** con Ampere A1 (arm64): el nivel Always Free da 2 OCPU, 12 GB de RAM y 200 GB de disco, y durante el curso iba a usarse una A1 de 4 OCPU y 24 GB pagada con el crédito del Free Trial. Oracle rechazó la tarjeta de André el 18-nov y la VM se creó en Azure el 21-nov.
  - Los límites de memoria por contenedor son los mismos con 12, 16 o 24 GB.
- **Máquinas locales:** la Mac de André es Apple Silicon con 8 GB de RAM y Docker limitado a 3.83 GiB (medido). No se usa `sudo` en las máquinas locales. En la VM sí se puede usar.

**Plazo y forma de trabajo**
- Unas 3 semanas para las etapas 2 a 5. **Hito fijo: Entrega 2 (avance) el lunes 23 de noviembre de 2026 a las 17:30** (Canvas). Cuenta lo que esté en `main` a esa hora. La fecha de la entrega final y de la presentación sigue pendiente.
- **La VM se creó el 21-nov en Azure** (Tareas 0 y 7 del Plan 1). Iba a crearse en Oracle a más tardar el miércoles 18, pero Oracle rechazó la tarjeta ese día. Hasta el 21-nov se trabajó con el perfil de la Mac.
- Prioridad: simplicidad > robustez > mantenibilidad > features.
- **Quién hace qué:** el brief repartía roles A, B y C, pero en la práctica André hace todo el trabajo del equipo.
  - **Claude:** la plomería, explicando cada pieza. Eso incluye Docker y Compose, la VM, el esquema y los roles de Cassandra, los adaptadores de lectura de CT, los checkpoints, los arneses de prueba, los loaders de datasets y el export del JSON.
  - **André:** decide y escribe lo que tiene criterio: las reglas y pesos del score, las 5 consultas y su pregunta de negocio, los hallazgos, el README analítico y la presentación. Claude propone opciones y revisa, pero no entrega esas partes terminadas.
  - El plan separa explícitamente ambos tipos de tarea y tiene paradas para que André revise.
- **Pendiente externo:** el profesor no ha aprobado el cambio de stream. El riesgo es bajo: su repositorio `stream-consumers` (anunciado en Canvas el 19-oct) incluye `ct` y lo marca "passes (certain)" con 263.6 ev/s. **Plan de contingencia (propuesta):**
- El correo se manda en la Tarea 0 del Plan 1, y la semana 1 se dedica a lo que sirve con cualquier stream: la VM, el clúster de Cassandra, Neo4j, el control de accesos y el arnés de pruebas de recuperación.
- Si el profesor rechaza CT, se vuelve a GDELT y Bluesky (la etapa 1 ya entregada). Se conservan la infraestructura y las pruebas, y se pierden el lector, el score, el grafo de campañas, las consultas y el JSON.
- No se espera su respuesta para empezar el lector de CT, porque el equipo considera muy poco probable el rechazo.

## 4. Hallazgos de la investigación que fijan el diseño

Se midió y verificó el 15 de noviembre de 2026.

1. **Google y Let's Encrypt ya solo publican logs tiled (static-ct-api).** Let's Encrypt apagó sus logs RFC 6962 el 28 de febrero de 2026. Siguen activos con RFC 6962 los logs de Sectigo, DigiCert, Cloudflare y TrustAsia. Esto cambia la decisión 1 del brief: el lector necesita dos adaptadores. El argumento original se mantiene, porque un log tiled también se lee por índice y cualquier entrada se puede volver a pedir.
2. **Tasa de eventos:** cada shard 2027h1 crece entre 170 y 260 entradas por segundo. Con dos logs entran unos 444-470 eventos por segundo, más de 400 veces el mínimo. El riesgo es el volumen, no la falta de datos. Se mide con la hora firmada de cada cabeza del log (STH o checkpoint) en ventanas de 2 min o más: Elephant publica un STH nuevo cada ~123 s, así que medir por minuto con el reloj daría ceros falsos.
3. **Shards:** un certificado se registra en el shard que corresponde a su fecha de **vencimiento**. Hasta mediados de diciembre de 2026, casi todo cae en los shards 2027h1. No hace falta cambiar de shard durante el proyecto.
4. **Neo4j Community no tiene roles** (`CREATE ROLE` falla). La licencia de evaluación de Enterprise dura 30 días y es solo para evaluación, así que se descarta.
5. **Parseo:** cuesta entre 30 y 50 µs por certificado con `cryptography`. Con 250 por segundo se usa menos del 5 % de un núcleo, así que la CPU no es el cuello de botella.
6. **Disco:** guardar el certificado completo durante 48 h con 3 copias ocuparía unos 390 GB y no cabe. Guardando solo los campos parseados (~400 B) durante 24 h se usan unos 45 GB antes de comprimir.

## 5. Diseño

### 5.1 Stream: lector de CT

**Logs:**
- **Sectigo Elephant2027h1**, con RFC 6962: `https://elephant2027h1.ct.sectigo.com/`.
- **Google ParcelYard2027h1**, tiled: `https://storage.googleapis.com/parcelyard2027h1.prod.certificate.transparency.goog/`.

La lista de logs vive en un archivo de configuración. Wyvern queda descartado porque es más lento que lo que crece.

**Cambio de log (decisión D14 de André, 16-nov).** Elephant se conserva mientras funcione, pero RFC 6962 va de salida: Sectigo pedirá pasarlo a solo lectura (lo previsible es 2027) y en 2026 tuvo varias caídas. Si se congela (aviso `log_congelado`), se cae por días o Sectigo anuncia la fecha, se cambia a **Monument2027h1** (Sectigo, tiled, `https://monument2027h1.mon.ct.sectigo.com/`, ~161 entradas/s). El 16-nov se leyeron su cabeza y un tile completo con `TiledLog`: 256 entradas, 0 errores de parseo. El cambio no toca código:

1. Descomentar Monument en `ingesta/config.yaml`.
2. Agregar `consumidor-monument2027h1` a los compose de dev y prod (copia del de Elephant con su `--log`) y su `--log` al verificador.
3. Crear su checkpoint con `--crear-checkpoint punta` y levantar el servicio.
4. Si Elephant quedó en solo lectura, apagar su consumidor cuando deje de avanzar y quitarlo del verificador; su último bucket queda incompleto y se revisa con `--desde`/`--hasta`.
5. Repetir la medición de la tasa (Tarea 8) y anotar el cambio en el README.

Con el cambio se pierde la demostración de RFC 6962 y la tasa baja de ~210 a ~161 entradas/s. Cambiar de log además es seguro a mediano plazo: los shards 2027h1 solo reciben certificados que vencen en el primer semestre de 2027. Desde el 13-dic, del 6 al 13 % de lo nuevo se va a 2027h2, y hacia la primavera de 2027 casi todo. Si el proyecto sigue después del curso, los shards nuevos se agregan con este mismo procedimiento.

**Adaptadores.** Cada uno entrega bloques de entradas con su índice.
- **RFC 6962:** `GET ct/v1/get-sth` para conocer el tamaño del árbol y `GET ct/v1/get-entries?start=&end=` en bloques alineados a 256 (el servidor nunca devuelve más de 256). El índice de cada entrada es `start + posición`.
- **Tiled:** leer `checkpoint` (la línea 2 es el tamaño) y luego `tile/data/<N>` con N en grupos de 3 dígitos con prefijo `x`, por ejemplo `x003/x214/213`. Solo se leen tiles completos de 256 entradas, nunca parciales. El índice de cada entrada es `N*256 + posición`. La caché local de certificados emisores (`issuer/<sha256>`) es opcional. El formato binario de cada entrada sigue https://c2sp.org/static-ct-api.

**Garantía de no pérdida (at-least-once + idempotencia).**
- Un worker por log, con confirmación **secuencial**: los bloques se confirman en orden y el checkpoint nunca salta un bloque pendiente. Cada worker guarda en la tabla `checkpoints` de Cassandra `next_index`, el último `tree_size` observado y la hora, **solo después** de que **todas** las escrituras del bloque fueron confirmadas por Cassandra. No basta con enviarlas.
- Las respuestas parciales son normales: `get-entries` puede devolver menos de lo pedido. El worker avanza solo por lo recibido.
- Las filas de `entradas` de cada bloque van en un **lote UNLOGGED de una sola partición** `(log_id, bucket)` (decisión D10). Cassandra lo aplica como una sola mutación, sin batchlog, y ahorra ~25 % de CPU en el servidor y ~20 % en el cliente. Un bloque nunca cruza de partición: los bloques se alinean a 256 y los buckets a 65,536, que es múltiplo de 256. El límite `batch_size_fail_threshold` (50 KiB) no aplica a lotes de una sola partición: el 16-nov, 256 filas y ~384 KB pasaron sin aviso, y repartidas en 2 particiones se rechazaron con "Batch too large".
- Las demás tablas usan inserciones individuales asíncronas con un límite de concurrencia. Nunca se usan *logged batches* ni lotes de varias particiones, porque generan un *hotspot* en el coordinador y dan una atomicidad falsa entre particiones.
- Al reiniciar, el worker continúa desde `next_index`. Sin checkpoint no arranca: el checkpoint se crea a propósito una sola vez (`--crear-checkpoint punta|N`) y nunca se pisa, porque saltar en silencio a la punta del log dejaría huecos invisibles. Si un bloque se escribe dos veces, no pasa nada, porque toda escritura es un upsert con clave determinista.
- Si un certificado no se puede parsear, no se descarta: se guarda con `parse_error = true` y el DER en base64.
- Solo los errores transitorios se reintentan con espera exponencial: red, HTTP 429/5xx, WriteTimeout, ReadTimeout, Unavailable, OperationTimedOut y NoHostAvailable. Los deterministas se registran como ERROR con el rango del bloque y disparan el aviso de worker atascado; nada se pierde, porque el log se puede releer. Los servicios permanentes llevan `restart: unless-stopped` y los consumidores además `init: true`; los CLI de una sola corrida no llevan restart.
- `User-Agent` descriptivo, con un contacto genérico del proyecto.

**Atributos de cada evento.** Son 17, más que los 10 que pide la rúbrica: `log_id`, `idx`, `log_timestamp`, `entry_type` (cert o precert), `tbs_sha256`, `spki_sha256` (hash de la llave pública), `serial`, `issuer_dn`, `issuer_cn`, `not_before`, `not_after`, `subject_cn`, `sans` (lista), `key_type`, `validation_type` (DV, OV o EV), `parse_error` e `ingest_ts`.

**Identidad del evento.** El evento se identifica por `(log_id, idx)` y el certificado por `tbs_sha256`. Se guardan los dos: así se quitan duplicados de certificado sin perder de qué log y qué índice salió cada uno.

`tbs_sha256` es el SHA-256 del TBS sin las extensiones poison ni SCT, el mismo criterio que usa Cert Spotter. Es igual para un precertificado y su certificado final:
- Precertificado: hashear el TBS que ya viene en la entrada.
- Certificado final: `tbs_precertificate_bytes`, y si falla, `tbs_certificate_bytes`.

### 5.2 Ingesta: Cassandra 5.0.9 (AP)

**Clúster (opción A, decidida por André).** 3 nodos en contenedores (`cassandra:5.0.9`, arm64) dentro de la VM, corriendo todo el tiempo.
- **Memoria (decisión D7):** cada nodo con `MAX_HEAP_SIZE=1024M` (sin `HEAP_NEWSIZE`, que G1 ignora), `MAX_DIRECT_MEMORY_SIZE=512M`, cachés de 64 MiB, `mem_limit = memswap_limit = 2304m` y `concurrent_compactors: 1`. Es el único perfil medido: en reposo usa 1,709 de 2,304 MiB, y con 1200M y 2 GB un nodo murió por OOM. El mismo perfil sirve con 12, 16 y 24 GB. Si un nodo pasa de ~1.9 GiB de memoria anónima y al host le sobra RAM, primero se sube su `mem_limit`.
- **Imagen:** el Dockerfile fija `endpoint_snitch: GossipingPropertyFileSnitch` (así el DC se llama `dc1` desde el primer arranque; cambiarlo después exige borrar el volumen), `commitlog_total_space: 1024MiB` y las cachés, y falla al construir si algún reemplazo no se aplicó.
- Arrancan uno tras otro con un healthcheck sin credenciales (sonda TCP al puerto 9042).
- **Neo4j no corre todo el tiempo:** se prende para la carga diaria y el análisis, y se apaga (sección 5.4). La cuenta se hizo para 12 GB: 3 × 2.25 + Neo4j 2.5 + consumidores 0.75 + jobs 0.5 ≈ 10.5 GiB, de ~11.6 visibles. En la VM de Azure, de 16 GB, sobra margen.
- **Compuerta de la semana 1:** correr 60 minutos de ingesta real con Neo4j prendido y medir la memoria por contenedor. Si hay OOM o *swap*, se sube la memoria de la VM (opción C) sin cambiar nada más. En la VM de Azure se corrió como compuerta de capacidad (memoria, CPU, atraso y OOM) y se **aprobó el 21-nov con 16 GB**: memoria disponible mínima de 9.1 GB, p95 de CPU de 37 % y 0 OOM (`pruebas/resultados/2026-11-21-2146Z-capacidad-resumen.md`).
- En las tablas con TTL, `gc_grace_seconds` baja a 3 horas, porque solo expiran y no tienen borrados explícitos. El repair diario corre solo sobre `system_auth` y las tablas sin TTL; las tablas con TTL no se reparan, porque sus datos caducan igual en las tres réplicas.
- **Honestidad técnica:** los 3 nodos comparten un solo servidor. Demuestran replicación, sharding y recuperación ante la caída de un proceso o un nodo, pero no ante la caída del servidor. El README lo dice así.
- **Sharding visible (decisión D13 de André, 16-nov):** con RF = N = 3, `nodetool status ct` marca 100 % en cada nodo y el reparto no se ve. Se demuestra con un keyspace `demo` de RF 2 y ~10,000 filas reales de `por_dominio`: cada nodo guarda ~2/3 (la revisión estimó 60-76 %) y `nodetool getendpoints` muestra en qué dos nodos vive un dominio. Lo acompañan `ring` y `describering`. La caída de un nodo se demuestra en el Plan 1 si hay VM antes del 21-nov; si no, en la etapa 3.
- Keyspace `ct` con `NetworkTopologyStrategy` y `dc1: 3`.
- Las escrituras usan `LOCAL_QUORUM` **(propuesta)**: toleran un nodo caído y permiten leer lo último escrito con lecturas también en `LOCAL_QUORUM`.

**Tablas (propuesta)**

| Tabla | Clave | TTL | Compactación | Para qué |
|---|---|---|---|---|
| `entradas` | `((log_id, bucket), idx)` con `bucket = idx // 65536` | 24 h (2 h en dev) | TWCS, ventana de 1 h | La verdad operativa por log. Permite detectar huecos de índice y consultar una entrada puntual por (log, idx) |
| `por_dominio` | `((dominio_registrado), not_before, tbs_sha256)`, orden `not_before DESC` | 24 h | TWCS, 1 h | Consulta puntual de baja latencia: certificados recientes de un dominio. Una fila por certificado y dominio registrado (decisión D8): el precertificado, el certificado final y sus copias en los dos logs caen en la misma fila. Guarda `fqdns`, y `log_id`, `idx` y `log_timestamp` de la última aparición |
| `gob_mx` | `((dominio_registrado), fqdn, tbs_sha256)` | sin TTL | UCS | Certificados bajo `*.gob.mx` (Lente 2; decenas al día), desde el Plan 1 (decisión D11). `fqdn` conserva el `*.`, y el ápice `gob.mx` va en la partición `gob.mx`. No guarda la dependencia: se resuelve al cargar a Neo4j. Columnas: `sans`, `not_before`, `not_after`, `issuer_dn`, `issuer_cn`, `validation_type`, `spki_sha256`, `log_id`, `idx` y `log_timestamp` |
| `conteos_bucket` | `((log_id), bucket)` | sin TTL | UCS | Evidencia permanente de cobertura (decisión D11). Por cada bucket completo: `esperados`, `presentes`, `faltantes`, `ts_min`, `ts_max`, `x509`, `precert`, `parse_errors`, `por_emisor_tipo` (mapa "O del emisor\|tipo" → conteo) y `procesado_en`. Son valores absolutos, nunca `counter`: reprocesar un bucket escribe la misma fila |
| `senales` | `((marca), detectado_en, dominio)` | sin TTL | UCS | Se crea en el Plan 2. Dominios que superan el umbral del score (Lente 1). Además de la clave guarda `tbs_sha256`, `spki_sha256`, `score`, `evidencia` (reglas que dispararon), `detector_version`, **todos los SANs del certificado**, `issuer_cn`, `validation_type`, `not_before`, `not_after`, `log_id`, `idx` y `estado` con su `nivel_atribucion` (sección 5.6b) |
| `checkpoints` | `log_id` | sin TTL | por defecto | El `next_index` de cada worker, el último `tree_size`, la hora y el `inicio` de la ingesta |
| `migraciones` | `nombre` | sin TTL | por defecto | Qué archivos `infra/cql/NNN_*.cql` ya se aplicaron |

- La tabla cruda se llama `entradas` porque ENTRIES es palabra reservada de CQL: en 5.0.9, `CREATE TABLE ct.entries` da SyntaxException. No se usan comillas dobles.
- **Sin tabla `certificates` (decisión D9):** quitaba solo 16-22 % de duplicados y se llevaba ~40 % del disco y hasta un tercio de la CPU de escritura, y ninguna consulta la leía. Los duplicados se agrupan por `tbs_sha256` al leer y en la limpieza de la etapa 4.
- **Sin `agregados_hora`:** los volúmenes por log, tipo y emisor salen de `conteos_bucket`, y las métricas de señales (`senales_por_marca`, `senales_por_ca`) se calculan desde `senales`.
- **Partición caliente de `por_dominio`:** unos pocos dominios de infraestructura juntan 0.6-1.5 M filas al día. Agregar el día a la clave no ayuda, porque el TTL ya limita cada partición a ~1 día. Se mide la partición más grande en dev antes de la Tarea 7 y se confirma en la VM. `nodetool tablehistograms` mide por SSTable, y con TWCS de 1 h cada SSTable guarda ~1 h de la partición: el 16-nov el dominio más caliente tuvo 5.8 MB en 30 min, es decir ~11-12 MB por hora y ~230-280 MB por día. Decisión D8b de André (16-nov): el umbral de ~100 MB se compara con el fragmento de cada SSTable, porque es lo que Cassandra compacta de una vez (TWCS no junta ventanas) y lo que mide su alarma `partition_size_warn_threshold`, que en 5.0 viene apagada y el Dockerfile enciende en 100 MiB. El tamaño de un día se documenta en el README. Si en la VM un fragmento pasa de ~100 MB o las lecturas del dominio caliente se vuelven lentas, se parte por hora de `not_before` con una migración `002`; como la tabla caduca en 24 h, no hay datos que migrar. **Confirmado en la VM el 22-nov:** el fragmento más grande midió ≤ 7.0 MB por hora y la primera página del dominio caliente se lee en ~7 ms, así que no hace falta la `002` (`pruebas/resultados/2026-11-22-1816Z-particion-por-dominio.md`). Las lecturas siempre van con rango y `LIMIT`.

**Retención (propuesta).** Lo crudo vive 24 h. Lo que el análisis necesita por más tiempo se conserva así:
- **`senales` y `gob_mx`:** se guardan sin TTL y con todos los SANs del certificado, para que el WCC pueda agrupar dominios que comparten certificado aunque `entradas` ya haya caducado.
- **`conteos_bucket`:** un verificador continuo procesa cada bucket completo una sola vez, leyendo por su partición, y escribe sus conteos. La escritura es idempotente: sobrescribe la misma clave y no usa contadores de Cassandra, porque esos se duplicarían al reprocesar. Así el README puede afirmar "0 perdidos" para todo el periodo, y las consultas 2 y 3 tienen volúmenes por log, tipo y emisor de semanas, aunque el crudo dure un día.
- **Plazo crítico:** el verificador avisa si el bucket pendiente más viejo pasa de 12 h. Si se pierde un bucket, ParcelYard se puede releer; Elephant, solo hasta ~5 días atrás.
- **Qué carga Neo4j:** solo `senales`, `gob_mx`, los SANs de esos certificados, los contratos y la 69-B. Son miles de nodos, no millones. Nunca el stream completo.

**Detalles de diseño de las tablas**
- **Dominio registrado:** se calcula con `tldextract` usando una copia local de la Public Suffix List (`datos/estaticos/psl.dat`, versionada sin editar, MPL-2.0), cargada como URI `file://` con `fallback_to_snapshot=False`: si falta el archivo, el consumidor no arranca. Sin consultas a internet.
- **Claves vacías:** ninguna fila se escribe con clave de partición vacía o nula (Cassandra la rechaza con "Key may not be empty" y el worker se atoraría). Un SAN sin dominio registrado (por ejemplo `vercel.app` o `gob.mx` solos) no genera fila en `por_dominio`, pero el evento sí va a `entradas`.
- **Dónde se calcula el score:** dentro del consumidor, porque es barato. Solo los dominios con señal llegan a `senales`, y los de `*.gob.mx` llegan a `gob_mx`.
- **Volumen:** unos 38 millones de filas al día en `entradas`. Con `certificates`, 3 copias y la retención efectiva de 28 h (TTL más la ventana de TWCS) eran ~86 GB comprimidos; sin ella y con hashes en `blob`, la estimación baja a ~40-55 GB. Se mide en la Tarea 7. El volumen de arranque de la VM es de 200 GB.
- **Tipos y lápidas:** ninguna clave sale de `ingest_ts`. Los tiempos van en UTC con zona. Las colecciones son `frozen` y los valores vacíos se escriben como UNSET, para no generar lápidas. Los hashes y el serial se guardan como `blob`. Las métricas por certificado cuentan `tbs_sha256` distintos.
- **Migraciones:** el esquema vive en archivos numerados `infra/cql/NNN_*.cql`. `init_db.py` aplica los pendientes en orden y los registra en `migraciones`, porque `CREATE TABLE IF NOT EXISTS` ignora los cambios a una tabla que ya existe. Un cambio de opciones va con `ALTER` en un archivo nuevo.

**Control de accesos**
- Cassandra se construye con un Dockerfile `FROM cassandra:5.0.9` que activa `PasswordAuthenticator` y `CassandraAuthorizer`. El `cassandra.yaml` no se monta compartido entre nodos, porque el entrypoint lo reescribe.
- `init_db.py` verifica que el DC sea `dc1` y sube `system_auth` a RF 3. Antes de crear el superusuario nuevo (`admin_huella`) relee la fila de `cassandra` con consistencia ALL, y después desactiva `cassandra/cassandra`. Es idempotente: una segunda corrida entra directo como `admin_huella`. Al final se corre `nodetool repair -full system_auth`.
- Las contraseñas viven solo en el `.env` de cada máquina. Ningún healthcheck, comando ni archivo versionado lleva usuario o contraseña.
- Roles:
  - `ingestor`: `MODIFY` y `SELECT` sobre `ct`.
  - `analista`: solo `SELECT`.
  - `ct_admin`: todos los permisos.

**CAP.** Texto base para el README:

> Cassandra replica cada partición en RF nodos según el anillo de tokens y prioriza disponibilidad y tolerancia a particiones (AP). El nivel de consistencia se elige por operación. Con ONE, una escritura procede mientras quede una réplica viva. Con R + W > RF (QUORUM/QUORUM y RF = 3), una lectura ve lo último escrito. La convergencia se apoya en hinted handoff, read repair y anti-entropy repair.

Fuentes: https://cassandra.apache.org/doc/5.0/cassandra/architecture/dynamo.html y https://cassandra.apache.org/doc/5.0/cassandra/architecture/guarantees.html.

### 5.3 Detección: score de suplantación (Lente 1)

El nombre de dominio se trata como **texto no estructurado**. Se separa en etiquetas y tokens (por puntos, guiones y dígitos) y se decodifica el punycode (`xn--`).

**Ajustes de la revisión y de la literatura** (Drichel 2021, Tian 2018, Nowak 2026; detalle en `docs/investigacion/2026-11-15-lectura-papers.md`):
- **Se queda con reglas, sin ML.** En CT real, las reglas superaron al ML con la misma tasa de falsos positivos (Drichel).
- **Marcas cortas:** "sat" y "nu" solo cuentan como token completo (separado por punto, guion o dígito) y con una palabra de contexto (`gob`, `cfdi`, `factura`, `rfc`, `devolucion`, `banco`…). Nunca cuentan como subcadena.
- **Plataformas de *hosting* gratuito** (`vercel.app`, `github.io`, `blogspot.com`, `wixsite.com`, `pages.dev`, etc., con la lista del Apéndice B de Nowak 2026): la marca se busca en el **subdominio**, después de quitar el sufijo de la plataforma.
- **No suma puntos** usar Let's Encrypt, una CA gratuita, subdominios profundos ni alta entropía. En plataformas de *hosting* eso es normal (Nowak).
- **Cada señal guarda** la lista de reglas que dispararon (`evidencia`), `detector_version` y el `score`. Así se explica cualquier alerta y se puede auditar un cambio de pesos.

**Señales y pesos iniciales (propuesta).** André los calibra en la etapa 4.

| Señal | Peso |
|---|---|
| Un token coincide con una palabra clave de marca (`sat`, `bbva`, `banorte`, `bienestar`…) y el dominio registrado **no** es oficial de esa marca | +3 |
| Distancia de edición ≤ 2 contra la etiqueta de un dominio oficial (`banorte` → `bannorte`) | +3 |
| El esqueleto de homoglifos (confusables de Unicode) coincide con una marca | +3 |
| Imita la estructura de gob.mx (`gob-mx`, `gobmx`, `.gob.mx.` incrustado) sin ser `*.gob.mx` | +3 |
| Coincide con un dominio oficial que **no existe** (`becasbenitojuarez.gob.mx`, `pensionbienestar.gob.mx`) | +4 |
| Hay palabras de engaño (`login`, `verifica`, `devolucion`, `pago`, `actualiza`, `seguridad`, `cita`…) | +1 cada una, hasta +2 |
| TLD barato o abusado (lista configurable) | +1 |
| Certificado DV con vigencia ≤ 90 días | +1 (peso bajo: describe un sitio desechable, no prueba nada) |
| Llave pública (`spki_sha256`) ya vista en otra señal | +2 |
| Primera vez que aparece el dominio registrado (no está en `por_dominio`) | +1 |

**Umbral inicial:** score ≥ 4 **(propuesta)**. Los dominios oficiales de la lista de marcas y sus subdominios nunca generan señal.

**Validación** (André la ejecuta y decide el umbral final).
- **Positivos:** dominios de OpenPhish, PhishTank (`online-valid.csv`) y Phishing.Database filtrados a marcas mexicanas, más **mutaciones sintéticas** (typos, homoglifos, cambio de TLD, marca incrustada) de los dominios oficiales.
- **Negativos:** los dominios oficiales y una muestra aleatoria de CT.
- **Métricas:** precisión en los primeros K, falsas alertas por día y métricas por clase. No se usa la exactitud global, porque engaña con clases desbalanceadas (Nowak).
- **Validación diferida:** a los 7 y 30 días se revisa si las señales aparecieron en listas negras, y cuántos días antes las vimos (Tian, Drichel).
- Los feeds se usan solo para validar, nunca se publican.

**Archivo de marcas.** Vive en `datos/estaticos/marcas.yaml`, versionado. Lleva cada marca con sus dominios oficiales y palabras clave, y la lista de dominios oficiales inexistentes. Unas 20 marcas ya vienen verificadas por la investigación: SAT, CURP/RENAPO, los bancos principales, Banco del Bienestar, programas sociales, IMSS, ISSSTE, Infonavit, CFE, Telmex/Telcel, ComprasMX, Mercado Pago, Banxico/SPEI.

### 5.4 Procesamiento y grafo: Neo4j Community + GDS (etapa 4)

**Contenedor.** `neo4j:5.26` LTS Community (arm64) con el plugin `graph-data-science`, cuyo jar va fijado en `/plugins`. Usa heap de 1 GB (fijo; con 1.5 GB llegó al límite en el spike), pagecache de 512 MB y `mem_limit` de 2.5 GB. **Se prende solo para la carga y el análisis**, y luego se apaga (opción A).

**Verificación de la semana 1:** que GDS corra en Community sobre arm64 (`gds.wcc.stream`). Si no corre, el plan B es calcular WCC con NetworkX sobre el mismo grafo exportado; son miles de nodos y tarda segundos.

**Jobs por lote (Python).** El verificador de `conteos_bucket` corre de forma continua (sección 5.2). Los de limpieza, cruce y carga a Neo4j corren una vez al día o a demanda **(propuesta)**. Son:
1. **Limpieza:** quitar duplicados por `tbs_sha256`, normalizar a minúsculas y a punycode, validar tipos y fechas, descartar `parse_error` del análisis (contándolos aparte) y verificar que no haya huecos de índice.
2. **Cruce con datasets estáticos:**
   - Lista 69-B: CSV en Windows-1252 con 2 líneas de preámbulo; 15,126 filas con corte al 31 de octubre de 2026.
   - Contratos 2023–2026 (CompraNet 2023 y 2024, ComprasMX 2025 y 2026): descarga directa de los cuatro archivos, CSV de 73 columnas en cp1252, con 2 nombres de columna repetidos que hay que renombrar. Las direcciones están en el Anexo B.
   - Población por entidad: `datos/estaticos/poblacion_censo2020.csv`, transcrita del Censo 2020 del INEGI.
   - Mapa de dependencias a dominios `gob.mx`: `datos/estaticos/dependencias_gobmx.csv`, revisado a mano.
   - Los CSV grandes no se versionan; `procesamiento/descargas.py` los baja y `datos/estaticos/descargas.json` guarda su hash.
3. **Carga a Neo4j y análisis.** Ciclo: Neo4j en modo escritura → cargar el grafo → reiniciar con `server.databases.read_only=neo4j` → el analista consulta. GDS usa los modos `stream` y `mutate`, que trabajan sobre el grafo en memoria.

**Modelo del grafo** (el que carga `procesamiento/cargar_neo4j.py`; sus restricciones están en `infra/neo4j/esquema.cypher`)
- `(:Dominio {nombre, senal, gob_mx})-[:EN_CERT]->(:Certificado {tbs_sha256, …})-[:EMITIDO_POR]->(:CA {nombre})`
- `(:Certificado)-[:USA_LLAVE]->(:Llave {spki_sha256, compartida})`. Con `compartida = true` la llave no une dominios: aparece en más de 10 dominios con señal.
- `(:Dominio)-[:IMITA {score, …}]->(:Marca {nombre})`
- `(:Dependencia {clave, …})-[:OPERA]->(:Dominio)` para `*.gob.mx`, solo con filas revisadas a mano
- `(:Proveedor {rfc, situacion_69b, fecha_lista})-[:GANO]->(:Contrato {id, …})-[:DE]->(:Dependencia)`. El proveedor no lleva nombre.
- `(:Proveedor)-[:EN_69B {situacion, …}]->(:Lista69B {corte})`
- `(:Carga {id: "actual", …})`, sin relaciones: con qué archivos, reglas y ventana se cargó el grafo

**Campañas:** WCC sobre la proyección de dominios que comparten certificado (aparecen juntos como SANs) o llave pública (`spki_sha256`). Louvain queda fuera.
- **Exclusión obligatoria:** las aristas no pueden venir de certificados de plataformas de *hosting* gratuito o CDN (misma lista de la sección 5.3). Nowak et al. (2026) mostraron que sin esto se forma un grupo gigante de miles de dominios sin relación.
- **Control:** se reporta el tamaño del componente más grande. Si supera un umbral (propuesta: 200 dominios), se revisa a mano antes de llamarlo campaña.
- Un componente es un **candidato** a campaña, no una campaña confirmada.

**Lista 69-B (entregable 3):** se cruza **solo por RFC** y solo con la situación **definitivo** (presunto, desvirtuado y sentencia favorable van aparte o se excluyen). Se separan dos métricas, siguiendo a Quinto Elemento (2025):
- Contratos firmados **después** de que el proveedor entró a la lista: falla de debida diligencia.
- Contratos firmados **antes**: exposición *ex post*, porque las EFOS operan en promedio 8.1 años antes de ser listadas.

Los resultados de 2023 en adelante se comparan con la base pública de Quinto Elemento (2002–2022) donde se traslapen.

**CompraNet:** se cargan solo unas 10 columnas (institución, unidad compradora, partida, tipo de procedimiento, código y título del contrato, fecha de firma, importe, RFC, proveedor). Las 73 completas se quedan en el CSV.

**Contratos de TI:** se filtran por partida (31904, 32301, 32701, 33301, 33304, 35301, 51501, 59101) **y** por palabras clave en el título, con `Orden de gobierno = APF`. La partida sola es ruidosa. Las partidas 3360x no son de TI.

**Control de accesos en Neo4j.** Community no tiene roles. El control es a nivel servidor: la base queda en modo solo lectura para el análisis y solo el job de carga la abre en escritura. Se documenta que Enterprise daría roles. Si el profesor se inscribe al Neo4j Educator Program, se cambia a Enterprise con un usuario de solo lectura.

**CAP.** Neo4j en una sola instancia es CP en la práctica: sus transacciones son ACID y, si el servidor cae, no está disponible. En clúster (Enterprise), los primarios replican por Raft y aceptan escrituras solo con mayoría. Fuente: https://neo4j.com/docs/operations-manual/current/clustering/introduction/.

**Neo4j como motor OLAP.** La rúbrica lista explícitamente "Spark, OpenSearch o Neo4j", así que Neo4j cuenta como el motor de análisis.

### 5.5 Análisis (etapa 5): las 5 consultas (propuesta; André las decide y escribe)

Reparto entre entregables: las consultas 1 a 3 son del 1, la 4 es del 2 y la 5 es del 3.

| # | Pregunta de negocio | Motor |
|---|---|---|
| 1 | ¿Cuántas campañas de suplantación hubo por marca (componentes WCC con 3 o más dominios), de qué tamaño y cuánto duraron? | Neo4j + GDS |
| 2 | ¿Qué marcas se imitan más cada semana y cómo cambia la tendencia? | Cassandra (`senales`) agregada por un job, o Neo4j |
| 3 | ¿Qué CA emite más certificados con señal, en proporción a su volumen total? | Cassandra + Neo4j |
| 4 | ¿Qué dependencias estrenan más subdominios `gob.mx` frente a lo que gastan en contratos de TI? | Neo4j (Lente 2) |
| 5 | ¿Cuánto del gasto en TI de cada dependencia fue a proveedores que aparecen en la 69-B, desglosado por situación? Solo agregados, nunca nombres | Neo4j (Lente 3 reducida) |

**Consultas puntuales de baja latencia (etapa 3),** medidas con percentiles:
- Certificados recientes de un dominio, en `por_dominio`.
- Una entrada por (log, idx), en `entradas`.
- El estado del checkpoint de cada log.

**Trazabilidad.** Se sigue un certificado desde su tile o bloque crudo hasta el JSON publicado: `entradas` → `por_dominio` → `senales` → nodo en Neo4j → agregado en el JSON. Como ejemplo se usa un dominio ya caducado o un caso benigno.

### 5.6 Pruebas de carga y recuperación (etapa 3)

Cada prueba tiene un script en `pruebas/` y guarda su resultado en `pruebas/resultados/`, en CSV o Markdown con fecha.

1. **Carga máxima:** arrancar el worker con un `next_index` atrasado unos millones de entradas y medir cuántas inserta por segundo hasta alcanzar al log.
2. **Kill del consumidor:** hacer `docker kill` en medio de un bloque y reiniciar. El verificador de huecos (`idx` contiguos por log entre dos índices) debe dar 0 faltantes.
3. **Caída de un nodo de Cassandra:** detener un nodo durante la ingesta. Con `LOCAL_QUORUM` y RF 3 las escrituras siguen. Al volver se reproducen los hints y se corre `nodetool repair`. Se reportan los conteos antes y después.
4. **Corte de red al log:** no se automatiza. Se documenta con los reintentos reales que ocurran durante la ingesta.

**Herramientas que acompañan las pruebas:**
- **Verificador de huecos:** para cada log, cuenta los `idx` presentes en `entradas` entre dos índices y reporta los que faltan.
- **Script de reproceso:** vuelve a leer y escribir un rango de índices dado. Es idempotente.
- **Métricas mínimas** en logs estructurados (JSON), consultables desde un script: atraso de cada worker (`tree_size − next_index`), eventos por segundo, errores de parseo, edad del dato más viejo en `entradas` y espacio libre en disco. La alerta de disco es al 70 %.
- **Avisos:** `log_congelado` si el `tree_size` de un log no cambia en 30 minutos, y `worker_atascado` si el checkpoint no avanza en 15 minutos mientras hay atraso.
- **Una prueba de caos automatizada:** el script mata al consumidor a mitad de un bloque, lo reinicia y corre el verificador de huecos.

### 5.6b Mapa por estado (función secundaria)

Muestra a qué estado **apuntan** las señales, no desde dónde operan. Nunca se resuelven ni se visitan los dominios.
- **Nivel 1, confirmada:** la señal imita un dominio oficial estatal del catálogo curado (por ejemplo `*.edomex.gob.mx`, `*.jalisco.gob.mx`), o es un subdominio nuevo de un gobierno estatal en `gob_mx`.
- **Nivel 2, textual:** el nombre trae un token de estado (`cdmx`, `edomex`, `jalisco`…) junto con un servicio estatal (`predial`, `tenencia`, `placas`, `licencia`, `agua`).
- **Nivel 3, nacional:** todo lo demás. No se atribuye a ningún estado.

El mapa usa solo los niveles 1 y 2, dice qué nivel es cada cifra, se normaliza por población (Censo 2020, en `datos/estaticos/poblacion_censo2020.csv`) y siempre muestra cuántas señales quedaron sin estado. Si el nivel 1 resulta casi vacío, se presenta por servicio y no por estado. Se dibuja con MapLibre en el tablero de Datos México. Aquí solo se produce el JSON.

### 5.7 Publicación

**Formato.** Un job exporta `publico/agregados.json` **(propuesta: JSON estático regenerado, no una API)**. Contiene:
- Conteos por marca y por día.
- Número y tamaño de campañas.
- Subdominios `gob.mx` nuevos por dependencia.
- Los agregados de las consultas 4 y 5.

**Reglas de lo que se publica**
- Nunca dominios, nunca RFC, nunca nombres.
- Las celdas con menos de 5 casos se suprimen **(propuesta)**.
- Cada cifra va con su nota de método.

**Lo que queda fuera de este repo.** El esquema del JSON sí se documenta aquí. El hosting de Datos México todavía no se conoce, y cómo el sitio de Next.js consume el JSON queda fuera de este repo.

### 5.8 Infraestructura y despliegue

**VM de Azure** (iba a ser de Oracle)
- Ubuntu 24.04 aarch64 con Docker CE desde el repo oficial y Docker Compose.
- Los puertos de las bases (9042, 7687, 7474) se publican solo en `127.0.0.1`, y el equipo entra por túnel SSH. A internet no se abre nada más que SSH, y solo para la IP de André.

**Archivos de Compose**
- `infra/compose.yml`: 3 nodos de Cassandra, el consumidor y un contenedor de jobs, que corren todo el tiempo. Neo4j va en un *profile* de Compose (`analisis`), así que solo se levanta con `docker compose --profile analisis up neo4j`.
- `infra/compose.dev.yml`: la versión para la Mac, con 1 nodo de Cassandra con el mismo perfil de memoria que producción, keyspace con RF 1 y TTL de 2 h (`--ttl 7200 --gc-grace 3600`). Corre sin `sudo`. Los consumidores de la Mac nunca corren al mismo tiempo que los de la VM. Neo4j en la Mac necesita heap de 1.5G (con 1G muere al arrancar), así que no cabe junto con Cassandra en los 3.83 GiB de Docker: se prenden por turnos.
- Compose corre siempre desde la raíz del repo y sin `-f`: el `.env` de cada máquina fija `COMPOSE_FILE`.

**Python**
- Python 3.12 con `uv` y `pyproject.toml` **(propuesta)**.
- Dependencias: `cryptography`, `cassandra-driver` (o `scylla-driver` si el primero falla en arm64), `neo4j`, `httpx`, `tldextract`, `pyyaml`, `pytest` y una librería de confusables Unicode.

### 5.9 Estructura del repo

```
infra/            compose.yml, compose.dev.yml, cassandra/ y consumidor/ (Dockerfile), cql/001_ingesta.cql y 002_senales.cql,
                  init_db.py, generar_env.sh, demo_sharding.py, neo4j/ (Dockerfile y *.cypher), azure.md
ingesta/          logs.py, parser.py, modelo.py, dominios.py, store.py, conexion.py, consumidor.py, verificador.py, config.yaml
deteccion/        tokens.py, catalogo.py, detector.py, tasa_base.py, validacion.py, feeds.py, extraer_oficiales.py
procesamiento/    descargas.py, limpieza.py, estaticos.py, emisores.py, semilla_dependencias.py, senales.py, campanas.py,
                  cargar_neo4j.py
analisis/         preguntas.yaml, regimenes.yaml, consultas.cypher, consultas.cql, consultas.py, estados.py, supresion.py,
                  contrato.py, exportar_agregados.py, fugas.py, trazabilidad.py, graficas.py, y los YAML de revisión
publico/          CONTRATO.md, agregados.schema.json, agregados.ejemplo.json
pruebas/          unit/, integracion/, integracion_neo4j/, carga/, recuperacion/, fixtures/, resultados/
datos/estaticos/  FUENTES.md, descargas.json, marcas.yaml, reglas.yaml, estados.yaml, contratos_ti.yaml, plataformas.txt,
                  exclusiones_wcc.txt, oficiales_gobierno.txt, dependencias_gobmx.csv, emisores.csv,
                  poblacion_censo2020.csv, psl.dat, confusables.txt
docs/             arquitectura.md, investigacion/, prompts/, revision/, superpowers/ (specs/ y plans/)
README.md         etapas 1–5
```

## 6. Enfoques considerados

| Decisión | Opciones | Elegida | Por qué |
|---|---|---|---|
| Leer CT | CertStream (WebSocket) / solo RFC 6962 / RFC 6962 + tiled | **RFC 6962 + tiled** | CertStream no permite volver a pedir eventos. Solo RFC 6962 deja fuera a Google y Let's Encrypt. |
| Dónde corre | Oracle 12 GB gratis / Oracle 24 GB de pago / Azure for Students / todo local con ScyllaDB | **Azure for Students, 16 GB** (desde el 21-nov) | Primero se eligió Oracle 24 GB con el Free Trial y el equipo descartó Azure: según la revisión del 16-nov, el crédito del trial pagaba 4/24 hasta después del cierre. Oracle rechazó la tarjeta de André el 18-nov, y Azure for Students, con el crédito de la cuenta del ITAM, quedó como la opción sin costo. Los 16 GB alcanzaron (compuerta del 21-nov). |
| Memoria en 12 GB | A: 3 nodos de Cassandra + Neo4j bajo demanda / B: 1 nodo + 3 nodos solo para la demo / C: pagar 24 GB / reemplazar Cassandra por Postgres | **A** (decisión de André) | Cumple replicación y sharding con datos reales. C es la salida si falla la compuerta de la semana 1 (no hizo falta: pasó con 16 GB). Postgres se descarta porque la materia exige NoSQL. |
| Ingesta | Cassandra / ScyllaDB | **Cassandra 5.0.9** | Ya estaba decidido en el brief; cabe en 12 GB con heaps de 1 GB (y sobra en los 16 GB de Azure). |
| Control de accesos en Neo4j | Enterprise en evaluación / Community en solo lectura / Educator Program | **Community en solo lectura**, y Educator si el profesor acepta | La evaluación dura 30 días y no permite este uso. |
| Score | Reglas con pesos / modelo de ML | **Reglas con pesos** | Son explicables en el README, no requieren datos etiquetados para entrenar y caben en el plazo. |
| Publicación | JSON estático / API ligera | **JSON estático** | Es lo más simple y no deja nada expuesto. |
| Entregable 3 | Inferir el dominio de cada proveedor / emparejar certificados OV con `C=MX` / solo el cruce RFC ∩ 69-B | **Solo el cruce RFC ∩ 69-B** | Inferir dominios es adivinar. En la muestra no apareció ningún certificado OV mexicano. El cruce responde la pregunta útil sin adivinar. |
| Paraguas | "Fraude + corrupción" / "Huella digital del dinero público" | **Huella digital del dinero público** | CT mide fraude directamente, pero no corrupción. Prometer corrupción sería un flanco débil en la presentación. |

## 7. Ética

Reglas, incluidas las del brief del equipo:
- Solo se trabaja con metadatos de certificados.
- El tablero público muestra solo agregados (conteos, tendencias y campañas por marca), nunca listas de dominios activos ni acusaciones contra proveedores concretos.
- Nunca se visitan los sitios detectados.
- Se habla de "señales de suplantación", no de fraude confirmado.
- Para la 69-B se respeta la situación de cada contribuyente ("presunto" ≠ "definitivo"), y se aclara que "sin presencia web" no indica ilegalidad.
- Los RFC de personas físicas son datos personales (LFPDPPP, DOF del 20 de marzo de 2025) y no se publican.
- **Divulgación responsable:** las campañas activas se reportan a Google Safe Browsing y al abuse del registrar o del banco. Let's Encrypt no revoca certificados por el contenido del sitio.
- No se versionan dominios activos con señal ni los feeds de phishing. `senales` vive solo en Cassandra.

## 8. Lo que queda en manos de quien construye

- Los pesos y el umbral finales del score, calibrados con los feeds.
- Los nombres exactos de columnas y tipos CQL, siempre que respeten las claves de la tabla 5.2.
- La frecuencia del job de Neo4j y del export.
- El tamaño de bucket en `entradas`, si 65536 resulta mal.
- La librería de confusables y el formato exacto de `marcas.yaml`.
- Los diagramas de la etapa 2.

## 9. Después del curso (fuera del plan de 3 semanas)

- **OECD Anti-Corruption Research Challenge:** cierra el **8 de enero de 2027**. Artículo de 2,000 palabras en inglés con el entregable 3 y los *Public Integrity Indicators*.
- **APWG eCrime 2027:** artículo con el entregable 1, con cierre probable entre mayo y junio de 2027.
- **LACNIC/LACNOG 2027 y MICAI 2027:** presentaciones.
- Detalle y fuentes en `docs/investigacion/2026-11-15-convocatorias-y-trabajos-previos.md`.

## Anexo A. Marcas objetivo

Investigación del 15 de noviembre de 2026. ✓ = el dominio resolvía por DNS.

| Marca | Dominios oficiales | Palabras clave |
|---|---|---|
| SAT | sat.gob.mx ✓ | sat, efirma, rfc, devolucion, buzon-tributario, cfdi, constancia |
| gob.mx / CURP | gob.mx ✓, curp.gob.mx ✓, consultas.curp.gob.mx ✓, renapo.gob.mx ✓ | curp, renapo, tramite, cita |
| BBVA | bbva.mx ✓, bbva.com.mx ✓, bbvanet.com.mx ✓ | bbva, bancomer, netcash, token |
| Banorte | banorte.com ✓ | banorte, bxi |
| Santander | santander.com.mx ✓ | santander, supernet |
| Banamex | banamex.com ✓, citibanamex.com ✓ | banamex, bancanet |
| HSBC | hsbc.com.mx ✓ | hsbc |
| Scotiabank | scotiabank.com.mx ✓ | scotia |
| Banco Azteca | bancoazteca.com.mx ✓ | azteca, guardadito |
| Coppel / BanCoppel | coppel.com ✓, bancoppel.com ✓ | coppel |
| Banco del Bienestar | bancodelbienestar.fin.mx ✓ | bienestar, tarjeta |
| Programas sociales | bienestar.gob.mx ✓, programasparaelbienestar.gob.mx ✓ | pension, beca, benito-juarez, adultos-mayores, apoyo |
| Inbursa | inbursa.com ✓ | inbursa |
| Nu | nu.com.mx ✓ | nu, nubank |
| Mercado Pago / Libre | mercadopago.com.mx ✓, mercadolibre.com.mx ✓ | mercadopago, meli, envio |
| IMSS / ISSSTE / Infonavit | imss.gob.mx ✓, issste.gob.mx ✓, infonavit.org.mx ✓ | semanas, nss, credito, mi-cuenta |
| CFE | cfe.mx ✓, cfe.gob.mx ✓ | recibo, adeudo, corte |
| Telmex / Telcel | telmex.com ✓, telcel.com ✓ | recibo, puntos, saldo |
| ComprasMX | comprasmx.buengobierno.gob.mx ✓ | compranet, licitacion, proveedor |
| Banxico / SPEI | banxico.org.mx ✓, spei.org.mx ✓ | spei, cep, transferencia |

Dominios oficiales **inexistentes** (verlos en CT es una señal fuerte): `becasbenitojuarez.gob.mx`, `pensionbienestar.gob.mx`, `mibienestar.gob.mx`.

## Anexo B. Fuentes de datos

- **Lista de logs CT:** https://www.gstatic.com/ct/log_list/v3/log_list.json
- **static-ct-api:** https://c2sp.org/static-ct-api
- **SAT 69-B:** https://wu1agsprosta001.blob.core.windows.net/agsc-publicaciones/Datos_abiertos/Documents_AGAFF/Listado_completo_69-B.csv. Es CSV en Windows-1252 con 2 líneas de preámbulo; son 15,126 filas con corte al 31 de octubre de 2026 (descarga del 10-dic).
- **Contratos 2023–2026, por enlace directo:** `https://upcp-cnetservicios.buengobierno.gob.mx/norah/documentos/recursos/lck/expedientes/obtener/` + `Contratos_CompraNet_2023.csv`, `Contratos_CompraNet_2024.csv`, `Contratos_ComprasMX_2025.csv` y `Contratos_ComprasMX_2026.csv`. La página oficial es https://comprasmx.buengobierno.gob.mx/datos-abiertos
- **Población:** INEGI, Censo 2020, https://www.inegi.org.mx/contenidos/programas/ccpv/2020/tabulados/cpv2020_b_eum_01_poblacion.xlsx. Las 32 entidades están transcritas en `datos/estaticos/poblacion_censo2020.csv`.
- **Detalle de cada descarga** (fecha, licencia y hash): `datos/estaticos/FUENTES.md` y `datos/estaticos/descargas.json`.
- **Feeds de validación:**
  - OpenPhish: https://openphish.com/feed.txt (uso no comercial).
  - PhishTank: `data.phishtank.com/data/online-valid.csv`.
  - Phishing.Database: https://github.com/Phishing-Database/Phishing.Database (MIT).
