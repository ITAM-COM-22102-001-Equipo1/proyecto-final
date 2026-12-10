"""El modelo del grafo cargado en el Neo4j de producción (Plan 3, Tarea 6, Step 4).

Se corren EN LA VM, con la base en solo lectura y después de `python -m procesamiento.cargar_neo4j`:

    docker compose --profile analisis up -d --wait neo4j
    ~/.local/bin/uv run --env-file .env pytest -m neo4j pruebas/integracion_neo4j -v

Solo afirman conteos y booleanos: ningún dominio, RFC ni nombre sale en un mensaje de error.
"""

from deteccion.catalogo import cargar_catalogo
from procesamiento.cargar_neo4j import CLAVE_PROVEEDOR, CLAVES, ETIQUETAS
from pruebas.integracion_neo4j.test_neo4j_acceso import RESTRICCIONES


def consulta(driver, cypher: str, **parametros) -> list:
    return driver.execute_query(cypher, parametros, database_="neo4j").records


def test_modelo_cargado_tiene_cada_etiqueta(solo_lectura):
    vacias = [e for e in ETIQUETAS if consulta(solo_lectura, f"MATCH (n:{e}) RETURN count(n) > 0 AS hay")[0]["hay"]
              is not True]
    assert vacias == [], f"etiquetas sin nodos: {vacias}"


def test_restricciones_del_modelo(solo_lectura):
    assert len(RESTRICCIONES) == 9
    assert {e[0]: p[0] for e, p in RESTRICCIONES.values()} == CLAVES
    registros = consulta(solo_lectura, "SHOW CONSTRAINTS YIELD name, type, labelsOrTypes, properties "
                                       "RETURN name, type, labelsOrTypes, properties")
    actuales = {r["name"]: (r["type"], r["labelsOrTypes"], r["properties"]) for r in registros}
    faltan = [n for n, (et, pr) in RESTRICCIONES.items() if actuales.get(n) != ("UNIQUENESS", et, pr)]
    assert faltan == [], f"aplica infra/neo4j/esquema.cypher con la base en escritura; faltan: {faltan}"


def test_cada_imita_apunta_a_una_marca_del_catalogo(solo_lectura):
    ids = [m.id for m in cargar_catalogo().marcas]
    r = consulta(solo_lectura, "MATCH (:Dominio)-[i:IMITA]->(m:Marca) "
                               "RETURN count(i) AS imita, sum(CASE WHEN m.nombre IN $ids THEN 0 ELSE 1 END) AS fuera",
                 ids=ids)[0]
    assert r["imita"] > 0 and r["fuera"] == 0
    sueltas = consulta(solo_lectura, "MATCH (m:Marca) WHERE NOT m.nombre IN $ids RETURN count(m) AS n", ids=ids)
    assert sueltas[0]["n"] == 0


def test_ningun_proveedor_con_rfc_de_13(solo_lectura):
    # D39 (a), pendiente de André: con el RFC en claro, toda clave de :Proveedor es un RFC de persona moral (12).
    r = consulta(solo_lectura, f"MATCH (p:Proveedor) RETURN count(p) AS total, "
                               f"sum(CASE WHEN size(p.{CLAVE_PROVEEDOR}) = 12 THEN 0 ELSE 1 END) AS otros")[0]
    assert r["total"] > 0 and r["otros"] == 0
