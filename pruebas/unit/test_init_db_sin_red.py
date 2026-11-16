"""Reglas de init_db que no necesitan Cassandra."""

import pytest

from infra.init_db import validar_rf


@pytest.mark.parametrize("pedido, actual, nodos", [(1, 1, 1), (3, 1, 3), (3, 3, 3), (2, 2, 3)])
def test_rf_valido_no_sale(pedido, actual, nodos):
    validar_rf(pedido, actual, nodos)


def test_init_db_no_baja_el_rf():
    """Correr en la VM el comando de la Mac (--rf 1) bajaría producción a una réplica sin aviso."""
    with pytest.raises(SystemExit, match="no baja el RF"):
        validar_rf(1, 3, 3)


def test_init_db_no_pide_mas_replicas_que_nodos():
    with pytest.raises(SystemExit, match="sin quórum"):
        validar_rf(3, 1, 1)
