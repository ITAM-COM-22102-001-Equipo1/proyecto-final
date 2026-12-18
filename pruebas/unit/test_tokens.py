"""Tokens, esqueleto de homoglifos y partes evaluables de un nombre (Plan 2, Tarea 1)."""

import re
from hashlib import sha256
from pathlib import Path

from deteccion.tokens import cargar_confusables, esqueleto, etiquetas_unicode, partes, tokens
from ingesta.dominios import normalizar_san

ESTATICOS = Path(__file__).resolve().parents[2] / "datos" / "estaticos"
CONFUSABLES = ESTATICOS / "confusables.txt"


def _sha_en_fuentes(archivo: str) -> str:
    for linea in (ESTATICOS / "FUENTES.md").read_text().splitlines():
        if linea.startswith(f"| `{archivo}` |"):
            return re.findall(r"`([0-9a-f]{64})`", linea)[0]
    raise AssertionError(f"{archivo} no está en FUENTES.md")


def test_tokens_separa_por_guion_y_digitos():
    assert tokens("bbva-seguridad2024") == ["bbva", "seguridad"]


def test_tokens_separa_por_guion_bajo_y_quita_vacios():
    assert tokens("--sat__cfdi--") == ["sat", "cfdi"]


def test_etiquetas_unicode_decodifica_punycode():
    assert etiquetas_unicode(normalizar_san("bаnorte.com"))[0] == "bаnorte"  # "а" cirílica


def test_etiquetas_unicode_deja_ascii_si_el_punycode_es_invalido():
    assert etiquetas_unicode("xn--zz.com") == ["xn--zz", "com"]


def test_esqueleto_iguala_cirilico_y_griego():
    t = cargar_confusables(CONFUSABLES)
    assert esqueleto("bаnorte", t) == esqueleto("banorte", t)  # U+0430
    assert esqueleto("banοrte", t) == esqueleto("banorte", t)  # U+03BF


def test_esqueleto_distingue_marcas_distintas():
    t = cargar_confusables(CONFUSABLES)
    assert esqueleto("banorte", t) != esqueleto("santander", t)


def test_confusables_es_la_version_fijada():
    assert sha256(CONFUSABLES.read_bytes()).hexdigest() == _sha_en_fuentes("confusables.txt")


def test_plataformas_es_la_version_fijada():
    assert sha256((ESTATICOS / "plataformas.txt").read_bytes()).hexdigest() == _sha_en_fuentes("plataformas.txt")


def test_partes_de_un_dominio_normal_con_subdominio():
    p = partes("bbva.mx.pagos-seguros.com", frozenset())
    assert (p.dominio, p.dominio_registrado, p.evaluables, p.sufijo, p.plataforma) == (
        "pagos-seguros.com", "pagos-seguros.com", ("bbva", "mx", "pagos-seguros"), "com", None)


def test_partes_en_plataforma_de_la_psl():
    p = partes("banorte-login.vercel.app", frozenset())
    assert (p.dominio, p.evaluables, p.plataforma) == ("banorte-login.vercel.app", ("banorte-login",), "vercel.app")


def test_partes_en_plataforma_de_la_lista_que_no_esta_en_la_psl():
    p = partes("a.banorte-login.plataforma-prueba.com", frozenset({"plataforma-prueba.com"}))
    assert (p.dominio, p.dominio_registrado, p.plataforma, p.evaluables) == (
        "banorte-login.plataforma-prueba.com", "plataforma-prueba.com", "plataforma-prueba.com", ("a", "banorte-login"))


def test_partes_con_comodin_de_sufijo_en_la_lista():
    p = partes("banorte-login.blogspot.mx", frozenset({"blogspot.*"}))
    assert (p.dominio, p.plataforma, p.evaluables) == ("banorte-login.blogspot.mx", "blogspot.mx", ("banorte-login",))


def test_partes_decodifica_punycode_en_evaluables():
    p = partes(normalizar_san("bаnorte-pagos.com"), frozenset())
    assert p.evaluables == ("bаnorte-pagos",)


def test_partes_de_un_sufijo_solo_es_none():
    assert partes("vercel.app", frozenset()) is None


def test_partes_del_apice_de_una_plataforma_de_la_lista_es_none():
    assert partes("plataforma-prueba.com", frozenset({"plataforma-prueba.com"})) is None
