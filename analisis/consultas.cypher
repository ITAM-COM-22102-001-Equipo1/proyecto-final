// Consultas de Neo4j del Plan 3 (Tarea 7). `analisis.consultas.cargar_bloques` separa el archivo por las líneas
// «// nombre:». Todas leen: la base está en solo lectura y GDS solo usa `stream` sobre una proyección en memoria.
//
// Proyección de candidatos a campaña (la misma en los dos motores, spec §5.4):
// - entran los :Certificado {con_senal: true, plataforma: false} (la bandera `plataforma` incluye exclusiones y
//   multiinquilinos), sus :Dominio por EN_CERT y sus :Llave por USA_LLAVE, sin dirección;
// - todo :Dominio {senal: true} entra, aunque solo tenga certificados de plataforma (queda solo);
// - una :Llave {compartida: true} no entra (D32/D37: el tope de 10 dominios con señal, contado al cargar sobre lo
//   leído y antes del recuento; aquí no se vuelve a contar, porque las filas rebajadas a mención ya no están);
// - por omisión no hay más topes: una :Llave tampoco entra si une más de $max_por_llave dominios con señal (null =
//   sin tope; solo para medir) o, con $excluir_llaves_de_excluidos, si aparece en algún certificado de plataforma
//   con señal (como `procesamiento.campanas.aristas`; los certificados que solo vienen de gob_mx no cuentan);
// - los certificados que solo vienen de gob_mx (con_senal: false) no entran.

// proyeccion_campanas:
CALL () {
  MATCH (d:Dominio {senal: true})
  RETURN d AS origen, null AS destino
  UNION
  MATCH (d:Dominio)-[:EN_CERT]->(c:Certificado {con_senal: true, plataforma: false})
  RETURN d AS origen, c AS destino
  UNION
  MATCH (l:Llave)<-[:USA_LLAVE]-(c:Certificado {con_senal: true, plataforma: false})
  WHERE NOT coalesce(l.compartida, false)
    AND NOT ($excluir_llaves_de_excluidos
             AND EXISTS { (l)<-[:USA_LLAVE]-(:Certificado {con_senal: true, plataforma: true}) })
  OPTIONAL MATCH (c)<-[:EN_CERT]-(d:Dominio {senal: true})
  WITH l, collect(DISTINCT c) AS certs, count(DISTINCT d) AS senales
  WHERE $max_por_llave IS NULL OR senales <= $max_por_llave
  UNWIND certs AS c
  RETURN c AS origen, l AS destino
}
WITH gds.graph.project($nombre, origen, destino, {}, {undirectedRelationshipTypes: ['*']}) AS g
RETURN g.nodeCount AS nodos, g.relationshipCount AS relaciones

// componentes_gds:
CALL gds.wcc.stream($nombre) YIELD nodeId, componentId
WITH gds.util.asNode(nodeId) AS n, componentId
WHERE n:Dominio
RETURN componentId AS componente,
       collect(CASE WHEN n.senal THEN n.nombre END) AS senal,
       sum(CASE WHEN n.senal THEN 0 ELSE 1 END) AS acompanantes

// borrar_proyeccion:
CALL gds.graph.drop($nombre, false) YIELD graphName
RETURN graphName

// dominios_senal:
MATCH (d:Dominio {senal: true})
RETURN d.nombre AS dominio

// certs_proyeccion:
MATCH (d:Dominio)-[:EN_CERT]->(c:Certificado {con_senal: true, plataforma: false})
RETURN c.tbs_sha256 AS cert, collect(DISTINCT d.nombre) AS dominios

// llaves_proyeccion:
MATCH (l:Llave)<-[:USA_LLAVE]-(c:Certificado {con_senal: true, plataforma: false})
WITH l, collect(DISTINCT c.tbs_sha256) AS certs
RETURN l.spki_sha256 AS llave, certs,
       EXISTS { (l)<-[:USA_LLAVE]-(:Certificado {con_senal: true, plataforma: true}) } AS de_excluido,
       coalesce(l.compartida, false) AS compartida

// atributos_campanas:
UNWIND $dominios AS nombre
MATCH (d:Dominio {nombre: nombre})
OPTIONAL MATCH (d)-[:IMITA]->(m:Marca)
WITH d, collect(DISTINCT m.nombre) AS marcas
OPTIONAL MATCH (d)-[:EN_CERT]->(c:Certificado {con_senal: true})
RETURN d.nombre AS dominio, marcas,
       collect(DISTINCT CASE WHEN c IS NULL THEN null
                             ELSE {cert: c.tbs_sha256, not_before: c.not_before, plataforma: c.plataforma} END) AS certs

// senales_por_ca:
MATCH (c:Certificado {con_senal: true})-[:EMITIDO_POR]->(ca:CA)
WHERE c.not_before >= $desde AND c.not_before < $hasta
RETURN ca.nombre AS ca, count(DISTINCT c) AS senales

// carga:
MATCH (c:Carga {id: "actual"})
RETURN properties(c) AS carga
