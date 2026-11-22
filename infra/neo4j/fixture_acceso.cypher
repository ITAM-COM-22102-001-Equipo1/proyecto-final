// infra/neo4j/fixture_acceso.cypher
// Grafo mínimo y permanente para pruebas/integracion_neo4j/test_neo4j_acceso.py: 5 nodos :PruebaAcceso
// en 2 componentes (1-2-3 y 4-5).
// Por qué vive en la base: los tests corren con la base en solo lectura y no pueden crearlo, y GDS solo
// intenta escribir (y choca con el solo lectura) sobre nodos reales. Con una proyección de literales,
// gds.wcc.write falla antes por otra razón ("does not support `write` execution mode", probado el 21-nov).
// Ninguna proyección de análisis usa la etiqueta :PruebaAcceso.
// Requiere la base en ESCRITURA. Idempotente.

MERGE (a:PruebaAcceso {id: 1})
MERGE (b:PruebaAcceso {id: 2})
MERGE (c:PruebaAcceso {id: 3})
MERGE (d:PruebaAcceso {id: 4})
MERGE (e:PruebaAcceso {id: 5})
MERGE (a)-[:PRUEBA_LIGA]->(b)
MERGE (b)-[:PRUEBA_LIGA]->(c)
MERGE (d)-[:PRUEBA_LIGA]->(e);

MATCH (n:PruebaAcceso) OPTIONAL MATCH (n)-[r:PRUEBA_LIGA]->()
RETURN count(DISTINCT n) AS nodos, count(r) AS relaciones;
