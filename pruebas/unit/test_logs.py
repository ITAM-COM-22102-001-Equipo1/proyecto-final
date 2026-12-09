import base64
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
    # 2027h2 desde el 9-dic: desde el 13-dic los certificados de 200 días vencen después del 1-jul-2027
    assert set(logs) == {"elephant2027h1", "parcelyard2027h1", "elephant2027h2", "parcelyard2027h2"}
    assert isinstance(logs["elephant2027h1"], RFC6962Log) and isinstance(logs["elephant2027h2"], RFC6962Log)
    assert isinstance(logs["parcelyard2027h1"], TiledLog) and isinstance(logs["parcelyard2027h2"], TiledLog)
    assert all(log.log_id == clave for clave, log in logs.items())


@pytest.mark.parametrize("compose", ["compose.yml", "compose.dev.yml"])
def test_cada_log_tiene_consumidor_y_verificador(compose):
    import yaml
    servicios = yaml.safe_load((Path(__file__).parents[2] / "infra" / compose).read_text())["services"]
    verificados = servicios["verificador"]["command"]
    for log_id in cargar_logs():
        assert servicios[f"consumidor-{log_id}"]["command"] == ["--log", log_id]
        assert log_id in verificados



def _checkpoint(origen, tree_size, firmas):
    return f"{origen}\n{tree_size}\nhashraiz=\n\n" + "".join(f"— {n} {base64.b64encode(f).decode()}\n" for n, f in firmas)


def _firma_rfc6962(ts_ms):  # key hash (4) + timestamp (8) + hash alg, sig alg, uint16 largo, firma
    firma = b"\x30" * 71
    return b"\x0e\x33\xad\x4b" + ts_ms.to_bytes(8, "big") + b"\x04\x03" + len(firma).to_bytes(2, "big") + firma


def test_cabeza_rfc_lee_tree_size_y_timestamp():
    log = RFC6962Log("r", URL, cliente(lambda r: httpx.Response(200, json={"tree_size": 925825039, "timestamp": 1794856565898})))
    assert log.cabeza() == (925825039, 1794856565898)


def test_cabeza_tiled_lee_timestamp_de_la_firma_rfc6962():
    texto = _checkpoint("log.example/x", 843810355, [
        ("log.example/x", b"\x01\x02\x03\x04" + b"\x55" * 64),   # firma sin timestamp (Ed25519)
        ("log.example/x", _firma_rfc6962(1794856651004)),
        ("testigo.example", b"\x09" * 76),
    ])
    log = TiledLog("t", URL, cliente(lambda r: httpx.Response(200, text=texto)))
    assert log.cabeza() == (843810355, 1794856651004)


def test_cabeza_tiled_sin_firma_con_timestamp_lanza():
    texto = _checkpoint("log.example/x", 10, [("log.example/x", b"\x01\x02\x03\x04" + b"\x55" * 64)])
    with pytest.raises(ValueError):
        TiledLog("t", URL, cliente(lambda r: httpx.Response(200, text=texto))).cabeza()
