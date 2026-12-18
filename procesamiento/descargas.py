"""Baja la 69-B, los contratos 2023-2026, el censo y el directorio de gob.mx, y fija cada descarga en un manifiesto.

    uv run python -m procesamiento.descargas --todas
    uv run python -m procesamiento.descargas --fuente censo2020
    uv run python -m procesamiento.descargas --registrar ARCHIVO --fuente contratos_2026

Los archivos van a datos/privado/descargas/<nombre>/<AAAA-MM-DD>-<archivo> (fuera de git). El manifiesto
datos/estaticos/descargas.json sí se versiona: una entrada por descarga con URL, bytes, sha256 y fecha.
Solo se piden los hosts de HOSTS_OFICIALES, una descarga a la vez, sin reintentos y con el User-Agent del
proyecto. Con 403 o 429 se detiene y se reporta: nunca se cambia el agente ni se agregan cabeceras.
"""

import argparse
import base64
import csv
import hashlib
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import httpx

from deteccion.extraer_oficiales import JS_POR_OMISION
from deteccion.feeds import USER_AGENT

RAIZ = Path(__file__).resolve().parents[1]
PRIVADO = RAIZ / "datos" / "privado"
MANIFIESTO = RAIZ / "datos" / "estaticos" / "descargas.json"
MAX_REDIRECCIONES = 5
_CONTRATOS = "https://upcp-cnetservicios.buengobierno.gob.mx/norah/documentos/recursos/lck/expedientes/obtener/"
_COMPRASMX = "https://comprasmx.buengobierno.gob.mx/datos-abiertos"


class DescargaInvalida(Exception):
    """El archivo no pasó una verificación (hash, MD5, columnas, host o vacío)."""


class DescargaRechazada(Exception):
    """El servidor respondió 403 o 429: se detiene sin reintentar."""


class ArchivoCambiado(Exception):
    """El archivo en disco no es el que registró el manifiesto."""


@dataclass(frozen=True)
class Fuente:
    nombre: str
    url: str
    archivo: str
    pagina_oficial: str
    sha256_fijo: str | None = None
    md5_cabecera: bool = False  # comparar el MD5 del cuerpo con la cabecera Content-MD5
    columnas: int | None = None  # columnas esperadas en el encabezado del CSV
    codificacion: str = "cp1252"


@dataclass(frozen=True)
class Descarga:
    nombre: str
    url: str
    archivo: str
    bytes: int
    sha256: str
    fecha: str  # ISO 8601 en UTC, con zona


def _contratos(nombre: str, archivo: str) -> Fuente:
    return Fuente(nombre, _CONTRATOS + archivo, archivo, _COMPRASMX, columnas=73)


FUENTES = {f.nombre: f for f in (
    Fuente("69b", "https://wu1agsprosta001.blob.core.windows.net/agsc-publicaciones/Datos_abiertos/Documents_AGAFF/"
           "Listado_completo_69-B.csv", "Listado_completo_69-B.csv",
           "https://www.sat.gob.mx/minisitio/DatosAbiertos/contribuyentes_publicados.html", md5_cabecera=True),
    _contratos("contratos_2023", "Contratos_CompraNet_2023.csv"),
    _contratos("contratos_2024", "Contratos_CompraNet_2024.csv"),
    _contratos("contratos_2025", "Contratos_ComprasMX_2025.csv"),
    _contratos("contratos_2026", "Contratos_ComprasMX_2026.csv"),
    Fuente("censo2020", "https://www.inegi.org.mx/contenidos/programas/ccpv/2020/tabulados/"
           "cpv2020_b_eum_01_poblacion.xlsx", "cpv2020_b_eum_01_poblacion.xlsx",
           "https://www.inegi.org.mx/programas/ccpv/2020/",
           sha256_fijo="387965e04fa3aa0494fdd35a6e6fd16f2da02f35a87289955f2f9df8a6c5f39d"),
    Fuente("directorio_gobmx", JS_POR_OMISION, Path(httpx.URL(JS_POR_OMISION).path).name,
           "https://www.gob.mx/gobierno/"),
)}
HOSTS_OFICIALES = frozenset({httpx.URL(f.url).host for f in FUENTES.values()} | {"www.gob.mx"})


def _revisar_url(url: httpx.URL) -> None:
    if url.scheme != "https" or url.host not in HOSTS_OFICIALES:
        raise DescargaInvalida(f"{url.host} no está en HOSTS_OFICIALES (o no es https)")


def _sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        while trozo := f.read(1 << 20):
            h.update(trozo)
    return h.hexdigest()


def _revisar_archivo(f: Fuente, ruta: Path, n: int, sha: str) -> None:
    """Verificaciones que no dependen de la respuesta HTTP: vacío, hash fijo y columnas del encabezado."""
    if n == 0:
        raise DescargaInvalida(f"{f.nombre}: archivo vacío")
    if f.sha256_fijo and sha != f.sha256_fijo:
        raise DescargaInvalida(f"{f.nombre}: sha256 {sha} distinto del fijo {f.sha256_fijo}")
    if f.columnas:
        with ruta.open("rb") as x:
            linea = x.readline(1 << 20).decode(f.codificacion, errors="replace").lstrip("﻿ï»¿")
        columnas = len(next(csv.reader([linea])))
        if columnas != f.columnas:
            raise DescargaInvalida(f"{f.nombre}: el encabezado trae {columnas} columnas, se esperaban {f.columnas}")


def _guardar(f: Fuente, respuesta: httpx.Response, directorio: Path, ahora: datetime) -> Descarga:
    """Escribe el cuerpo en streaming a un .part, lo verifica y solo entonces le pone su nombre."""
    fecha = ahora.astimezone(timezone.utc)
    carpeta = directorio / f.nombre
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{fecha:%Y-%m-%d}-{f.archivo}"
    parcial = ruta.with_name(ruta.name + ".part")
    h256, h5, n = hashlib.sha256(), hashlib.md5(usedforsecurity=False), 0
    try:
        with parcial.open("wb") as salida:
            for trozo in respuesta.iter_bytes():
                salida.write(trozo)
                h256.update(trozo)
                h5.update(trozo)
                n += len(trozo)
        if f.md5_cabecera:
            cabecera = respuesta.headers.get("Content-MD5")
            if cabecera != base64.b64encode(h5.digest()).decode():
                raise DescargaInvalida(f"{f.nombre}: el MD5 del cuerpo no coincide con Content-MD5 ({cabecera})")
        _revisar_archivo(f, parcial, n, h256.hexdigest())
    except BaseException:
        parcial.unlink(missing_ok=True)
        raise
    parcial.replace(ruta)
    return Descarga(f.nombre, f.url, ruta.name, n, h256.hexdigest(), fecha.isoformat(timespec="seconds"))


def descargar(f: Fuente, directorio: Path, cliente: httpx.Client, ahora: datetime) -> Descarga:
    """Baja una fuente a <directorio>/<nombre>/<AAAA-MM-DD>-<archivo>; nunca deja un archivo a medias."""
    if not directorio.resolve().is_relative_to(PRIVADO.resolve()):
        raise ValueError(f"las descargas solo se escriben dentro de datos/privado/, no en {directorio}")
    url = httpx.URL(f.url)
    _revisar_url(url)
    for _ in range(MAX_REDIRECCIONES + 1):
        # follow_redirects=False aunque el cliente diga otra cosa: cada salto se revisa contra la lista.
        with cliente.stream("GET", url, headers={"User-Agent": USER_AGENT}, follow_redirects=False,
                            timeout=60) as respuesta:
            if respuesta.is_redirect:
                url = respuesta.url.join(respuesta.headers["Location"])
                _revisar_url(url)
                continue
            if respuesta.status_code in (403, 429):
                raise DescargaRechazada(f"{f.nombre}: HTTP {respuesta.status_code}")
            respuesta.raise_for_status()
            return _guardar(f, respuesta, directorio, ahora)
    raise DescargaInvalida(f"{f.nombre}: más de {MAX_REDIRECCIONES} redirecciones")


def _descargas(manifiesto: Path) -> list[Descarga]:
    return [Descarga(**e) for e in json.loads(manifiesto.read_text())] if manifiesto.exists() else []


def _mas_reciente(descargas: list[Descarga]) -> Descarga:
    return sorted(descargas, key=lambda d: datetime.fromisoformat(d.fecha))[-1]


def registrar(manifiesto: Path, d: Descarga) -> None:
    """Agrega una entrada al manifiesto; nunca reemplaza las anteriores."""
    entradas = [asdict(x) for x in _descargas(manifiesto)] + [asdict(d)]
    parcial = manifiesto.with_name(manifiesto.name + ".part")
    parcial.write_text(json.dumps(entradas, ensure_ascii=False, indent=2) + "\n")
    parcial.replace(manifiesto)


def verificar(ruta: Path, nombre: str, manifiesto: Path = MANIFIESTO) -> None:
    """Lanza ArchivoCambiado si el archivo no tiene entrada o si su sha256 no es el de la entrada más reciente."""
    entradas = [d for d in _descargas(manifiesto) if d.nombre == nombre and d.archivo == ruta.name]
    if not entradas:
        raise ArchivoCambiado(f"{ruta.name} no está en el manifiesto de {nombre}")
    esperado = _mas_reciente(entradas).sha256
    if _sha256(ruta) != esperado:
        raise ArchivoCambiado(f"{ruta.name} cambió: su sha256 ya no es {esperado}")


def ultima(nombre: str, manifiesto: Path = MANIFIESTO) -> Descarga:
    """La descarga más reciente de una fuente."""
    entradas = [d for d in _descargas(manifiesto) if d.nombre == nombre]
    if not entradas:
        raise KeyError(f"{nombre} no tiene descargas en el manifiesto")
    return _mas_reciente(entradas)


def main(argv: list[str] | None = None, *, cliente: httpx.Client | None = None,
         ahora: datetime | None = None) -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--todas", action="store_true", help="baja todas las fuentes, una a la vez")
    args.add_argument("--fuente", choices=sorted(FUENTES), help="baja solo esta fuente")
    args.add_argument("--registrar", type=Path, metavar="ARCHIVO", help="registra un archivo bajado a mano")
    opciones = args.parse_args(argv)
    if opciones.registrar and (opciones.todas or not opciones.fuente):
        args.error("--registrar va con --fuente NOMBRE")
    if not opciones.registrar and opciones.todas == bool(opciones.fuente):
        args.error("usa --todas o --fuente NOMBRE")

    if opciones.registrar:
        f, ruta = FUENTES[opciones.fuente], opciones.registrar
        if not ruta.resolve().is_relative_to(PRIVADO.resolve()):
            args.error(f"el archivo debe estar dentro de {PRIVADO}")
        sha = _sha256(ruta)
        try:
            _revisar_archivo(f, ruta, ruta.stat().st_size, sha)
        except DescargaInvalida as e:
            print(f"falla: {e}", file=sys.stderr)
            return 1
        fecha = (ahora or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
        registrar(MANIFIESTO, Descarga(f.nombre, f.url, ruta.name, ruta.stat().st_size, sha, fecha))
        print(f"{f.nombre}: {ruta.stat().st_size} bytes, sha256 {sha} (a mano; sin Content-MD5)")
        return 0

    cliente = cliente or httpx.Client()
    fallas = 0
    for nombre in (FUENTES if opciones.todas else [opciones.fuente]):
        try:
            d = descargar(FUENTES[nombre], PRIVADO / "descargas", cliente, ahora or datetime.now(timezone.utc))
        except DescargaRechazada as e:
            print(f"{e}. Se detiene: no se reintenta ni se cambia el User-Agent.", file=sys.stderr, flush=True)
            return 1
        except (DescargaInvalida, httpx.HTTPError, OSError) as e:
            fallas += 1
            print(f"{nombre}: falla {type(e).__name__}: {e}"[:300], file=sys.stderr, flush=True)
            continue
        registrar(MANIFIESTO, d)
        print(f"{nombre}: {d.bytes} bytes, sha256 {d.sha256} → datos/privado/descargas/{nombre}/{d.archivo}",
              flush=True)
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
