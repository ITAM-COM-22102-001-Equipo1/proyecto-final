"""Carga/conteo contra el cluster de 3 nodos (cliente DENTRO de la red de Docker, como el consumidor).

Escribe en bloques de 256 (como el worker) con prepared + execute_concurrent_with_args y el CL pedido.
Cuenta TODAS las fallas por tipo (raise_on_first_error=False) para poder reportarlas.
  python carga_c3.py escribir --filas 20000 --idx0 0 --cl LOCAL_QUORUM [--tasa 1500]
  python carga_c3.py contar --idx0 0 --hasta 40000 --cl ALL
"""
import argparse, collections, datetime as dt, json, logging, statistics, sys, time, uuid
from cassandra import ConsistencyLevel
from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import EXEC_PROFILE_DEFAULT, Cluster, ExecutionProfile
from cassandra.concurrent import execute_concurrent_with_args
from cassandra.policies import DCAwareRoundRobinPolicy, TokenAwarePolicy
from cassandra.query import UNSET_VALUE

logging.basicConfig(level=logging.ERROR)
COLS = ("log_id, bucket, idx, log_timestamp, entry_type, tbs_sha256, spki_sha256, serial, issuer_dn, issuer_cn, "
        "not_before, not_after, subject_cn, sans, key_type, validation_type, parse_error, ingest_ts, raw_b64")
LOG = "parcelyard2027h1"

def filas(n, idx0):
    ahora = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    for i in range(n):
        idx = idx0 + i
        nombre = f"sitio-de-prueba-{idx % 997:03d}-{uuid.uuid4().hex[:8]}.ejemplo.test"
        yield (LOG, idx // 65536, idx, ahora, "precert", uuid.uuid4().hex * 2, uuid.uuid4().hex * 2, uuid.uuid4().hex,
               "CN=Autoridad Certificadora de Prueba R11,O=Organizacion Ficticia de Pruebas,C=US",
               "Autoridad Certificadora de Prueba R11", ahora, ahora + dt.timedelta(days=90), nombre,
               [nombre, "www." + nombre], "ec", "DV", False, ahora, UNSET_VALUE)

def sesion(hosts, cl, usuario, pwd):
    perfil = ExecutionProfile(load_balancing_policy=TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc="dc1")),
                              consistency_level=getattr(ConsistencyLevel, cl), request_timeout=20)
    c = Cluster(hosts, port=9042, auth_provider=PlainTextAuthProvider(usuario, pwd),
                execution_profiles={EXEC_PROFILE_DEFAULT: perfil}, connect_timeout=5)
    return c, c.connect()

ap = argparse.ArgumentParser()
ap.add_argument("modo", choices=["escribir", "contar"])
ap.add_argument("--hosts", default="cassandra-1")
ap.add_argument("--cl", default="LOCAL_QUORUM")
ap.add_argument("--filas", type=int, default=20000)
ap.add_argument("--idx0", type=int, default=0)
ap.add_argument("--hasta", type=int, default=0)
ap.add_argument("--concurrencia", type=int, default=64)
ap.add_argument("--tasa", type=float, default=0, help="filas/s objetivo (0 = maxima)")
ap.add_argument("--usuario", default="ingestor"); ap.add_argument("--password", default="<contraseña-de-prueba>")
ap.add_argument("--etiqueta", default="")
a = ap.parse_args()
t_con = time.perf_counter()
cluster, s = sesion(a.hosts.split(","), a.cl, a.usuario, a.password)
t_con = time.perf_counter() - t_con
r = {"etiqueta": a.etiqueta, "modo": a.modo, "cl": a.cl, "hosts": a.hosts, "conexion_s": round(t_con, 2),
     "hosts_vistos": sorted(f"{h.address}:{'UP' if h.is_up else 'DOWN'}" for h in cluster.metadata.all_hosts())}
if a.modo == "contar":
    q = s.prepare("SELECT count(*) FROM ct.entradas WHERE log_id=? AND bucket=? AND idx>=? AND idx<?")
    total, t0 = 0, time.perf_counter()
    try:
        for b in range(a.idx0 // 65536, (a.hasta - 1) // 65536 + 1):
            total += s.execute(q, (LOG, b, max(a.idx0, b * 65536), min(a.hasta, (b + 1) * 65536)), timeout=60).one()[0]
        r.update(filas_contadas=total, esperado=a.hasta - a.idx0, segundos=round(time.perf_counter() - t0, 2))
    except Exception as e:
        r.update(error=f"{type(e).__name__}: {str(e)[:300]}")
else:
    ps = s.prepare(f"INSERT INTO ct.entradas ({COLS}) VALUES ({', '.join(['?'] * 19)})")
    datos = list(filas(a.filas, a.idx0))
    fallas, ok, lat = collections.Counter(), 0, []
    t0 = time.perf_counter()
    for b in range(0, len(datos), 256):
        tb = time.perf_counter()
        res = execute_concurrent_with_args(s, ps, datos[b:b + 256], concurrency=a.concurrencia, raise_on_first_error=False)
        for exito, x in res:
            if exito: ok += 1
            else: fallas[f"{type(x).__name__}: {str(x)[:160]}"] += 1
        lat.append((time.perf_counter() - tb) * 1000)
        if a.tasa:
            atraso = (b + 256) / a.tasa - (time.perf_counter() - t0)
            if atraso > 0: time.sleep(atraso)
    seg = time.perf_counter() - t0
    lat.sort()
    r.update(filas=a.filas, ok=ok, fallidas=sum(fallas.values()), fallas_por_tipo=dict(fallas), segundos=round(seg, 2),
             filas_por_s=round(a.filas / seg), bloque256_ms={"p50": round(statistics.median(lat), 1),
             "p95": round(lat[max(0, int(len(lat) * .95) - 1)], 1), "max": round(lat[-1], 1)})
print(json.dumps(r, ensure_ascii=False), flush=True)
cluster.shutdown()
