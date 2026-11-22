"""Reproduce el estado de init_db en el orden del plan: un rol creado con system_auth en RF 1 y luego RF -> 3 sin repair.
Para cada intento: system_auth -> SimpleStrategy RF1, CREATE ROLE r_i, system_auth -> NTS dc1:3, y ALTER ROLE r_i
con el coordinador forzado a cada nodo (WhiteList). Con --fix, antes del ALTER ROLE se lee la fila con CL ALL
(read repair bloqueante a las 3 replicas)."""
import argparse, logging, socket, time
from cassandra import ConsistencyLevel
from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import Cluster, ExecutionProfile, EXEC_PROFILE_DEFAULT
from cassandra.policies import WhiteListRoundRobinPolicy
from cassandra.query import SimpleStatement
logging.basicConfig(level=logging.CRITICAL)
ap = argparse.ArgumentParser(); ap.add_argument("--intentos", type=int, default=6); ap.add_argument("--fix", action="store_true")
ap.add_argument("--prefijo", default="r"); a = ap.parse_args()
nodos = [socket.gethostbyname(n) for n in ("cassandra-1", "cassandra-2", "cassandra-3")]
def sesion(ip):
    c = Cluster([ip], port=9042, auth_provider=PlainTextAuthProvider("admin_huella", "<contraseña-de-prueba>"),
                execution_profiles={EXEC_PROFILE_DEFAULT: ExecutionProfile(load_balancing_policy=WhiteListRoundRobinPolicy([ip]),
                                    consistency_level=ConsistencyLevel.LOCAL_QUORUM, request_timeout=30)}, protocol_version=5)
    return c, c.connect()
ses = {ip: sesion(ip)[1] for ip in nodos}
s1 = ses[nodos[0]]
res = {"ok": 0, "falla": 0}
for i in range(a.intentos):
    rol = f"{a.prefijo}{i}_{int(time.time())}"
    coord = nodos[i % 3]
    s1.execute("ALTER KEYSPACE system_auth WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1}")
    s1.execute(f"CREATE ROLE {rol} WITH LOGIN = true AND PASSWORD = 'x'")
    s1.execute("ALTER KEYSPACE system_auth WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': 3}")
    time.sleep(2.5)   # roles_validity = 2000 ms
    if a.fix:
        n = ses[coord].execute(SimpleStatement(f"SELECT role FROM system_auth.roles WHERE role='{rol}'", consistency_level=ConsistencyLevel.ALL)).all()
    try:
        ses[coord].execute(f"ALTER ROLE {rol} WITH LOGIN = false")
        res["ok"] += 1; estado = "OK"
    except Exception as e:
        res["falla"] += 1; estado = f"FALLA {type(e).__name__}: {str(e)[:90]}"
    print(f"intento {i+1}: rol={rol} coordinador={coord} -> {estado}", flush=True)
    s1.execute(f"DROP ROLE IF EXISTS {rol}")
print("RESUMEN", "con fix (lectura CL ALL)" if a.fix else "orden del plan (sin repair)", res, flush=True)
