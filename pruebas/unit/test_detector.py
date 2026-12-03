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


def test_homoglifo_cirilico(det):
    assert "homoglifo:banorte" in det.candidatos(ev(["bаnorte.com"]))[0].puntos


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
    [c] = det.candidatos(ev(["bbva-bbva-bbva.com"]))
    assert c.puntos == {"marca_token:bbva": 3}


def test_engano_topado_y_tld_abusado(det):
    [c] = det.candidatos(ev(["bbva-login-verifica-pago.top"]))
    assert sum(v for k, v in c.puntos.items() if k.startswith("engano:")) == 2
    assert c.puntos["tld_abusado:top"] == 1


def test_plataforma_marca_el_subdominio(det):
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
