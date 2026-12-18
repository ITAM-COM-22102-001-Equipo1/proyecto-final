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
//
// Consulta 4 (Tarea 8): por cada :Dependencia {orden: "APF"} (de los contratos o del mapa revisado, D31), los FQDN
// distintos (EN_CERT.fqdns: solo en las relaciones de gob_mx, normalizados y sin «*.») y los certificados con
// not_before en la ventana de gob_mx de sus dominios (OPERA solo existe para las filas revisadas), y sus contratos de
// TI (2023-2026, sin ventana): contratos, proveedores distintos, proveedores con importe en MXN y suma del importe en
// MXN. Una fila más ($sin_clave) junta los dominios gob_mx sin OPERA (sin fila revisada). Los dominios estatales
// revisados tienen OPERA y no son APF: no salen aquí (van a la capa gobmx_estatal del mapa). `+ [null]` deja una
// fila por relación aunque `fqdns` venga vacío, para no perder su certificado; count(DISTINCT) no cuenta el null.
//
// Consulta 5 (Tarea 9), conjunto «Contratos APF de TI» (D40: solo la fila nacional): contratos de proveedores con
// :Proveedor.situacion_69b Definitivo o Presunto (calculada al cargar con D28 sin_reversa: Desvirtuado y Sentencia
// Favorable no cuentan), momento con c.fecha frente a :Proveedor.fecha_lista (D29: el definitivo en el DOF o la
// página del SAT; el presunto, su presunción), y el gasto total de TI (todos los :Contrato, en MXN). El cruce es
// solo por RFC (la clave de :Proveedor): los contratos de persona física no tienen GANO. Sin contratos que crucen,
// el OPTIONAL MATCH deja un solo renglón con situacion null que solo trae el gasto. El conjunto «fuera de TI» no
// está en el grafo: sale de contratos_69b_fuera_ti.csv (analisis.consultas.filas_q5_fuera_ti).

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

// consulta_4:
MATCH (dep:Dependencia {orden: "APF"})
CALL (dep) {
  OPTIONAL MATCH (dep)-[:OPERA]->(d:Dominio)
  RETURN count(DISTINCT d) AS dominios_revisados
}
CALL (dep) {
  OPTIONAL MATCH (dep)-[:OPERA]->(:Dominio)-[r:EN_CERT]->(c:Certificado)
  WHERE r.fqdns IS NOT NULL AND c.not_before >= $desde AND c.not_before < $hasta
  UNWIND coalesce(r.fqdns, []) + [null] AS f
  RETURN count(DISTINCT f) AS subdominios, count(DISTINCT c) AS certificados
}
CALL (dep) {
  OPTIONAL MATCH (c:Contrato)-[:DE]->(dep)
  OPTIONAL MATCH (p:Proveedor)-[:GANO]->(c)
  RETURN count(DISTINCT c) AS contratos_ti, count(DISTINCT p) AS proveedores_ti,
         count(DISTINCT CASE WHEN c.importe_mxn IS NOT NULL THEN p END) AS proveedores_ti_mxn,
         sum(c.importe_mxn) AS monto_ti_mxn
}
RETURN dep.clave AS clave, coalesce(dep.siglas, "") AS siglas, coalesce(dep.nombre, "") AS dependencia,
       subdominios, certificados, contratos_ti, proveedores_ti, proveedores_ti_mxn, monto_ti_mxn, dominios_revisados
UNION ALL
OPTIONAL MATCH (d:Dominio)-[r:EN_CERT]->(c:Certificado)
WHERE r.fqdns IS NOT NULL AND c.not_before >= $desde AND c.not_before < $hasta
  AND NOT EXISTS { (:Dependencia)-[:OPERA]->(d) }
UNWIND coalesce(r.fqdns, []) + [null] AS f
RETURN $sin_clave AS clave, "" AS siglas, $sin_nombre AS dependencia, count(DISTINCT f) AS subdominios,
       count(DISTINCT c) AS certificados, 0 AS contratos_ti, 0 AS proveedores_ti, 0 AS proveedores_ti_mxn,
       0 AS monto_ti_mxn, 0 AS dominios_revisados

// consulta_5:
MATCH (todos:Contrato)
WITH sum(todos.importe_mxn) AS gasto_ti
OPTIONAL MATCH (p:Proveedor)-[:GANO]->(c:Contrato)
WHERE p.situacion_69b IN ["Definitivo", "Presunto"]
WITH gasto_ti, p, c,
     CASE WHEN p IS NULL THEN null
          WHEN p.fecha_lista IS NULL THEN "sin_fecha"
          WHEN c.fecha >= p.fecha_lista THEN "despues"
          ELSE "antes" END AS momento
RETURN toLower(p.situacion_69b) AS situacion, momento, count(c) AS contratos, count(DISTINCT p) AS proveedores,
       count(DISTINCT CASE WHEN c.importe_mxn IS NOT NULL THEN p END) AS proveedores_mxn,
       sum(c.importe_mxn) AS monto_mxn, gasto_ti

// carga:
MATCH (c:Carga {id: "actual"})
RETURN properties(c) AS carga
