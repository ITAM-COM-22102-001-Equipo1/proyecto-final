import json
from pathlib import Path

import httpx
import pytest
from cassandra import InvalidRequest, WriteTimeout, WriteType

from ingesta.consumidor import SinCheckpoint, Worker, main
from ingesta.modelo import RawEntry
from ingesta.parser import parse_tile

TILE = parse_tile((Path(__file__).parents[1] / "fixtures" / "parcelyard2027h1_tile_3214213.bin").read_bytes(), 3214213)


def raw(idx: int) -> RawEntry:
    """Una entrada real del fixture, con el índice que pida el test."""
    r = TILE[idx % 256]
    return RawEntry(idx=idx, timestamp_ms=r.timestamp_ms, entry_type=r.entry_type, der=r.der, tbs=r.tbs)


class FakeLog:
    log_id = "fake"

    def __init__(self, tamanos, *, recorte=None, errores=(), solo_tiles_completos=False):
        self.tamanos = list(tamanos) if isinstance(tamanos, (list, tuple)) else [tamanos]
        self.recorte = recorte
        self.errores = list(errores)
        self.solo_tiles_completos = solo_tiles_completos
        self.consultas = 0
        self.fetches = []

    def tree_size(self):
        self.consultas += 1
        return self.tamanos.pop(0) if len(self.tamanos) > 1 else self.tamanos[0]

    def fetch(self, start, tree_size):
        self.fetches.append(start)
        if self.errores:
            raise self.errores.pop(0)
        if self.solo_tiles_completos and start // 256 >= tree_size // 256:
            return []
        if self.recorte:
            return self.recorte(start)
        return [raw(i) for i in range(start, min(start - start % 256 + 256, tree_size))]


class FakeStore:
    def __init__(self, checkpoint=None, *, fallar=None):
        self.checkpoints = {} if checkpoint is None else {"fake": checkpoint}
        self.bloques = []
        self.fallar = fallar  # excepción que se lanza siempre, o lista con una por llamada

    def write_block(self, events):
        if isinstance(self.fallar, list) and self.fallar:
            raise self.fallar.pop(0)
        if isinstance(self.fallar, Exception):
            raise self.fallar
        self.bloques.append(events)
        return {"entradas": len(events), "por_dominio": 0, "gob_mx": 0, "sin_dominio_registrado": 0}

    def get_checkpoint(self, log_id):
        return self.checkpoints.get(log_id)

    def save_checkpoint(self, log_id, next_index, tree_size):
        self.checkpoints[log_id] = (next_index, tree_size)

    def crear_checkpoint(self, log_id, next_index, tree_size):
        if log_id in self.checkpoints:
            return False
        self.checkpoints[log_id] = (next_index, tree_size)
        return True


class Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class Parada:
    """Sustituto de threading.Event: cada espera avanza el reloj falso; se detiene tras `maximo` esperas."""

    def __init__(self, reloj, maximo):
        self.reloj = reloj
        self.maximo = maximo
        self.esperas = []

    def is_set(self):
        return len(self.esperas) >= self.maximo

    def wait(self, segundos):
        self.esperas.append(segundos)
        self.reloj.t += segundos
        return self.is_set()


def lineas_json(capsys):
    return [json.loads(linea) for linea in capsys.readouterr().out.splitlines() if linea.startswith("{")]


class StoreConErroresDetector(FakeStore):
    """Un store cuyo detector falló en dos eventos del bloque."""

    def write_block(self, events):
        conteos = super().write_block(events)
        return {**conteos, "candidatos": 0, "senales": 0, "errores_detector": 2,
                "primer_idx_error_detector": events[0].idx, "detalle_error_detector": "KeyError: 'x'"}


def test_worker_avisa_errores_detector(capsys):
    store = StoreConErroresDetector((0, 256))
    assert Worker(FakeLog(256), store).run_once() == 256
    assert store.checkpoints["fake"] == (256, 256)  # el bloque avanza aunque el detector haya fallado
    avisos = [x for x in lineas_json(capsys) if x["evento"] == "errores_detector"]
    assert len(avisos) == 1 and avisos[0]["nivel"] == "WARN"
    assert (avisos[0]["log_id"], avisos[0]["errores"], avisos[0]["primer_idx"]) == ("fake", 2, 0)
    assert avisos[0]["detalle"] == "KeyError: 'x'"


def test_worker_sin_errores_detector_no_avisa(capsys):
    Worker(FakeLog(256), FakeStore((0, 256))).run_once()
    assert not [x for x in lineas_json(capsys) if x["evento"] == "errores_detector"]


def test_avanza_checkpoint_tras_bloque():
    store = FakeStore((0, 256))
    assert Worker(FakeLog(256), store).run_once() == 256
    assert store.checkpoints["fake"] == (256, 256)


def test_reanuda_desde_checkpoint():
    log = FakeLog(1024)
    Worker(log, FakeStore((512, 512))).run_once()
    assert log.fetches == [512]


def test_respuesta_parcial_avanza_solo_lo_recibido():
    store = FakeStore((256, 256))
    log = FakeLog(1024, recorte=lambda start: [raw(i) for i in range(start, start + 4)])
    assert Worker(log, store).run_once() == 4
    assert store.checkpoints["fake"][0] == 260


def test_falla_de_escritura_no_mueve_checkpoint():
    store = FakeStore((0, 256), fallar=[RuntimeError("falla")])
    log = FakeLog(256)
    worker = Worker(log, store)
    with pytest.raises(RuntimeError):
        worker.run_once()
    assert store.checkpoints["fake"] == (0, 256)
    assert worker.run_once() == 256
    assert log.fetches == [0, 0]
    assert store.checkpoints["fake"] == (256, 256)


def test_log_sin_crecer_no_hace_trabajo():
    log = FakeLog(512)
    assert Worker(log, FakeStore((512, 512))).run_once() == 0
    assert log.fetches == []


def test_indices_no_contiguos_detienen_el_bloque():
    store = FakeStore((10, 10))
    log = FakeLog(1024, recorte=lambda start: [raw(10), raw(11), raw(13)])
    assert Worker(log, store).run_once() == 2
    assert store.checkpoints["fake"][0] == 12


def test_sin_checkpoint_lanza():
    with pytest.raises(SinCheckpoint):
        Worker(FakeLog(1024), FakeStore()).run_once()


def test_tree_size_solo_se_consulta_al_alcanzar_el_conocido():
    log = FakeLog(1024)
    worker = Worker(log, FakeStore((0, 0)))
    assert [worker.run_once() for _ in range(4)] == [256] * 4
    assert log.consultas == 1
    assert worker.run_once() == 0  # alcanzó el conocido: vuelve a consultar
    assert log.consultas == 2


def test_tile_incompleto_vuelve_a_consultar_tree_size():
    # tiled: el último tile está incompleto y no se lee; sin volver a consultar, el worker se quedaría ahí.
    log = FakeLog([300, 600], solo_tiles_completos=True)
    worker = Worker(log, FakeStore((0, 0)))
    assert worker.run_once() == 256  # consulta: 300
    assert worker.run_once() == 0  # tile 1 incompleto (300 entradas); no consulta, aún no alcanza 300
    assert worker.run_once() == 256  # vuelve a consultar: 600, el tile 1 ya está completo
    assert log.consultas == 2


def test_bloque_con_entrada_corrupta_avanza_checkpoint():
    store = FakeStore((0, 256))
    corrupta = RawEntry(idx=0, timestamp_ms=1, entry_type="x509", der=b"\x30\x03basura", tbs=None)
    log = FakeLog(256, recorte=lambda start: [corrupta] + [raw(i) for i in range(1, 256)])
    assert Worker(log, store).run_once() == 256
    assert store.bloques[0][0].parse_error is True
    assert store.checkpoints["fake"] == (256, 256)


def test_error_transitorio_hace_backoff_y_reintenta(capsys):
    reloj = Reloj()
    log = FakeLog(256, errores=[httpx.ConnectError("sin red"), httpx.ConnectError("sin red")])
    store = FakeStore((0, 256))
    parada = Parada(reloj, maximo=3)
    Worker(log, store, reloj=reloj).run_forever(parada)
    assert 1 <= parada.esperas[0] <= 1.25 and 2 <= parada.esperas[1] <= 2.5
    assert parada.esperas[2] == 5  # ya al día: espera poll_seconds
    assert store.checkpoints["fake"] == (256, 256)
    avisos = [x for x in lineas_json(capsys) if x["evento"] == "error_transitorio"]
    assert [x["errores_consecutivos"] for x in avisos] == [1, 2]


def test_error_determinista_se_registra_y_no_avanza(capsys):
    reloj = Reloj()
    log = FakeLog(512)
    store = FakeStore((0, 512), fallar=InvalidRequest("Key may not be empty"))
    parada = Parada(reloj, maximo=2)
    Worker(log, store, reloj=reloj, backoff_max=60).run_forever(parada)
    assert parada.esperas == [60, 60]
    assert log.fetches == [0, 0]
    assert store.checkpoints["fake"] == (0, 512)
    error = next(x for x in lineas_json(capsys) if x["evento"] == "error_determinista")
    assert (error["nivel"], error["tipo"], error["desde"], error["hasta"]) == ("ERROR", "InvalidRequest", 0, 256)


def test_aviso_log_congelado(capsys):
    reloj = Reloj()
    parada = Parada(reloj, maximo=31)
    Worker(FakeLog(512), FakeStore((512, 512)), reloj=reloj, poll_seconds=60).run_forever(parada)
    avisos = [x for x in lineas_json(capsys) if x["evento"] == "log_congelado"]
    assert len(avisos) == 1 and avisos[0]["nivel"] == "WARN"


def test_aviso_worker_atascado(capsys):
    reloj = Reloj()
    store = FakeStore((0, 1024), fallar=WriteTimeout("timeout", write_type=WriteType.SIMPLE))
    parada = Parada(reloj, maximo=25)
    Worker(FakeLog(1024), store, reloj=reloj).run_forever(parada)
    avisos = [x for x in lineas_json(capsys) if x["evento"] == "worker_atascado"]
    assert len(avisos) == 1 and avisos[0]["lag"] == 1024


def test_cli_sin_checkpoint_sale_con_codigo_2():
    assert main(["--log", "fake"], logs={"fake": FakeLog(1024)}, store=FakeStore()) == 2


def test_crear_checkpoint_en_la_punta_alineada_y_sin_pisar():
    store = FakeStore()
    logs = {"fake": FakeLog(1000)}
    assert main(["--log", "fake", "--crear-checkpoint", "punta"], logs=logs, store=store) == 0
    assert store.checkpoints["fake"] == (768, 1000)
    assert main(["--log", "fake", "--crear-checkpoint", "0"], logs=logs, store=store) == 1
    assert store.checkpoints["fake"] == (768, 1000)
