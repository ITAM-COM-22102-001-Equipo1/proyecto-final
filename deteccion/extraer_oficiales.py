"""Portales de gobierno fuera de gob.mx, tomados del directorio oficial de gob.mx (se corre una vez por versión).

    uv run python -m deteccion.extraer_oficiales [--js URL]

El directorio (https://www.gob.mx/gobierno/) es una app de Vue: los nombres y enlaces de dependencias y
entidades viven en un archivo de compilación cuyo nombre cambia con cada despliegue. Si la URL por omisión
ya no existe, se busca en el HTML de la página el `chunk-*.js` que trae los enlaces y se pasa con --js.
El archivo se guarda en datos/descargas/ (no se versiona) y su sha256 queda en el encabezado de la salida.
"""

import argparse
import re
import sys
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import httpx

from ingesta.dominios import dominio_registrado, normalizar_san

RAIZ = Path(__file__).resolve().parents[1]
JS_POR_OMISION = "https://www.gob.mx/gobierno/js/chunk-59fc6dff.58d4e2bb.js"
SALIDA = RAIZ / "datos" / "estaticos" / "oficiales_gobierno.txt"
DESCARGAS = RAIZ / "datos" / "descargas" / "gobmx"
USER_AGENT = "huella-digital-bdnr/0.1 (proyecto academico ITAM)"
_URL = re.compile(r'url:"(https?://[^"]+)"')
MINIMO, MAXIMO = 70, 100  # valor esperado del plan: ~85 dominios
EXTRA = ("buengobierno.gob.mx\t# compras: upcp-cnetservicios, upcp-compranet e historico-compranet (también lo cubre gob.mx)",)


def dominios_fuera_de_gobmx(js: str) -> list[str]:
    """Dominios registrables de los enlaces del directorio que no están bajo gob.mx, sin repetir y en orden."""
    salida = []
    for url in _URL.findall(js):
        host = normalizar_san(httpx.URL(url).host)
        if host is None or host == "gob.mx" or host.endswith(".gob.mx"):
            continue
        dominio = dominio_registrado(host)
        if dominio and dominio not in salida:
            salida.append(dominio)
    return sorted(salida)


# Una entrada del directorio: `{…name:"…",…,url:"…"}` (dependencias, entidades y estados). `short_name` no cuenta.
# El nombre va entre comillas simples cuando lleva comillas dobles.
_ENTRADA = re.compile(r'\{[^{}]*?(?<!\w)name:(?:"([^"]*)"|\'([^\']*)\')[^{}]*?' + _URL.pattern + r'[^{}]*\}')


def enlaces_con_nombre(js: str) -> list[tuple[str, str]]:
    """(nombre, dominio registrable del enlace) de cada entrada del directorio; sin las que no tienen dominio."""
    salida = []
    for dobles, simples, url in _ENTRADA.findall(js):
        nombre = dobles or simples
        host = normalizar_san(httpx.URL(url).host)
        dominio = dominio_registrado(host) if host else None
        if dominio:
            salida.append((nombre.strip(), dominio))
    return salida


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--js", default=JS_POR_OMISION)
    opciones = args.parse_args(argv)
    respuesta = httpx.get(opciones.js, headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=30)
    respuesta.raise_for_status()
    DESCARGAS.mkdir(parents=True, exist_ok=True)
    (DESCARGAS / Path(httpx.URL(opciones.js).path).name).write_bytes(respuesta.content)
    dominios = dominios_fuera_de_gobmx(respuesta.text)
    if not MINIMO <= len(dominios) <= MAXIMO:
        print(f"Se esperaban {MINIMO}-{MAXIMO} dominios y salieron {len(dominios)}: revisa el JS.", file=sys.stderr)
        return 1
    fecha = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    encabezado = [
        "# Portales de gobierno con dominio fuera de gob.mx: nunca generan señal (Plan 2, Tarea 2).",
        "# Fuente: directorio de https://www.gob.mx/gobierno/ (dependencias y entidades), archivo de compilación",
        f"#   {opciones.js}",
        f"#   sha256 {sha256(respuesta.content).hexdigest()}, descargado el {fecha}.",
        "# Se extrae con `uv run python -m deteccion.extraer_oficiales`; un dominio registrable por línea.",
        f"# {len(dominios)} dominios del directorio, más los agregados a mano al final.",
    ]
    SALIDA.write_text("\n".join([*encabezado, *dominios, *EXTRA]) + "\n")
    print(f"{len(dominios)} dominios en {SALIDA.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
