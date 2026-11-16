"""Conexión a Cassandra con el rol que corresponda a cada proceso.

Los hosts y el puerto salen de CASS_HOSTS (separados por coma) y CASS_PORT, salvo que se pasen.
Todas las operaciones usan LOCAL_QUORUM: con RF 3 toleran un nodo caído y leen lo último escrito.
"""

import os

from cassandra import ConsistencyLevel
from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import EXEC_PROFILE_DEFAULT, Cluster, ExecutionProfile, Session
from cassandra.policies import DCAwareRoundRobinPolicy, TokenAwarePolicy, WhiteListRoundRobinPolicy

DATACENTER = "dc1"


def _hosts_del_entorno() -> list[str]:
    return [h.strip() for h in os.environ.get("CASS_HOSTS", "127.0.0.1").split(",") if h.strip()]


def conectar(usuario: str, password: str, hosts: list[str] | None = None, port: int | None = None) -> Session:
    __tracebackhide__ = True  # pytest no muestra este marco: sus argumentos incluyen la contraseña
    hosts = hosts or _hosts_del_entorno()
    port = port or int(os.environ.get("CASS_PORT", "9042"))
    if hosts == ["127.0.0.1"]:
        # Desde la propia máquina (o por túnel SSH) solo se llega a 127.0.0.1: si el driver intentara
        # las IPs internas de los contenedores que descubre en system.peers, fallaría.
        balanceo = WhiteListRoundRobinPolicy(hosts)
    else:
        balanceo = TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc=DATACENTER))
    perfil = ExecutionProfile(load_balancing_policy=balanceo, consistency_level=ConsistencyLevel.LOCAL_QUORUM)
    cluster = Cluster(
        hosts,
        port=port,
        auth_provider=PlainTextAuthProvider(username=usuario, password=password),
        execution_profiles={EXEC_PROFILE_DEFAULT: perfil},
        protocol_version=5,  # Cassandra 5.0: evita la negociación y sus avisos de downgrade
    )
    return cluster.connect()
