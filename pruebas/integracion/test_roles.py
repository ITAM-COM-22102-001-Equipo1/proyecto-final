"""Control de accesos. Es de solo lectura sobre la configuración y se puede correr en la VM.

Las pruebas que vuelven a correr init_db viven en test_init_db.py, que solo corre en el nodo de desarrollo.
"""

import pytest
from cassandra import Unauthorized
from cassandra.cluster import NoHostAvailable

from ingesta.conexion import conectar

# Lo esperado se escribe a mano: si se derivara de init_db.ROLES, un cambio ahí cambiaría también la prueba.
PERMISOS = {
    "ingestor": {"MODIFY", "SELECT"},
    "analista": {"SELECT"},
    "ct_admin": {"ALTER", "AUTHORIZE", "CREATE", "DROP", "MODIFY", "SELECT", "SELECT_MASKED", "UNMASK"},
}


def test_analista_no_puede_escribir(sesion_analista, log_prueba):
    with pytest.raises(Unauthorized):
        sesion_analista.execute("INSERT INTO ct.checkpoints (log_id, next_index) VALUES (%s, 1)", (log_prueba,))


def test_analista_puede_leer(sesion_analista):
    sesion_analista.execute("SELECT log_id FROM ct.checkpoints LIMIT 1")


def test_ingestor_escribe_y_lee(sesion_ingestor, log_prueba):
    sesion_ingestor.execute("INSERT INTO ct.checkpoints (log_id, next_index) VALUES (%s, 1)", (log_prueba,))
    fila = sesion_ingestor.execute("SELECT next_index FROM ct.checkpoints WHERE log_id = %s", (log_prueba,)).one()
    assert fila.next_index == 1


def test_usuario_por_defecto_desactivado(sesion_admin):
    with pytest.raises(NoHostAvailable, match="not permitted to log in"):
        conectar("cassandra", "cassandra")
    fila = sesion_admin.execute("SELECT is_superuser, can_login FROM system_auth.roles WHERE role = 'cassandra'").one()
    assert (fila.is_superuser, fila.can_login) == (False, False)


@pytest.mark.parametrize("rol", sorted(PERMISOS))
def test_permisos_minimos_de_cada_rol(sesion_admin, rol):
    filas = sesion_admin.execute("SELECT resource, permissions FROM system_auth.role_permissions WHERE role = %s", (rol,))
    assert {f.resource: set(f.permissions) for f in filas} == {"data/ct": PERMISOS[rol]}
    fila = sesion_admin.execute("SELECT is_superuser FROM system_auth.roles WHERE role = %s", (rol,)).one()
    assert fila.is_superuser is False
