"""Descarga listas públicas de phishing a datos/privado/feeds/, para cruzarlas después con las señales en la VM.

Solo se bajan archivos completos y el cruce es local: ningún dominio detectado sale de la VM. Las listas no se
republican; el reporte lleva solo agregados («al menos X % apareció después en una lista»). Fuentes y términos en
datos/estaticos/FUENTES.md. En la VM corre con cron dos veces al día:

    uv run python -m deteccion.feeds

PhishTank queda fuera hasta tener cuenta: su User-Agent debe llevar un usuario registrado.
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

RAIZ = Path(__file__).resolve().parents[1]
PRIVADO = RAIZ / "datos" / "privado"
USER_AGENT = "huella-digital-bdnr/0.1 (proyecto academico ITAM)"

FUENTES = {  # nombre → (URL, extensión del archivo guardado)
    "openphish": ("https://raw.githubusercontent.com/openphish/public_feed/refs/heads/main/feed.txt", "txt"),
    "sans-isc": ("https://isc.sans.edu/feeds/domaindata.json.gz", "json.gz"),
}


def descargar(nombre: str, destino: Path, cliente: httpx.Client, ahora: datetime) -> Path:
    """Baja una lista y la guarda como <destino>/<nombre>/<AAAA-MM-DD-HHMMZ>.<ext>; nunca deja un archivo a medias."""
    url, extension = FUENTES[nombre]
    respuesta = cliente.get(url, headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=60)
    respuesta.raise_for_status()
    if not respuesta.content:
        raise ValueError("respuesta vacía")
    carpeta = destino / nombre
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{ahora.astimezone(timezone.utc):%Y-%m-%d-%H%MZ}.{extension}"
    parcial = ruta.with_name(ruta.name + ".part")
    parcial.write_bytes(respuesta.content)
    parcial.replace(ruta)
    return ruta


def main(argv: list[str] | None = None, *, cliente: httpx.Client | None = None, ahora: datetime | None = None,
         privado: Path = PRIVADO) -> int:
    args = argparse.ArgumentParser(description="Descarga listas públicas de phishing a datos/privado/feeds/.")
    args.add_argument("--destino", type=Path, default=privado / "feeds")
    opciones = args.parse_args(argv)
    if not opciones.destino.resolve().is_relative_to(privado.resolve()):
        args.error(f"--destino debe estar dentro de {privado}")
    cliente = cliente or httpx.Client()
    ahora = ahora or datetime.now(timezone.utc)
    fallas = 0
    for nombre in FUENTES:
        try:
            ruta = descargar(nombre, opciones.destino, cliente, ahora)
            print(f"{ahora:%Y-%m-%dT%H:%MZ} {nombre}: {ruta.stat().st_size} bytes → {ruta.name}", flush=True)
        except (httpx.HTTPError, ValueError, OSError) as e:
            fallas += 1
            print(f"{ahora:%Y-%m-%dT%H:%MZ} {nombre}: falla {type(e).__name__}: {e}"[:300], file=sys.stderr, flush=True)
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
