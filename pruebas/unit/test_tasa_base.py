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
Fila = namedtuple("Fila", "marca detectado_en dominio score evidencia sans spki_sha256 nivel estado nivel_atribucion "
                          "detector_version", defaults=(None, None, None, None))


def _sin_zona_a_utc(valor):
    return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)


def _en_la_ventana(fila, parametros):
    """Los límites de detectado_en que traiga la consulta: >= desde y, si viene, < hasta."""
    cuando = _sin_zona_a_utc(fila.detectado_en)
    desde = parametros[1] if len(parametros) > 1 else None
    hasta = parametros[2] if len(parametros) > 2 else None
    return (desde is None or cuando >= desde) and (hasta is None or cuando < hasta)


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
            filas = [s for s in self.senales if s.marca == parametros[0] and _en_la_ventana(s, parametros)]
            # el orden de la tabla: detectado_en DESC, dominio ASC
            filas.sort(key=lambda s: s.dominio)
            return sorted(filas, key=lambda s: _sin_zona_a_utc(s.detectado_en), reverse=True)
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
    fila = Fila("bbva", (AHORA - timedelta(hours=1)).replace(tzinfo=None), "bbva-seguridad.com", 5,
                {"marca_token:bbva": 3, "engano:seguridad": 1, "no_visto_24h": 1}, ["bbva-seguridad.com"], b"\xcd" * 32)
    m = medir_senales(SesionFalsa(senales=[fila]), det, horas=24, ahora=AHORA)
    assert m.fuente == "senales" and m.score("bbva-seguridad.com", "bbva", cota="alta") == 5
    escribir_reporte(m, tmp_path / "r.md")
    assert "bbva-seguridad" not in (tmp_path / "r.md").read_text()


# --- resumen de senales con ventana fija y conteos por nivel, estado y versión (Plan 2, Tarea 7 Step 4) ------

HASTA = datetime(2026, 12, 10, 17, tzinfo=timezone.utc)
MS = timedelta(milliseconds=1)  # la precisión de un timestamp de Cassandra


def senal(dominio, marca="bbva", cuando=HASTA - timedelta(hours=1), evidencia=None, nivel="senal", estado=None,
          nivel_atribucion=None, version="0.1.0+6b1eb93e", sans=None):
    evidencia = {"marca_token:" + marca: 3, "engano:seguridad": 1} if evidencia is None else evidencia
    return Fila(marca, cuando.replace(tzinfo=None), dominio, sum(evidencia.values()), evidencia,
                list(sans or [dominio]), b"\xcd" * 32, nivel, estado, nivel_atribucion, version)


def reporte_de_senales(det, tmp_path, filas, horas=24):
    m = medir_senales(SesionFalsa(senales=filas), det, horas=horas, ahora=HASTA)
    escribir_reporte(m, tmp_path / "r.md")
    return m, (tmp_path / "r.md").read_text()


def seccion(texto, titulo):
    """Las líneas de la sección `titulo` hasta la siguiente sección."""
    _, _, resto = texto.partition(titulo + "\n")
    return resto.split("\n## ", 1)[0].splitlines()


def test_senales_respeta_la_ventana_hasta(det):
    desde = HASTA - timedelta(hours=24)
    filas = [senal("bbva-justo-en-hasta.com", cuando=HASTA), senal("bbva-antes-de-hasta.com", cuando=HASTA - MS),
             senal("bbva-en-desde.com", cuando=desde), senal("bbva-antes-de-desde.com", cuando=desde - MS)]
    m = medir_senales(SesionFalsa(senales=filas), det, horas=24, ahora=HASTA)
    assert sorted(d for d, _ in m.hallazgos) == ["bbva-antes-de-hasta.com", "bbva-en-desde.com"]
    assert (m.desde, m.hasta) == (desde, HASTA)


def test_senales_un_candidato_con_mencion_y_senal_cuenta_como_senal(det):
    # la fila más reciente es la señal con menos puntos; la mención, más vieja, suma más y es la que se queda
    filas = [senal("bbva-seguridad.com", nivel="senal", evidencia={"marca_token:bbva": 3, "engano:seguridad": 1}),
             senal("bbva-seguridad.com", nivel="mencion", cuando=HASTA - timedelta(hours=5), estado="09",
                   nivel_atribucion=2, evidencia={"marca_token:bbva": 3, "engano:seguridad": 1, "dv_corta": 2})]
    m = medir_senales(SesionFalsa(senales=filas), det, horas=24, ahora=HASTA)
    [h] = m.hallazgos.values()
    assert h.puntos == {"marca_token:bbva": 3, "engano:seguridad": 1, "dv_corta": 2}
    assert (h.nivel, h.estado, h.nivel_atribucion, h.dia) == ("senal", "09", 2, (HASTA - timedelta(hours=5)).date())


def test_senales_sin_nivel_se_leen_como_senal(det):
    filas = [senal("bbva-seguridad.com", nivel=None), senal("bbva-noticias.com", nivel="mencion"),
             senal("bbva-noticias.com", nivel="mencion", cuando=HASTA - timedelta(hours=3))]
    m = medir_senales(SesionFalsa(senales=filas), det, horas=24, ahora=HASTA)
    assert m.hallazgos[("bbva-seguridad.com", "bbva")].nivel == "senal"
    assert m.hallazgos[("bbva-noticias.com", "bbva")].nivel == "mencion"


def test_reporte_senales_por_marca_y_nivel_con_total(det, tmp_path):
    filas = [senal("bbva-uno.com"), senal("bbva-dos.com"), senal("bbva-dos.com", cuando=HASTA - timedelta(hours=2)),
             senal("bbva-tres.com", nivel="mencion"), senal("hsbc-uno.com", marca="hsbc", nivel="mencion")]
    _, texto = reporte_de_senales(det, tmp_path, filas)
    lineas = seccion(texto, "## Por marca y nivel")
    assert "| Marca | Señales | Menciones |" in lineas
    filas_de_marca = [l for l in lineas if l.startswith("| ") and not l.startswith("| Marca")]
    assert filas_de_marca == ["| bbva | 2 | 1 |", "| banorte | 0 | 0 |", "| sat | 0 | 0 |", "| scotiabank | 0 | 0 |",
                              "| hsbc | 0 | 1 |", "| gobmx | 0 | 0 |", "| gobierno-estatal | 0 | 0 |",
                              "| **Total** | 2 | 2 |"]


def test_reporte_senales_por_estado_y_nivel_de_atribucion(det, tmp_path):
    ge = "gobierno-estatal"
    filas = [senal("predial-edomex.com", marca=ge, estado="15", nivel_atribucion=2),
             senal("cdmx-gob-mx-pagos.com", marca=ge, estado="09", nivel_atribucion=1),
             senal("tenencia-cdmx.com", marca=ge, estado="09", nivel_atribucion=2, nivel="mencion"),
             senal("predial-pagos.com", marca=ge, nivel_atribucion=3),
             senal("bbva-seguridad.com")]
    _, texto = reporte_de_senales(det, tmp_path, filas)
    lineas = [l for l in seccion(texto, "## Por estado (atribución)") if l.startswith("| ") and "---" not in l]
    assert lineas == ["| Estado | Señales | Menciones |", "| 09 | 1 | 1 |", "| 15 | 1 | 0 |", "| sin estado | 2 | 0 |",
                      "| Nivel de atribución | Candidatos |", "| 1 | 1 |", "| 2 | 2 |", "| 3 | 1 |",
                      "| sin nivel | 1 |"]


def test_reporte_senales_versiones_y_aviso_si_difieren(det, tmp_path):
    actual = det.version
    filas = [senal("bbva-uno.com", version=actual), senal("bbva-uno.com", version=actual, cuando=HASTA - 2 * MS),
             senal("bbva-dos.com", version="0.0.9"), senal("bbva-tres.com", version=None)]
    _, texto = reporte_de_senales(det, tmp_path, filas)
    lineas = seccion(texto, "## Versión del detector en las filas")
    assert "| Versión | Filas |" in lineas
    assert {f"| {actual} | 2 |", "| 0.0.9 | 1 |", "| sin versión | 1 |"} <= set(lineas)
    assert any(l.startswith("**Aviso:**") for l in lineas)

    _, texto = reporte_de_senales(det, tmp_path, [senal("bbva-uno.com", version=actual)])
    lineas = seccion(texto, "## Versión del detector en las filas")
    assert f"| {actual} | 1 |" in lineas and not any(l.startswith("**Aviso:**") for l in lineas)


@pytest.mark.parametrize("hasta, aceptada", [
    ("2026-12-10", False), ("2026-12-10T17:00", False), ("2026-12-10T17:00-06:00", False),
    ("2026-12-10T17:00Z", True), ("2026-12-10T17:00+00:00", True)])
def test_cli_hasta_exige_utc_con_zona(det, tmp_path, monkeypatch, capsys, hasta, aceptada):
    sesion = SesionFalsa(senales=[senal("bbva-seguridad.com", cuando=HASTA - timedelta(hours=1))])
    conexiones = []
    monkeypatch.setattr("ingesta.conexion.conectar", lambda *a, **k: conexiones.append(a) or sesion)
    monkeypatch.setattr(tasa_base, "cargar_detector", lambda: det)
    monkeypatch.setenv("CASS_ANALISTA_PASS", "x")
    argv = ["--senales", "--horas", "24", "--hasta", hasta, "--reporte", str(tmp_path / "r.md")]
    if not aceptada:
        with pytest.raises(SystemExit) as salida:
            tasa_base.main(argv)
        error = capsys.readouterr().err
        assert salida.value.code == 2 and conexiones == []
        assert "argument --hasta" in error and "UTC" in error  # rechazo del valor, no de una opción desconocida
        return
    assert tasa_base.main(argv) == 0
    assert sesion.consultas[0][1] == ("bbva", HASTA - timedelta(hours=24), HASTA)
    assert "[2026-12-09T17:00:00Z, 2026-12-10T17:00:00Z) UTC." in (tmp_path / "r.md").read_text()


def test_reporte_senales_no_contiene_dominios(det, tmp_path):
    ge = "gobierno-estatal"
    filas = [senal("bbva-seguridad-xq7z.com", sans=["bbva-seguridad-xq7z.com", "login.bbva-seguridad-xq7z.com"]),
             senal("predial-cdmx-pago.com", marca=ge, estado="09", nivel_atribucion=2, nivel="mencion",
                   sans=["predial-cdmx-pago.com", "www.predial-cdmx-pago.com", "otro-sitio-qw9k.net"])]
    _, texto = reporte_de_senales(det, tmp_path, filas)
    assert "## Por marca y nivel" in texto and "## Por estado (atribución)" in texto
    assert "## Versión del detector en las filas" in texto
    for nombre in ("bbva-seguridad-xq7z", "login.bbva", "predial-cdmx-pago", "www.predial", "otro-sitio-qw9k",
                   "xq7z", "qw9k", "cd" * 32):
        assert nombre not in texto
