"""Reglas, candidatos y score del detector de suplantación (Plan 2, Tarea 3).

Todo con el catálogo de prueba y nombres sintéticos: ningún dominio de aquí salió del stream.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from deteccion.detector import REGLAS_APOYO, REGLAS_IDENTIDAD, cargar_detector
from ingesta.modelo import Event

PRUEBA = Path(__file__).resolve().parents[1] / "fixtures" / "catalogo_prueba"
AHORA = datetime(2026, 12, 2, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def det():
    return cargar_detector(PRUEBA)


def ev(sans, validacion="OV", dias=398):
    return Event("log-prueba", 1, AHORA, "x509", "ab" * 32, "cd" * 32, "01", "CN=CA de prueba", "CA de prueba",
                 AHORA, AHORA + timedelta(days=dias), sans[0] if sans else None, tuple(sans), "EC-P256",
                 validacion, False, AHORA, None)


def ev_parse_error():
    return Event("log-prueba", 2, AHORA, "x509", None, None, None, None, None, None, None, None, (), None,
                 "desconocido", True, AHORA, "AAAA")


def test_nombres_de_reglas():
    assert "marca_token" in REGLAS_IDENTIDAD and "no_visto_24h" in REGLAS_APOYO


def test_dv_corta_suma_solo_con_dv_y_vigencia_corta(det):
    assert det.candidatos(ev(["bbva-seguridad.com"], validacion="DV", dias=90))[0].puntos["dv_corta:90"] == 1
    assert "dv_corta:90" not in det.candidatos(ev(["bbva-seguridad.com"], validacion="DV", dias=200))[0].puntos
    assert "dv_corta:90" not in det.candidatos(ev(["bbva-seguridad.com"], validacion="OV", dias=90))[0].puntos


def test_marca_en_etiqueta_con_palabra_de_engano(det):
    [c] = det.candidatos(ev(["bbva-seguridad.com"]))
    assert (c.marca, c.dominio, c.puntos) == ("bbva", "bbva-seguridad.com", {"marca_token:bbva": 3, "engano:seguridad": 1})
    assert c.score_parcial == 4 and c.dominio_registrado == "bbva-seguridad.com"


def test_oficiales_y_gob_mx_nunca_son_candidatos(det):
    assert det.candidatos(ev(["www.bbva.mx", "x.sat.gob.mx", "otra-cosa.gob.mx"])) == []


def test_portal_de_gobierno_fuera_de_gobmx_no_es_candidato(det):
    assert det.candidatos(ev(["sat-cfdi.portal-prueba.org.mx"])) == []


def test_marca_corta_no_cuenta_como_subcadena(det):
    assert det.candidatos(ev(["satelite-cfdi.com", "nuevo-menu.com"])) == []


def test_marca_corta_sin_contexto_no_cuenta(det):
    assert det.candidatos(ev(["sat-noticias.com"])) == []
    assert det.candidatos(ev(["sat-cfdi.com"]))[0].puntos["marca_token:sat"] == 3


def test_distancia_de_edicion_y_transposicion(det):
    assert "distancia_edicion:banorte" in det.candidatos(ev(["bannorte.com"]))[0].puntos
    assert "distancia_edicion:banorte" in det.candidatos(ev(["bnaorte.com"]))[0].puntos


def test_distancia_ignora_oficiales_cortos(det):
    assert det.candidatos(ev(["hsbd.com"])) == []
    assert det.candidatos(ev(["hsbqcq.com"])) == []  # 6 letras a 2 de `hsbc`: lo frena el largo del oficial


def test_homoglifo_cirilico(det):
    [c] = det.candidatos(ev(["bаnorte.com"]))
    assert "homoglifo:banorte" in c.puntos and "distancia_edicion:banorte" not in c.puntos  # un hecho, una regla


def test_homoglifo_con_digito(det):
    assert "homoglifo:banorte" in det.candidatos(ev(["ban0rte.com"]))[0].puntos


def test_homoglifo_no_dispara_si_la_marca_ya_esta_escrita(det):
    [c] = det.candidatos(ev(["banorte2024.com"]))
    assert "homoglifo:banorte" not in c.puntos and "marca_token:banorte" in c.puntos


def test_estructura_gob_y_oficial_inexistente(det):
    assert {c.marca for c in det.candidatos(ev(["sat.gob.mx.pagos.com"]))} == {"gobmx", "sat"}  # "gob" es contexto de sat
    puntos = {k for c in det.candidatos(ev(["pension-bienestar.com"])) for k in c.puntos}
    assert "oficial_inexistente:pensionbienestar" in puntos


def test_una_regla_cuenta_una_vez_por_marca(det):
    [c] = det.candidatos(ev(["bbva-bancomer.com"]))
    assert c.puntos == {"marca_token:bbva": 3}


def test_engano_topado_y_tld_abusado(det):
    [c] = det.candidatos(ev(["bbva-login-verifica-pago.top"]))
    assert sum(v for k, v in c.puntos.items() if k.startswith("engano:")) == 2
    assert c.puntos["tld_abusado:top"] == 1


def test_plataforma_marca_el_subdominio(det):
    assert det.candidatos(ev(["banorte-login.app"]))[0].puntos["tld_abusado:app"] == 1  # `app` es abusado en la prueba
    [c] = det.candidatos(ev(["banorte-login.vercel.app"]))
    assert c.dominio == "banorte-login.vercel.app" and "tld_abusado:app" not in c.puntos


def test_plataforma_de_la_lista_guarda_el_registrado_para_por_dominio(det):
    [c] = det.candidatos(ev(["banorte-login.plataforma-prueba.com"]))
    assert (c.dominio, c.dominio_registrado) == ("banorte-login.plataforma-prueba.com", "plataforma-prueba.com")


def test_certificado_multi_dominio_solo_marca_al_impostor(det):
    sans = [f"cliente{i}.com" for i in range(50)] + ["bbva-seguridad.com"]
    assert [c.dominio for c in det.candidatos(ev(sans))] == ["bbva-seguridad.com"]


def test_varios_sans_del_mismo_dominio_dan_un_candidato(det):
    assert len(det.candidatos(ev(["bbva-seguridad.com", "www.bbva-seguridad.com", "*.bbva-seguridad.com"]))) == 1


def test_atribucion_por_estado(det):
    [c] = det.candidatos(ev(["predial-cdmx-pago.com"]))
    assert (c.marca, c.estado, c.nivel_atribucion) == ("gobierno-estatal", "09", 2)


def test_atribucion_nivel_1_con_estructura_gob(det):
    cs = det.candidatos(ev(["edomex.gob-mx.tramites.com"]))
    assert {(c.marca, c.estado, c.nivel_atribucion) for c in cs} == {("gobmx", "15", 1)}


def test_sin_estado_es_nivel_3(det):
    [c] = det.candidatos(ev(["bbva-seguridad.com"]))
    assert (c.estado, c.nivel_atribucion) == (None, 3)


def test_finalizar_aplica_umbral_y_consultas(det):
    [c] = det.candidatos(ev(["bbva-noticias.com"]))                 # 3 puntos, umbral 4
    assert det.finalizar(c, no_visto_24h=False, llave_repetida=False) is None
    s = det.finalizar(c, no_visto_24h=True, llave_repetida=False)
    assert (s.score, s.evidencia["no_visto_24h"], s.detector_version) == (4, 1, det.version)
    s = det.finalizar(c, no_visto_24h=False, llave_repetida=True)
    assert (s.score, s.evidencia["llave_repetida"]) == (5, 2)


def test_evidencia_sin_pedazos_del_dominio(det):  # Global Constraints
    for c in det.candidatos(ev(["bbva-seguridad-xq7z.com", "bannorte-xq7z.com"])):
        assert all("xq7z" not in k and "xq" not in k.split(":", 1)[-1] for k in c.puntos)


def test_sans_raros_no_lanzan(det):              # Review Focus 1
    raros = ["xn--zz", "", "1.2.3.4", "*.", "*.bbva-seguridad.com", "a" * 300, "..", "-.com", "xn--bnorte-3ve.com"]
    det.candidatos(ev(raros + [f"x{i}.com" for i in range(200)]))  # no lanza


def test_parse_error_no_da_candidatos(det):
    assert det.candidatos(ev_parse_error()) == []


def test_sin_not_before_no_da_candidatos(det):
    e = ev(["bbva-seguridad.com"])
    sin_fecha = Event(*[None if campo == "not_before" else getattr(e, campo) for campo in e.__dataclass_fields__])
    assert det.candidatos(sin_fecha) == []


def test_distancia_ignora_tokens_cortos(det):  # `banco` está a 2 de `banxico`: un token corto no se mide
    assert det.candidatos(ev(["banor-x.com"])) == []


# --- auditoría de Fable (2-dic): cada prueba reproduce un hallazgo confirmado ---------------------------------

def _vocabulario(cat):
    terminos = {n for m in cat.marcas for n in (*m.nombres, *m.cortos)} | {i.etiqueta for i in cat.inexistentes}
    terminos |= {o.split(".")[0] for m in cat.marcas for o in m.oficiales} | {"gob.mx"}
    terminos |= set(cat.engano) | set(cat.tlds_abusados) | set(cat.servicios_estatales)
    return terminos | {str(cat.reglas.dv_corta_dias)}


def test_evidencia_solo_con_terminos_del_catalogo(det):  # Global Constraints, versión que sí puede fallar
    sans = ["bbva-seguridad-q1.com", "bannorte-q2.top", "bаnorte-q3.com", "sat.gob.mx.q4.com", "pension-bienestar-q5.com",
            "predial-cdmx-q6.com", "edomex.gob-mx.q7.com", "ban-orte-q8.com", "bancorner-q9.com", "tramites-gob.mx"]
    vocabulario = _vocabulario(det.cat)
    for c in det.candidatos(ev(sans, validacion="DV", dias=90)):
        assert all(k.split(":", 1)[1] in vocabulario for k in c.puntos), c.puntos


def test_homoglifo_no_usa_marcas_cortas(det):  # `ѕ` cirílica: `ѕatelite` no es el SAT
    assert det.candidatos(ev(["ѕatelite-x.com"])) == []


def test_homoglifo_con_rn_y_acentos(det):
    assert "homoglifo:bancomer" in det.candidatos(ev(["bancorner-x.com"]))[0].puntos
    assert "homoglifo:banorte" in det.candidatos(ev(["bánorte-x.com"]))[0].puntos


def test_estructura_gob_no_depende_del_orden_de_los_sans(det):
    for sans in (["mx.evil-x.com", "gob.mx.evil-x.com"], ["gob.mx.evil-x.com", "mx.evil-x.com"]):
        assert "gobmx" in {c.marca for c in det.candidatos(ev(sans))}


def test_estructura_gob_no_mezcla_sans(det):
    assert det.candidatos(ev(["xqgob.com", "mx1.xqgob.com"])) == []


def test_estructura_gob_con_sufijo_mx_y_guion_bajo(det):
    assert "estructura_gob:gob.mx" in det.candidatos(ev(["tramites-gob.mx"]))[0].puntos
    assert "estructura_gob:gob.mx" in det.candidatos(ev(["gob_mx.evil-x.com"]))[0].puntos


def test_corto_y_contexto_en_el_mismo_san(det):
    assert det.candidatos(ev(["mail.acme-x.com", "gob.acme-x.com", "sat.acme-x.com"])) == []
    assert "marca_token:sat" in det.candidatos(ev(["sat.gob.acme-x.com"]))[0].puntos


def test_nombre_partido_por_guiones(det):
    assert "marca_token:banorte" in det.candidatos(ev(["ban-orte-pagos.com"]))[0].puntos


def test_nombre_partido_no_une_palabras_ajenas(det):  # `hotel-mexico` no es `telmex`: solo uniones de tokens enteros
    assert det.candidatos(ev(["ba-nor-tex-x.com"])) == []


def test_distancia_no_duplica_la_marca_escrita(det):
    [c] = det.candidatos(ev(["bannorte-banorte.com"]))
    assert c.puntos == {"marca_token:banorte": 3}


def test_distancia_no_usa_oficiales_que_son_cortos(det):  # `bienestar` necesita contexto; su typo también
    import dataclasses

    from deteccion.catalogo import Marca
    from deteccion.detector import Detector
    bienestar = Marca("programas", "Programas", "gobierno", ("bienestar.gob.mx",), (), ("bienestar",), ("pension",))
    d = Detector(dataclasses.replace(det.cat, marcas=det.cat.marcas + (bienestar,)))
    assert d.candidatos(ev(["benestar-spa.com"])) == []


def test_dos_estados_es_nivel_3(det):
    [c] = det.candidatos(ev(["predial-cdmx-edomex.com"]))
    assert (c.marca, c.estado, c.nivel_atribucion) == ("gobierno-estatal", None, 3)


def test_servicio_sin_estado_no_es_candidato(det):
    assert det.candidatos(ev(["predial-x.com"])) == []


def test_estado_sin_servicio_no_atribuye(det):
    [c] = det.candidatos(ev(["cdmx-bbva-x.com"]))
    assert (c.marca, c.estado, c.nivel_atribucion) == ("bbva", None, 3)


def test_estado_de_varias_palabras_gana_el_mas_largo(det):
    [c] = det.candidatos(ev(["predial-baja-california-sur-x.com"]))
    assert (c.estado, c.nivel_atribucion) == ("03", 2)


def test_estado_con_acento(det):
    [c] = det.candidatos(ev(["predial-michoacán-x.com"]))
    assert (c.estado, c.nivel_atribucion) == ("16", 2)


def test_nivel_1_con_la_etiqueta_oficial_del_estado(det):
    cs = det.candidatos(ev(["col.gob.mx.pagos-x.com"]))  # `col` no es token de Colima, pero sí su etiqueta oficial
    assert {(c.marca, c.estado, c.nivel_atribucion) for c in cs} == {("gobmx", "06", 1)}


def test_nivel_1_pide_la_etiqueta_entera(det):
    [c] = det.candidatos(ev(["hotel-cdmx.gobmx-x.com"]))
    assert c.nivel_atribucion != 1


# --- calibración 0.2.0 (7-dic, D23): distancia según el largo del oficial y nivel «mención» ---------------------

def _con_reglas(det, **cambios):
    import dataclasses

    from deteccion.detector import Detector
    return Detector(dataclasses.replace(det.cat, reglas=dataclasses.replace(det.cat.reglas, **cambios)))


def test_distancia_dos_no_alcanza_a_un_oficial_de_menos_de_diez_letras(det):  # Moore y Edelman (FC 2010)
    assert det.candidatos(ev(["bannortte.com"])) == []      # 2 de `banorte` (7 letras)
    assert det.candidatos(ev(["bannorte.com"]))              # 1 de `banorte` sí


def test_distancia_dos_desde_diez_letras(det):
    assert "distancia_edicion:scotiabank" in det.candidatos(ev(["scotiaabbank.com"]))[0].puntos  # 2 de 10 letras
    assert det.candidatos(ev(["scottiaabbank.com"])) == []   # 3: ya no


def test_distancia_uno_no_alcanza_a_un_oficial_de_cuatro_letras(det):
    assert det.candidatos(ev(["hsbd.com", "bbvb.com"])) == []


def test_mencion_entre_los_dos_umbrales(det):
    d = _con_reglas(det, umbral_mencion=3)
    [c] = d.candidatos(ev(["bbva-noticias.com"]))            # 3 puntos: solo la marca
    s = d.finalizar(c, no_visto_24h=False, llave_repetida=False)
    assert (s.score, s.nivel) == (3, "mencion")
    s = d.finalizar(c, no_visto_24h=False, llave_repetida=True)
    assert (s.score, s.nivel) == (5, "senal")


def test_debajo_del_umbral_de_mencion_no_hay_nada(det):
    d = _con_reglas(det, umbral_mencion=4)                   # sin nivel mención: como en 0.1.0
    [c] = d.candidatos(ev(["bbva-noticias.com"]))
    assert d.finalizar(c, no_visto_24h=False, llave_repetida=False) is None
    assert d.finalizar(c, no_visto_24h=True, llave_repetida=False).nivel == "senal"


def test_no_confundir_apaga_la_distancia_solo_para_esa_palabra(det):  # D23: `copper` no es `coppel`
    assert det.candidatos(ev(["banorta-q1.com"])) == []
    assert "distancia_edicion:banorte" in det.candidatos(ev(["banorts-q1.com"]))[0].puntos
    assert det.candidatos(ev(["banorta-banorte-q1.com"]))[0].puntos == {"marca_token:banorte": 3}

# --- catálogo real 0.2.0 (D23, 7-dic): las decisiones de André sobre palabras, con nombres sintéticos ---------

@pytest.fixture(scope="module")
def real():
    return cargar_detector()


def _marcas(d, sans, **kw):
    return {c.marca for c in d.candidatos(ev(sans, **kw))}


def test_real_palabras_genericas_piden_contexto(real):
    assert "imss" not in _marcas(real, ["kimss-tienda-q1.com", "imss-q1.com"])
    assert "imss" in _marcas(real, ["imss-nss-q1.com"])
    assert "sat" not in _marcas(real, ["mi-efirma-q1.com", "unternehmensefirma-q1.de"])
    assert "sat" in _marcas(real, ["efirma-cfdi-q1.com"])
    assert "gobmx" not in _marcas(real, ["recurpera-q1.com", "renapo-q1.com"])
    assert "gobmx" in _marcas(real, ["curp-consulta-q1.com"])


def test_real_sin_supernet_ni_netcash(real):
    assert _marcas(real, ["supernet-q1.com", "dollarnetcash-q1.com"]) == set()


def test_real_sitios_oficiales_del_extranjero(real):
    assert _marcas(real, ["www.santander.pt", "x.mercadolivre.com.br", "scotiabank.com", "bbva.es"]) == set()


def test_real_engano_en_ingles_y_tld_abusado(real):
    [c] = real.candidatos(ev(["bbva-online-q1.xin"]))
    assert c.puntos == {"marca_token:bbva": 3, "engano:online": 1, "tld_abusado:xin": 1}


def test_real_pesos_de_la_calibracion(real):
    [c] = real.candidatos(ev(["bbva-q1.com"], validacion="DV", dias=90))
    assert c.puntos == {"marca_token:bbva": 3}                                  # dv_corta pesa 0
    s = real.finalizar(c, no_visto_24h=True, llave_repetida=False)
    assert (s.score, s.nivel) == (3, "mencion")                                 # no_visto_24h pesa 0
    assert real.finalizar(c, no_visto_24h=False, llave_repetida=True).nivel == "senal"
    [t] = real.candidatos(ev(["bannorte-q1.com"]))
    assert real.finalizar(t, no_visto_24h=False, llave_repetida=False).nivel == "senal"  # un disfraz basta


def test_real_copper_no_es_coppel(real):
    assert "coppel" not in _marcas(real, ["copper-q1.com"])
    assert "coppel" in _marcas(real, ["copel-q1.com"])
