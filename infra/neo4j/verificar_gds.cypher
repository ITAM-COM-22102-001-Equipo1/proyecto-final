// infra/neo4j/verificar_gds.cypher
// Verifica que GDS carga y que WCC separa 5 nodos en 2 componentes.
// Requiere la base en modo ESCRITURA (crea y borra 5 nodos :VerifGDS).
// Idempotente: limpia antes y despues. Si no salen 2 componentes, la ultima
// consulta lanza "/ by zero" y cypher-shell sale con codigo distinto de 0.

RETURN gds.version() AS gds_version;

MATCH (n:VerifGDS) DETACH DELETE n;

CALL gds.graph.drop('verif_gds', false) YIELD graphName
RETURN graphName AS proyeccion_previa_borrada;

CREATE (a:VerifGDS {id: 1}), (b:VerifGDS {id: 2}), (c:VerifGDS {id: 3}),
       (d:VerifGDS {id: 4}), (e:VerifGDS {id: 5}),
       (a)-[:VERIF_LIGA]->(b), (b)-[:VERIF_LIGA]->(c),
       (d)-[:VERIF_LIGA]->(e);

CALL gds.graph.project('verif_gds', 'VerifGDS', {VERIF_LIGA: {orientation: 'UNDIRECTED'}})
YIELD graphName, nodeCount, relationshipCount
RETURN graphName, nodeCount, relationshipCount;

CALL gds.wcc.stream('verif_gds') YIELD nodeId, componentId
RETURN gds.util.asNode(nodeId).id AS id, componentId
ORDER BY id;

CALL gds.wcc.stream('verif_gds') YIELD componentId
WITH count(DISTINCT componentId) AS componentes
RETURN componentes,
       CASE WHEN componentes = 2 THEN 'OK' ELSE toString(1 / 0) END AS resultado;

CALL gds.graph.drop('verif_gds') YIELD graphName
RETURN graphName AS proyeccion_borrada;

MATCH (n:VerifGDS) DETACH DELETE n;
