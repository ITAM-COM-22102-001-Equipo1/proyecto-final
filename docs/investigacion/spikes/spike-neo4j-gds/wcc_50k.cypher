CALL gds.graph.drop('dom', false) YIELD graphName RETURN graphName AS previa;
CALL gds.graph.project('dom', 'Dom', {COMPARTE: {orientation: 'UNDIRECTED'}})
YIELD nodeCount, relationshipCount, projectMillis
RETURN nodeCount, relationshipCount, projectMillis;
CALL gds.wcc.stats('dom')
YIELD componentCount, componentDistribution, preProcessingMillis, computeMillis
RETURN componentCount, componentDistribution.max AS mayor, componentDistribution.p50 AS mediana, preProcessingMillis, computeMillis;
CALL gds.wcc.stream('dom') YIELD nodeId, componentId
WITH componentId, count(*) AS tam
RETURN count(*) AS componentes, max(tam) AS mayor, min(tam) AS menor;
CALL gds.wcc.mutate('dom', {mutateProperty: 'campana'})
YIELD componentCount, nodePropertiesWritten, computeMillis, mutateMillis
RETURN componentCount, nodePropertiesWritten, computeMillis, mutateMillis;
CALL gds.graph.nodeProperty.stream('dom', 'campana') YIELD nodeId, propertyValue
WITH propertyValue, count(*) AS tam
RETURN count(*) AS componentes_desde_mutate, max(tam) AS mayor;
CALL gds.graph.list('dom') YIELD memoryUsage, sizeInBytes RETURN memoryUsage, sizeInBytes;
CALL gds.wcc.stream.estimate('dom', {}) YIELD requiredMemory RETURN requiredMemory;
