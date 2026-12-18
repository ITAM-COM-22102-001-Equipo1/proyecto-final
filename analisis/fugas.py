"""Compuerta de fuga: ningún archivo versionable trae un dominio con señal, un RFC o un nombre de proveedor.

    uv run python -m analisis.fugas --raiz . --limpios datos/privado/limpios
    uv run --env-file .env python -m analisis.fugas --raiz . --limpios datos/privado/limpios --senales  # en la VM

Recorre todo archivo de texto bajo --raiz menos datos/privado/, datos/descargas/, las carpetas ocultas (.venv,
.git…) y .env. Busca el patrón de RFC, los RFC y los proveedores de los CSV limpios y, con --senales, los dominios de
`ct.senales` (los dos niveles) por nombre completo. En publico/ y pruebas/resultados/ (lo que se publica) también
busca el vocabulario prohibido de `analisis.contrato`. Los patrones son los de `analisis.contrato.fugas_en`: los de
siempre y los del tablero (Unicode, puntos disfrazados, anchos completos, RFC con guiones o espacios); los RFC
ficticios se comparan sin separadores.

Imprime solo `ruta:línea:tipo`, nunca el valor, y sale con 1 si encontró algo. Los RFC de pruebas/ficticios.py son
la única excepción del patrón. Con --detalle, la línea completa de cada hallazgo va a un archivo dentro de
datos/privado/. Se corre en la VM antes de copiar cualquier archivo a la Mac.
"""

import argparse
import csv
import os
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

from analisis.contrato import RFC, Prohibidos, acusaciones, fugas_en

RAIZ = Path(__file__).resolve().parents[1]
PRIVADO = RAIZ / "datos" / "privado"
FICTICIOS = RAIZ / "pruebas" / "ficticios.py"
EXCLUIDAS = ("datos/privado", "datos/descargas")
# Copias sin editar de fuentes públicas (Public Suffix List, confusables de Unicode): no son salida nuestra, y un
# nombre con señal puede coincidir con una de sus entradas.
VENDORIZADOS = ("datos/estaticos/psl.dat", "datos/estaticos/confusables.txt")
CON_VOCABULARIO = ("publico/", "pruebas/resultados/")


def _exentos() -> frozenset[str]:
    """Los RFC inventados de las pruebas."""
    if not FICTICIOS.exists():
        return frozenset()
    return frozenset(m.group().upper() for m in RFC.finditer(FICTICIOS.read_text()))


def revisar_texto(texto: str, prohibidos: Prohibidos) -> list[str]:
    """Tipos de fuga en un texto: «dominio», «nombre» o «rfc»."""
    return fugas_en(texto, prohibidos, exentos=_exentos())


def escribir_privado(ruta: Path, lineas: Iterable[str]) -> None:
    """Escribe líneas solo dentro de datos/privado/; fuera lanza ValueError sin escribir nada."""
    if not ruta.resolve().is_relative_to(PRIVADO.resolve()):
        raise ValueError(f"esto solo se escribe dentro de datos/privado/, no en {ruta}")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text("".join(f"{linea}\n" for linea in lineas))


def leer_limpios(carpeta: Path) -> tuple[frozenset[str], frozenset[str]]:
    """(RFC, proveedores) de las columnas `rfc` y `proveedor` de cada CSV limpio."""
    rfc, nombres = set(), set()
    for ruta in sorted(carpeta.glob("*.csv")) if carpeta.is_dir() else []:
        with ruta.open(newline="", encoding="utf-8") as f:
            for fila in csv.DictReader(f):
                if (fila.get("rfc") or "").strip():
                    rfc.add(fila["rfc"].strip())
                if (fila.get("proveedor") or "").strip():
                    nombres.add(fila["proveedor"].strip())
    return frozenset(rfc), frozenset(nombres)


def dominios_de_senales(sesion=None) -> frozenset[str]:
    """Todos los dominios de `ct.senales`, señales y menciones, leídos como `analista` (solo SELECT)."""
    from deteccion.catalogo import cargar_catalogo
    from deteccion.validacion import leer_senales

    if sesion is None:
        from ingesta.conexion import conectar

        sesion = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
    return frozenset(s.dominio for s in leer_senales(sesion, [m.id for m in cargar_catalogo().marcas]))


def archivos(raiz: Path) -> Iterator[Path]:
    """Los archivos versionables bajo `raiz`."""
    for actual, carpetas, nombres in os.walk(raiz):
        relativa = Path(actual).relative_to(raiz)
        carpetas[:] = sorted(c for c in carpetas if not c.startswith(".") and c != "__pycache__"
                             and (relativa / c).as_posix() not in EXCLUIDAS)
        for nombre in sorted(nombres):
            if nombre == ".env" or (nombre.startswith(".env.") and nombre != ".env.example"):
                continue
            if (relativa / nombre).as_posix() in VENDORIZADOS:
                continue
            yield Path(actual) / nombre


def _texto(ruta: Path) -> str | None:
    datos = ruta.read_bytes()
    if b"\0" in datos:  # binario
        return None
    try:
        return datos.decode("utf-8")
    except UnicodeDecodeError:
        return datos.decode("cp1252", errors="replace")


def revisar_arbol(raiz: Path, prohibidos: Prohibidos) -> list[tuple[str, int, str, str]]:
    """(ruta relativa, línea, tipo, texto de la línea) de cada hallazgo, en orden."""
    exentos = _exentos()
    hallazgos = []
    for ruta in archivos(raiz):
        texto = _texto(ruta)
        if texto is None:
            continue
        relativa = ruta.relative_to(raiz).as_posix()
        con_vocabulario = relativa.startswith(CON_VOCABULARIO)
        for n, linea in enumerate(texto.splitlines(), 1):
            tipos = fugas_en(linea, prohibidos, exentos=exentos)
            if con_vocabulario and acusaciones(linea):
                tipos.append("vocabulario")
            hallazgos += [(relativa, n, tipo, linea) for tipo in tipos]
    return sorted(hallazgos)


def main(argv: list[str] | None = None, *, sesion=None) -> int:
    args = argparse.ArgumentParser(description="Compuerta de fuga: imprime solo ruta:línea:tipo.")
    args.add_argument("--raiz", type=Path, default=RAIZ, help="carpeta a revisar (por omisión, el repo)")
    args.add_argument("--limpios", type=Path, default=PRIVADO / "limpios",
                      help="CSV limpios con las columnas rfc y proveedor")
    args.add_argument("--senales", action="store_true",
                      help="lee los dominios de ct.senales como analista (en la VM; necesita CASS_ANALISTA_PASS)")
    args.add_argument("--detalle", type=Path, help="archivo dentro de datos/privado/ con la línea de cada hallazgo")
    opciones = args.parse_args(argv)
    if opciones.detalle and not opciones.detalle.resolve().is_relative_to(PRIVADO.resolve()):
        args.error("--detalle debe estar dentro de datos/privado/")
    if not opciones.limpios.is_dir():
        print(f"aviso: no existe {opciones.limpios}; no se revisan los RFC ni los proveedores de los limpios",
              file=sys.stderr)
    if not opciones.senales:
        print("aviso: sin --senales no se revisan los dominios de ct.senales", file=sys.stderr)
    rfc, nombres = leer_limpios(opciones.limpios)
    dominios = dominios_de_senales(sesion) if opciones.senales else frozenset()
    hallazgos = revisar_arbol(opciones.raiz, Prohibidos(dominios=dominios, rfc=rfc, nombres=nombres))
    for ruta, n, tipo, _ in hallazgos:
        print(f"{ruta}:{n}:{tipo}")
    if opciones.detalle:
        escribir_privado(opciones.detalle, (f"{ruta}:{n}:{tipo}:{linea}" for ruta, n, tipo, linea in hallazgos))
    return 1 if hallazgos else 0


if __name__ == "__main__":
    sys.exit(main())
