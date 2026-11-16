import json
from pathlib import Path

import httpx
import pytest

from ingesta.logs import RFC6962Log, TiledLog, cargar_logs, tile_path

FIXTURES = Path(__file__).parent.parent / "fixtures"
FIXTURE_TILE = (FIXTURES / "parcelyard2027h1_tile_3214213.bin").read_bytes()
FIXTURE_RFC = json.loads((FIXTURES / "elephant2027h1_entries.json").read_text())
URL = "https://log.example/"


def cliente(manejador, peticiones=None):
    def registrar(request):
        if peticiones is not None:
            peticiones.append(request)
        return manejador(request)

    return httpx.Client(transport=httpx.MockTransport(registrar))


def test_tile_path():
    assert tile_path(5) == "tile/data/005"
    assert tile_path(1000) == "tile/data/x001/000"
    assert tile_path(3214213) == "tile/data/x003/x214/213"


def test_tiled_tree_size_lee_linea_2_del_checkpoint():
    log = TiledLog("t", URL, cliente(lambda r: httpx.Response(200, text="origen\n822799909\nhash\n")))
    assert log.tree_size() == 822799909


def test_tiled_no_pide_tile_incompleto():
    peticiones = []
    log = TiledLog("t", URL, cliente(lambda r: httpx.Response(200, content=FIXTURE_TILE), peticiones))
    assert log.fetch(768, tree_size=1000) == []
    assert peticiones == []


def test_tiled_filtra_desde_start():
    def manejador(request):
        assert request.url.path == "/tile/data/x003/x214/213"
        return httpx.Response(200, content=FIXTURE_TILE)

    start = 3214213 * 256 + 10
    raws = TiledLog("t", URL, cliente(manejador)).fetch(start, tree_size=3214214 * 256)
    assert len(raws) == 246
    assert raws[0].idx == start


def _respuesta_rfc(n):
    return httpx.Response(200, json={"entries": FIXTURE_RFC["entries"][:n]})


def test_rfc_pide_bloque_alineado():
    peticiones = []
    RFC6962Log("r", URL, cliente(lambda r: _respuesta_rfc(4), peticiones)).fetch(300, tree_size=10_000)
    assert peticiones[0].url.params["start"] == "300"
    assert peticiones[0].url.params["end"] == "511"


def test_rfc_no_pasa_de_tree_size():
    peticiones = []
    RFC6962Log("r", URL, cliente(lambda r: _respuesta_rfc(4), peticiones)).fetch(300, tree_size=400)
    assert peticiones[0].url.params["end"] == "399"


def test_rfc_respuesta_corta_devuelve_lo_recibido():
    raws = RFC6962Log("r", URL, cliente(lambda r: _respuesta_rfc(4))).fetch(300, tree_size=10_000)
    assert len(raws) == 4
    assert [r.idx for r in raws] == [300, 301, 302, 303]


def test_rfc_tree_size_lee_get_sth():
    def manejador(request):
        assert request.url.path == "/ct/v1/get-sth"
        return httpx.Response(200, json={"tree_size": 925061900, "timestamp": 1})

    assert RFC6962Log("r", URL, cliente(manejador)).tree_size() == 925061900


def test_error_http_se_propaga():
    log = RFC6962Log("r", URL, cliente(lambda r: httpx.Response(503)))
    with pytest.raises(httpx.HTTPStatusError):
        log.tree_size()


def test_cargar_logs_lee_config():
    logs = cargar_logs()
    assert set(logs) == {"elephant2027h1", "parcelyard2027h1"}
    assert isinstance(logs["elephant2027h1"], RFC6962Log)
    assert isinstance(logs["parcelyard2027h1"], TiledLog)
    assert all(log.log_id == clave for clave, log in logs.items())

