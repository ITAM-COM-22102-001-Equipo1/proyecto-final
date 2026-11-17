"""Intenta login como <usuario> forzando a cada nodo como coordinador (WhiteListRoundRobinPolicy).
Cada ronda espera > credentials_validity (2000 ms) para que la cache no oculte el resultado."""
import argparse, logging, socket, time
from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import Cluster, ExecutionProfile, EXEC_PROFILE_DEFAULT, NoHostAvailable
from cassandra.policies import WhiteListRoundRobinPolicy
logging.basicConfig(level=logging.CRITICAL)
ap = argparse.ArgumentParser()
ap.add_argument("--usuario", default="admin_huella"); ap.add_argument("--password", default="<contraseña-de-prueba>")
ap.add_argument("--rondas", type=int, default=5); ap.add_argument("--pausa", type=float, default=2.5)
a = ap.parse_args()
nodos = {n: socket.gethostbyname(n) for n in ("cassandra-1", "cassandra-2", "cassandra-3")}
tot = {n: [0, 0] for n in nodos}
for r in range(a.rondas):
    linea = []
    for n, ip in nodos.items():
        c = Cluster([ip], port=9042, auth_provider=PlainTextAuthProvider(a.usuario, a.password),
                    execution_profiles={EXEC_PROFILE_DEFAULT: ExecutionProfile(load_balancing_policy=WhiteListRoundRobinPolicy([ip]))},
                    connect_timeout=5, protocol_version=5)
        try:
            c.connect(); tot[n][0] += 1; linea.append(f"{n}=OK")
        except NoHostAvailable as e:
            tot[n][1] += 1; linea.append(f"{n}=FALLA({str(list(e.errors.values())[0])[:70]})")
        finally:
            c.shutdown()
    print(f"ronda {r+1}: " + "  ".join(linea), flush=True)
    time.sleep(a.pausa)
print("TOTAL ok/falla por coordinador:", {n: f"{v[0]}/{v[1]}" for n, v in tot.items()}, flush=True)
