"""Adaptadores para leer logs de CT por índice: RFC 6962 (get-entries) y tiled (static-ct-api).

Los dos devuelven RawEntry desde `start` hasta donde alcance una petición, nunca más allá de `tree_size`.
Los errores HTTP se propagan: el reintento es responsabilidad del worker.
"""

import base64
from pathlib import Path
from typing import Protocol

import httpx
import yaml

from ingesta.modelo import RawEntry
from ingesta.parser import ENTRADAS_POR_TILE, parse_rfc6962, parse_tile

USER_AGENT = "huella-digital-bdnr/0.1 (proyecto academico ITAM)"
CONFIG = Path(__file__).parent / "config.yaml"


class CTLog(Protocol):
    log_id: str

    def tree_size(self) -> int: ...

    def cabeza(self) -> tuple[int, int]: ...

    def fetch(self, start: int, tree_size: int) -> list[RawEntry]: ...


def cliente_por_defecto() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}, timeout=30)


def tile_path(n: int) -> str:
    """Ruta de un tile de datos: el índice en grupos de 3 dígitos, todos menos el último con prefijo x."""
    grupos = []
    while True:
        grupos.append(f"{n % 1000:03d}")
        n //= 1000
        if n == 0:
            break
    grupos.reverse()
    return "tile/data/" + "/".join(["x" + g for g in grupos[:-1]] + [grupos[-1]])


class RFC6962Log:
    def __init__(self, log_id: str, url: str, client: httpx.Client):
        self.log_id = log_id
        self.url = url
        self.client = client

    def tree_size(self) -> int:
        return self.cabeza()[0]

    def cabeza(self) -> tuple[int, int]:
        """(tree_size, timestamp_ms) del STH firmado."""
        sth = self.client.get(self.url + "ct/v1/get-sth").raise_for_status().json()
        return sth["tree_size"], sth["timestamp"]

    def fetch(self, start: int, tree_size: int) -> list[RawEntry]:
        fin = min(start - start % ENTRADAS_POR_TILE + ENTRADAS_POR_TILE - 1, tree_size - 1)
        if fin < start:
            return []
        resp = self.client.get(self.url + "ct/v1/get-entries", params={"start": start, "end": fin})
        entradas = resp.raise_for_status().json()["entries"]
        return [parse_rfc6962(e, start + i) for i, e in enumerate(entradas)]


class TiledLog:
    def __init__(self, log_id: str, url: str, client: httpx.Client):
        self.log_id = log_id
        self.url = url
        self.client = client

    def tree_size(self) -> int:
        checkpoint = self.client.get(self.url + "checkpoint").raise_for_status().text
        return int(checkpoint.splitlines()[1])

    def cabeza(self) -> tuple[int, int]:
        """(tree_size, timestamp_ms) del checkpoint, con la hora de su firma RFC 6962."""
        checkpoint = self.client.get(self.url + "checkpoint").raise_for_status().text
        return int(checkpoint.splitlines()[1]), timestamp_de_checkpoint(checkpoint)

    def fetch(self, start: int, tree_size: int) -> list[RawEntry]:
        tile = start // ENTRADAS_POR_TILE
        if tile >= tree_size // ENTRADAS_POR_TILE:
            return []  # solo se leen tiles completos
        datos = self.client.get(self.url + tile_path(tile)).raise_for_status().content
        return [r for r in parse_tile(datos, tile) if r.idx >= start]


def timestamp_de_checkpoint(texto: str) -> int:
    """Hora firmada de un checkpoint de static-ct-api.

    El log firma con dos llaves bajo su propio nombre; solo la RFC6962NoteSignature trae la hora:
    key hash (4 bytes) | timestamp (8) | hash alg (1) | sig alg (1) | largo de la firma (2) | firma.
    """
    lineas = texto.split("\n")
    origen = lineas[0]
    for linea in lineas[lineas.index("") + 1 :]:
        if not linea.startswith("— "):
            continue
        nombre, firma_b64 = linea[2:].rsplit(" ", 1)
        if nombre != origen:
            continue  # cofirmas de testigos
        firma = base64.b64decode(firma_b64)
        if len(firma) >= 16 and len(firma) == 16 + int.from_bytes(firma[14:16], "big"):
            return int.from_bytes(firma[4:12], "big")
    raise ValueError("el checkpoint no trae una firma RFC 6962 con timestamp")


_TIPOS = {"rfc6962": RFC6962Log, "tiled": TiledLog}


def cargar_logs(path: str | Path = CONFIG, client: httpx.Client | None = None) -> dict[str, CTLog]:
    config = yaml.safe_load(Path(path).read_text())
    client = client or cliente_por_defecto()
    return {log["id"]: _TIPOS[log["tipo"]](log["id"], log["url"], client) for log in config["logs"]}
