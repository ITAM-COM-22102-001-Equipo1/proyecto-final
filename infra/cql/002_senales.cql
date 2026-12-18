-- Migración 002: señales del detector (Plan 2, Tarea 6; spec, sección 5.2).
-- Se aplica una sola vez con infra/init_db.py, igual que la 001. Las dos tablas son permanentes (sin TTL):
-- `senales` guarda todos los SANs del certificado para que el WCC de Neo4j pueda agrupar dominios aunque
-- `entradas` ya haya caducado. Los permisos vienen del keyspace (GRANT ... ON KEYSPACE ct en init_db.py).

-- Dominios que superan el umbral de mención del score (Lente 1). detectado_en = not_before del certificado: el
-- precert, el final y sus copias en los dos logs caen en la misma fila, como en por_dominio (D8).
-- nivel: «senal» desde el umbral; «mencion» entre umbral_mencion y el umbral (una marca sin segundo indicio).
-- El tablero y Neo4j cuentan cada nivel por separado.
CREATE TABLE IF NOT EXISTS ct.senales (
    marca            text,
    detectado_en     timestamp,
    dominio          text,
    tbs_sha256       blob,
    spki_sha256      blob,
    score            int,
    evidencia        frozen<map<text, int>>,
    detector_version text,
    sans             frozen<list<text>>,
    issuer_cn        text,
    validation_type  text,
    not_before       timestamp,
    not_after        timestamp,
    log_id           text,
    idx              bigint,
    estado           text,
    nivel_atribucion int,
    nivel            text,
    PRIMARY KEY ((marca), detectado_en, dominio)
) WITH CLUSTERING ORDER BY (detectado_en DESC, dominio ASC)
  AND compaction = {'class': 'UnifiedCompactionStrategy'};

-- Llaves públicas de los certificados con señal: la llave de otro certificado con señal en otro dominio suma
-- la regla llave_repetida. tbs_sha256 en la clave distingue a los dominios de un mismo certificado (no cuentan
-- entre sí); log_id e idx dicen qué bloque escribió la fila, para que repetir ese bloque no se lea a sí mismo.
CREATE TABLE IF NOT EXISTS ct.llaves_senal (
    spki_sha256 blob,
    dominio     text,
    tbs_sha256  blob,
    log_id      text,
    idx         bigint,
    PRIMARY KEY ((spki_sha256), dominio, tbs_sha256)
) WITH compaction = {'class': 'UnifiedCompactionStrategy'};
