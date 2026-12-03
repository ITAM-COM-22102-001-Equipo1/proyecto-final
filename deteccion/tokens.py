"""El nombre de dominio como texto: etiquetas en Unicode, tokens, esqueleto de homoglifos y partes evaluables.

Nada de aquí toca la red. La PSL es la misma copia local del Plan 1 (`ingesta.dominios.EXT`), con los
dominios privados incluidos: en `banorte-login.vercel.app` el dominio registrable ya es el subdominio
de la plataforma. Las plataformas de hosting que no están en la PSL vienen de `plataformas.txt`.
"""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import idna

from ingesta.dominios import EXT

_SEPARADORES = re.compile(r"[-_0-9]+")


def etiquetas_unicode(fqdn: str) -> list[str]:
    """Las etiquetas del nombre, con las `xn--` decodificadas; una etiqueta que no decodifica se deja en ASCII."""
    salida = []
    for etiqueta in fqdn.split("."):
        if etiqueta.startswith("xn--"):
            try:
                etiqueta = idna.decode(etiqueta)
            except (idna.IDNAError, UnicodeError, ValueError):
                pass
        salida.append(etiqueta)
    return salida


def tokens(etiqueta: str) -> list[str]:
    """Pedazos de una etiqueta separados por guiones, guion bajo y dígitos."""
    return [t for t in _SEPARADORES.split(etiqueta) if t]


def cargar_confusables(ruta: Path) -> dict[str, str]:
    """`confusables.txt` de Unicode (UTS #39): carácter fuente → secuencia a la que se parece."""
    tabla = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        datos = linea.split("#", 1)[0].strip()
        if not datos:
            continue
        fuente, destino = (campo.strip() for campo in datos.split(";")[:2])
        tabla[chr(int(fuente, 16))] = "".join(chr(int(c, 16)) for c in destino.split())
    return tabla


def esqueleto(texto: str, tabla: dict[str, str]) -> str:
    """Esqueleto de UTS #39 sin mayúsculas: dos textos que se ven iguales dan el mismo esqueleto."""
    nfd = unicodedata.normalize("NFD", texto.casefold())
    mapeado = "".join(tabla.get(c, c) for c in nfd)
    return unicodedata.normalize("NFD", mapeado).casefold()


@dataclass(frozen=True)
class Partes:
    dominio: str  # el dominio de la señal: el registrable, o <etiqueta>.<plataforma>
    dominio_registrado: str | None  # la clave de por_dominio
    evaluables: tuple[str, ...]  # etiquetas en Unicode a la izquierda del sufijo y de la plataforma
    sufijo: str  # el sufijo público que da la PSL
    plataforma: str | None  # sufijo privado de la PSL o plataforma de plataformas.txt


def _plataforma_de_la_lista(etiquetas: list[str], registrado: str, plataformas: frozenset[str]) -> int | None:
    """Cuántas etiquetas de la derecha forman la plataforma más larga de la lista, o None."""
    for i in range(len(etiquetas)):
        if ".".join(etiquetas[i:]) in plataformas:
            return len(etiquetas) - i
    etiqueta_registrada = registrado.split(".", 1)[0]
    if f"{etiqueta_registrada}.*" in plataformas:
        return len(registrado.split("."))
    return None


def partes(fqdn: str, plataformas: frozenset[str]) -> Partes | None:
    """Qué parte del nombre se evalúa y con qué dominio se guarda. None si no hay nada registrable que evaluar."""
    ext = EXT(fqdn)
    registrado = ext.top_domain_under_public_suffix
    if not registrado:
        return None
    etiquetas = fqdn.split(".")
    if ext.is_private:
        izquierda = etiquetas[: len(etiquetas) - len(ext.suffix.split("."))]
        return Partes(registrado, registrado, tuple(etiquetas_unicode(".".join(izquierda))), ext.suffix, ext.suffix)
    largo = _plataforma_de_la_lista(etiquetas, registrado, plataformas)
    if largo is not None:
        izquierda = etiquetas[: len(etiquetas) - largo]
        if not izquierda:
            return None  # el ápice de la plataforma: es del proveedor
        plataforma = ".".join(etiquetas[len(etiquetas) - largo:])
        return Partes(f"{izquierda[-1]}.{plataforma}", registrado, tuple(etiquetas_unicode(".".join(izquierda))),
                      ext.suffix, plataforma)
    izquierda = etiquetas[: len(etiquetas) - len(ext.suffix.split("."))]
    return Partes(registrado, registrado, tuple(etiquetas_unicode(".".join(izquierda))), ext.suffix, None)
