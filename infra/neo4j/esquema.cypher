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
CREATE CONSTRAINT proveedor_rfc IF NOT EXISTS FOR (n:Proveedor) REQUIRE n.rfc IS UNIQUE;
CREATE CONSTRAINT contrato_id IF NOT EXISTS FOR (n:Contrato) REQUIRE n.id IS UNIQUE;

SHOW CONSTRAINTS YIELD name, type, labelsOrTypes, properties
RETURN name, type, labelsOrTypes, properties ORDER BY name;
