from ingesta.dominios import dominio_registrado, normalizar_san


def test_normaliza_sans_raros():
    assert normalizar_san("*.Banorte-Pago.COM.") == "banorte-pago.com"
    assert normalizar_san("sát-devolucion.mx") == "xn--st-devolucion-3db.mx"
    assert normalizar_san("xn--st-devolucion-3db.mx") == "xn--st-devolucion-3db.mx"  # ASCII: no pasa por idna
    assert normalizar_san("192.168.0.1") is None
    assert normalizar_san("") is None
    assert normalizar_san("a..b.com") is None


def test_normalizar_san_nunca_lanza():
    raros = ("*", "_dmarc.ejemplo.com", "-a.com", "a-.com", "x" * 64 + ".com", "a." * 130 + "com",
             "ejemplo.com\n", "2001:db8::1", "*.*.ejemplo.com", "ﬁ.com", "​.com", "\U0001F600.com")
    for raro in raros:
        normalizar_san(raro)  # no debe lanzar
    assert normalizar_san("_dmarc.ejemplo.com") == "_dmarc.ejemplo.com"
    assert normalizar_san("-a.com") is None
    assert normalizar_san("x" * 64 + ".com") is None
    assert normalizar_san("2001:db8::1") is None


def test_dominio_registrado_respeta_sufijos_mx():
    assert dominio_registrado("a.b.sat.gob.mx") == "sat.gob.mx"
    assert dominio_registrado("pago.banco.com.mx") == "banco.com.mx"
    assert dominio_registrado("sat-devolucion.vercel.app") == "sat-devolucion.vercel.app"  # sección privada de la PSL


def test_sufijo_publico_solo_no_tiene_dominio_registrado():
    for s in ("vercel.app", "github.io", "gob.mx", "localhost"):
        assert dominio_registrado(s) is None


def test_psl_local_sin_respaldo_silencioso():
    """Con fallback_to_snapshot=True, un error de ruta usaría en silencio la PSL de abril de 2025."""
    from ingesta.dominios import EXT, PSL

    assert EXT.fallback_to_snapshot is False
    assert EXT.suffix_list_urls == (PSL.as_uri(),)
    assert EXT.include_psl_private_domains is True
