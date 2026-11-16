import subprocess
import sys
from pathlib import Path

import pytest
from cassandra import Unauthorized
from cassandra.cluster import NoHostAvailable

from ingesta.conexion import conectar
from pruebas.integracion.conftest import secreto

RAIZ = Path(__file__).parents[2]
INIT_DB_DEV = [sys.executable, "infra/init_db.py", "--rf", "1", "--ttl", "7200", "--gc-grace", "3600"]


def test_analista_no_puede_escribir(sesion_analista):
    with pytest.raises(Unauthorized):
        sesion_analista.execute("INSERT INTO ct.checkpoints (log_id, next_index) VALUES ('x', 1)")


def test_ingestor_escribe_y_lee(sesion_ingestor):
    sesion_ingestor.execute("INSERT INTO ct.checkpoints (log_id, next_index) VALUES ('t', 1)")
    assert sesion_ingestor.execute("SELECT next_index FROM ct.checkpoints WHERE log_id='t'").one().next_index == 1
    sesion_ingestor.execute("DELETE FROM ct.checkpoints WHERE log_id='t'")


def test_usuario_por_defecto_desactivado():
    with pytest.raises(NoHostAvailable):
        conectar("cassandra", "cassandra")


def test_init_db_es_idempotente():
    """Una segunda corrida entra directo como admin_huella y termina sin errores."""
    resultado = subprocess.run(INIT_DB_DEV, cwd=RAIZ, capture_output=True, text=True)
    assert resultado.returncode == 0, resultado.stderr


def test_init_db_recrea_un_rol_borrado_sin_chocar_con_el_limite_de_contrasenas(sesion_admin):
    """Crear un rol y volver a fijar su contraseña en menos de 5 s es un error en Cassandra 5.0."""
    sesion_admin.execute("DROP ROLE IF EXISTS ct_admin")
    for _ in range(2):  # dos corridas seguidas: crear y luego no tocar
        resultado = subprocess.run(INIT_DB_DEV, cwd=RAIZ, capture_output=True, text=True)
        assert resultado.returncode == 0, resultado.stderr
    conectar("ct_admin", secreto("CASS_CTADMIN_PASS")).cluster.shutdown()
