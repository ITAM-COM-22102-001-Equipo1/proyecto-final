"""Baja los fixtures reales de los tests del parser. Se corre una vez y los archivos se versionan.

    uv run python pruebas/fixtures/descargar_fixtures.py
"""

import hashlib
import json
from pathlib import Path

import httpx

AQUI = Path(__file__).parent
USER_AGENT = "huella-digital-bdnr/0.1 (proyecto academico ITAM)"

PARCELYARD = "https://storage.googleapis.com/parcelyard2027h1.prod.certificate.transparency.goog/"
TILE_PATH = "tile/data/x003/x214/213"  # tile 3214213
TILE_BYTES = 376_879
TILE_SHA256 = "4a808e6edcb4f7be6a36bb3214cde88dddfb4c1834bc05f64cb11efc9ca136f9"

ELEPHANT = "https://elephant2027h1.ct.sectigo.com/"
ENTRADAS_A_GUARDAR = 4


def bajar_tile(client: httpx.Client) -> None:
    datos = client.get(PARCELYARD + TILE_PATH).raise_for_status().content
    sha = hashlib.sha256(datos).hexdigest()
    if len(datos) != TILE_BYTES or sha != TILE_SHA256:
        raise SystemExit(f"El tile no coincide: {len(datos)} B, sha256 {sha}")
    (AQUI / "parcelyard2027h1_tile_3214213.bin").write_bytes(datos)


def bajar_rfc6962(client: httpx.Client) -> None:
    tree_size = client.get(ELEPHANT + "ct/v1/get-sth").raise_for_status().json()["tree_size"]
    inicio = (tree_size // 256 - 1) * 256  # inicio del último bloque completo
    resp = client.get(ELEPHANT + "ct/v1/get-entries", params={"start": inicio, "end": inicio + 255})
    entradas = resp.raise_for_status().json()["entries"][:ENTRADAS_A_GUARDAR]
    if len(entradas) < ENTRADAS_A_GUARDAR:
        raise SystemExit(f"El log devolvió solo {len(entradas)} entradas")
    salida = {"start": inicio, "entries": entradas}
    (AQUI / "elephant2027h1_entries.json").write_text(json.dumps(salida, indent=1) + "\n")


def main() -> None:
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30) as client:
        bajar_tile(client)
        bajar_rfc6962(client)
    print("fixtures listos")


if __name__ == "__main__":
    main()
