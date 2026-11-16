Actúa como ingeniero senior de datos con experiencia operando Apache Cassandra en producción. Necesito tu opinión crítica sobre 5 decisiones de diseño antes de crear el esquema. No me des la razón por default: si una recomendación es mala, dilo y explica por qué.

## Contexto

Proyecto universitario de Bases de Datos No Relacionales (entrega de avance el 23-nov-2026). Ingiere en tiempo real logs públicos de Certificate Transparency (CT) para detectar dominios nuevos que imitan instituciones mexicanas (SAT, bancos, programas sociales, gob.mx). La rúbrica pide una base NoSQL de ingesta con replicación y sharding, optimizada para escritura; consultas puntuales de baja latencia; pruebas de carga que demuestren que no se pierden mensajes y que el sistema se recupera solo ante fallos.

- **Stream:** 2 logs de CT, ~444-470 eventos/s en total. Cada evento es una entrada del log con 17 atributos (log_id, idx, log_timestamp, entry_type x509/precert, tbs_sha256, spki_sha256, serial, issuer, not_before, not_after, subject_cn, SANs, key_type, validation_type, parse_error, ingest_ts).
- **Consumidor:** un worker en Python por log. Lee bloques de 256 entradas por índice, escribe y solo después avanza un checkpoint. La entrega es al menos una vez, así que las escrituras deben ser idempotentes.
- **Cassandra 5.0.9:** 3 nodos en Docker dentro de una sola VM ARM (Oracle A1, 4 OCPU / 24 GB durante el curso; después quizá 2 OCPU / 12 GB). Keyspace con NetworkTopologyStrategy y RF 3, LOCAL_QUORUM. Las tablas crudas tienen TTL de 24 h, TWCS con ventanas de 1 h y gc_grace de 3 h.
- **Tablas previstas:**
  - `entradas`, clave `((log_id, bucket), idx)` con bucket = idx // 65536;
  - `por_dominio`, una fila por dominio registrado (eTLD+1 con la Public Suffix List);
  - `certificates`, deduplicada por tbs_sha256;
  - `checkpoints`.
  - Después (Plan 2): `senales` y `gob_mx` sin TTL.
- **Mediciones reales (spikes en Docker, arm64):**
  - Escribir con RF1 cuesta 347-415 µs de servidor y 380-470 µs de cliente por evento.
  - Cada evento genera ~3.03 escrituras.
  - 3 nodos en una Mac usaron 1.73 núcleos a 1,500 escrituras/s.
  - Con heap 1200M y mem_limit 2g, un nodo murió por OOM: fuera del heap la JVM usa 0.5-0.7 GiB, y MaxDirectMemorySize se calcula con la RAM del host, no la del contenedor.
  - Con heap 1024M, MaxDirectMemorySize 512M, cachés de 64 MiB y mem_limit 2304m, en reposo se usan 1,709 de 2,304 MiB de memoria anónima.
  - Entre 16 y 22 % de los eventos repiten tbs_sha256 (el precert y el certificado final, o el mismo en los dos logs).
  - La tabla `certificates` se lleva ~40 % del disco y entre 1/4 y 1/3 de la CPU de escritura, y ninguna consulta planeada la lee.
  - Disco estimado: ~86 GB con RF3 y 28 h de retención efectiva.

## Las 5 decisiones

**D7. Memoria por nodo.**
- (a) heap 1024M, direct 512M, cachés de 64 MiB y mem_limit/memswap 2304m (medido);
- (b) heap 1200M con mem_limit 2560m (sin medir);
- (c) 1200M/2g y confiar en una prueba de 60 min.

Propuesta: (a), con el mismo perfil en 12 y en 24 GB.

**D8. Qué representa una fila de `por_dominio`.**
- (A) un certificado por dominio registrado, con clave `((dominio_registrado), not_before, tbs_sha256)`; es idempotente frente a reintentos, a la pareja precert/final y a los dos logs;
- (B) una aparición en el log, con `visto_en = log_timestamp` (1-4 filas por certificado).

Propuesta: (A). Nota: el dominio más frecuente acumula ~0.6-1.5 M filas al día en una partición, así que la lectura siempre va con rango y LIMIT.

**D9. Tabla `certificates`.**
- (a) quitarla y agrupar por tbs_sha256 al leer y en la limpieza de la etapa 4;
- (b) adelgazarla;
- (c) conservarla con blob, frozen y columnas `ultimo_*`.

Propuesta: (a).

**D10. Lote UNLOGGED de una sola partición para `entradas`.** Cada bloque de 256 entradas cae en un solo bucket, así que el lote es una sola mutación sin batchlog. Se midió ~25 % menos CPU en el servidor y ~20 % en el cliente.

Propuesta: sí, en lugar de 256 INSERT individuales asíncronos.

**D11. Evidencia durable desde el día 1.** Todo lo crudo caduca a las 24 h. Para poder afirmar "0 eventos perdidos" en todo el periodo, propongo:
- (a) una tabla `conteos_bucket` sin TTL (conteos y cobertura por log y bucket, escritos por un verificador continuo) y guardar `gob_mx` desde ya;
- (b) dejarlo para dentro de una semana (se pierden ~5 días);
- (c) dejarlo para el final.

Propuesta: (a).

## Qué quiero de ti

Para cada decisión (D7-D11):
1. Tu elección y una confianza de 0 a 100 %.
2. El riesgo principal de la propuesta y cómo fallaría en la práctica.
3. Si cambiarías algo del diseño de la clave o de la configuración (escribe el CQL o el parámetro exacto).

Al final:
- ¿Hay alguna interacción entre estas decisiones que se me esté escapando? Por ejemplo, TTL con lotes, TWCS con particiones grandes, lápidas, hints o repair en un solo host.
- ¿Qué medirías antes de comprometerte?

Sé concreto. Si algo depende de una versión específica de Cassandra 5.0 o del driver de Python (cassandra-driver 3.30), dilo y di cómo verificarlo.
