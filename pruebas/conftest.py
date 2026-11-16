from pathlib import Path

import pytest

_INTEGRACION = Path(__file__).parent / "integracion"


def pytest_collection_modifyitems(items):
    """Todo lo que vive en pruebas/integracion/ necesita Cassandra: se marca solo."""
    for item in items:
        if _INTEGRACION in Path(item.fspath).parents:
            item.add_marker(pytest.mark.integration)
