"""Tasa base del detector con una sesión falsa de Cassandra (Plan 2, Tarea 4). Nombres sintéticos."""

from collections import namedtuple
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from deteccion import tasa_base
from deteccion.detector import cargar_detector
from deteccion.tasa_base import (buckets_de_la_ventana, celdas_debajo_de_5, escribir_muestra_privada,
                                 escribir_reporte, eventos_de_bucket, medir, medir_senales, sensibilidad_dv)
from ingesta.modelo import Event
from ingesta.store import BUCKET

PRUEBA = Path(__file__).resolve().parents[1] / "fixtures" / "catalogo_prueba"
AHORA = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)
Conteo = namedtuple("Conteo", "bucket ts_min ts_max")
Entrada = namedtuple("Entrada", "log_id bucket idx log_timestamp entry_type tbs_sha256 spki_sha256 serial issuer_dn "
                                "issuer_cn not_before not_after subject_cn sans key_type validation_type parse_error "
                                "ingest_ts raw_b64")
Fila = namedtuple("Fila", "marca detectado_en dominio score evidencia sans spki_sha256")


class SesionFalsa:
    def __init__(self, conteos=(), entradas=(), senales=()):
        self.conteos, self.entradas, self.senales, self.consultas = list(conteos), list(entradas), list(senales), []

    def execute(self, consulta, parametros=()):
        self.consultas.append((consulta, parametros))
        if "conteos_bucket" in consulta:
            return self.conteos
        if "ct.entradas" in consulta:
            return [e for e in self.entradas if (e.log_id, e.bucket) == tuple(parametros)]
        if "ct.senales" in consulta:
            return [s for s in self.senales if s.marca == parametros[0]]
        raise AssertionError(consulta)


@pytest.fixture(scope="module")
def det():
    return cargar_detector(PRUEBA)


def ev(sans, idx=1, log="log-a", entry_type="x509", spki="cd", validacion="OV", dias=398, cuando=AHORA):
    emitido = cuando - timedelta(hours=1)
    return Event(log, idx, cuando, entry_type, "ab" * 32, spki * 32, "01", "CN=CA", "CA", emitido,
                 emitido + timedelta(days=dias), sans[0], tuple(sans), "EC", validacion, False, cuando, None)


def test_buckets_de_la_ventana_toma_uno_de_cada_k():
    viejo = AHORA - timedelta(hours=30)
    conteos = [Conteo(b, AHORA - timedelta(hours=2), AHORA - timedelta(hours=1)) for b in range(10, 18)]
    sesion = SesionFalsa(conteos=[Conteo(9, viejo, viejo)] + conteos)
    assert buckets_de_la_ventana(sesion, "log-a", horas=24, fraccion=0.25, ahora=AHORA) == [10, 14]
    assert buckets_de_la_ventana(sesion, "log-a", horas=24, fraccion=1, ahora=AHORA) == list(range(10, 18))


def test_eventos_de_bucket_reconstruye_eventos():
    fila = Entrada("log-a", 3, 3 * BUCKET + 7, AHORA.replace(tzinfo=None), "precert", bytes.fromhex("ab" * 32),
                   bytes.fromhex("cd" * 32), b"\x01", "CN=CA", "CA", AHORA.replace(tzinfo=None), None, None,
                   ["bbva-seguridad.com"], "EC", "DV", False, AHORA.replace(tzinfo=None), None)
    [e] = list(eventos_de_bucket(SesionFalsa(entradas=[fila]), "log-a", 3))
    assert (e.idx, e.tbs_sha256, e.spki_sha256, e.sans, e.not_before.tzinfo) == (
        3 * BUCKET + 7, "ab" * 32, "cd" * 32, ("bbva-seguridad.com",), timezone.utc)


def test_medir_cuenta_un_dominio_una_vez_aunque_llegue_dos_veces(det):
    m = medir([ev(["bbva-seguridad.com"], idx=1, entry_type="precert"),
               ev(["bbva-seguridad.com"], idx=2), ev(["bbva-seguridad.com"], idx=9, log="log-b")], det, horas_cubiertas=6)
    assert list(m.hallazgos) == [("bbva-seguridad.com", "bbva")] and m.eventos == 3


def test_cota_alta_suma_no_visto_y_llave_repetida_en_la_muestra(det):
    m = medir([ev(["bbva-seguridad.com"], spki="ee"), ev(["banorte-login.com"], spki="ee"),
               ev(["hsbc-pago.com"], spki="ff")], det, horas_cubiertas=6)
    assert m.score("bbva-seguridad.com", "bbva", cota="baja") == 4
    assert m.score("bbva-seguridad.com", "bbva", cota="alta") == 4 + 1 + 2
    assert m.score("hsbc-pago.com", "hsbc", cota="alta") == 4 + 1


def test_reporte_no_contiene_dominios(det, tmp_path):
    nombres = ["bbva-seguridad.com", "bannorte-xq7z.com", "predial-cdmx-pago.com", "banorte-login.vercel.app"]
    m = medir([ev([n], idx=i) for i, n in enumerate(nombres)], det, horas_cubiertas=6)
    ruta = tmp_path / "reporte.md"
    escribir_reporte(m, ruta)
    texto = ruta.read_text()
    assert "Candidatos únicos" in texto
    for nombre in nombres:
        assert nombre not in texto and nombre.split(".")[0] not in texto
    assert "xq7z" not in texto


def test_muestra_privada_se_niega_fuera_de_datos_privado(det, tmp_path, monkeypatch):
    m = medir([ev(["bbva-seguridad.com"])], det, horas_cubiertas=6)
    with pytest.raises(ValueError, match="datos/privado"):
        escribir_muestra_privada(m, tmp_path / "muestra.csv", k=5)
    privado = tmp_path / "datos" / "privado"
    privado.mkdir(parents=True)
    monkeypatch.setattr(tasa_base, "PRIVADO", privado)
    escribir_muestra_privada(m, privado / "muestra.csv", k=5)
    assert "bbva-seguridad.com" in (privado / "muestra.csv").read_text()


def test_celdas_debajo_de_5(det):
    dia1, dia2 = AHORA, AHORA + timedelta(days=1)
    eventos = [ev([f"bbva-seguridad{i}.com"], idx=i, cuando=dia1) for i in range(5)]
    eventos += [ev(["bbva-login.com"], idx=10, cuando=dia2), ev(["hsbc-login.com"], idx=11, cuando=dia2)]
    m = medir(eventos, det, horas_cubiertas=48)
    # 2 días × marcas del catálogo de prueba (7); solo (bbva, día 1) llega a 5
    debajo, total = celdas_debajo_de_5(m, cota="baja")
    assert (debajo, total) == (13, 14)


def test_sensibilidad_dv_cambia_conteos(det):
    m = medir([ev(["bbva-noticias.com"], validacion="DV", dias=90)], det, horas_cubiertas=6)
    assert sensibilidad_dv(m, cota="baja") == {"con_dv_corta": 1, "sin_dv_corta": 0}


def test_resumen_de_senales_usa_el_mismo_formato(det, tmp_path):
    fila = Fila("bbva", AHORA.replace(tzinfo=None), "bbva-seguridad.com", 5,
                {"marca_token:bbva": 3, "engano:seguridad": 1, "no_visto_24h": 1}, ["bbva-seguridad.com"], b"\xcd" * 32)
    m = medir_senales(SesionFalsa(senales=[fila]), det, horas=24, ahora=AHORA)
    assert m.fuente == "senales" and m.score("bbva-seguridad.com", "bbva", cota="alta") == 5
    escribir_reporte(m, tmp_path / "r.md")
    assert "bbva-seguridad" not in (tmp_path / "r.md").read_text()
