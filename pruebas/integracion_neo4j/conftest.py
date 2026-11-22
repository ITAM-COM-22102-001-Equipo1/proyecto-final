"""Conexión al Neo4j de producción. Los tests se corren EN LA VM, con Neo4j en solo lectura:

    docker compose --profile analisis up -d --wait neo4j
    ~/.local/bin/uv run --env-file .env pytest -m neo4j pruebas/integracion_neo4j -v

Antes, una sola vez y con la base en escritura, se aplican infra/neo4j/esquema.cypher y
infra/neo4j/fixture_acceso.cypher (infra/azure.md, sección "Neo4j").
"""

import os

import pytest
from neo4j import GraphDatabase
from neo4j.exceptions import ServiceUnavailable

URI = os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687")
USUARIO = "neo4j"   # Community no tiene roles: este usuario es el único que importa (ver test_community_no_tiene_roles)


def contrasena() -> str:
    valor = os.environ.get("NEO4J_PASS")
    if not valor:
        pytest.fail("Falta NEO4J_PASS: corre los tests con `uv run --env-file .env pytest -m neo4j`")
    return valor


@pytest.fixture(scope="session")
def neo4j_uri() -> str:
    return URI


@pytest.fixture(scope="session")
def driver():
    d = GraphDatabase.driver(URI, auth=(USUARIO, contrasena()))
    try:
        d.verify_connectivity()
    except ServiceUnavailable:
        d.close()
        pytest.fail(f"Neo4j no responde en {URI}: préndelo con `docker compose --profile analisis up -d --wait neo4j`")
    yield d
    d.close()


@pytest.fixture(scope="session")
def solo_lectura(driver):
    """El driver, pero solo si la base `neo4j` está en solo lectura.

    Los tests que intentan escribir lo usan: si alguien los corre con la base en escritura, fallan aquí antes de
    escribir nada en producción (gds.wcc.write escribe en sus propias transacciones y no se puede deshacer)."""
    registros = driver.execute_query("SHOW DATABASE neo4j YIELD access RETURN access", database_="system").records
    acceso = registros[0]["access"]
    if acceso != "read-only":
        pytest.fail(f"La base neo4j está en {acceso!r}: estos tests exigen solo lectura. "
                    "Vuelve a prenderla con `docker compose --profile analisis up -d --wait neo4j`")
    return driver
