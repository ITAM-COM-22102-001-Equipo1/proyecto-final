// infra/neo4j/borrar_sintetica.cypher
// Borra el grafo sintético de carga_sintetica.cypher (50,000 :Dom y sus :COMPARTE) y su restricción.
// Se corre al terminar una compuerta de capacidad: la base de producción guarda solo el esquema, el
// fixture de los tests de acceso y datos reales. Para otra compuerta se vuelve a cargar (tarda segundos).
// Requiere la base en ESCRITURA. Idempotente.

MATCH (n:Dom) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 10000 ROWS;
DROP CONSTRAINT dom_id IF EXISTS;
MATCH (n:Dom) RETURN count(n) AS nodos_dom;
