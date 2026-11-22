# Copia literal de los 3 tests del Plan 1, Tarea 3, Step 5 (solo se agregan los imports).
import pytest
from cassandra import Unauthorized
from cassandra.cluster import NoHostAvailable

from conftest import conectar


@pytest.mark.integration
def test_analista_no_puede_escribir(sesion_analista):
    with pytest.raises(Unauthorized):
        sesion_analista.execute("INSERT INTO ct.checkpoints (log_id, next_index) VALUES ('x', 1)")


@pytest.mark.integration
def test_ingestor_escribe_y_lee(sesion_ingestor):
    sesion_ingestor.execute("INSERT INTO ct.checkpoints (log_id, next_index) VALUES ('t', 1)")
    assert sesion_ingestor.execute("SELECT next_index FROM ct.checkpoints WHERE log_id='t'").one().next_index == 1


@pytest.mark.integration
def test_usuario_por_defecto_desactivado():
    with pytest.raises(NoHostAvailable):
        conectar("cassandra", "cassandra")
