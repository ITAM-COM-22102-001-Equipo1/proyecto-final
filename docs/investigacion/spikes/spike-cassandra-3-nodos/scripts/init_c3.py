"""Replica de infra/init_db.py (Plan 1, Tarea 3 Step 4) para 3 nodos, corrida DENTRO de la red de Docker.

--orden plan:      cassandra -> CREATE admin_huella -> reconecta admin_huella -> ALTER system_auth RF -> desactiva cassandra -> ct
--orden corregido: cassandra -> ALTER system_auth RF -> CREATE admin_huella -> reconecta admin_huella -> desactiva cassandra -> ct
"""
import argparse, logging, os, sys, time
from cassandra import AuthenticationFailed, ConsistencyLevel
from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import EXEC_PROFILE_DEFAULT, Cluster, ExecutionProfile, NoHostAvailable
from cassandra.policies import DCAwareRoundRobinPolicy, TokenAwarePolicy

logging.basicConfig(level=logging.ERROR)
PASS = {"CASS_ADMIN_PASS": "<contraseña-de-prueba>", "CASS_INGESTOR_PASS": "<contraseña-de-prueba>",
        "CASS_ANALISTA_PASS": "<contraseña-de-prueba>", "CASS_CTADMIN_PASS": "<contraseña-de-prueba>"}
T0 = time.time()

def log(m): print(f"[{time.time()-T0:6.1f}s] {m}", flush=True)

def conectar(u, p, hosts, plazo=0.0):
    fin = time.time() + plazo
    while True:
        perfil = ExecutionProfile(load_balancing_policy=TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc="dc1")),
                                  consistency_level=ConsistencyLevel.LOCAL_QUORUM, request_timeout=60)
        c = Cluster(hosts, port=9042, auth_provider=PlainTextAuthProvider(u, p),
                    execution_profiles={EXEC_PROFILE_DEFAULT: perfil}, connect_timeout=5)
        try:
            return c, c.connect()
        except NoHostAvailable as e:
            c.shutdown()
            if time.time() >= fin:
                raise
            time.sleep(2)

def ejecutar(s, cql, params=None):
    t = time.time()
    f = s.execute_async(cql, params)
    try:
        f.result()
    except Exception as e:
        log(f"FAIL {' '.join(cql.split())[:100]} -> {type(e).__name__}: {e}"); sys.exit(2)
    log(f"OK ({time.time()-t:5.2f}s) {' '.join(cql.split())[:100]}")
    for w in (f.warnings or []): log(f"   WARN servidor: {w}")

def sentencias(path):
    texto = "\n".join(l for l in open(path, encoding="utf-8") if not l.strip().startswith("--"))
    return [x.strip() for x in texto.split(";") if x.strip()]

ap = argparse.ArgumentParser()
ap.add_argument("--rf", type=int, default=3)
ap.add_argument("--hosts", default="cassandra-1")
ap.add_argument("--orden", choices=["plan", "corregido"], default="plan")
a = ap.parse_args()
hosts = a.hosts.split(",")
alter_auth = ("ALTER KEYSPACE system_auth WITH replication = "
              f"{{'class': 'NetworkTopologyStrategy', 'dc1': {a.rf}}}")
crear_admin = ("CREATE ROLE IF NOT EXISTS admin_huella WITH SUPERUSER = true AND LOGIN = true "
               "AND PASSWORD = %(CASS_ADMIN_PASS)s")
c0, s0 = conectar("cassandra", "cassandra", hosts, plazo=120)
log("conectado como cassandra")
if a.orden == "corregido":
    ejecutar(s0, alter_auth)
    # La fila del rol 'cassandra' se escribio con RF 1 (una sola replica). Una lectura con CL ALL hace read repair
    # bloqueante y la copia a las 3 replicas, sin depender de `nodetool repair` (que init_db no puede correr).
    from cassandra.query import SimpleStatement
    t = time.time()
    filas = s0.execute(SimpleStatement("SELECT role FROM system_auth.roles WHERE role = 'cassandra'",
                                       consistency_level=ConsistencyLevel.ALL)).all()
    log(f"OK ({time.time()-t:5.2f}s) SELECT ... role='cassandra' con CL ALL -> {len(filas)} fila(s)")
ejecutar(s0, crear_admin, PASS)
c0.shutdown()
c, s = conectar("admin_huella", PASS["CASS_ADMIN_PASS"], hosts, plazo=30)
log("reconectado como admin_huella")
if a.orden == "plan":
    ejecutar(s, alter_auth)
ejecutar(s, "ALTER ROLE cassandra WITH SUPERUSER = false AND LOGIN = false")
ejecutar(s, f"CREATE KEYSPACE IF NOT EXISTS ct WITH replication = {{'class': 'NetworkTopologyStrategy', 'dc1': {a.rf}}}")
for q in sentencias("/cql/esquema.cql"):
    ejecutar(s, q)
for q in sentencias("/cql/roles.cql"):
    ejecutar(s, q, PASS if "%(" in q else None)
if a.rf > 1:
    log("RECORDATORIO: nodetool repair system_auth")
c.shutdown()
