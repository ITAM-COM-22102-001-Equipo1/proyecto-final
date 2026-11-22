from pathlib import Path

import pytest

_INTEGRACION = Path(__file__).parent / "integracion"
_NEO4J = Path(__file__).parent / "integracion_neo4j"


def pytest_collection_modifyitems(items):
    """Lo que vive en pruebas/integracion/ necesita Cassandra y lo de pruebas/integracion_neo4j/, el Neo4j de
    producción en solo lectura: se marcan solos."""
    for item in items:
        padres = Path(item.fspath).parents
        if _INTEGRACION in padres:
            item.add_marker(pytest.mark.integration)
        if _NEO4J in padres:
            item.add_marker(pytest.mark.neo4j)
