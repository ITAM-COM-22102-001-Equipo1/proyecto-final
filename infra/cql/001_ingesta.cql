-- Migración 001: tablas del Plan 1 (spec, sección 5.2).
-- El keyspace `ct` lo crea infra/init_db.py con el RF del argumento, y este archivo se aplica una
-- sola vez (queda registrado en ct.migraciones). Un cambio posterior va en un archivo nuevo con ALTER.
-- Los TTL de aquí son los de producción; init_db.py los ajusta con --ttl y --gc-grace.

-- La verdad operativa por log: una fila por entrada, particionada por log y bloques de 65,536 índices.
-- Se llama `entradas` porque ENTRIES es palabra reservada de CQL.
CREATE TABLE IF NOT EXISTS ct.entradas (
    log_id          text,
    bucket          int,
    idx             bigint,
    log_timestamp   timestamp,
    entry_type      text,
    tbs_sha256      blob,
    spki_sha256     blob,
    serial          blob,
    issuer_dn       text,
    issuer_cn       text,
    not_before      timestamp,
    not_after       timestamp,
    subject_cn      text,
    sans            frozen<list<text>>,
    key_type        text,
    validation_type text,
    parse_error     boolean,
    ingest_ts       timestamp,
    raw_b64         text,
    PRIMARY KEY ((log_id, bucket), idx)
) WITH CLUSTERING ORDER BY (idx ASC)
  AND default_time_to_live = 86400
  AND gc_grace_seconds = 10800
  AND compaction = {'class': 'TimeWindowCompactionStrategy',
                    'compaction_window_unit': 'HOURS', 'compaction_window_size': '1'};

-- Consulta puntual: certificados recientes de un dominio registrado (D8). Una fila por certificado:
-- el precert, el final y sus copias en los dos logs comparten not_before y tbs_sha256.
CREATE TABLE IF NOT EXISTS ct.por_dominio (
    dominio_registrado text,
    not_before         timestamp,
    tbs_sha256         blob,
    fqdns              frozen<list<text>>,
    log_id             text,
    idx                bigint,
    log_timestamp      timestamp,
    PRIMARY KEY ((dominio_registrado), not_before, tbs_sha256)
) WITH CLUSTERING ORDER BY (not_before DESC, tbs_sha256 ASC)
  AND default_time_to_live = 86400
  AND gc_grace_seconds = 10800
  AND compaction = {'class': 'TimeWindowCompactionStrategy',
                    'compaction_window_unit': 'HOURS', 'compaction_window_size': '1'};

-- Certificados bajo *.gob.mx (Lente 2), permanentes (D11). La dependencia se resuelve al cargar a Neo4j.
CREATE TABLE IF NOT EXISTS ct.gob_mx (
    dominio_registrado text,
    fqdn               text,
    tbs_sha256         blob,
    sans               frozen<list<text>>,
    not_before         timestamp,
    not_after          timestamp,
    issuer_dn          text,
    issuer_cn          text,
    validation_type    text,
    spki_sha256        blob,
    log_id             text,
    idx                bigint,
    log_timestamp      timestamp,
    PRIMARY KEY ((dominio_registrado), fqdn, tbs_sha256)
) WITH compaction = {'class': 'UnifiedCompactionStrategy'};

-- Evidencia permanente de cobertura por bucket (D11). Valores absolutos: reprocesar escribe la misma fila.
CREATE TABLE IF NOT EXISTS ct.conteos_bucket (
    log_id          text,
    bucket          int,
    esperados       int,
    presentes       int,
    faltantes       int,
    ts_min          timestamp,
    ts_max          timestamp,
    x509            int,
    precert         int,
    parse_errors    int,
    por_emisor_tipo frozen<map<text, int>>,
    procesado_en    timestamp,
    PRIMARY KEY ((log_id), bucket)
) WITH compaction = {'class': 'UnifiedCompactionStrategy'};

-- Progreso de cada worker: hasta dónde está confirmado y desde dónde empezó.
CREATE TABLE IF NOT EXISTS ct.checkpoints (
    log_id      text PRIMARY KEY,
    next_index  bigint,
    tree_size   bigint,
    actualizado timestamp,
    inicio      bigint
);
