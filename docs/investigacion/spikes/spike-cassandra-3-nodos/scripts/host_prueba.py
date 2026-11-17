"""Cliente en el HOST (Mac) contra el cluster de 3 nodos con SOLO 127.0.0.1:19042 -> cassandra-1:9042 publicado.
Variantes: default | whitelist | translator. Escribe 1,000 filas LOCAL_QUORUM y reporta hosts, tiempos y avisos."""
import collections, datetime as dt, json, logging, sys, time, uuid
from cassandra import ConsistencyLevel
from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import EXEC_PROFILE_DEFAULT, Cluster, ExecutionProfile
from cassandra.concurrent import execute_concurrent_with_args
from cassandra.policies import (AddressTranslator, DCAwareRoundRobinPolicy, TokenAwarePolicy,
                                WhiteListRoundRobinPolicy)
from cassandra.query import UNSET_VALUE

variante = sys.argv[1]
avisos = collections.Counter()
class Cuenta(logging.Handler):
    def emit(self, rec):
        avisos[f"{rec.levelname} {rec.name}: {rec.getMessage()[:150]}"] += 1
logging.getLogger().addHandler(Cuenta()); logging.getLogger().setLevel(logging.WARNING)

class TodoA127(AddressTranslator):
    def translate(self, addr): return "127.0.0.1"

lbp = (WhiteListRoundRobinPolicy(["127.0.0.1"]) if variante == "whitelist"
       else TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc="dc1")))
kw = {"address_translator": TodoA127()} if variante == "translator" else {}
t0 = time.perf_counter()
c = Cluster(["127.0.0.1"], port=19042, auth_provider=PlainTextAuthProvider("ingestor", "<contraseña-de-prueba>"),
            execution_profiles={EXEC_PROFILE_DEFAULT: ExecutionProfile(load_balancing_policy=lbp,
                                consistency_level=ConsistencyLevel.LOCAL_QUORUM, request_timeout=20)},
            connect_timeout=5, **kw)
r = {"variante": variante}
try:
    s = c.connect()
    r["conexion_s"] = round(time.perf_counter() - t0, 2)
    r["hosts"] = sorted(f"{h.endpoint}:{'UP' if h.is_up else 'DOWN'}" for h in c.metadata.all_hosts())
    ps = s.prepare("INSERT INTO ct.entradas (log_id, bucket, idx, subject_cn, raw_b64) VALUES (?, ?, ?, ?, ?)")
    filas = [("host-mac", 0, i, f"fila-{i}.ejemplo.test", UNSET_VALUE) for i in range(1000)]
    t1 = time.perf_counter()
    res = execute_concurrent_with_args(s, ps, filas, concurrency=64, raise_on_first_error=False)
    fallas = collections.Counter(f"{type(x).__name__}: {str(x)[:120]}" for ok, x in res if not ok)
    r.update(escritura_s=round(time.perf_counter() - t1, 2), ok=sum(1 for ok, _ in res if ok), fallas=dict(fallas))
    r["conteo_LQ"] = s.execute("SELECT count(*) FROM ct.entradas WHERE log_id='host-mac' AND bucket=0").one()[0]
    r["coordinadores_usados"] = sorted({str(f.coordinator_host) for f in [s.execute_async(ps, filas[0]) for _ in range(9)] if f.result() is not None or True})
except Exception as e:
    r["error"] = f"{type(e).__name__}: {str(e)[:300]}"; r["conexion_s"] = round(time.perf_counter() - t0, 2)
t2 = time.perf_counter(); c.shutdown(); r["shutdown_s"] = round(time.perf_counter() - t2, 2)
r["avisos_driver"] = dict(avisos.most_common(6))
print(json.dumps(r, ensure_ascii=False, indent=1))
