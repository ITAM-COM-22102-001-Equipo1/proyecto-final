// Variante que NO escribe en la base: sirve con la base en solo lectura.
// Proyecta 5 nodos (ids 1..5) en 2 grupos (1-2-3 y 4-5) desde literales.
RETURN gds.version() AS gds_version;

CALL gds.graph.drop('verif_gds_ro', false) YIELD graphName
RETURN graphName AS proyeccion_previa_borrada;

UNWIND [[1, 2], [2, 3], [4, 5]] AS arista
WITH gds.graph.project('verif_gds_ro', arista[0], arista[1], {},
                       {undirectedRelationshipTypes: ['*']}) AS g
RETURN g.graphName AS graphName, g.nodeCount AS nodeCount,
       g.relationshipCount AS relationshipCount;

CALL gds.wcc.stream('verif_gds_ro') YIELD componentId
WITH count(DISTINCT componentId) AS componentes
RETURN componentes,
       CASE WHEN componentes = 2 THEN 'OK' ELSE toString(1 / 0) END AS resultado;

CALL gds.graph.drop('verif_gds_ro') YIELD graphName
RETURN graphName AS proyeccion_borrada;
