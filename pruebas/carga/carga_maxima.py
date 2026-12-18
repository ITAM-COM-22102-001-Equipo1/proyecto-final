"""Carga máxima (spec §5.6, prueba 1): cuántas entradas por segundo escribe un consumidor que empieza muy atrasado.

Arranca un consumidor de prueba unos millones de entradas atrás de la punta de un log y lo deja leer, interpretar y
escribir sin pausa hasta alcanzarla, mientras los consumidores reales siguen trabajando. Se corre EN LA VM, desde la
raíz del repo y fuera de la sesión SSH (plan, riesgos y cómo abortar: docs/investigacion/2026-12-15-plan-carga-maxima.md):

    ~/.local/bin/uv run --env-file .env python -m pruebas.carga.carga_maxima --ensayo     # revisa todo, no escribe nada
    (nohup setsid ~/.local/bin/uv run --env-file .env python -m pruebas.carga.carga_maxima \\
        > /tmp/carga.log 2>&1 < /dev/null &)
    ~/.local/bin/uv run --env-file .env python -m pruebas.carga.carga_maxima --limpiar    # si algo quedó a medias

Qué código usa: el de producción. `Worker`, `Store`, los lectores de logs, el parser, el detector y `huecos` son los
mismos; aquí solo se envuelven para tomar el tiempo y para que escriban en otro lado.

Nunca escribe en `ct`. Tres barreras, de la más fuerte a la más débil:
1. El consumidor de prueba entra con el rol `carga_prueba`, creado para la corrida, que solo tiene permisos sobre el
   keyspace `carga`: si el código fallara, Cassandra rechaza la escritura.
2. `SesionCarga` cambia `ct.` por `carga.` en cada sentencia y rechaza cualquier otra.
3. Las sentencias de administración (crear y borrar) pasan por una lista cerrada que solo nombra `carga` y su rol.
`admin_huella` hace falta porque es el único rol que puede crear y borrar un keyspace; solo corre esa lista. El lag de
los consumidores reales se lee como `analista`, que no puede escribir.

Se detiene sola si los consumidores reales se atrasan, si falta memoria o disco, si un contenedor se cae, si deja de
ver el estado de producción o si se acaba el tiempo. Al final borra el keyspace, el rol y los snapshots pase lo que
pase: también si el reporte no se puede escribir o si la salida por pantalla se rompe. Si el proceso muere con
`kill -9`, las filas caducan solas a las 6 h (TTL_S) y `--limpiar` borra lo demás.

Sale con 0 si todo pasó, con 1 si algo no pasó o hubo un error, y con 2 si quedó algo sin borrar.
"""

import argparse
import fcntl
import os
import re
import secrets
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time
import traceback
from array import array
from collections import Counter
from contextlib import redirect_stdout, suppress
from datetime import datetime, timezone
from pathlib import Path

from cassandra.cluster import NoHostAvailable
from cassandra.query import BatchStatement, PreparedStatement

from infra.demo_sharding import NODOS, parsear_status
from infra.init_db import MIGRACIONES, replicacion, sentencias, tablas_definidas
from ingesta.consumidor import TRANSITORIOS_CASSANDRA, SinCheckpoint, Worker, es_transitorio
from ingesta.parser import ENTRADAS_POR_TILE, to_event
from ingesta.store import BUCKET, Store
from ingesta.verificador import huecos
from pruebas.carga.latencia_puntual import percentiles
from pruebas.carga.medir_tasa import resumen, ventanas
from pruebas.carga.resumir_capacidad import ANON_MAX
from pruebas.recuperacion.caida_nodo import CANDADO, contenedores, docker, iso, leer_eventos, nodetool

RAIZ = Path(__file__).resolve().parents[2]
KEYSPACE = "carga"
ROL = "carga_prueba"
TTL_S = 6 * 3600               # si la limpieza falla, las filas caducan solas
GC_GRACE_S = 3600
CADA_S = 30                    # segundos entre muestras de producción
VENTANA = 10                   # muestras (~5 min): a Elephant le caben dos ciclos de publicación, de ~2 min cada uno
VENTANA_S = (VENTANA - 1.5) * CADA_S   # lo que cubren 10 muestras a tiempo; si salen lentas, bastan menos muestras
COMPLETAS_MIN = 0.7            # de una ventana, qué parte de las muestras debe ver el atraso de todos los logs
MUESTRA_VIEJA_S = 120          # sin una muestra nueva en este tiempo nadie mira a producción: se detiene la carga
DOCKER_S = 10                  # lo más que se espera a Docker en una muestra
SIN_VER_MAX = 3                # muestras seguidas sin ver un contenedor, o sin poder leer la memoria de un nodo
LAG_MARGEN = 10_000            # atrasado = ni una sola muestra de la ventana por debajo de esto
LAG_TOPE = 150_000             # paro inmediato; la compuerta del 9-dic midió 35,501 con el consumidor al día
CIEGAS_MAX = 4                 # muestras seguidas sin ver a los consumidores reales
MEM_MIN_MB = 2_048             # la compuerta del 9-dic midió 10,170 MB disponibles como mínimo
MEM_ARRANQUE_MB = 4_096
DISCO_MAX_PCT = 70.0           # la alerta de disco del spec §5.6
BYTES_POR_ENTRADA = 3 * 664    # 664 B por evento y réplica (revisión del 16-nov, cambio [25]): cota para reservar disco
MUESTREO_FILAS = 20            # de las filas sueltas se guarda 1 tiempo de cada 20
BLOQUES_ENSAYO = 40
ALCANZADO = "alcanzó la punta del log"
LIMITE = "se acabó el tiempo"
FASES = ("antes", "carga", "después", "verificación")


class FueraDeCarga(Exception):
    """Una sentencia que no va al keyspace `carga`: se detiene todo antes de mandarla."""


class SalidaSegura:
    """Un stdout que no lanza. Si se cae la SSH (tubería rota) o se llena el disco, se pierde esa línea y no la corrida:
    la medición va en el reporte."""

    def __init__(self, destino):
        self._destino = destino

    def write(self, texto: str) -> int:
        self._intentar(self._destino.write, texto)
        return len(texto)

    def flush(self) -> None:
        self._intentar(self._destino.flush)

    def _intentar(self, hacer, *args) -> None:
        try:
            hacer(*args)
        except BrokenPipeError:   # ya nadie lee: sin esto Python lo reintenta al salir y cambia el código a 120
            with suppress(OSError, ValueError, AttributeError):
                nada = os.open(os.devnull, os.O_WRONLY)
                os.dup2(nada, self._destino.fileno())
                os.close(nada)
        except (OSError, ValueError):   # ValueError: el archivo ya está cerrado
            pass


def decir(texto: str) -> None:
    print(texto, file=SalidaSegura(sys.stdout), flush=True)


def comando_limpiar(hosts: str) -> str:
    """El comando exacto, con los mismos nodos que usó la corrida."""
    return ("~/.local/bin/uv run --env-file .env python -m pruebas.carga.carga_maxima --limpiar "
            f"--hosts {','.join(lista_de_hosts(hosts))}")


def lista_de_hosts(texto: str) -> list[str]:
    return [h.strip() for h in texto.split(",") if h.strip()]


# --- Nunca el keyspace ct --------------------------------------------------------------------------------------

def a_carga(cql: str) -> str:
    """La misma sentencia de producción, dirigida a `carga`. Rechaza la que nombre otro keyspace o ninguno."""
    nueva = re.sub(r"\bct\.", f"{KEYSPACE}.", cql)
    nombrados = set(re.findall(r"\b([A-Za-z_]\w*)\.\w", nueva))
    if nombrados != {KEYSPACE}:
        raise FueraDeCarga(f"keyspaces {sorted(nombrados)} en: {cql[:80]}")
    return nueva


def _revisada(sentencia):
    if isinstance(sentencia, str):
        return a_carga(sentencia)
    if isinstance(sentencia, PreparedStatement):
        keyspaces = {c.keyspace_name for c in sentencia.column_metadata or ()}
    else:   # un lote o una sentencia ya ligada
        keyspaces = {sentencia.keyspace}
    if keyspaces != {KEYSPACE}:
        raise FueraDeCarga(f"sentencia para {sorted(map(str, keyspaces))}")
    return sentencia


class Latencias:
    """Milisegundos desde que el driver manda una escritura hasta que 2 de 3 réplicas la confirman."""

    def __init__(self):
        self.ms = {"lote de entradas": array("d"), "fila de por_dominio": array("d")}
        self._vistas = 0

    def tipo(self, sentencia) -> str | None:
        if isinstance(sentencia, BatchStatement):
            return "lote de entradas"
        if getattr(sentencia, "query_string", "").startswith(f"INSERT INTO {KEYSPACE}.por_dominio"):
            self._vistas += 1
            return "fila de por_dominio" if self._vistas % MUESTREO_FILAS == 1 else None
        return None


class SesionCarga:
    """Una sesión del driver que solo deja pasar lo que va a `carga`, y que toma el tiempo de cada escritura."""

    def __init__(self, sesion, latencias: Latencias | None = None):
        self._sesion = sesion
        self._latencias = latencias or Latencias()

    def prepare(self, cql: str):
        return self._sesion.prepare(a_carga(cql))

    def execute(self, sentencia, parametros=None, **opciones):
        return self._sesion.execute(_revisada(sentencia), parametros, **opciones)

    def execute_async(self, sentencia, parametros=None, **opciones):
        sentencia = _revisada(sentencia)
        tipo = self._latencias.tipo(sentencia)
        inicio = time.perf_counter()
        futuro = self._sesion.execute_async(sentencia, parametros, **opciones)
        if tipo is not None:
            tiempos = self._latencias.ms[tipo]
            futuro.add_callbacks(lambda _: tiempos.append((time.perf_counter() - inicio) * 1000), lambda _: None)
        return futuro

    def submit(self, *args, **opciones):   # lo usa execute_concurrent cuando se acumulan errores
        return self._sesion.submit(*args, **opciones)


_DDL_PERMITIDO = re.compile(
    rf"CREATE KEYSPACE {KEYSPACE} WITH replication = {{[^;]*}}"
    rf"|CREATE TABLE {KEYSPACE}\.\w+ \([^;]*"
    rf"|ALTER TABLE {KEYSPACE}\.\w+ WITH [^;]*"
    rf"|CREATE ROLE {ROL} WITH PASSWORD = %s AND LOGIN = true AND SUPERUSER = false"
    rf"|GRANT (?:MODIFY|SELECT) ON KEYSPACE {KEYSPACE} TO {ROL}"
    rf"|DROP KEYSPACE IF EXISTS {KEYSPACE}"
    rf"|DROP ROLE IF EXISTS {ROL}")


def ejecutar_ddl(admin, cql: str, parametros=None) -> None:
    """Lo único que corre `admin_huella` para cambiar algo: la lista cerrada de arriba."""
    if not _DDL_PERMITIDO.fullmatch(cql):
        raise FueraDeCarga(f"sentencia de administración fuera de la lista: {cql[:80]}")
    admin.execute(cql, parametros, timeout=120)


def ddl(rf: int) -> list[str]:
    """Las tablas de producción tal como están en infra/cql/, en `carga` y con TTL corto en todas."""
    salida = [f"CREATE KEYSPACE {KEYSPACE} WITH replication = {replicacion(rf)}"]
    for archivo in sorted(MIGRACIONES.glob("[0-9][0-9][0-9]_*.cql")):
        salida += [a_carga(s).replace("CREATE TABLE IF NOT EXISTS ", "CREATE TABLE ", 1)
                   for s in sentencias(archivo.read_text())]
    return salida + [f"ALTER TABLE {KEYSPACE}.{t} WITH default_time_to_live = {TTL_S} AND gc_grace_seconds = {GC_GRACE_S}"
                     for t in sorted(tablas_definidas() - {"migraciones"})]


def crear_todo(admin) -> str:
    """Crea el keyspace, sus tablas y el rol. Devuelve la contraseña del rol, que solo vive en memoria."""
    for cql in ddl(len(NODOS)):
        ejecutar_ddl(admin, cql)
    clave = secrets.token_hex(24)
    ejecutar_ddl(admin, f"CREATE ROLE {ROL} WITH PASSWORD = %s AND LOGIN = true AND SUPERUSER = false", (clave,))
    for permiso in ("MODIFY", "SELECT"):
        ejecutar_ddl(admin, f"GRANT {permiso} ON KEYSPACE {KEYSPACE} TO {ROL}")
    permisos = {f.resource: set(f.permissions) for f in admin.execute(
        "SELECT resource, permissions FROM system_auth.role_permissions WHERE role = %s", (ROL,))}
    if permisos != {f"data/{KEYSPACE}": {"MODIFY", "SELECT"}}:
        raise FueraDeCarga(f"{ROL} tiene permisos que no debe: {permisos}")
    return clave


def existe_keyspace(admin) -> bool:
    return admin.execute("SELECT keyspace_name FROM system_schema.keyspaces WHERE keyspace_name = %s",
                         (KEYSPACE,)).one() is not None


def existe_rol(admin) -> bool:
    return admin.execute("SELECT role FROM system_auth.roles WHERE role = %s", (ROL,)).one() is not None


def snapshots_de_carga(texto: str) -> int:
    """Cuántos snapshots de `carga` lista `nodetool listsnapshots` (una columna de cada línea es el keyspace)."""
    return sum(KEYSPACE in linea.split() for linea in texto.splitlines())


def esquema_acordado(texto: str) -> bool:
    """`nodetool describecluster`: una sola versión del esquema, con los 3 nodos en ella. Un nodo que no responde sale
    aparte, como UNREACHABLE, y entonces no hay acuerdo."""
    versiones = re.findall(r"^\s*[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}: \[(.*)\]", texto, re.M)
    return len(versiones) == 1 and set(NODOS.values()) <= {ip.strip() for ip in versiones[0].split(",")}


def limpiar(admin, nodetool=nodetool, *, dormir=time.sleep, intentos: int = 5) -> list[str]:
    """Borra lo que creó la prueba y comprueba que ya no esté. Nunca lanza: devuelve lo que no pudo borrar.

    Cassandra guarda un snapshot de cada tabla al borrarla; sin `clearsnapshot`, el disco no se libera. Un nodo lento
    puede aplicar el borrado, y crear su snapshot, después que los otros: por eso se espera a que los 3 tengan el mismo
    esquema y los snapshots se quitan dos veces, con 30 s en medio.
    """
    def keyspace():
        ejecutar_ddl(admin, f"DROP KEYSPACE IF EXISTS {KEYSPACE}")
        return not existe_keyspace(admin)

    def rol():
        ejecutar_ddl(admin, f"DROP ROLE IF EXISTS {ROL}")
        return not existe_rol(admin)

    def snapshots(nodo):
        nodetool(nodo, "clearsnapshot", "--all", "--", KEYSPACE, timeout=300)
        return snapshots_de_carga(nodetool(nodo, "listsnapshots", timeout=300)) == 0

    def acuerdo():
        return esquema_acordado(nodetool("cassandra-1", "describecluster", timeout=60))

    def listo(que: str, paso, intentos: int, espera: float) -> bool:
        for intento in range(1, intentos + 1):
            try:
                if paso():
                    return True
                detalle = "todavía no"
            except Exception as e:  # noqa: BLE001 - se reintenta y se sigue con lo demás
                detalle = f"{type(e).__name__}: {str(e)[:150]}"
            decir(f"limpieza: {que}, intento {intento} de {intentos}: {detalle}")
            if intento < intentos:
                dormir(espera)
        return False

    quedo = [que for que, paso in ((f"el keyspace {KEYSPACE}", keyspace), (f"el rol {ROL}", rol))
             if not listo(que, paso, intentos, 5)]
    if not listo("el mismo esquema en los 3 nodos", acuerdo, 12, 10):
        quedo.append("comprobar que los 3 nodos aplicaron el borrado")
    for n in NODOS:
        listo(f"los snapshots en {n}, primera pasada", lambda n=n: snapshots(n), 1, 0)
    dormir(30)
    return quedo + [que for n in NODOS if not listo(que := f"los snapshots en {n}", lambda n=n: snapshots(n), intentos, 5)]


# --- El consumidor de prueba: el Worker real, con cronómetro ---------------------------------------------------

class Medidas:
    """Lo que se mide de la carga. `confirmaciones` guarda (segundo, entradas) cada vez que avanza el checkpoint."""

    def __init__(self, inicio: int, reloj=time.monotonic):
        self.inicio = self.confirmado = inicio
        self.reloj, self._t0 = reloj, reloj()
        self.confirmaciones: list[tuple[float, int]] = []
        self.leer_s = self.escribir_s = 0.0
        self.bloques_ms = array("d")
        self.contadores: Counter[str] = Counter()

    def segundos(self) -> float:
        return self.reloj() - self._t0

    def confirmar(self, next_index: int) -> None:
        self.confirmaciones.append((self.segundos(), next_index - self.confirmado))
        self.confirmado = next_index


class LogMedido:
    def __init__(self, log, medidas: Medidas):
        self.log, self.medidas, self.log_id = log, medidas, log.log_id

    def tree_size(self) -> int:
        return self.log.tree_size()

    def fetch(self, start: int, tree_size: int):
        inicio = time.perf_counter()
        try:
            return self.log.fetch(start, tree_size)
        finally:
            self.medidas.leer_s += time.perf_counter() - inicio


class StoreMedido:
    def __init__(self, store, medidas: Medidas):
        self.store, self.medidas = store, medidas
        self.get_checkpoint, self.crear_checkpoint = store.get_checkpoint, store.crear_checkpoint

    def write_block(self, eventos) -> dict:
        inicio = time.perf_counter()
        try:
            conteos = self.store.write_block(eventos)
        finally:
            segundos = time.perf_counter() - inicio
            self.medidas.escribir_s += segundos
        self.medidas.bloques_ms.append(segundos * 1000)
        self.medidas.contadores["parse_errors"] += sum(e.parse_error for e in eventos)
        for tabla in ("por_dominio", "errores_detector"):
            self.medidas.contadores[tabla] += conteos.get(tabla, 0)
        return conteos

    def save_checkpoint(self, log_id: str, next_index: int, tree_size: int) -> None:
        inicio = time.perf_counter()
        self.store.save_checkpoint(log_id, next_index, tree_size)
        self.medidas.escribir_s += time.perf_counter() - inicio
        self.medidas.confirmar(next_index)


class WorkerDeCarga(Worker):
    """El Worker de producción, que además termina: al alcanzar al log, al acabarse el tiempo, si la última muestra de
    producción ya es vieja (`edad`, en segundos) o ante un error que no se arregla reintentando (el de producción lo
    reintenta sin fin, porque ahí nadie más va a leer ese bloque)."""

    def __init__(self, log, store, *, parar: threading.Event, limite_s: float, edad=lambda: 0.0, **opciones):
        super().__init__(log, store, **opciones)
        self.parar, self.limite_s, self.edad, self._empezo = parar, limite_s, edad, self.reloj()
        self.motivo: str | None = None
        self.transitorios: Counter[str] = Counter()
        self._cabeza_fresca = False

    def _refrescar_tree_size(self) -> None:
        super()._refrescar_tree_size()
        self._cabeza_fresca = True

    def _terminar(self, motivo: str) -> int:
        self.motivo = motivo
        self.parar.set()
        return 0

    def run_once(self) -> int:
        if self.reloj() - self._empezo >= self.limite_s:
            return self._terminar(LIMITE)
        if (edad := self.edad()) > MUESTRA_VIEJA_S:   # el vigía se quedó esperando a algo: nadie ve a producción
            return self._terminar(f"sin muestra de producción desde hace {edad:.0f} s")
        self._cabeza_fresca = False
        try:
            procesadas = super().run_once()
            if procesadas == 0 and not self._cabeza_fresca:
                # El worker solo relee la cabeza al acabarse lo que conocía: en un log por tiles llega al último tile,
                # incompleto, con la cabeza de hace una hora. Eso no es haber alcanzado al log: se relee y se sigue.
                procesadas = super().run_once()
        except SinCheckpoint:
            raise
        except Exception as e:
            if es_transitorio(e):
                self.transitorios[type(e).__name__] += 1
            else:
                self._terminar(f"error que no se arregla solo: {type(e).__name__}")
            raise   # run_forever lo registra y espera, igual que en producción
        if procesadas == 0 and self._cabeza_fresca and self.lag < ENTRADAS_POR_TILE:
            return self._terminar(ALCANZADO)
        return procesadas


def verificar(sesion, log_id: str, desde: int, hasta: int, *, seguir=lambda: True, dormir=time.sleep) -> dict:
    """Cuenta en LOCAL_QUORUM los índices de [desde, hasta) que sí están, partición por partición, con el mismo
    `huecos` del verificador de producción. `completa` es falso si `seguir()` pidió detenerse a la mitad."""
    v = {"esperados": 0, "encontrados": 0, "huecos": 0, "buckets": 0, "completa": True}
    for bucket in range(desde // BUCKET, (hasta - 1) // BUCKET + 1) if hasta > desde else ():
        if not seguir():
            return {**v, "completa": False}
        lo, hi = max(desde, bucket * BUCKET), min(hasta, (bucket + 1) * BUCKET)
        for intento in range(5):
            try:
                faltan = len(huecos(sesion, log_id, lo, hi))
                break
            except TRANSITORIOS_CASSANDRA:
                if intento == 4:
                    raise
                dormir(5)
        v["esperados"] += hi - lo
        v["encontrados"] += hi - lo - faltan
        v["huecos"] += faltan
        v["buckets"] += 1
    return v


# --- Producción: lo que se vigila, solo con lecturas -----------------------------------------------------------

def parsear_cpu(texto: str) -> list[int]:
    """Primera línea de /proc/stat: user, nice, system, idle, iowait, irq, softirq y steal, en tics."""
    return [int(x) for x in texto.splitlines()[0].split()[1:9]]


def porcentaje_cpu(antes: list[int], despues: list[int]) -> tuple[float, float]:
    """(us + sy + st, st) en % del host entre dos lecturas: la misma medida de la compuerta de capacidad."""
    user, nice, system, idle, iowait, irq, softirq, steal = (b - a for a, b in zip(antes, despues))
    ocupado = user + nice + system + irq + softirq + steal
    total = ocupado + idle + iowait
    return (100 * ocupado / total, 100 * steal / total) if total else (0.0, 0.0)


def parsear_mem(texto: str) -> int:
    """MemAvailable de /proc/meminfo, en MB."""
    return int(re.search(r"^MemAvailable:\s+(\d+) kB", texto, re.M).group(1)) // 1024


def leer_cpu() -> list[int]:
    return parsear_cpu(Path("/proc/stat").read_text())


def leer_maquina(cgroups: dict[str, Path]) -> dict:
    """`anon_max` es None si no se pudo leer la memoria de ningún nodo: no medir no es lo mismo que medir 0."""
    disco = shutil.disk_usage("/")
    anon = {}
    for nodo, ruta in cgroups.items():
        try:
            anon[nodo] = int(re.search(r"^anon (\d+)", ruta.read_text(), re.M).group(1))
        except (OSError, AttributeError):   # el cgroup desaparece con el contenedor
            pass
    return {"mem_mb": parsear_mem(Path("/proc/meminfo").read_text()), "disco_pct": 100 * disco.used / disco.total,
            "anon_max": max(anon.values(), default=None), "sin_memoria": [n for n in cgroups if n not in anon]}


def estados_docker(ids: dict[str, str]) -> dict[str, dict | None]:
    """{servicio: estado} con un solo `docker inspect`. None = no se ve: ese contenedor ya no existe o Docker no
    respondió a tiempo."""
    try:
        texto = docker("inspect", "-f", "{{.Id}} {{.RestartCount}} {{.State.Running}} {{.State.OOMKilled}}",
                       *ids.values(), timeout=DOCKER_S)
    except subprocess.CalledProcessError as e:   # si falta uno, Docker imprime los demás y sale con 1
        texto = e.stdout or ""
    except (subprocess.SubprocessError, OSError):
        texto = ""
    vistos = {}
    for partes in map(str.split, texto.splitlines()):
        if len(partes) == 4 and partes[1].isdigit():
            vistos[partes[0]] = {"reinicios": int(partes[1]), "corriendo": partes[2] == "true", "oom": partes[3] == "true"}
    # `docker compose ps` da el id corto y `docker inspect` el completo
    return {s: next((e for completo, e in vistos.items() if completo.startswith(i)), None) for s, i in ids.items()}


def cgroups_de(ids: dict[str, str]) -> dict[str, Path]:
    """Dónde lee el host la memoria anónima de cada nodo (la misma ruta de muestrear_capacidad.sh)."""
    return {n: Path(f"/sys/fs/cgroup/system.slice/docker-{docker('inspect', '-f', '{{.Id}}', ids[n]).strip()}.scope/"
                    "memory.stat") for n in NODOS}


class Produccion:
    """Una muestra del estado de producción. Lee `ct.checkpoints` como `analista`; nunca escribe."""

    def __init__(self, sesion, logs_ct: dict, ids: dict[str, str], cgroups: dict[str, Path]):
        self.sesion, self.logs_ct, self.cgroups = sesion, logs_ct, cgroups
        estados = estados_docker(ids)
        if sin_ver := [s for s, e in estados.items() if e is None]:   # sin estado inicial no se sabría si se cae
            sys.exit(f"Docker no dijo cómo están {', '.join(sin_ver)}: no se creó nada")
        self.ids = {s: ids[s] for s, e in estados.items() if e["corriendo"]}
        self.reinicios = {s: estados[s]["reinicios"] for s in self.ids}
        self._cpu = leer_cpu()

    def muestra(self) -> dict:
        cabezas = {}
        for log_id, log in self.logs_ct.items():
            try:
                cabezas[log_id] = log.cabeza()
            except Exception:  # noqa: BLE001, S110 - el lag de ese log queda en None
                pass
        confirmados = {f.log_id: f.next_index for f in self.sesion.execute("SELECT log_id, next_index FROM ct.checkpoints")}
        lag = {log_id: max(0, cabezas[log_id][0] - confirmados[log_id])
               if log_id in cabezas and log_id in confirmados else None for log_id in self.logs_ct}
        estados = estados_docker(self.ids)
        caidos = [s for s, e in estados.items()
                  if e and (not e["corriendo"] or e["oom"] or e["reinicios"] != self.reinicios[s])]
        antes, self._cpu = self._cpu, leer_cpu()
        cpu, st = porcentaje_cpu(antes, self._cpu)
        return {"cabezas": cabezas, "lag": lag, "caidos": caidos, "sin_ver": [s for s, e in estados.items() if e is None],
                "cpu": cpu, "st": st, **leer_maquina(self.cgroups)}


def revisar_ct(sesion, logs, desde: datetime) -> dict:
    """Qué le pasó a la ingesta real desde `desde`, por log: los buckets que contó su verificador, cuántas entradas
    faltaron y qué avisos dejó su consumidor. Solo lecturas, como `analista`; None es que no se pudo leer."""
    corte = desde.astimezone(timezone.utc).replace(tzinfo=None)   # el driver entrega las fechas en UTC, sin zona
    salida = {}
    for log_id in logs:
        filas = [f for f in sesion.execute(
            "SELECT esperados, faltantes, procesado_en FROM ct.conteos_bucket WHERE log_id = %s", (log_id,))
            if f.procesado_en is not None and f.procesado_en >= corte]
        try:
            avisos = Counter(f"{e['evento']} {e.get('tipo', '')}".strip() for e in leer_eventos(docker(
                "compose", "logs", "--no-log-prefix", "--since", iso(desde), f"consumidor-{log_id}", timeout=DOCKER_S * 3))
                if e.get("nivel") in ("WARN", "ERROR"))
        except (subprocess.SubprocessError, OSError):
            avisos = None
        salida[log_id] = {"buckets": len(filas), "esperados": sum(f.esperados for f in filas),
                          "faltantes": sum(f.faltantes for f in filas), "avisos": avisos}
    return salida


def _ciega(m: dict) -> bool:
    return not m.get("lag") or any(v is None for v in m["lag"].values())


def ventana(muestras: list[dict]) -> list[dict]:
    """Las últimas muestras que cubren ~5 min (`t` es el reloj al terminar cada una), o [] si todavía no hay tantas."""
    for i in range(len(muestras) - 1, -1, -1):
        if muestras[-1]["t"] - muestras[i]["t"] >= VENTANA_S:
            return muestras[i:]
    return []


def motivo_de_atraso(muestras: list[dict]) -> str | None:
    """Los consumidores reales se están quedando atrás: mucho pendiente de golpe, o pendiente que ya no baja."""
    recientes = ventana(muestras)
    for log_id, lag in (muestras[-1].get("lag") or {}).items():
        if lag is not None and lag > LAG_TOPE:
            return f"{log_id} tiene {lag:,} entradas pendientes (tope {LAG_TOPE:,})"
        serie = [(x.get("lag") or {}).get(log_id) for x in recientes]
        if serie and all(v is not None and v > LAG_MARGEN for v in serie):
            return f"{log_id} lleva {len(serie)} muestras seguidas con más de {LAG_MARGEN:,} entradas pendientes"
    return None


def _sin_ver(m: dict) -> list[str]:
    return [*m["sin_ver"], *(f"la memoria de {n}" for n in m["sin_memoria"])]


def motivo_de_paro(muestras: list[dict]) -> str | None:
    """Por qué hay que soltar la máquina ya, o None. Ante la duda (no se ve producción), también se para."""
    m = muestras[-1]
    if len(muestras) >= CIEGAS_MAX and all(_ciega(x) for x in muestras[-CIEGAS_MAX:]):
        return f"{CIEGAS_MAX} muestras seguidas sin ver el atraso de los consumidores reales"
    if "error" in m:
        return None
    if m["caidos"]:
        return f"se cayó o se reinició: {', '.join(m['caidos'])}"
    ultimas = muestras[-SIN_VER_MAX:]
    if len(ultimas) == SIN_VER_MAX:
        if nunca := [x for x in _sin_ver(m) if all("error" in u or x in _sin_ver(u) for u in ultimas)]:
            return f"{SIN_VER_MAX} muestras seguidas sin ver {', '.join(nunca)}"
    if m["mem_mb"] < MEM_MIN_MB:
        return f"la memoria disponible bajó a {m['mem_mb']:,} MB (mínimo {MEM_MIN_MB:,})"
    if m["anon_max"] is not None and m["anon_max"] >= ANON_MAX:
        return f"un nodo de Cassandra llegó a {m['anon_max'] / 2**30:.2f} GiB de memoria anónima (tope 1.9)"
    if m["disco_pct"] >= DISCO_MAX_PCT:
        return f"el disco llegó a {m['disco_pct']:.1f} % (tope {DISCO_MAX_PCT:g} %)"
    return motivo_de_atraso(muestras)


def recuperados(muestras: list[dict]) -> bool:
    """Todos los consumidores reales tocaron la punta de su log (o casi) en la última ventana. Al menos 7 de cada 10
    muestras de la ventana deben haber visto a todos: una sola buena entre nueve ciegas no prueba nada."""
    recientes = ventana(muestras)
    vistas = [x["lag"] for x in recientes if not _ciega(x)]
    if not vistas or len(vistas) < COMPLETAS_MIN * len(recientes):
        return False
    return all(min(x[log_id] for x in vistas) <= LAG_MARGEN for log_id in vistas[-1])


class Vigia:
    """Toma una muestra de producción cada CADA_S en un hilo aparte y levanta `parar` si algo se sale de lo previsto."""

    def __init__(self, tomar):
        self.tomar = tomar
        self.muestras: list[dict] = []
        self.fase = FASES[0]
        self.medidas: Medidas | None = None
        self.motivo: str | None = None        # por qué se detuvo esta fase
        self.corte: str | None = None         # una señal o una falla del vigía: vale para todo lo que sigue
        self.parar, self.cortar, self._fin = threading.Event(), threading.Event(), threading.Event()
        self._ultima = time.monotonic()
        self._hilo = threading.Thread(target=self._ciclo, daemon=True)

    def edad(self) -> float:
        """Segundos desde que terminó la última muestra. El hilo puede estar vivo y atorado en una que no acaba."""
        return time.monotonic() - self._ultima

    def una(self) -> dict:
        empezo = time.monotonic()
        try:
            m = self.tomar()
        except Exception as e:  # noqa: BLE001 - una muestra fallida no tira la prueba; varias seguidas la detienen
            m = {"error": type(e).__name__}
        self._ultima = time.monotonic()
        m = {"ts": iso(datetime.now(timezone.utc)), "t": self._ultima, "tardo_s": self._ultima - empezo, **m,
             "fase": self.fase}
        if self.fase == "carga" and self.medidas is not None:
            m["s"], m["confirmado"] = self.medidas.segundos(), self.medidas.confirmado
        self.muestras.append(m)
        motivo = motivo_de_paro(self.muestras)
        if motivo and not self.parar.is_set():
            self.motivo = motivo
            self.parar.set()
        return m

    def _ciclo(self) -> None:
        try:
            while not self._fin.is_set():
                m = self.una()
                decir(f"{m['ts']} {m['fase']}: " + (m["error"] if "error" in m else
                      f"cpu {m['cpu']:.0f} % mem {m['mem_mb']:,} MB disco {m['disco_pct']:.1f} % lag {m['lag']}")
                      + (f" confirmadas {m['confirmado'] - self.medidas.inicio:,}" if "confirmado" in m else ""))
                self._fin.wait(max(1.0, CADA_S - m["tardo_s"]))
        except BaseException as e:   # sin nadie mirando a producción no hay carga
            self.cortar_todo(f"el vigía falló: {type(e).__name__}")
            raise

    def start(self) -> None:
        self._hilo.start()

    def terminar(self) -> None:
        self._fin.set()
        if self._hilo.is_alive():
            self._hilo.join(timeout=120)

    def cortar_todo(self, motivo: str) -> None:
        """Una señal o una falla del vigía: se termina el bloque en curso, se salta lo que falta y se limpia."""
        self.motivo = self.corte = motivo
        self.cortar.set()
        self.parar.set()

    def cambiar_fase(self, fase: str) -> None:
        self.fase = fase
        self.motivo = None
        self.parar.clear()
        if self.cortar.is_set():   # se revisa al final: la señal pudo llegar a la mitad de este cambio
            self.motivo = self.corte
            self.parar.set()

    def de_fase(self, fase: str) -> list[dict]:
        return [m for m in self.muestras if m["fase"] == fase]

    def esperar(self, segundos: float, listo) -> None:
        """Hasta que listo() sea verdad, pasen los segundos o llegue una señal."""
        limite = time.monotonic() + segundos
        while not listo() and time.monotonic() < limite and not self.cortar.wait(1):
            pass


def revisar(args, admin, ids: dict[str, str], log, logs_reales, conectados: int, cgroups: dict[str, Path]) -> list[str]:
    """Todo lo que tiene que ser cierto antes de crear nada. Solo lecturas. Vacío = se puede empezar."""
    problemas = []
    estados = parsear_status(nodetool("cassandra-1", "status", "ct"))
    if len(estados) != len(NODOS) or any(e != "UN" for e, _ in estados.values()):
        problemas.append(f"no están los {len(NODOS)} nodos UN: {({ip: e for ip, (e, _) in estados.items()})}")
    hosts = lista_de_hosts(args.hosts)
    if conectados != len(hosts):
        problemas.append(f"el driver solo llega a {conectados} de {len(hosts)} nodos; si la VM no alcanza las IPs internas, "
                         "usa --hosts 127.0.0.1 (todo entra por cassandra-1)")
    necesarios = (*NODOS, *(f"consumidor-{x}" for x in logs_reales), "verificador")
    corriendo = {s for s, e in estados_docker(ids).items() if e and e["corriendo"]}
    if faltan := [s for s in necesarios if s not in corriendo]:
        problemas.append(f"no están corriendo: {', '.join(faltan)}")
    if "neo4j" in corriendo:
        problemas.append("Neo4j está prendido: apágalo (docker compose --profile analisis stop neo4j) para no mezclar cargas")
    if existe_keyspace(admin) or existe_rol(admin):
        problemas.append(f"quedó algo de una corrida anterior (keyspace {KEYSPACE} o rol {ROL}): {comando_limpiar(args.hosts)}")
    maquina = leer_maquina(cgroups)
    if maquina["mem_mb"] < MEM_ARRANQUE_MB:
        problemas.append(f"hay {maquina['mem_mb']:,} MB de memoria disponible; hacen falta {MEM_ARRANQUE_MB:,}")
    if maquina["anon_max"] is None or maquina["sin_memoria"]:
        problemas.append(f"no se puede leer la memoria de {', '.join(maquina['sin_memoria']) or 'ningún nodo'}: "
                         "el tope de 1.9 GiB no serviría")
    disco = shutil.disk_usage("/")
    previsto = 100 * (disco.used + 2 * args.atraso * BYTES_POR_ENTRADA) / disco.total   # 2 ×: el log crece mientras tanto
    if previsto >= DISCO_MAX_PCT:
        problemas.append(f"el disco llegaría a {previsto:.0f} % (tope {DISCO_MAX_PCT:g} %)")
    if log.tree_size() <= args.atraso:
        problemas.append(f"{log.log_id} tiene menos de {args.atraso:,} entradas")
    return problemas


# --- Cálculos y reporte ----------------------------------------------------------------------------------------

def por_minuto(confirmaciones: list[tuple[float, int]]) -> list[dict]:
    """Entradas confirmadas en cada minuto desde que empezó la carga. El último se divide entre lo que duró."""
    if not confirmaciones:
        return []
    final = confirmaciones[-1][0]
    ultimo = int(final // 60)
    entradas = Counter()
    for segundo, n in confirmaciones:
        entradas[int(segundo // 60)] += n
    return [{"minuto": m + 1, "entradas": entradas[m], "completo": m < ultimo,
             "por_s": entradas[m] / (60 if m < ultimo else max(final - 60 * ultimo, 1))} for m in range(ultimo + 1)]


def llegada_real(muestras: list[dict]) -> dict[str, float]:
    """Cuántas entradas por segundo crece cada log, con el método de medir_tasa.py (README, sección 1.12)."""
    lecturas = [{"log_id": log_id, "tree_size": tamano, "sth_ms": ms}
                for m in muestras for log_id, (tamano, ms) in m.get("cabezas", {}).items()]
    return {log_id: r["media"] for log_id, r in resumen(ventanas(lecturas)).items()}


def criterios(d: dict) -> list[tuple[str, bool, str]]:
    v, muestras = d["verificacion"], [m for m in d["muestras"] if "error" not in m]
    total = d["medidas"].confirmado - d["medidas"].inicio
    despues = [m for m in d["muestras"] if m["fase"] == "después"]
    maximos = ", ".join(f"{x} {max((m['lag'][x] for m in muestras if m['lag'][x] is not None), default=0):,}"
                        for x in d["logs"])
    caidos = sorted({s for m in muestras for s in m["caidos"]})
    # Un reinicio no se borra del contador de Docker: basta verlos a todos una vez después de la carga.
    contenedores_vistos, memoria_vista = (any(m["fase"] in FASES[2:] and not m[campo] for m in muestras)
                                          for campo in ("sin_ver", "sin_memoria"))
    errores = d["medidas"].contadores["errores_detector"]
    ct = d["ct"]
    todas = d["muestras"]
    atraso = next((x for i in range(len(todas)) if (x := motivo_de_atraso(todas[:i + 1]))), None)
    mem, disco = min(m["mem_mb"] for m in muestras), max(m["disco_pct"] for m in muestras)
    anon = max((m["anon_max"] for m in muestras if m["anon_max"] is not None), default=None)
    return [
        ("El consumidor de prueba alcanzó la punta del log", d["motivo"] == ALCANZADO, f"terminó porque {d['motivo']}"
         if d["motivo"] in (ALCANZADO, LIMITE) else f"se detuvo: {d['motivo']}"),
        ("El consumidor de prueba no perdió ninguna entrada (índices contiguos, en LOCAL_QUORUM)",
         bool(v) and v["completa"] and v["huecos"] == 0 and v["esperados"] == total > 0,
         f"{v['encontrados']:,} de {v['esperados']:,} índices en {v['buckets']} particiones; {v['huecos']:,} huecos"
         + ("" if v["completa"] else "; se interrumpió antes de terminar") if v else f"No se verificó: {d['sin_verificar']}"),
        ("El detector trabajó sin errores", d["detector"] is not None and errores == 0,
         "apagado: el ritmo no es el de producción" if d["detector"] is None else
         f"{errores:,} certificados con error" + ("; con errores el ritmo no es el de producción" if errores else "")),
        ("Los consumidores reales siguieron al día",
         atraso is None and recuperados(despues), (f"{atraso}; " if atraso else "")
         + f"máximo de entradas pendientes: {maximos}"),
        ("La ingesta real no perdió ninguna entrada, según su verificador",
         bool(ct) and sum(x["buckets"] for x in ct.values()) > 0 and not any(x["faltantes"] for x in ct.values()),
         f"{sum(x['faltantes'] for x in ct.values()):,} faltantes en {sum(x['buckets'] for x in ct.values()):,} buckets "
         "contados durante la prueba" if ct else f"no se midió: {d['sin_ct']}"),
        ("Ningún contenedor se cayó ni se reinició", not caidos and contenedores_vistos,
         ", ".join(caidos) or ("ninguno" if contenedores_vistos else "no se midió: después de la carga no se vio a todos")),
        ("Memoria y disco dentro de los límites",
         mem >= MEM_MIN_MB and disco < DISCO_MAX_PCT and anon is not None and memoria_vista and anon < ANON_MAX,
         f"memoria disponible mínima {mem:,} MB; disco máximo {disco:.1f} %; nodo de Cassandra más lleno: {_gib(anon)}"
         + ("" if memoria_vista else "; después de la carga no se pudo leer la de todos")),
        ("No quedó nada de la prueba en Cassandra", d["quedo"] == [],
         "pendiente" if d["quedo"] is None else "falta borrar: " + ", ".join(d["quedo"]) if d["quedo"]
         else f"borrados el keyspace `{KEYSPACE}`, el rol `{ROL}` y sus snapshots"),
    ]


def _o_raya(valor, formato: str = ",.1f") -> str:
    return "—" if valor is None else format(valor, formato)


def _gib(valor: int | None) -> str:
    return "no se midió" if valor is None else f"{valor / 2**30:.2f} GiB"


def reporte(d: dict) -> str:
    filas, medidas, logs = criterios(d), d["medidas"], d["logs"]
    total = medidas.confirmado - medidas.inicio
    segundos = medidas.confirmaciones[-1][0] if medidas.confirmaciones else 0.0
    ritmo = total / segundos if segundos else 0.0
    minutos = por_minuto(medidas.confirmaciones)
    enteros = [f["por_s"] for f in minutos if f["completo"]]
    llegada = llegada_real(d["muestras"])
    suma = sum(llegada.values()) if set(llegada) == set(logs) else None
    s = [f"# Carga máxima: {d['nombre']}\n",
         f"Un consumidor de prueba empezó {d['atraso']:,} entradas atrás de la punta de `{d['log']}` y leyó, interpretó y "
         f"escribió sin pausa. Mientras tanto, los {len(logs)} consumidores reales siguieron trabajando en la misma "
         f"máquina. La prueba escribió en su propio keyspace, `{KEYSPACE}` (RF {len(NODOS)}, las mismas tablas), nunca en "
         "`ct`. Usó el código de producción: el mismo lector, el mismo parser, el mismo detector "
         f"({d['detector'] or 'apagado'}) y las mismas escrituras en `LOCAL_QUORUM`.\n",
         "| Criterio | Resultado | Detalle |\n|---|---|---|",
         *[f"| {c} | {'pasa' if ok else '**no pasa**'} | {x} |" for c, ok, x in filas],
         f"\n**Veredicto: {'aprobada' if all(ok for _, ok, _ in filas) else 'no aprobada'}.**\n"]
    if d["quedo"]:
        s.append(f"**Falta limpiar.** En la VM: `{comando_limpiar(d['hosts'])}`. Mientras tanto, las filas caducan solas a "
                 f"las {TTL_S // 3600} h.\n")

    s.append("## Qué tan rápido escribió\n")
    s.append("| Medida | Valor |\n|---|---|")
    s.append(f"| Entradas confirmadas | {total:,} |")
    s.append(f"| Tiempo | {segundos / 60:.1f} min |")
    s.append(f"| **Entradas por segundo, en toda la corrida** | **{ritmo:,.1f}** |")
    s.append(f"| Minuto completo más lento / mediano / más rápido | {_o_raya(min(enteros, default=None))} / "
             f"{_o_raya(statistics.median(enteros) if enteros else None)} / {_o_raya(max(enteros, default=None))} |")
    s.append(f"| Llegada real de `{d['log']}` durante la prueba | {_o_raya(llegada.get(d['log']))} entradas/s |")
    s.append(f"| Veces la llegada de ese log | {_o_raya(ritmo / llegada[d['log']] if llegada.get(d['log']) else None)} |")
    s.append(f"| Llegada real de los {len(logs)} logs juntos | {_o_raya(suma)} entradas/s |")
    s.append(f"| Veces la llegada de los {len(logs)} logs juntos | {_o_raya(ritmo / suma if suma else None)} |")
    s.append(f"| Certificados que no se pudieron interpretar | {medidas.contadores['parse_errors']:,} |")
    s.append(f"| Errores del detector | {medidas.contadores['errores_detector']:,} |")
    s.append("\nUna entrada cuenta cuando Cassandra confirmó todas sus escrituras y el checkpoint avanzó. La llegada se "
             "mide con la hora firmada de cada cabeza del log, igual que en la sección 1.12 del README.\n")
    if segundos:
        resto = max(0.0, segundos - medidas.leer_s - medidas.escribir_s)
        s.append("En qué se fue el tiempo del consumidor, que hace una cosa a la vez:\n")
        s.append("| Parte | % del tiempo |\n|---|---|")
        for nombre, parte in (("Pedir el bloque al log y separarlo en entradas", medidas.leer_s),
                              ("Buscar señales, escribir en Cassandra y esperar la confirmación", medidas.escribir_s),
                              ("Interpretar los certificados y lo demás", resto)):
            s.append(f"| {nombre} | {100 * parte / segundos:.1f} |")

    s.append("\n## Cuánto tarda una escritura\n")
    s.append("| Escritura | Medidas | p50 (ms) | p95 (ms) | p99 (ms) | Máximo (ms) |\n|---|---|---|---|---|---|")
    for nombre, tiempos in (("Lote de `entradas` (hasta 256 filas)", d["latencias"].ms["lote de entradas"]),
                            (f"Fila de `por_dominio` (1 de cada {MUESTREO_FILAS})", d["latencias"].ms["fila de por_dominio"]),
                            ("Bloque completo", medidas.bloques_ms)):
        p = percentiles(tiempos) if len(tiempos) > 1 else {}
        s.append(f"| {nombre} | {len(tiempos):,} | "
                 + " | ".join(_o_raya(p.get(x), ",.2f") for x in ("p50", "p95", "p99", "max")) + " |")
    s.append("\nDesde que el cliente manda la escritura hasta que 2 de 3 réplicas la confirman; incluye la espera dentro del "
             "cliente, que manda hasta 64 a la vez. El bloque completo incluye al detector y sus lecturas.\n")

    s.append("## Los consumidores reales\n")
    s.append("Entradas pendientes: la punta del log menos lo último confirmado en `ct.checkpoints`. Elephant publica a "
             "saltos, así que su pendiente sube y baja aunque vaya al día; por eso importa que el mínimo vuelva a ~0.\n")
    s.append("| Log | " + " | ".join(f"{f}: mín / mediana / máx" for f in FASES) + " |")
    s.append("|---|" + "---|" * len(FASES))
    for x in logs:
        celdas = []
        for fase in FASES:
            serie = [m["lag"][x] for m in d["muestras"] if m["fase"] == fase and m.get("lag") and m["lag"][x] is not None]
            celdas.append(f"{min(serie):,} / {statistics.median(serie):,.0f} / {max(serie):,}" if serie else "—")
        s.append(f"| {x} | " + " | ".join(celdas) + " |")
    if d["ct"]:
        s.append("\nLo que el verificador de producción contó en `ct` desde que empezó la prueba, y los avisos (`WARN` y "
                 "`ERROR`) que dejó cada consumidor. Un error transitorio se reintenta: no es una pérdida.\n")
        s.append("| Log | Buckets contados | Faltantes | Avisos del consumidor |\n|---|---|---|---|")
        for x, c in d["ct"].items():
            avisos = "no se pudieron leer" if c["avisos"] is None else ", ".join(
                f"{nombre}: {n:,}" for nombre, n in sorted(c["avisos"].items())) or "ninguno"
            s.append(f"| {x} | {c['buckets']:,} | {c['faltantes']:,} | {avisos} |")
        s.append("\nUn bucket que tardó más de 24 horas en llenarse sale con faltantes que no lo son: sus primeras filas "
                 "caducaron antes del conteo.")

    s.append("\n## La máquina\n")
    s.append("| Fase | Muestras | CPU: mediana / máx (%) | CPU que quitó el host, máx (%) | Memoria disponible, mín (MB) "
             "| Nodo de Cassandra más lleno | Disco, máx (%) |\n|---|---|---|---|---|---|---|")
    for fase in FASES:
        ms = [m for m in d["muestras"] if m["fase"] == fase and "error" not in m]
        if ms:
            cpu = [m["cpu"] for m in ms]
            s.append(f"| {fase} | {len(ms)} | {statistics.median(cpu):.0f} / {max(cpu):.0f} | {max(m['st'] for m in ms):.1f} "
                     f"| {min(m['mem_mb'] for m in ms):,} "
                     f"| {_gib(max((m['anon_max'] for m in ms if m['anon_max'] is not None), default=None))} "
                     f"| {max(m['disco_pct'] for m in ms):.1f} |")
    ciegas = sum(_ciega(m) for m in d["muestras"])
    s.append(f"\nUna muestra cada ~{CADA_S} s; {ciegas} de {len(d['muestras'])} salieron incompletas. La más lenta tardó "
             f"{max(m['tardo_s'] for m in d['muestras']):.0f} s.\n")

    s.append("## Errores que reintentó el consumidor de prueba\n")
    s.append("\n".join(f"- {tipo}: {n}" for tipo, n in sorted(d["transitorios"].items())) or "Ninguno.")

    s.append("\n## Minuto a minuto\n")
    s.append("| Minuto | Entradas | Entradas/s | Le faltaban | CPU (%) | Memoria (MB) | "
             + " | ".join(f"Pendientes {x}" for x in logs) + " |")
    s.append("|---|---|---|---|---|---|" + "---|" * len(logs))
    for f in minutos:
        m = next((m for m in reversed(d["muestras"]) if "error" not in m and int(m.get("s", -60) // 60) == f["minuto"] - 1), None)
        cabeza = (m or {}).get("cabezas", {}).get(d["log"])
        falta = max(0, cabeza[0] - m["confirmado"]) if cabeza else None
        s.append(f"| {f['minuto']}{'' if f['completo'] else ' (incompleto)'} | {f['entradas']:,} | {f['por_s']:,.1f} | "
                 f"{_o_raya(falta, ',')} | {_o_raya(m and m['cpu'], '.0f')} | {_o_raya(m and m['mem_mb'], ',')} | "
                 + " | ".join(_o_raya(m and m["lag"][x], ",") for x in logs) + " |")

    s.append("\n## Qué no dice esta prueba\n")
    s.append("- Es el máximo de **un** consumidor, que lee y escribe en serie. No es el techo de Cassandra.\n"
             "- El consumidor de prueba, los reales y los 3 nodos comparten una sola máquina: compiten por la misma CPU.\n"
             "- Solo se cuentan los índices de `entradas`, en `carga` y en `ct`. `por_dominio` depende de que el bloque "
             "completo se confirme.\n"
             "- De `ct` solo se sabe lo que el verificador alcanzó a contar: los buckets que no se habían llenado al "
             "terminar no entran.\n"
             "- Las señales que salieron aquí no valen: el keyspace empezó vacío y el detector no vio la historia de cada "
             "dominio. Solo corrió para que el costo fuera el real.")
    return "\n".join(s) + "\n"


# --- La corrida ------------------------------------------------------------------------------------------------

def revisar_argumentos(atraso: int, minutos: float, despues: float) -> None:
    if atraso < 100_000:
        raise ValueError("--atraso: al menos 100,000 entradas; con menos no hay ni dos minutos que medir")
    if minutos <= 0 or (minutos + despues + 60) * 60 > TTL_S:
        raise ValueError(f"--minutos: mayor que 0, y la corrida con una hora de margen debe caber en el TTL de {TTL_S // 3600} h")
    if despues < (minimo := (VENTANA + 2) * CADA_S / 60):
        raise ValueError(f"--despues: al menos {minimo:g} min; con menos no hay muestras para saber si producción se "
                         "repuso, y la prueba nunca verificaría lo que escribió")


def inicio_atrasado(log, atraso: int) -> tuple[int, int]:
    """(índice donde empieza, alineado a un bloque de 256; tamaño del log)."""
    tamano = log.tree_size()
    inicio = max(0, tamano - atraso)
    return inicio - inicio % ENTRADAS_POR_TILE, tamano


def ensayo(args, admin, log, vigia: Vigia, ids: dict, logs_reales, conectados: int, cgroups: dict) -> int:
    """Todo menos escribir: revisa las condiciones, vigila un minuto y lee unos bloques para estimar la duración."""
    problemas = revisar(args, admin, ids, log, logs_reales, conectados, cgroups)
    decir(f"{KEYSPACE}: {len(ddl(len(NODOS)))} sentencias para crearlo, revisadas y sin enviar")
    vigia.start()
    vigia.esperar(120, lambda: len(vigia.muestras) >= 3)
    vigia.terminar()
    buenas = [m for m in vigia.muestras if not _ciega(m)]
    if not buenas:
        problemas.append(f"no se pudo ver el atraso de los consumidores reales: {vigia.muestras[-1:]}")
    elif vigia.motivo:
        problemas.append(f"producción no está en condiciones: {vigia.motivo}")
    idx, tamano = inicio_atrasado(log, args.atraso)
    ahora, entradas, empezo = datetime.now(timezone.utc), 0, time.perf_counter()
    for _ in range(BLOQUES_ENSAYO):
        bloque = log.fetch(idx + entradas, tamano)
        if not bloque:
            break
        entradas += len([to_event(r, log.log_id, ahora) for r in bloque])
    ritmo = entradas / (time.perf_counter() - empezo)
    decir(f"lectura e interpretación, sin escribir: {entradas:,} entradas a {ritmo:,.0f} entradas/s")
    for p in problemas:
        decir(f"PROBLEMA: {p}")
    decir("ensayo terminado: no se escribió nada; " + (f"{len(problemas)} problema(s)" if problemas else "se puede correr"))
    return 1 if problemas else 0


def _escribir_reporte(d: dict, salida: Path) -> Exception | None:
    """No lanza: la limpieza no puede depender del reporte. Devuelve el error, para decirlo al final."""
    try:
        salida.write_text(reporte(d))
    except Exception as e:  # noqa: BLE001
        decir(f"no se pudo escribir {salida}: {type(e).__name__}: {str(e)[:150]}")
        return e
    return None


def correr(args, inicio: datetime, admin, conectar_carga, log, vigia: Vigia, salida: Path, *, mirar_ct, detector=None,
           nodetool=nodetool, dormir=time.sleep) -> int:
    """La corrida, con una salida por pantalla que no lanza: el Worker de producción escribe una línea por bloque."""
    with redirect_stdout(SalidaSegura(sys.stdout)):
        return _correr(args, inicio, admin, conectar_carga, log, vigia, salida, mirar_ct, detector, nodetool, dormir)


def _correr(args, inicio, admin, conectar_carga, log, vigia, salida, mirar_ct, detector, nodetool, dormir) -> int:
    """Antes, carga, después, verificación y limpieza. La limpieza corre pase lo que pase."""
    d = {"nombre": salida.stem, "log": log.log_id, "atraso": args.atraso, "detector": getattr(detector, "version", None),
         "latencias": Latencias(), "verificacion": None, "sin_verificar": "", "quedo": None, "muestras": vigia.muestras,
         "hosts": args.hosts, "ct": None, "sin_ct": "la prueba se cortó antes"}
    base = error = None
    tocado = False
    vigia.start()
    try:
        minimo = max(VENTANA, int(args.base * 60 / CADA_S))
        vigia.esperar(2 * minimo * CADA_S, lambda: len(vigia.muestras) >= minimo)
        if vigia.motivo or not recuperados(vigia.muestras):
            sys.exit(f"{vigia.motivo or 'los consumidores reales no están al día'}: no se creó nada")
        d["logs"] = sorted(next(m["lag"] for m in reversed(vigia.muestras) if m.get("lag")))

        tocado = True   # antes de crear: si falla a la mitad, se limpia igual
        base = conectar_carga(crear_todo(admin))
        sesion = SesionCarga(base, d["latencias"])
        store = Store(sesion, detector=detector)
        desde, tamano = inicio_atrasado(log, args.atraso)
        if not store.crear_checkpoint(log.log_id, desde, tamano):
            raise FueraDeCarga("el checkpoint de prueba ya existía")
        d["medidas"] = medidas = Medidas(desde)
        worker = WorkerDeCarga(LogMedido(log, medidas), StoreMedido(store, medidas), parar=vigia.parar,
                               limite_s=args.minutos * 60, edad=vigia.edad)
        vigia.medidas = medidas
        vigia.cambiar_fase("carga")
        worker.run_forever(vigia.parar)
        d["motivo"], d["transitorios"] = worker.motivo or vigia.motivo, worker.transitorios

        vigia.cambiar_fase("después")
        vigia.esperar(args.despues * 60, lambda: recuperados(vigia.de_fase("después")))
        if not vigia.cortar.is_set():
            try:
                d["ct"] = mirar_ct(inicio)
            except Exception as e:  # noqa: BLE001 - sin este dato el reporte sale igual, y lo dice
                d["sin_ct"] = f"no se pudo leer ({type(e).__name__})"
        if vigia.cortar.is_set():
            d["sin_verificar"] = vigia.motivo
        elif not recuperados(vigia.de_fase("después")):
            d["sin_verificar"] = f"en {args.despues:g} min no se vio a los consumidores reales al día"
        else:
            vigia.cambiar_fase("verificación")
            d["sin_verificar"] = "la verificación falló con un error (ver la salida del script)"
            fin = store.get_checkpoint(log.log_id)[0]
            d["verificacion"] = verificar(sesion, log.log_id, desde, fin,
                                          seguir=lambda: not vigia.parar.is_set() and vigia.edad() <= MUESTRA_VIEJA_S)
    except BaseException as e:  # noqa: BLE001 - primero se limpia; el error se lanza al final
        error = e
    senales = _ignorar_senales() if tocado else {}
    vigia.terminar()
    sin_reporte = _escribir_reporte(d, salida) if "motivo" in d else None   # ya: si algo corta la limpieza, quedó la medición
    if tocado:
        d["quedo"] = limpiar(admin, nodetool, dormir=dormir)
        if "motivo" in d:
            sin_reporte = _escribir_reporte(d, salida)   # otra vez, con la limpieza; si faltaba disco, ya hay
    if base is not None and hasattr(base, "cluster"):
        base.cluster.shutdown()
    for s, manejador in senales.items():
        signal.signal(s, manejador)
    error = error or sin_reporte
    if d["quedo"]:   # manda sobre cualquier otro error: hay algo que borrar en producción
        if error is not None:
            decir("".join(traceback.format_exception(error)))
        decir(f"FALTA BORRAR: {', '.join(d['quedo'])}. Corre: {comando_limpiar(args.hosts)}")
        return 2
    if error is not None:
        raise error
    aprobada = all(ok for _, ok, _ in criterios(d))
    decir(f"listo: {salida}; veredicto: {'aprobada' if aprobada else 'no aprobada'}")
    return 0 if aprobada else 1


SENALES = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)


def _ignorar_senales() -> dict:
    return {s: signal.signal(s, signal.SIG_IGN) for s in SENALES}


def nodos_conectados(sesion, esperados: int, espera_s: float = 15) -> int:
    """A cuántos nodos abrió conexión el driver. Si a uno no se llega por su IP, nunca aparece."""
    limite = time.monotonic() + espera_s
    while len(sesion.get_pool_state()) < esperados and time.monotonic() < limite:
        time.sleep(0.5)
    return len(sesion.get_pool_state())


def main(argv: list[str] | None = None) -> int:
    from deteccion.detector import cargar_detector
    from ingesta.conexion import conectar
    from ingesta.logs import cargar_logs, cliente_por_defecto

    cliente = cliente_por_defecto()
    cliente.timeout = 10   # un log que no contesta no debe dejar ciego al vigía medio minuto
    logs_vigia, logs_prueba = cargar_logs(client=cliente), cargar_logs()   # un cliente HTTP para cada hilo
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--log", default="elephant2027h1", choices=sorted(logs_prueba))
    parser.add_argument("--atraso", type=int, default=3_000_000, help="entradas atrás de la punta donde empieza")
    parser.add_argument("--minutos", type=float, default=120, help="tope de la carga; después se verifica y se limpia")
    parser.add_argument("--base", type=float, default=5, help="minutos de producción sola antes de empezar")
    parser.add_argument("--despues", type=float, default=10, help="minutos máximos para que producción vuelva a lo normal")
    parser.add_argument("--hosts", default=",".join(NODOS.values()), help="nodos, igual que los consumidores reales")
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--ensayo", action="store_true", help="revisa todo y no escribe nada")
    modo.add_argument("--limpiar", action="store_true", help=f"solo borra {KEYSPACE}, {ROL} y sus snapshots")
    args = parser.parse_args(argv)
    try:
        revisar_argumentos(args.atraso, args.minutos, args.despues)
    except ValueError as e:
        parser.error(str(e))
    os.chdir(RAIZ)   # docker compose toma COMPOSE_FILE del .env de la raíz
    candado = open(CANDADO, "w")   # el mismo de caida_nodo.py: una sola prueba a la vez en la VM
    try:
        fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(f"Ya hay otra prueba corriendo ({CANDADO}): no se tocó nada")

    hosts = lista_de_hosts(args.hosts)
    admin = conectar("admin_huella", os.environ["CASS_ADMIN_PASS"], hosts)
    if args.limpiar:
        _ignorar_senales()
        quedo = limpiar(admin)
        admin.cluster.shutdown()
        decir(f"falta borrar: {', '.join(quedo)}" if quedo else f"no queda nada de {KEYSPACE}")
        return 2 if quedo else 0

    def conectar_carga(clave: str):
        for intento in range(1, 6):   # el rol recién creado puede tardar unos segundos en valer en los 3 nodos
            try:
                return conectar(ROL, clave, hosts)
            except NoHostAvailable:
                if intento == 5:
                    raise
                time.sleep(3)

    analista = conectar("analista", os.environ["CASS_ANALISTA_PASS"], hosts)
    try:
        ids = contenedores()
        cgroups = cgroups_de(ids)
        vigia = Vigia(Produccion(analista, logs_vigia, ids, cgroups).muestra)
        for s in SENALES:
            signal.signal(s, lambda n, _marco: vigia.cortar_todo(f"señal {n}"))
        log, conectados = logs_prueba[args.log], nodos_conectados(analista, len(hosts))
        if args.ensayo:
            return ensayo(args, admin, log, vigia, ids, tuple(logs_vigia), conectados, cgroups)
        if problemas := revisar(args, admin, ids, log, tuple(logs_vigia), conectados, cgroups):
            sys.exit("No se creó nada:\n- " + "\n- ".join(problemas))
        inicio = datetime.now(timezone.utc)
        salida = RAIZ / "pruebas" / "resultados" / f"{inicio:%Y-%m-%d-%H%MZ}-carga-maxima.md"
        return correr(args, inicio, admin, conectar_carga, log, vigia, salida, detector=cargar_detector(),
                      mirar_ct=lambda desde: revisar_ct(analista, tuple(logs_vigia), desde))
    finally:
        analista.cluster.shutdown()
        admin.cluster.shutdown()


if __name__ == "__main__":
    sys.exit(main())
