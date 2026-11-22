// 50,000 nodos :Dom en 1,000 bloques de 50; 100,000 aristas dentro de cada bloque.
// Solo para compuertas de capacidad, en escritura; al terminar se borra con borrar_sintetica.cypher.
CREATE CONSTRAINT dom_id IF NOT EXISTS FOR (d:Dom) REQUIRE d.id IS UNIQUE;
UNWIND range(0, 49999) AS i CREATE (:Dom {id: i, bloque: i / 50});
UNWIND range(1, 100000) AS j
CALL (j) {
  WITH toInteger(rand() * 1000) AS bloque
  MATCH (a:Dom {id: bloque * 50 + toInteger(rand() * 50)})
  MATCH (b:Dom {id: bloque * 50 + toInteger(rand() * 50)})
  CREATE (a)-[:COMPARTE]->(b)
} IN TRANSACTIONS OF 10000 ROWS;
MATCH (n:Dom) RETURN count(n) AS nodos;
MATCH (:Dom)-[r:COMPARTE]->(:Dom) RETURN count(r) AS relaciones;
