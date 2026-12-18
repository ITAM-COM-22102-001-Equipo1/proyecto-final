"""Carga máxima sin base de datos, sin red y sin Docker (spec §5.6, prueba 1).

El Store, el Worker y el verificador son los de producción; lo falso es la Cassandra (en memoria, con las
sentencias preparadas y los lotes reales del driver) y el log de CT (un tile del fixture repetido).
"""

import argparse
import json
import re
import subprocess
import sys
import threading
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from cassandra import InvalidRequest, Unauthorized
from cassandra.cqltypes import (
    BooleanType,
    BytesType,
    DateType,
    Int32Type,
    ListType,
    LongType,
    MapType,
    UTF8Type,
)
from cassandra.protocol import ColumnMetadata
from cassandra.query import BatchStatement, PreparedStatement

from infra.init_db import MIGRACIONES, sentencias
from ingesta.modelo import RawEntry
from ingesta.parser import parse_tile
from ingesta.store import BUCKET, Store
from pruebas.carga import carga_maxima as cm

TILE = parse_tile((Path(__file__).parents[1] / "fixtures" / "parcelyard2027h1_tile_3214213.bin").read_bytes(), 3214213)
LOG = "parcelyard2027h1"
AHORA = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)


# --- Una Cassandra en memoria ----------------------------------------------------------------------------------

_TIPOS = {"text": UTF8Type, "int": Int32Type, "bigint": LongType, "timestamp": DateType, "blob": BytesType,
          "boolean": BooleanType, "frozen<list<text>>": ListType.apply_parameters([UTF8Type]),
          "frozen<map<text, int>>": MapType.apply_parameters([UTF8Type, Int32Type])}
_COLUMNAS = {}
for _archivo in MIGRACIONES.glob("*.cql"):
    for _cql in sentencias(_archivo.read_text()):
        _tabla = re.search(r"EXISTS ct\.(\w+)", _cql).group(1)
        _COLUMNAS[_tabla] = {n: _TIPOS[t.strip()] for n, t in re.findall(
            r"^\s+(\w+)\s+((?:frozen<.*>|\w+)\s*)(?:PRIMARY KEY)?,?$", _cql, re.M) if t.strip() in _TIPOS}


def preparada(cql: str) -> PreparedStatement:
    """La sentencia preparada que devolvería el servidor: con el keyspace y la tabla de cada parámetro."""
    ks, tabla = re.search(r"(?:INTO|FROM) (\w+)\.(\w+)", cql).groups()
    if cql.startswith("INSERT"):
        nombres = [c.strip() for c in re.search(r"\(([^)]*)\) VALUES", cql).group(1).split(",")]
    else:
        nombres = re.findall(r"(\w+) (?:=|<|>=) \?", cql)
    meta = [ColumnMetadata(ks, tabla, n, _COLUMNAS[tabla][n]) for n in nombres]
    claves = [nombres.index(c) for c in {"entradas": ("log_id", "bucket")}.get(tabla, nombres[:1])]
    return PreparedStatement(meta, cql.encode(), claves, cql, None, 5, None, None)


Idx = namedtuple("Idx", "idx")
Checkpoint = namedtuple("Checkpoint", "next_index tree_size")


class Resultado(list):
    was_applied = True

    def one(self):
        return self[0] if self else None


class FuturoFalso:
    _col_names = _col_types = None
    has_more_pages = False

    def __init__(self, hilos):
        self.hilos = hilos

    def add_callbacks(self, callback, errback, callback_args=(), errback_args=()):
        self.hilos.submit(callback, None, *callback_args)

    def clear_callbacks(self):
        pass


class CassandraFalsa:
    """Guarda qué idx hay en cada partición de `entradas` y los checkpoints. Anota cada CQL que recibe."""

    def __init__(self):
        self.cql: list[str] = []
        self.entradas: dict[tuple[str, int], set[int]] = {}
        self.checkpoints: dict[str, tuple[int, int]] = {}
        self.fallas: list[Exception] = []
        self.hilos = ThreadPoolExecutor(1)

    def prepare(self, cql):
        self.cql.append(cql)
        return preparada(cql)

    def execute(self, sentencia, parametros=None, **_):
        cql = sentencia if isinstance(sentencia, str) else sentencia.query_string
        if cql.startswith("SELECT next_index"):
            fila = self.checkpoints.get(parametros[0])
            return Resultado([Checkpoint(*fila)] if fila else [])
        if "INTO carga.checkpoints" in cql:
            self.checkpoints[parametros[0]] = parametros[1:3]
            return Resultado()
        if cql.startswith("SELECT idx FROM carga.entradas"):
            log_id, bucket, desde, hasta = parametros
            return Resultado(Idx(i) for i in self.entradas.get((log_id, bucket), ()) if desde <= i < hasta)
        raise AssertionError(cql)

    def execute_async(self, sentencia, parametros=None, **_):
        if self.fallas:
            raise self.fallas.pop(0)
        if isinstance(sentencia, BatchStatement):
            for _preparada, _cql, valores in sentencia._statements_and_parameters:
                log_id, bucket, idx = (t.deserialize(v, 5) for t, v in zip((UTF8Type, Int32Type, LongType), valores))
                self.entradas.setdefault((log_id, bucket), set()).add(idx)
        return FuturoFalso(self.hilos)


class LogFalso:
    """Un log que crece `crece` entradas cada vez que se le pregunta su tamaño, hasta `tope`."""

    log_id = LOG

    def __init__(self, tamano, crece=0, tope=None, errores=()):
        self.tamano, self.crece, self.tope, self.errores = tamano, crece, tope or tamano, list(errores)

    def tree_size(self):
        actual = self.tamano
        self.tamano = min(self.tope, self.tamano + self.crece)
        return actual

    def fetch(self, start, tree_size):
        if self.errores:
            raise self.errores.pop(0)
        if start // 256 >= tree_size // 256:
            return []
        return [RawEntry(i, r.timestamp_ms, r.entry_type, r.der, r.tbs)
                for i, r in zip(range(start - start % 256, start - start % 256 + 256), TILE) if i >= start]


class Reloj:
    def __init__(self, paso=0.0):
        self.t, self.paso = 0.0, paso

    def __call__(self):
        self.t += self.paso
        return self.t


# --- Nunca el keyspace ct --------------------------------------------------------------------------------------

def test_toda_sentencia_del_store_real_va_al_keyspace_carga():
    """Con detector, el Store prepara también senales y llaves_senal: ninguna puede quedarse en ct."""
    base = CassandraFalsa()
    Store(cm.SesionCarga(base), detector=object())
    assert len(base.cql) == 11
    assert all(re.search(r"\bcarga\.\w+", c) and not re.search(r"\bct\.", c) for c in base.cql)


@pytest.mark.parametrize("cql", [
    "DELETE FROM system_auth.roles WHERE role = 'x'", "SELECT * FROM demo.por_dominio",
    "INSERT INTO entradas (idx) VALUES (1)", "SELECT a FROM ct.x; SELECT b FROM demo.y"])
def test_a_carga_rechaza_otro_keyspace_o_ninguno(cql):
    with pytest.raises(cm.FueraDeCarga):
        cm.a_carga(cql)


def test_la_sesion_rechaza_sentencias_preparadas_contra_ct():
    """Aunque alguien le pase una sentencia o un lote que no preparó ella, no sale hacia ct."""
    sesion = cm.SesionCarga(CassandraFalsa())
    de_ct = preparada("INSERT INTO ct.entradas (log_id, bucket, idx) VALUES (?, ?, ?)")
    lote = BatchStatement()
    lote.add(de_ct, (LOG, 0, 1))
    for sentencia in (de_ct, lote, de_ct.bind((LOG, 0, 1))):
        with pytest.raises(cm.FueraDeCarga):
            sesion.execute(sentencia)
        with pytest.raises(cm.FueraDeCarga):
            sesion.execute_async(sentencia)


def test_ddl_son_las_tablas_de_produccion_con_ttl_corto():
    ddl = cm.ddl(3)
    assert ddl[0] == ("CREATE KEYSPACE carga WITH replication = "
                      "{'class': 'NetworkTopologyStrategy', 'dc1': 3}")
    de_ct = [s for a in sorted(MIGRACIONES.glob("*.cql")) for s in sentencias(a.read_text())]
    creadas = [s for s in ddl if s.startswith("CREATE TABLE")]
    assert [s.replace("CREATE TABLE carga.", "CREATE TABLE IF NOT EXISTS ct.") for s in creadas] == de_ct
    for tabla in _COLUMNAS:
        assert f"ALTER TABLE carga.{tabla} WITH default_time_to_live = {cm.TTL_S} AND gc_grace_seconds = 3600" in ddl
    assert not any(re.search(r"\bct\b", s) for s in ddl)


class Admin:
    """Sesión de admin_huella: anota lo que se ejecuta y responde a las consultas de permisos."""

    def __init__(self, permisos=None, falla=None, keyspaces=("ct",), roles=()):
        self.cql, self.falla = [], falla
        self.keyspaces, self.roles = set(keyspaces), set(roles)
        self.permisos = {"data/carga": {"MODIFY", "SELECT"}} if permisos is None else permisos

    def execute(self, cql, parametros=None, **_):
        self.cql.append(cql)
        if self.falla and re.search(self.falla, cql):
            raise InvalidRequest("no")
        if m := re.match(r"(CREATE|DROP) KEYSPACE (?:IF EXISTS )?(\w+)", cql):
            (self.keyspaces.add if m[1] == "CREATE" else self.keyspaces.discard)(m[2])
        if m := re.match(r"(CREATE|DROP) ROLE (?:IF EXISTS )?(\w+)", cql):
            (self.roles.add if m[1] == "CREATE" else self.roles.discard)(m[2])
        fila = namedtuple("Fila", "resource permissions keyspace_name role is_superuser")
        if "role_permissions" in cql:
            return Resultado(fila(r, p, None, None, None) for r, p in self.permisos.items())
        if "system_schema.keyspaces" in cql:
            return Resultado(fila(None, None, k, None, None) for k in self.keyspaces if k == parametros[0])
        if "system_auth.roles" in cql:
            return Resultado(fila(None, None, None, r, True) for r in self.roles | {"admin_huella"} if r == parametros[0])
        return Resultado()

    def ddl(self):
        return [c for c in self.cql if not c.startswith("SELECT")]


@pytest.mark.parametrize("cql", [
    "DROP KEYSPACE ct", "DROP KEYSPACE IF EXISTS ct", "DROP KEYSPACE IF EXISTS carga2",
    "DROP KEYSPACE IF EXISTS carga; DROP KEYSPACE ct", "DROP KEYSPACE IF EXISTS cargas",
    "ALTER TABLE ct.entradas WITH default_time_to_live = 1", "TRUNCATE carga.entradas",
    "GRANT MODIFY ON KEYSPACE ct TO carga_prueba", "GRANT MODIFY ON KEYSPACE carga TO ingestor",
    "DROP ROLE IF EXISTS ingestor", "ALTER KEYSPACE carga WITH replication = {}", "DROP TABLE ct.entradas"])
def test_ejecutar_ddl_solo_acepta_carga_y_su_rol(cql):
    admin = Admin()
    with pytest.raises(cm.FueraDeCarga):
        cm.ejecutar_ddl(admin, cql)
    assert admin.cql == []


def test_crear_todo_da_un_rol_que_solo_alcanza_carga():
    admin = Admin()
    clave = cm.crear_todo(admin)
    assert len(clave) >= 32 and not any(clave in c for c in admin.cql)   # la contraseña va como parámetro
    assert admin.ddl()[-3:] == [
        "CREATE ROLE carga_prueba WITH PASSWORD = %s AND LOGIN = true AND SUPERUSER = false",
        "GRANT MODIFY ON KEYSPACE carga TO carga_prueba", "GRANT SELECT ON KEYSPACE carga TO carga_prueba"]


def test_crear_todo_se_detiene_si_el_rol_puede_tocar_otra_cosa():
    with pytest.raises(cm.FueraDeCarga, match="data/ct"):
        cm.crear_todo(Admin({"data/carga": {"MODIFY", "SELECT"}, "data/ct": {"MODIFY"}}))


# --- El worker real, desde atrás hasta la punta ----------------------------------------------------------------

def _correr_worker(log, inicio, *, base=None, limite_s=3600, reloj=None, **opciones):
    base = base or CassandraFalsa()
    latencias, parar = cm.Latencias(), threading.Event()
    sesion = cm.SesionCarga(base, latencias)
    medidas = cm.Medidas(inicio)
    store = cm.StoreMedido(Store(sesion), medidas)
    assert store.crear_checkpoint(LOG, inicio, log.tamano)
    worker = cm.WorkerDeCarga(cm.LogMedido(log, medidas), store, parar=parar, limite_s=limite_s, backoff_max=0,
                              reloj=reloj or cm.time.monotonic, **opciones)
    worker.run_forever(parar)
    return base, sesion, medidas, latencias, worker


def test_alcanza_al_log_mientras_crece_y_no_falta_ningun_indice():
    inicio = BUCKET - 512   # el rango cruza dos particiones
    log = LogFalso(inicio + 1024, crece=600, tope=inicio + 2100)
    base, sesion, medidas, latencias, worker = _correr_worker(log, inicio)
    assert worker.motivo == cm.ALCANZADO
    fin = base.checkpoints[LOG][0]
    assert fin == inicio + 2048   # el último tile todavía no está completo
    assert sum(n for _, n in medidas.confirmaciones) == medidas.confirmado - inicio == 2048
    assert cm.verificar(sesion, LOG, inicio, fin) == {
        "esperados": 2048, "encontrados": 2048, "huecos": 0, "buckets": 2, "completa": True}
    assert len(latencias.ms["lote de entradas"]) == 8 == len(medidas.bloques_ms)
    assert medidas.contadores["por_dominio"] > 0 and medidas.contadores["parse_errors"] == 0
    assert medidas.leer_s > 0 and medidas.escribir_s > 0


def test_llegar_al_tile_incompleto_con_la_cabeza_vieja_no_es_alcanzar_al_log():
    """La primera cabeza no es múltiplo de 256 (lo normal en ParcelYard) y el log creció 5,000 mientras tanto."""
    log = LogFalso(1_000, crece=5_000, tope=6_000)
    base, _, medidas, _, worker = _correr_worker(log, 0)
    assert worker.motivo == cm.ALCANZADO and medidas.confirmado == 5_888   # 23 tiles completos de 6,000 entradas


def test_un_error_transitorio_se_reintenta_sin_perder_el_bloque():
    base = CassandraFalsa()
    base.fallas = [cm.TRANSITORIOS_CASSANDRA[0]("lento", write_type=0)]
    _, sesion, medidas, _, worker = _correr_worker(
        LogFalso(1024, errores=[httpx.ConnectError("sin red")]), 0, base=base)
    assert worker.motivo == cm.ALCANZADO
    assert dict(worker.transitorios) == {"ConnectError": 1, "WriteTimeout": 1}
    assert cm.verificar(sesion, LOG, 0, 1024)["huecos"] == 0


def test_un_error_determinista_detiene_la_prueba_en_vez_de_reintentar_para_siempre():
    base = CassandraFalsa()
    base.fallas = [Unauthorized("carga_prueba no puede")]
    _, _, medidas, _, worker = _correr_worker(LogFalso(1024), 0, base=base)
    assert worker.motivo == "error que no se arregla solo: Unauthorized"
    assert medidas.confirmado == 0


def test_el_limite_de_tiempo_detiene_al_worker_entre_dos_bloques():
    base, sesion, medidas, _, worker = _correr_worker(LogFalso(25_600), 0, limite_s=50, reloj=Reloj(paso=1))
    assert worker.motivo == cm.LIMITE
    assert 0 < medidas.confirmado < 25_600 and medidas.confirmado % 256 == 0
    assert cm.verificar(sesion, LOG, 0, medidas.confirmado)["huecos"] == 0


def test_verificar_cuenta_un_hueco_y_dice_si_se_interrumpio():
    base = CassandraFalsa()
    base.entradas = {(LOG, 0): set(range(BUCKET)) - {7}, (LOG, 1): set(range(BUCKET, BUCKET + 100))}
    sesion = cm.SesionCarga(base)
    assert cm.verificar(sesion, LOG, 0, BUCKET + 100) == {
        "esperados": BUCKET + 100, "encontrados": BUCKET + 99, "huecos": 1, "buckets": 2, "completa": True}
    cortada = cm.verificar(sesion, LOG, 0, BUCKET + 100, seguir=lambda: False)
    assert cortada["completa"] is False and cortada["buckets"] == 0


# --- Condiciones de paro ---------------------------------------------------------------------------------------

def muestra(lag=0, *, otro=0, **cambios):
    return {"lag": {"elephant2027h1": lag, LOG: otro}, "mem_mb": 10_000, "disco_pct": 30.0, "anon_max": 10**9,
            "caidos": [], "sin_ver": [], "sin_memoria": [], "cpu": 50.0, "st": 0.0, "tardo_s": 1.0, **cambios}


def a_tiempo(muestras, cada_s=30):
    """Las muestras con su reloj, una cada `cada_s` segundos."""
    return [{**m, "t": cada_s * i} for i, m in enumerate(muestras)]


CIEGA = {"error": "OSError"}


def test_el_serrucho_normal_de_elephant_no_detiene_la_prueba():
    """Elephant publica a saltos: la compuerta del 9-dic midió hasta 35,501 pendientes con el consumidor al día."""
    assert cm.motivo_de_paro(a_tiempo(muestra(x) for x in [35_501, 20_000, 0, 28_000] * 5)) is None


@pytest.mark.parametrize("muestras, texto", [
    ([muestra(10_001 + i) for i in range(10)], "elephant2027h1 lleva 10 muestras"),
    ([muestra(otro=150_001)], f"{LOG} tiene 150,001 entradas pendientes"),
    ([muestra(mem_mb=2_047)], "memoria disponible"),
    ([muestra(disco_pct=70.0)], "disco"),
    ([muestra(anon_max=cm.ANON_MAX)], "nodo de Cassandra"),
    ([muestra(caidos=["cassandra-2"])], "cassandra-2"),
    ([CIEGA] * 4, "sin ver"),
    ([muestra(None)] * 4, "sin ver"),
    ([muestra(sin_ver=["verificador"])] * 3, "sin ver verificador"),
    ([muestra(anon_max=None, sin_memoria=["cassandra-2"])] * 3, "sin ver la memoria de cassandra-2"),
    ([muestra(sin_ver=["verificador"]), CIEGA, muestra(sin_ver=["verificador"])], "sin ver verificador"),
])
def test_motivo_de_paro(muestras, texto):
    assert texto in cm.motivo_de_paro(a_tiempo(muestras))


@pytest.mark.parametrize("muestras", [
    [CIEGA] * 3,
    [muestra(50_000)] * 9,
    [muestra(50_000)] * 9 + [muestra(None)],
    [muestra(sin_ver=["verificador"])] * 2,
    [muestra(sin_ver=["verificador"]), muestra(), muestra(sin_ver=["verificador"])],
])
def test_una_racha_corta_todavia_no_detiene(muestras):
    assert cm.motivo_de_paro(a_tiempo(muestras)) is None


def test_si_las_muestras_salen_lentas_el_atraso_se_mide_en_minutos_y_no_en_muestras():
    """Con Docker lento cada muestra puede tardar más de un minuto: cinco minutos siguen siendo cinco minutos."""
    assert cm.motivo_de_paro(a_tiempo([muestra(50_000)] * 3, cada_s=90)) is None
    assert "lleva 4 muestras" in cm.motivo_de_paro(a_tiempo([muestra(50_000)] * 4, cada_s=90))


def test_el_vigia_anota_el_error_y_pide_parar_si_queda_ciego():
    def tomar():
        raise OSError("docker no responde")

    vigia = cm.Vigia(tomar)
    for _ in range(4):
        vigia.una()
    assert vigia.parar.is_set() and "sin ver" in vigia.motivo
    assert [m["error"] for m in vigia.muestras] == ["OSError"] * 4


def test_si_el_vigia_muere_la_carga_se_detiene(monkeypatch):
    """Sin nadie mirando a producción no hay carga: cualquier falla del hilo levanta `parar`."""
    def revienta(muestras):
        raise RuntimeError("x")

    monkeypatch.setattr(cm, "motivo_de_paro", revienta)
    monkeypatch.setattr(threading, "excepthook", lambda a: None)
    vigia = cm.Vigia(lambda: muestra())
    vigia.start()
    assert vigia.parar.wait(5) and vigia.motivo == "el vigía falló: RuntimeError"


def test_si_una_muestra_se_atora_la_carga_se_detiene(monkeypatch):
    """El hilo sigue vivo, pero esperando a algo que no responde: nadie ve a producción aunque no haya ningún error."""
    monkeypatch.setattr(cm, "MUESTRA_VIEJA_S", 0.2)
    atorada = threading.Event()
    vigia = cm.Vigia(lambda: atorada.wait(30) and muestra())
    vigia.start()
    try:
        _, _, medidas, _, worker = _correr_worker(LogFalso(1 << 40), 0, limite_s=20, edad=vigia.edad)
    finally:
        atorada.set()
        vigia.terminar()
    assert "sin muestra de producción desde hace" in worker.motivo and medidas.segundos() < 10


def test_una_senal_a_la_mitad_del_cambio_de_fase_no_se_pierde(monkeypatch):
    """La señal llega justo cuando se baja `parar`: la fase nueva debe empezar ya detenida y con su motivo."""
    vigia = cm.Vigia(lambda: muestra())
    bajar = vigia.parar.clear

    def bajar_con_senal():
        vigia.cortar_todo("señal 15")
        bajar()

    monkeypatch.setattr(vigia.parar, "clear", bajar_con_senal)
    vigia.cambiar_fase("carga")
    assert vigia.parar.is_set() and vigia.motivo == "señal 15"


def test_un_nodo_caido_no_impide_leer_la_memoria_de_los_otros(tmp_path, monkeypatch):
    """El cgroup de un contenedor muerto desaparece: la muestra debe salir igual, para poder decir quién se cayó."""
    (tmp_path / "vivo").write_text("anon 1500\nfile 9\n")
    monkeypatch.setattr(cm.Path, "read_text", lambda self, _leer=Path.read_text: (
        "MemAvailable: 2048000 kB\n" if str(self) == "/proc/meminfo" else _leer(self)))
    m = cm.leer_maquina({"cassandra-1": tmp_path / "vivo", "cassandra-2": tmp_path / "no-existe"})
    assert m["anon_max"] == 1500 and m["mem_mb"] == 2_000 and m["sin_memoria"] == ["cassandra-2"]
    assert cm.leer_maquina({"cassandra-1": tmp_path / "no-existe"})["anon_max"] is None   # no medir no es medir 0


def test_recuperados_pide_una_ventana_completa_con_todos_al_dia():
    assert not cm.recuperados(a_tiempo([muestra()] * 9))
    assert cm.recuperados(a_tiempo([muestra(90_000)] * 5 + [muestra(0)] + [muestra(30_000)] * 9))
    assert not cm.recuperados(a_tiempo([muestra(0)] * 3 + [muestra(90_000)] * 10))


@pytest.mark.parametrize("mala", [CIEGA, muestra(None)])
def test_una_muestra_buena_entre_nueve_ciegas_no_prueba_que_produccion_este_al_dia(mala):
    assert not cm.recuperados(a_tiempo([mala] * 9 + [muestra()]))
    assert not cm.recuperados(a_tiempo([mala] * 4 + [muestra()] * 6))
    assert cm.recuperados(a_tiempo([mala] * 3 + [muestra()] * 7))


class SesionCheckpoints:
    def execute(self, cql, parametros=None):
        assert cql.startswith("SELECT") and "ct.checkpoints" in cql
        fila = namedtuple("Fila", "log_id next_index")
        return [fila("elephant2027h1", 900), fila(LOG, 5_000)]


def test_la_muestra_de_produccion_solo_lee_y_calcula_el_lag(monkeypatch):
    class Cabeza:
        def __init__(self, n):
            self.n = n

        def cabeza(self):
            if self.n is None:
                raise httpx.ConnectError("x")
            return self.n, 1_000

    contenedores = {"aaa1": "0 true false", "bbb2": "1 true false", "ccc3": "0 false false"}
    monkeypatch.setattr(cm, "docker", DockerFalso(contenedores))
    monkeypatch.setattr(cm, "leer_maquina", lambda cgroups: {"mem_mb": 9_000, "disco_pct": 20.0, "anon_max": 5,
                                                             "sin_memoria": []})
    monkeypatch.setattr(cm, "leer_cpu", lambda: [0, 0, 0, 0, 0, 0, 0, 0])
    p = cm.Produccion(SesionCheckpoints(), {"elephant2027h1": Cabeza(1_000), LOG: Cabeza(None)},
                      {"cassandra-1": "aaa", "verificador": "bbb", "neo4j": "ccc"}, cgroups={})
    contenedores["bbb2"] = "2 true false"
    m = p.muestra()
    assert m["lag"] == {"elephant2027h1": 100, LOG: None}
    assert m["cabezas"] == {"elephant2027h1": (1_000, 1_000)}
    assert m["caidos"] == ["verificador"] and m["sin_ver"] == [] and m["mem_mb"] == 9_000
    del contenedores["bbb2"]   # borrado o creado de nuevo con otro id: ni corre ni está caído, no se ve
    m = p.muestra()
    assert m["caidos"] == [] and m["sin_ver"] == ["verificador"]


class DockerFalso:
    """`docker inspect` de varios a la vez: imprime los que existen y, si falta alguno, sale con 1."""

    def __init__(self, contenedores):
        self.contenedores = contenedores

    def __call__(self, *args, timeout=60, **_):
        assert timeout <= cm.DOCKER_S   # una muestra no puede quedarse esperando a Docker
        ids = args[3:]
        salida = "".join(f"{c} {e}\n" for i in ids for c, e in self.contenedores.items() if c.startswith(i))
        if len(salida.splitlines()) < len(ids):
            raise subprocess.CalledProcessError(1, args, salida, "Error: No such object")
        return salida


def test_si_docker_no_responde_no_se_da_a_nadie_por_sano(monkeypatch):
    def lento(*args, timeout, **_):
        raise subprocess.TimeoutExpired(args, timeout)

    monkeypatch.setattr(cm, "docker", lento)
    assert cm.estados_docker({"cassandra-1": "a", "verificador": "b"}) == {"cassandra-1": None, "verificador": None}
    with pytest.raises(SystemExit, match="no se creó nada"):
        cm.Produccion(SesionCheckpoints(), {}, {"cassandra-1": "a"}, cgroups={})


def test_revisar_ct_solo_cuenta_lo_que_el_verificador_proceso_durante_la_prueba(monkeypatch):
    fila = namedtuple("Fila", "esperados faltantes procesado_en")
    minutos = AHORA.replace(tzinfo=None)

    class Sesion:
        def execute(self, cql, parametros):
            assert cql.startswith("SELECT") and "ct.conteos_bucket" in cql
            return [fila(65_536, 48_000, minutos - timedelta(minutes=1)), fila(65_536, 3, minutos + timedelta(minutes=9)),
                    fila(65_536, 0, minutos + timedelta(minutes=5))] if parametros == (LOG,) else []

    def docker(*args, **_):
        if args[-1] == "consumidor-elephant2027h1":
            raise subprocess.TimeoutExpired(args, 1)
        assert "--since" in args and "2026-12-15T12:00:00Z" in args
        linea = {"ts": "2026-12-15T12:03:00+00:00", "nivel": "WARN", "evento": "error_transitorio", "tipo": "ReadTimeout"}
        return "\n".join([json.dumps(linea)] * 2 + [json.dumps({**linea, "nivel": "INFO", "evento": "bloque"}), "basura"])

    monkeypatch.setattr(cm, "docker", docker)
    assert cm.revisar_ct(Sesion(), ("elephant2027h1", LOG), AHORA) == {
        "elephant2027h1": {"buckets": 0, "esperados": 0, "faltantes": 0, "avisos": None},
        LOG: {"buckets": 2, "esperados": 131_072, "faltantes": 3, "avisos": {"error_transitorio ReadTimeout": 2}}}


# --- Cálculos y lectura de la máquina --------------------------------------------------------------------------

def test_por_minuto_con_un_minuto_vacio_y_el_ultimo_a_medias():
    filas = cm.por_minuto([(1.0, 256), (59.9, 256), (125.0, 256), (150.0, 256)])
    assert [(f["minuto"], f["entradas"], round(f["por_s"], 2)) for f in filas] == [
        (1, 512, 8.53), (2, 0, 0.0), (3, 512, 17.07)]
    assert [f["completo"] for f in filas] == [True, True, False]
    assert cm.por_minuto([]) == []


def test_llegada_real_con_la_hora_firmada_de_las_cabezas():
    """El mismo método que la sección 1.12 del README: cabezas distintas separadas al menos 120 s."""
    muestras = [{"cabezas": {LOG: (1_000 + 250 * s, 1_000 * s)}, "ts": AHORA.isoformat()} for s in range(0, 400, 30)]
    assert cm.llegada_real([*muestras, {"error": "x"}]) == {LOG: 250.0}
    assert cm.llegada_real(muestras[:3]) == {}


def test_porcentaje_de_cpu_igual_que_vmstat():
    antes = cm.parsear_cpu("cpu  100 0 50 1000 10 0 0 0 0 0\ncpu0 1 1 1\n")
    despues = cm.parsear_cpu("cpu  140 10 70 1100 20 5 5 10 0 0\n")
    # 200 tics: 50 de usuario, 30 de sistema (con interrupciones), 10 robados por el host y 110 ociosos o en espera
    assert cm.porcentaje_cpu(antes, despues) == (45.0, 5.0)
    assert cm.porcentaje_cpu(antes, antes) == (0.0, 0.0)


def test_memoria_disponible_y_snapshots():
    assert cm.parsear_mem("MemTotal: 16000000 kB\nMemAvailable:   10485760 kB\n") == 10_240
    texto = ("Snapshot Details:\nSnapshot name Keyspace name Column family name\n"
             "dropped-1-entradas carga entradas 1.2 GiB\ntruncated-2-por_dominio demo por_dominio 1 MiB\n")
    assert cm.snapshots_de_carga(texto) == 1
    assert cm.snapshots_de_carga("There are no snapshots\n") == 0


def test_revisar_argumentos_exige_que_todo_quepa_en_el_ttl():
    cm.revisar_argumentos(atraso=3_000_000, minutos=120, despues=10)
    for malo in ({"minutos": 300}, {"minutos": 0}, {"atraso": 1_000}, {"despues": 5}):
        with pytest.raises(ValueError):
            cm.revisar_argumentos(**{"atraso": 3_000_000, "minutos": 120, "despues": 10, **malo})


# --- Limpieza --------------------------------------------------------------------------------------------------

ESQUEMA = ("Cluster Information:\n\tName: Test Cluster\n\tSchema versions:\n"
           "\t\t86afa796-d883-3932-aa73-6b017cef0d19: [10.77.0.11, 10.77.0.12, 10.77.0.13]\n\n")


class Nodetool:
    def __init__(self, quedan=0, esquema=ESQUEMA):
        self.llamadas, self.quedan, self.esquema = [], quedan, esquema

    def __call__(self, servicio, *args, **_):
        self.llamadas.append((servicio, *args))
        if args[0] == "describecluster":
            return self.esquema
        return "dropped-1-entradas carga entradas 1 GiB\n" * self.quedan if args[0] == "listsnapshots" else ""


def test_limpiar_borra_solo_carga_su_rol_y_sus_snapshots():
    admin, nodetool = Admin(keyspaces=("ct", "carga"), roles=("ingestor", "carga_prueba")), Nodetool()
    assert cm.limpiar(admin, nodetool, dormir=lambda s: None) == []
    assert admin.ddl() == ["DROP KEYSPACE IF EXISTS carga", "DROP ROLE IF EXISTS carga_prueba"]
    assert admin.keyspaces == {"ct"} and admin.roles == {"ingestor"}
    borrados = [c for c in nodetool.llamadas if c[1] == "clearsnapshot"]
    una_pasada = [(n, "clearsnapshot", "--all", "--", "carga") for n in ("cassandra-1", "cassandra-2", "cassandra-3")]
    assert borrados == una_pasada * 2   # un nodo lento puede crear su snapshot después de la primera


def test_limpiar_nunca_lanza_reintenta_y_dice_que_falto():
    admin, esperas = Admin(falla="DROP KEYSPACE", keyspaces=("ct", "carga")), []
    faltan = cm.limpiar(admin, Nodetool(quedan=1), dormir=esperas.append)
    assert admin.ddl().count("DROP KEYSPACE IF EXISTS carga") == 5
    assert admin.ddl()[-1] == "DROP ROLE IF EXISTS carga_prueba"   # sigue con lo demás
    assert faltan == ["el keyspace carga", "los snapshots en cassandra-1", "los snapshots en cassandra-2",
                      "los snapshots en cassandra-3"]


def test_limpiar_espera_al_nodo_que_aplica_el_borrado_tarde():
    """cassandra-3 borra el keyspace, y crea su snapshot, 40 s después que los demás."""
    reloj = {"t": 0}

    class ConUnNodoLento(Nodetool):
        limpios = 0

        def __call__(self, servicio, *args, **_):
            tarde = reloj["t"] >= 40
            if args[0] == "describecluster":
                return ESQUEMA if tarde else ESQUEMA.replace(", 10.77.0.13]", "]\n\t\tUNREACHABLE: [10.77.0.13]")
            if (servicio, args[0]) == ("cassandra-3", "clearsnapshot") and tarde:
                self.limpios += 1
            hay = servicio == "cassandra-3" and tarde and not self.limpios
            return "dropped-1-entradas carga entradas 1 GiB\n" if args[0] == "listsnapshots" and hay else ""

    nodetool = ConUnNodoLento()
    assert cm.limpiar(Admin(keyspaces=("ct", "carga")), nodetool, dormir=lambda s: reloj.update(t=reloj["t"] + s)) == []
    assert nodetool.limpios == 2 and reloj["t"] >= 70


@pytest.mark.parametrize("texto, acuerdo", [
    (ESQUEMA, True), ("", False), (ESQUEMA.replace(", 10.77.0.13", ""), False),
    (ESQUEMA.replace(", 10.77.0.13]", "]\n\t\t11111111-d883-3932-aa73-6b017cef0d19: [10.77.0.13]"), False)])
def test_esquema_acordado(texto, acuerdo):
    assert cm.esquema_acordado(texto) is acuerdo


def test_limpiar_avisa_si_los_nodos_nunca_tienen_el_mismo_esquema():
    esperas = []
    assert cm.limpiar(Admin(), Nodetool(esquema=""), dormir=esperas.append) == [
        "comprobar que los 3 nodos aplicaron el borrado"]
    assert 90 <= sum(esperas) <= 180


class SalidaRota:
    """La tubería de una SSH que se cayó."""

    def write(self, texto):
        raise BrokenPipeError

    def flush(self):
        raise BrokenPipeError


def test_una_tuberia_rota_no_cambia_el_codigo_de_salida():
    """Al salir, Python vuelve a escribir lo pendiente y, si no puede, sale con 120: taparía el 0, el 1 o el 2."""
    programa = "from pruebas.carga.carga_maxima import decir\ninput()\ndecir('x')\ndecir('y')\nraise SystemExit(2)"
    p = subprocess.Popen([sys.executable, "-c", programa], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True)
    p.stdout.close()
    p.stdin.write("\n")
    p.stdin.close()
    assert p.stderr.read() == "" and p.wait(30) == 2
    p.stderr.close()


def test_limpiar_no_depende_de_la_pantalla(monkeypatch):
    class UnaFalla(Admin):
        def execute(self, cql, *args, **opciones):
            self.falla = "DROP KEYSPACE" if not self.cql else None   # solo falla el primer intento
            return super().execute(cql, *args, **opciones)

    admin = UnaFalla(keyspaces=("ct", "carga"), roles=("carga_prueba",))
    monkeypatch.setattr(sys, "stdout", SalidaRota())
    assert cm.limpiar(admin, Nodetool(), dormir=lambda s: None) == []
    assert admin.keyspaces == {"ct"} and admin.roles == set()


# --- La corrida completa, con todo falso -----------------------------------------------------------------------

class VigiaFalso(cm.Vigia):
    """Sin hilo: cada espera toma las muestras de una ventana completa."""

    def __init__(self, muestras=None):
        self.t = 0
        super().__init__(lambda: self._una(muestras))

    def _una(self, muestras):
        self.t += 30
        base = muestras(self.fase) if muestras else muestra(otro=100)
        return {**base, "ts": (AHORA + timedelta(seconds=self.t)).isoformat(), "t": self.t,
                "cabezas": {"elephant2027h1": (240 * self.t, 1_000 * self.t), LOG: (260 * self.t, 1_000 * self.t)}}

    def start(self):
        pass

    def terminar(self):
        pass

    def esperar(self, segundos, listo=None):
        for _ in range(cm.VENTANA):
            self.una()


def _args(**cambios):
    return argparse.Namespace(**{"log": LOG, "atraso": 1_024, "minutos": 60, "base": 5, "despues": 10,
                                 "hosts": "10.77.0.11,10.77.0.12,10.77.0.13", **cambios})


class DetectorFalso:
    """No encuentra nada. Con `falla`, revienta en cada certificado."""

    def __init__(self, falla=False):
        self.version, self.falla = "0.0.0+prueba", falla

    def candidatos(self, evento):
        if self.falla:
            raise RuntimeError("x")
        return []


def ct(faltantes=0, buckets=3):
    return {log: {"buckets": buckets, "esperados": BUCKET * buckets, "faltantes": faltantes,
                  "avisos": {"error_transitorio HTTPStatusError": 2}} for log in ("elephant2027h1", LOG)}


def _corrida(tmp_path, *, log=None, admin=None, vigia=None, base=None, nodetool=None, detector=None,
             mirar_ct=lambda desde: ct()):
    admin, base, nodetool = admin or Admin(), base or CassandraFalsa(), nodetool or Nodetool()
    salida = tmp_path / "2026-12-15-1200Z-carga-maxima.md"
    codigo = cm.correr(_args(), AHORA, admin, lambda clave: base, log or LogFalso(2_048), vigia or VigiaFalso(), salida,
                       detector=detector or DetectorFalso(), nodetool=nodetool, dormir=lambda s: None, mirar_ct=mirar_ct)
    return codigo, admin, base, salida


def test_corrida_aprobada_escribe_el_reporte_y_no_deja_nada(tmp_path):
    codigo, admin, base, salida = _corrida(tmp_path)
    texto = salida.read_text()
    assert codigo == 0 and "**Veredicto: aprobada.**" in texto
    assert "1,024 de 1,024" in texto and "0 huecos" in texto
    assert admin.keyspaces == {"ct"} and admin.roles == set()
    assert not any(re.search(r"\bct\.", c) for c in base.cql)
    assert "| elephant2027h1 |" in texto and "Minuto a minuto" in texto
    assert "0 faltantes en 6 buckets" in texto and "error_transitorio HTTPStatusError: 2" in texto
    # solo conteos: ningún dominio del tile, ningún emisor y ninguna contraseña
    assert not re.search(r"\b[\w-]+\.(com|net|org|mx|app|dev|io)\b", texto) and "CN=" not in texto


def test_si_los_consumidores_reales_ya_van_atrasados_no_se_crea_nada(tmp_path):
    vigia, admin = VigiaFalso(lambda fase: muestra(40_000)), Admin()
    with pytest.raises(SystemExit, match="no se creó nada"):
        _corrida(tmp_path, admin=admin, vigia=vigia)
    assert admin.ddl() == [] and list(tmp_path.iterdir()) == []


def test_si_la_carga_revienta_la_limpieza_corre_igual(tmp_path):
    admin = Admin()

    class LogRoto(LogFalso):
        def fetch(self, start, tree_size):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        _corrida(tmp_path, admin=admin, log=LogRoto(2_048))
    assert admin.ddl()[-2:] == ["DROP KEYSPACE IF EXISTS carga", "DROP ROLE IF EXISTS carga_prueba"]
    assert admin.keyspaces == {"ct"}


def test_si_el_reporte_revienta_la_limpieza_corre_igual(tmp_path, monkeypatch):
    def lleno(d):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(cm, "reporte", lleno)
    admin, nodetool = Admin(), Nodetool()
    with pytest.raises(OSError, match="No space left"):
        _corrida(tmp_path, admin=admin, nodetool=nodetool)
    assert admin.keyspaces == {"ct"} and admin.roles == set()
    assert any(c[1] == "clearsnapshot" for c in nodetool.llamadas)


def test_si_no_se_puede_escribir_en_resultados_la_limpieza_corre_igual(tmp_path):
    admin = Admin()
    with pytest.raises(FileNotFoundError):
        _corrida(tmp_path / "no-existe", admin=admin)
    assert admin.keyspaces == {"ct"} and admin.roles == set()


def test_si_el_disco_estaba_lleno_el_reporte_se_escribe_despues_de_limpiar(tmp_path, monkeypatch):
    original, veces = cm.reporte, []

    def lleno_la_primera_vez(d):
        veces.append(d["quedo"])
        if len(veces) == 1:
            raise OSError(28, "No space left on device")
        return original(d)

    monkeypatch.setattr(cm, "reporte", lleno_la_primera_vez)
    codigo, _, _, salida = _corrida(tmp_path)
    assert codigo == 0 and veces == [None, []] and "**Veredicto: aprobada.**" in salida.read_text()


def test_con_la_pantalla_rota_la_medicion_y_la_limpieza_terminan(tmp_path, monkeypatch):
    """La SSH se cae a media corrida: el Worker escribe una línea por bloque y ninguna debe tirarlo."""
    monkeypatch.setattr(sys, "stdout", SalidaRota())
    codigo, admin, _, salida = _corrida(tmp_path)
    assert codigo == 0 and "**Veredicto: aprobada.**" in salida.read_text() and admin.keyspaces == {"ct"}


def test_si_algo_falla_y_ademas_no_se_pudo_borrar_el_codigo_es_2(tmp_path, capsys):
    """Lo que quedó en producción manda sobre el error, pero el error se dice."""
    admin = Admin(falla="CREATE TABLE carga.por_dominio|DROP KEYSPACE")
    codigo, *_ = _corrida(tmp_path, admin=admin)
    salida = capsys.readouterr().out
    assert codigo == 2 and admin.keyspaces == {"ct", "carga"}
    assert "InvalidRequest" in salida and "--limpiar --hosts 10.77.0.11,10.77.0.12,10.77.0.13" in salida


def test_con_errores_del_detector_no_se_aprueba(tmp_path):
    """Sin detector escribir cuesta menos: ese ritmo no es el de producción."""
    codigo, _, _, salida = _corrida(tmp_path, detector=DetectorFalso(falla=True))
    assert codigo == 1 and "1,024 certificados con error" in salida.read_text()


def _sin_datos(desde):
    raise cm.NoHostAvailable("x", {})


@pytest.mark.parametrize("mirar, texto", [
    (lambda desde: ct(faltantes=7), "14 faltantes en 6 buckets"),
    (lambda desde: ct(buckets=0), "0 faltantes en 0 buckets"),
    (_sin_datos, "no se midió: no se pudo leer (NoHostAvailable)")])
def test_si_la_ingesta_real_perdio_algo_o_no_se_sabe_no_se_aprueba(tmp_path, mirar, texto):
    codigo, _, _, salida = _corrida(tmp_path, mirar_ct=mirar)
    assert codigo == 1 and texto in salida.read_text()


@pytest.mark.parametrize("cambios, texto", [
    ({"sin_ver": ["verificador"]}, "no se midió: después de la carga no se vio a todos"),
    ({"anon_max": None, "sin_memoria": ["cassandra-1", "cassandra-2", "cassandra-3"]},
     "después de la carga no se pudo leer la de todos")])
def test_lo_que_no_se_pudo_medir_no_sale_como_aprobado(tmp_path, cambios, texto):
    codigo, _, _, salida = _corrida(tmp_path, vigia=VigiaFalso(
        lambda fase: muestra(**(cambios if fase == "después" else {}))))
    assert codigo == 1 and texto in salida.read_text()


def test_la_memoria_que_no_se_leyo_no_sale_como_cero():
    assert cm._gib(None) == "no se midió" and cm._gib(2**30) == "1.00 GiB"


def test_si_falla_al_crear_a_medias_se_limpia_lo_creado(tmp_path):
    admin = Admin(falla="CREATE TABLE carga.por_dominio")
    with pytest.raises(InvalidRequest):
        _corrida(tmp_path, admin=admin)
    assert admin.keyspaces == {"ct"}


def test_paro_por_atraso_de_produccion_sale_como_no_aprobada(tmp_path):
    """Durante la carga producción se atrasa: se detiene, se espera a que se recupere y se verifica lo escrito."""
    vigia = VigiaFalso()

    class LogQueAtrasa(LogFalso):
        def fetch(self, start, tree_size):
            if start >= 1_536:
                vigia.motivo = "elephant2027h1 tiene 150,001 entradas pendientes"
                vigia.parar.set()
            return super().fetch(start, tree_size)

    codigo, admin, _, salida = _corrida(tmp_path, log=LogQueAtrasa(20_480, tope=20_480), vigia=vigia)
    texto = salida.read_text()
    assert codigo == 1 and "**Veredicto: no aprobada.**" in texto
    assert "elephant2027h1 tiene 150,001 entradas pendientes" in texto
    assert "0 huecos" in texto and admin.keyspaces == {"ct"}


def test_si_la_limpieza_falla_el_codigo_es_2_y_el_reporte_dice_como_seguir(tmp_path):
    codigo, _, _, salida = _corrida(tmp_path, nodetool=Nodetool(quedan=1))
    assert codigo == 2
    assert "--limpiar --hosts 10.77.0.11" in salida.read_text() and "los snapshots en cassandra-1" in salida.read_text()


def test_una_senal_salta_la_verificacion_y_limpia(tmp_path):
    vigia = VigiaFalso()

    class LogConSenal(LogFalso):
        def fetch(self, start, tree_size):
            vigia.cortar_todo("señal 15")
            return super().fetch(start, tree_size)

    codigo, admin, _, salida = _corrida(tmp_path, log=LogConSenal(20_480), vigia=vigia)
    texto = salida.read_text()
    assert codigo == 1 and "señal 15" in texto and "No se verificó" in texto
    assert admin.keyspaces == {"ct"}


def test_el_ensayo_no_escribe_nada(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cm, "revisar", lambda *a, **k: [])
    admin = Admin()
    codigo = cm.ensayo(_args(), admin, LogFalso(4_096), VigiaFalso(), {}, (LOG,), 3, {})
    salida = capsys.readouterr().out
    assert codigo == 0 and admin.ddl() == [] and list(tmp_path.iterdir()) == []
    assert "no se escribió nada" in salida and "entradas/s" in salida
    monkeypatch.setattr(cm, "revisar", lambda *a, **k: ["Neo4j está prendido"])
    assert cm.ensayo(_args(), admin, LogFalso(4_096), VigiaFalso(), {}, (LOG,), 3, {}) == 1


def _para_revisar(monkeypatch, *, estado="UN", parado=None, neo4j=False, mem=10_000, disco=(100 * 2**30, 30 * 2**30),
                  sin_memoria=()):
    ids = {s: s for s in (*cm.NODOS, "consumidor-elephant2027h1", f"consumidor-{LOG}", "verificador", "neo4j")}
    monkeypatch.setattr(cm, "nodetool", lambda *a, **k: "".join(
        f"{estado if ip.endswith('12') else 'UN'}  {ip}  1 GiB  16  100.0%  x  rack1\n" for ip in cm.NODOS.values()))
    monkeypatch.setattr(cm, "estados_docker", lambda ids: {s: {
        "corriendo": s != parado and (s != "neo4j" or neo4j), "reinicios": 0, "oom": False} for s in ids})
    monkeypatch.setattr(cm, "leer_maquina", lambda cgroups: {"mem_mb": mem, "disco_pct": 30.0, "anon_max": 1,
                                                             "sin_memoria": list(sin_memoria)})
    monkeypatch.setattr(cm.shutil, "disk_usage", lambda ruta: namedtuple("U", "total used free")(*disco, 0))
    return ids


@pytest.mark.parametrize("cambios, admin, texto", [
    ({}, {}, None),
    ({"estado": "DN"}, {}, "nodos"),
    ({"parado": "verificador"}, {}, "verificador"),
    ({"neo4j": True}, {}, "Neo4j"),
    ({"mem": 3_000}, {}, "memoria"),
    ({"sin_memoria": ("cassandra-2",)}, {}, "no se puede leer la memoria de cassandra-2"),
    ({"disco": (100 * 2**30, 69 * 2**30)}, {}, "disco"),
    ({}, {"keyspaces": ("ct", "carga")}, "--limpiar"),
    ({}, {"roles": ("carga_prueba",)}, "--limpiar"),
])
def test_revisar_antes_de_crear_nada(monkeypatch, cambios, admin, texto):
    ids = _para_revisar(monkeypatch, **cambios)
    sesion = Admin(**admin)
    problemas = cm.revisar(_args(atraso=3_000_000), sesion, ids, LogFalso(900_000_000), ("elephant2027h1", LOG), 3, {})
    assert (problemas == []) if texto is None else any(texto in p for p in problemas)
    assert sesion.ddl() == []


def test_revisar_pide_llegar_a_todos_los_nodos_de_hosts(monkeypatch):
    ids, log = _para_revisar(monkeypatch), LogFalso(900_000_000)
    directo = _args(atraso=3_000_000, hosts="10.77.0.11,10.77.0.12,10.77.0.13")
    assert any("1 de 3 nodos" in p for p in cm.revisar(directo, Admin(), ids, log, (LOG,), 1, {}))
    assert cm.revisar(_args(atraso=3_000_000, hosts="127.0.0.1"), Admin(), ids, log, (LOG,), 1, {}) == []


def test_el_criterio_del_atraso_se_decide_con_las_muestras():
    """Pararse por memoria no acusa a los consumidores reales; atrasarse a media carga sí, aunque luego se repongan."""
    def d(carga):
        medidas = cm.Medidas(0)
        medidas.confirmar(256)
        muestras = ([{**muestra(), "fase": "carga"}] * 3 + [{**muestra(x), "fase": "carga"} for x in carga]
                    + [{**muestra(), "fase": "después"}] * 10)
        return {"motivo": "la memoria disponible bajó", "medidas": medidas, "verificacion": None, "sin_verificar": "x",
                "muestras": a_tiempo(muestras), "logs": ["elephant2027h1", LOG], "quedo": [], "detector": "x", "ct": ct()}

    fila = {c: ok for c, ok, _ in cm.criterios(d([0, 30_000]))}
    assert fila["Los consumidores reales siguieron al día"] is True
    assert {c: ok for c, ok, _ in cm.criterios(d([150_001]))}["Los consumidores reales siguieron al día"] is False
