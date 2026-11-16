"""Sesiones contra la Cassandra de desarrollo. Se corren con:

    uv run --env-file .env pytest -m integration pruebas/integracion
"""

import os

import pytest

from ingesta.conexion import conectar


def secreto(nombre: str) -> str:
    valor = os.environ.get(nombre)
    if not valor:
        pytest.fail(f"Falta {nombre}: corre los tests con `uv run --env-file .env pytest -m integration`")
    return valor


def _sesion(usuario: str, variable: str):
    sesion = conectar(usuario, secreto(variable))
    yield sesion
    sesion.cluster.shutdown()


@pytest.fixture(scope="session")
def sesion_admin():
    yield from _sesion("admin_huella", "CASS_ADMIN_PASS")


@pytest.fixture(scope="session")
def sesion_ingestor():
    yield from _sesion("ingestor", "CASS_INGESTOR_PASS")


@pytest.fixture(scope="session")
def sesion_analista():
    yield from _sesion("analista", "CASS_ANALISTA_PASS")
