// infra/neo4j/esquema.cypher
// Esquema del grafo: una restricción de unicidad por cada nodo con clave natural del modelo del spec
// (sección 5.4). Es la propuesta del spec; si el modelo cambia en el Plan 3, cambia aquí y en
// pruebas/integracion_neo4j/test_neo4j_acceso.py (RESTRICCIONES).
// Requiere la base en ESCRITURA. Idempotente: IF NOT EXISTS.

CREATE CONSTRAINT dominio_nombre IF NOT EXISTS FOR (n:Dominio) REQUIRE n.nombre IS UNIQUE;
CREATE CONSTRAINT certificado_tbs_sha256 IF NOT EXISTS FOR (n:Certificado) REQUIRE n.tbs_sha256 IS UNIQUE;
CREATE CONSTRAINT ca_nombre IF NOT EXISTS FOR (n:CA) REQUIRE n.nombre IS UNIQUE;
CREATE CONSTRAINT marca_nombre IF NOT EXISTS FOR (n:Marca) REQUIRE n.nombre IS UNIQUE;
CREATE CONSTRAINT dependencia_clave IF NOT EXISTS FOR (n:Dependencia) REQUIRE n.clave IS UNIQUE;
// D39 (a), decidida por André el 13-dic: con (b) esta restricción pasa a n.rfc_hmac.
CREATE CONSTRAINT proveedor_rfc IF NOT EXISTS FOR (n:Proveedor) REQUIRE n.rfc IS UNIQUE;
CREATE CONSTRAINT contrato_id IF NOT EXISTS FOR (n:Contrato) REQUIRE n.id IS UNIQUE;
// Plan 3, Tarea 6: la llave pública (arista por llave del WCC) y el corte de la 69-B.
CREATE CONSTRAINT llave_spki IF NOT EXISTS FOR (n:Llave) REQUIRE n.spki_sha256 IS UNIQUE;
CREATE CONSTRAINT lista69b_corte IF NOT EXISTS FOR (n:Lista69B) REQUIRE n.corte IS UNIQUE;
// Plan 3, Tarea 6 (auditoría): un solo nodo con la configuración de la última carga.
CREATE CONSTRAINT carga_id IF NOT EXISTS FOR (n:Carga) REQUIRE n.id IS UNIQUE;

SHOW CONSTRAINTS YIELD name, type, labelsOrTypes, properties
RETURN name, type, labelsOrTypes, properties ORDER BY name;
