"""Pruebas que vuelven a correr init_db con el perfil de desarrollo.

Solo corren en el nodo de desarrollo: en la VM, `init_db --rf 1 --ttl 7200` bajaría producción a una
réplica y a TTL de 2 h (revisión de la Tarea 3). La guarda las salta en cualquier otro clúster.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from ingesta.conexion import conectar
from pruebas.integracion.conftest import secreto

RAIZ = Path(__file__).parents[2]
INIT_DB_DEV = [sys.executable, "infra/init_db.py", "--rf", "1", "--ttl", "7200", "--gc-grace", "3600"]
PERMISOS_CT_ADMIN = {"ALTER", "AUTHORIZE", "CREATE", "DROP", "MODIFY", "SELECT", "SELECT_MASKED", "UNMASK"}


@pytest.fixture(autouse=True, scope="module")
def solo_en_el_nodo_de_dev(sesion_admin):
    def rf_de(ks):  # igual que rf_actual en init_db: un nodo nuevo deja system_auth en SimpleStrategy
        replicacion = sesion_admin.execute("SELECT replication FROM system_schema.keyspaces WHERE keyspace_name = %s",
                                           (ks,)).one().replication
        return replicacion.get("dc1") or replicacion.get("replication_factor")

    rf = {ks: rf_de(ks) for ks in ("ct", "system_auth")}
    t = sesion_admin.execute("SELECT default_time_to_live, gc_grace_seconds FROM system_schema.tables "
                             "WHERE keyspace_name = 'ct' AND table_name = 'entradas'").one()
    if rf != {"ct": "1", "system_auth": "1"} or (t.default_time_to_live, t.gc_grace_seconds) != (7200, 3600):
        pytest.skip("no es el nodo de desarrollo: init_db --rf 1 --ttl 7200 lo cambiaría")


def test_init_db_es_idempotente():
    """Una segunda corrida entra directo como admin_huella y no cambia nada."""
    resultado = subprocess.run(INIT_DB_DEV, cwd=RAIZ, capture_output=True, text=True)
    assert resultado.returncode == 0, resultado.stderr
    assert "admin_huella ya existe" in resultado.stdout
    assert "Migración aplicada" not in resultado.stdout
    assert "Contraseña de" not in resultado.stdout


def test_init_db_recrea_un_rol_borrado_sin_chocar_con_el_limite_de_contrasenas(sesion_admin):
    """Crear un rol y volver a fijar su contraseña en menos de 5 s es un error en Cassandra 5.0."""
    sesion_admin.execute("DROP ROLE IF EXISTS ct_admin")
    for _ in range(2):  # dos corridas seguidas: crear y luego no tocar
        resultado = subprocess.run(INIT_DB_DEV, cwd=RAIZ, capture_output=True, text=True)
        assert resultado.returncode == 0, resultado.stderr
    conectar("ct_admin", secreto("CASS_CTADMIN_PASS")).cluster.shutdown()
    fila = sesion_admin.execute("SELECT permissions FROM system_auth.role_permissions "
                                "WHERE role = 'ct_admin' AND resource = 'data/ct'").one()
    assert set(fila.permissions) == PERMISOS_CT_ADMIN
