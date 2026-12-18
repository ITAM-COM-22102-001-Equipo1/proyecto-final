"""Control de accesos de Neo4j Community en producción (Tarea 7b, decisión D12).

Community no tiene roles: el acceso se controla en el servidor, con contraseña obligatoria y la base `neo4j`
en solo lectura (`server.databases.read_only`, que no se puede quitar en caliente). El analista consulta y
corre GDS en modos `stream` y `mutate`, que trabajan en memoria; nada de lo que haga llega a la base.

Todo corre en sesiones de escritura (el modo por defecto del driver): así lo que bloquea es la base en solo
lectura y no el modo de la transacción. Los intentos de escritura van en transacciones explícitas que nunca se
confirman: si la base estuviera en escritura, close() las deshace y no queda nada (con `execute_query` se
confirmarían). El servidor responde Neo.ClientError.General.WriteOnReadOnlyAccessDatabase, que el driver no
reintenta (comprobado en la VM el 21-nov).
"""

import uuid

import pytest
from neo4j import GraphDatabase
from neo4j.exceptions import AuthError, Neo4jError

USUARIO = "neo4j"
SOLO_LECTURA = "No write operations are allowed on this database"
CODIGO_SOLO_LECTURA = "Neo.ClientError.General.WriteOnReadOnlyAccessDatabase"

# Las de infra/neo4j/esquema.cypher: nombre -> (etiquetas, propiedades).
RESTRICCIONES = {
    "dominio_nombre": (["Dominio"], ["nombre"]),
    "certificado_tbs_sha256": (["Certificado"], ["tbs_sha256"]),
    "ca_nombre": (["CA"], ["nombre"]),
    "marca_nombre": (["Marca"], ["nombre"]),
    "dependencia_clave": (["Dependencia"], ["clave"]),
    "proveedor_rfc": (["Proveedor"], ["rfc"]),  # D39 (a), decidida por André el 13-dic
    "contrato_id": (["Contrato"], ["id"]),
    "llave_spki": (["Llave"], ["spki_sha256"]),
    "lista69b_corte": (["Lista69B"], ["corte"]),
    "carga_id": (["Carga"], ["id"]),
}

ESCRITURAS = {
    "CREATE": "CREATE (:PruebaAcceso {id: 99})",
    "MERGE": "MERGE (:PruebaAcceso {id: 98})",
    "SET": "MATCH (n:PruebaAcceso {id: 1}) SET n.marca = 'x'",
    "DELETE": "MATCH (n:PruebaAcceso {id: 1}) DETACH DELETE n",
    "CREATE INDEX": "CREATE INDEX prueba_acceso_id IF NOT EXISTS FOR (n:PruebaAcceso) ON (n.id)",
}


def consulta(driver, cypher: str, **parametros) -> list:
    return driver.execute_query(cypher, parametros, database_="neo4j").records


def intentar_escribir(driver, cypher: str, **parametros) -> None:
    """Corre `cypher` en una transacción explícita que nunca se confirma: close() la deshace."""
    with driver.session(database="neo4j") as sesion:
        tx = sesion.begin_transaction()
        try:
            tx.run(cypher, parametros).consume()
        finally:
            tx.close()


@pytest.fixture
def proyeccion(driver):
    """Nombre único para una proyección de GDS; se borra al terminar aunque el test falle."""
    nombre = f"prueba_acceso_{uuid.uuid4().hex[:8]}"
    yield nombre
    consulta(driver, "CALL gds.graph.drop($g, false) YIELD graphName RETURN graphName", g=nombre)


def componentes(driver, nombre: str) -> int:
    return consulta(driver, "CALL gds.wcc.stream($g) YIELD componentId RETURN count(DISTINCT componentId) AS c",
                    g=nombre)[0]["c"]


def test_sin_contrasena_rechaza(neo4j_uri):
    with GraphDatabase.driver(neo4j_uri, auth=None) as d:
        with pytest.raises(AuthError):
            d.verify_connectivity()


def test_contrasena_incorrecta_rechaza(neo4j_uri):
    # Un solo intento fallido: Neo4j bloquea el usuario 5 s después de 3 seguidos.
    with GraphDatabase.driver(neo4j_uri, auth=(USUARIO, f"incorrecta-{uuid.uuid4().hex}")) as d:
        with pytest.raises(AuthError):
            d.verify_connectivity()


def test_lectura_funciona(driver):
    registros = consulta(driver, "SHOW CONSTRAINTS YIELD name, type, labelsOrTypes, properties "
                                 "RETURN name, type, labelsOrTypes, properties")
    actuales = {r["name"]: (r["type"], r["labelsOrTypes"], r["properties"]) for r in registros}
    for nombre, (etiquetas, propiedades) in RESTRICCIONES.items():
        assert actuales.get(nombre) == ("UNIQUENESS", etiquetas, propiedades), \
            f"falta la restricción {nombre}: aplica infra/neo4j/esquema.cypher con la base en escritura"
    nodos = consulta(driver, "MATCH (n:PruebaAcceso) RETURN count(n) AS n")[0]["n"]
    assert nodos == 5, "falta el fixture: aplica infra/neo4j/fixture_acceso.cypher con la base en escritura"


@pytest.mark.parametrize("cypher", ESCRITURAS.values(), ids=ESCRITURAS.keys())
def test_escritura_rechazada_en_solo_lectura(solo_lectura, cypher):
    with pytest.raises(Neo4jError, match=SOLO_LECTURA) as error:
        intentar_escribir(solo_lectura, cypher)
    assert error.value.code == CODIGO_SOLO_LECTURA


def test_gds_funciona_en_solo_lectura(solo_lectura, proyeccion):
    # Proyección de literales: GDS no lee ni escribe la base. 1-2-3 y 4-5 son 2 componentes.
    nodos = consulta(solo_lectura, "UNWIND [[1, 2], [2, 3], [4, 5]] AS a "
                                   "WITH gds.graph.project($g, a[0], a[1], {}, {undirectedRelationshipTypes: ['*']}) AS g "
                                   "RETURN g.nodeCount AS nodos", g=proyeccion)[0]["nodos"]
    assert nodos == 5
    assert componentes(solo_lectura, proyeccion) == 2


def test_gds_write_rechazado(solo_lectura, proyeccion):
    # Proyección nativa del fixture: gds.wcc.write sí intenta escribir en la base, y el solo lectura lo frena.
    nodos = consulta(solo_lectura, "CALL gds.graph.project($g, 'PruebaAcceso', "
                                   "{PRUEBA_LIGA: {orientation: 'UNDIRECTED'}}) YIELD nodeCount RETURN nodeCount",
                     g=proyeccion)[0]["nodeCount"]
    assert nodos == 5
    with pytest.raises(Neo4jError, match=SOLO_LECTURA):
        intentar_escribir(solo_lectura, "CALL gds.wcc.write($g, {writeProperty: 'componente'}) "
                                        "YIELD componentCount RETURN componentCount", g=proyeccion)
    # stream y mutate sí funcionan: trabajan sobre la proyección en memoria.
    assert componentes(solo_lectura, proyeccion) == 2
    mutadas = consulta(solo_lectura, "CALL gds.wcc.mutate($g, {mutateProperty: 'componente'}) "
                                     "YIELD nodePropertiesWritten RETURN nodePropertiesWritten",
                       g=proyeccion)[0]["nodePropertiesWritten"]
    assert mutadas == 5
    # Y nada llegó a la base.
    en_base = consulta(solo_lectura, "MATCH (n:PruebaAcceso) WHERE n.componente IS NOT NULL RETURN count(n) AS n")
    assert en_base[0]["n"] == 0


def test_community_no_tiene_roles(driver):
    # Por eso el control de accesos es del servidor. Enterprise tendría CREATE ROLE, GRANT y DENY.
    with pytest.raises(Neo4jError, match="Unsupported administration command"):
        driver.execute_query("SHOW ROLES", database_="system")
