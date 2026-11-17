import os
import pytest
from cassandra import ConsistencyLevel
from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import EXEC_PROFILE_DEFAULT, Cluster, ExecutionProfile
from cassandra.policies import DCAwareRoundRobinPolicy, TokenAwarePolicy

PUERTO = int(os.environ.get("CASS_PORT", "9042"))
HOST = os.environ.get("CASS_HOST", "cassandra-1")


def conectar(usuario, password):
    perfil = ExecutionProfile(
        load_balancing_policy=TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc="dc1")),
        consistency_level=ConsistencyLevel.LOCAL_QUORUM,
    )
    cluster = Cluster([HOST], port=PUERTO,
                      auth_provider=PlainTextAuthProvider(usuario, password),
                      execution_profiles={EXEC_PROFILE_DEFAULT: perfil})
    return cluster.connect()


@pytest.fixture
def sesion_analista():
    s = conectar("analista", os.environ.get("CASS_ANALISTA_PASS", "<contraseña-de-prueba>"))
    yield s
    s.cluster.shutdown()


@pytest.fixture
def sesion_ingestor():
    s = conectar("ingestor", os.environ.get("CASS_INGESTOR_PASS", "<contraseña-de-prueba>"))
    yield s
    s.cluster.shutdown()
