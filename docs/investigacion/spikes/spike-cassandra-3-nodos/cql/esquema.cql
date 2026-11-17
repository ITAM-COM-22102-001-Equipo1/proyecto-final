-- Esquema CORREGIDO (spike 15-nov-2026): ct.entries -> ct.entradas (ENTRIES es palabra reservada de CQL),
-- listas frozen (una lista no congelada escribe una lápida por INSERT) y orden de clustering explícito.
-- El keyspace lo crea init con el RF del argumento.

CREATE TABLE IF NOT EXISTS ct.entradas (
    log_id          text,
    bucket          int,
    idx             bigint,
    log_timestamp   timestamp,
    entry_type      text,
    tbs_sha256      text,
    spki_sha256     text,
    serial          text,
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
) WITH default_time_to_live = 86400
  AND gc_grace_seconds = 10800
  AND compaction = {'class': 'TimeWindowCompactionStrategy', 'compaction_window_unit': 'HOURS', 'compaction_window_size': 1};

CREATE TABLE IF NOT EXISTS ct.certificates (
    tbs_sha256      text PRIMARY KEY,
    spki_sha256     text,
    issuer_cn       text,
    not_before      timestamp,
    not_after       timestamp,
    sans            frozen<list<text>>,
    validation_type text,
    primer_log_id   text,
    primer_idx      bigint,
    visto_en        timestamp
) WITH default_time_to_live = 86400
  AND gc_grace_seconds = 10800
  AND compaction = {'class': 'TimeWindowCompactionStrategy', 'compaction_window_unit': 'HOURS', 'compaction_window_size': 1};

CREATE TABLE IF NOT EXISTS ct.por_dominio (
    dominio_registrado text,
    visto_en           timestamp,
    tbs_sha256         text,
    fqdn               text,
    log_id             text,
    idx                bigint,
    PRIMARY KEY ((dominio_registrado), visto_en, tbs_sha256)
) WITH CLUSTERING ORDER BY (visto_en DESC, tbs_sha256 ASC)
  AND default_time_to_live = 86400
  AND gc_grace_seconds = 10800
  AND compaction = {'class': 'TimeWindowCompactionStrategy', 'compaction_window_unit': 'HOURS', 'compaction_window_size': 1};

CREATE TABLE IF NOT EXISTS ct.senales (
    marca            text,
    detectado_en     timestamp,
    dominio          text,
    tbs_sha256       text,
    spki_sha256      text,
    score            int,
    evidencia        frozen<list<text>>,
    detector_version text,
    sans             frozen<list<text>>,
    issuer_cn        text,
    validation_type  text,
    not_before       timestamp,
    not_after        timestamp,
    log_id           text,
    idx              bigint,
    estado           text,
    nivel_atribucion text,
    PRIMARY KEY ((marca), detectado_en, dominio)
) WITH compaction = {'class': 'UnifiedCompactionStrategy'};

CREATE TABLE IF NOT EXISTS ct.gob_mx (
    dependencia      text,
    visto_en         timestamp,
    dominio          text,
    tbs_sha256       text,
    spki_sha256      text,
    evidencia        frozen<list<text>>,
    detector_version text,
    sans             frozen<list<text>>,
    issuer_cn        text,
    validation_type  text,
    not_before       timestamp,
    not_after        timestamp,
    log_id           text,
    idx              bigint,
    estado           text,
    nivel_atribucion text,
    PRIMARY KEY ((dependencia), visto_en, dominio)
) WITH compaction = {'class': 'UnifiedCompactionStrategy'};

CREATE TABLE IF NOT EXISTS ct.agregados_hora (
    metrica text,
    dia     date,
    hora    int,
    clave   text,
    valor   bigint,
    PRIMARY KEY ((metrica, dia), hora, clave)
) WITH compaction = {'class': 'UnifiedCompactionStrategy'};

CREATE TABLE IF NOT EXISTS ct.checkpoints (
    log_id      text PRIMARY KEY,
    next_index  bigint,
    tree_size   bigint,
    actualizado timestamp
);
