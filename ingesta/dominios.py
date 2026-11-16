"""Normalización de SANs y dominio registrado (eTLD+1) con la Public Suffix List local.

Ninguna función de aquí lanza con datos del stream: un SAN raro da None. La PSL se carga al importar
el módulo, así que si falta el archivo el error salta en ese momento (y el consumidor no arranca),
nunca a mitad de la ingesta ni con el snapshot viejo que trae tldextract.
"""

import ipaddress
import re
from pathlib import Path

import idna
import tldextract

PSL = Path(__file__).resolve().parents[1] / "datos" / "estaticos" / "psl.dat"
EXT = tldextract.TLDExtract(
    suffix_list_urls=(PSL.as_uri(),),
    cache_dir=None,
    fallback_to_snapshot=False,  # sin respaldo silencioso: con él, ~11 % de los certificados cambiaría de dominio
    include_psl_private_domains=True,  # vercel.app, github.io, web.app… cuentan como sufijos
)
EXT("ejemplo.com")  # una ruta mala falla aquí, al importar, y no en la primera extracción

LARGO_MAXIMO = 253
_ETIQUETA = re.compile(r"^[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?$")


def _es_ip(texto: str) -> bool:
    try:
        ipaddress.ip_address(texto)
        return True
    except ValueError:
        return False


def normalizar_san(s: str) -> str | None:
    """Minúsculas, sin comodín inicial ni punto final y en punycode ASCII. None si no es un nombre válido."""
    s = s.strip().lower()
    if s.startswith("*."):
        s = s[2:]
    if s.endswith("."):
        s = s[:-1]
    if not s or _es_ip(s):
        return None
    if not s.isascii():
        try:
            s = idna.encode(s, uts46=True).decode("ascii")
        except (idna.IDNAError, UnicodeError, ValueError):
            return None
    if len(s) > LARGO_MAXIMO or not all(_ETIQUETA.match(etiqueta) for etiqueta in s.split(".")):
        return None
    return s


def dominio_registrado(fqdn: str) -> str | None:
    """El dominio registrable según la PSL; None si el nombre es solo un sufijo (vercel.app, gob.mx…)."""
    return EXT(fqdn).top_domain_under_public_suffix or None
