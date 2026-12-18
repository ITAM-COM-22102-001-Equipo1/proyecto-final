"""Tablas `senales` y `llaves_senal` escritas desde el store (Plan 2, Tarea 6).

Cada test agrega al catálogo de prueba una marca sintética `test-<uuid8>` con un nombre inventado, así que sus
dominios no existen y sus filas no chocan con las de otros tests. Al terminar se borra todo lo que escribió.
"""

import shutil
import uuid
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
import yaml
from pruebas.integracion.conftest import evento

from deteccion.detector import cargar_detector
from ingesta.dominios import dominio_registrado, normalizar_san
from ingesta.store import Store

PLATAFORMA = "plataforma-prueba.com"  # en plataformas.txt del catálogo de prueba, no en la PSL

PRUEBA = Path(__file__).parents[1] / "fixtures" / "catalogo_prueba"
FILAS = ("SELECT detectado_en, dominio, score, evidencia, detector_version, sans, not_before, log_id, idx, "
         "tbs_sha256, spki_sha256, nivel FROM ct.senales WHERE marca = %s")


class Prueba:
    def __init__(self, sesion, directorio: Path, log_id: str, reglas: dict | None = None):
        u = uuid.uuid4().hex[:8]
        self.marca, self.nombre = f"test-{u}", f"zqxw{u}"
        catalogo = directorio / "catalogo"
        shutil.copytree(PRUEBA, catalogo)
        marcas = yaml.safe_load((catalogo / "marcas.yaml").read_text())
        marcas["marcas"].append({"id": self.marca, "nombre": "Marca de prueba", "sector": "banca",
                                 "oficiales": [f"{self.nombre}.com.mx"], "nombres": [self.nombre],
                                 "cortos": [], "contexto": []})
        (catalogo / "marcas.yaml").write_text(yaml.safe_dump(marcas, allow_unicode=True))
        if reglas:
            datos = yaml.safe_load((catalogo / "reglas.yaml").read_text())
            for clave, valor in reglas.items():
                if clave in datos["pesos"]:
                    datos["pesos"][clave] = valor
                else:
                    datos[clave] = valor
            (catalogo / "reglas.yaml").write_text(yaml.safe_dump(datos, allow_unicode=True))
        self.det = cargar_detector(catalogo)
        self.sesion, self.log_id, self.log_b = sesion, log_id, f"{log_id}-b"
        self.store = Store(sesion, detector=self.det)
        self._llaves: set[str] = set()
        self._dominios: set[str] = set()

    def ev(self, idx: int, sans, **cambios):
        """Un certificado nuevo (tbs y llave propios) con esos SANs; `cambios` reemplaza atributos."""
        return replace(evento(self.log_id, idx, tuple(sans)), **cambios)

    def escribir(self, *evs) -> dict[str, int]:
        for e in evs:
            if e.spki_sha256:
                self._llaves.add(e.spki_sha256)
            self._dominios.update(dominio_registrado(f) for f in map(normalizar_san, e.sans) if f)
        return self.store.write_block(list(evs))

    def filas(self) -> list:
        return list(self.sesion.execute(FILAS, (self.marca,)))

    def limpiar(self) -> None:
        self.sesion.execute("DELETE FROM ct.senales WHERE marca = %s", (self.marca,))
        for llave in self._llaves:
            self.sesion.execute("DELETE FROM ct.llaves_senal WHERE spki_sha256 = %s", (bytes.fromhex(llave),))
        for dominio in self._dominios - {None}:
            self.sesion.execute("DELETE FROM ct.por_dominio WHERE dominio_registrado = %s", (dominio,))
        self.sesion.execute("DELETE FROM ct.entradas WHERE log_id = %s AND bucket = 0", (self.log_b,))


@pytest.fixture
def prueba(sesion_ingestor, log_prueba, tmp_path):
    p = Prueba(sesion_ingestor, tmp_path, log_prueba)
    yield p
    p.limpiar()


@pytest.fixture
def con_menciones(sesion_ingestor, log_prueba, tmp_path):
    """Como en reglas 0.2.0: sin no_visto_24h ni dv_corta, y una marca sola (3) queda como mención."""
    p = Prueba(sesion_ingestor, tmp_path, log_prueba, reglas={"umbral_mencion": 3, "no_visto_24h": 0, "dv_corta": 0})
    yield p
    p.limpiar()


def test_senal_se_escribe_con_evidencia_y_detectado_en_igual_a_not_before(prueba):
    n = prueba.nombre
    ev = prueba.ev(1, (f"{n}-login.com", f"www.{n}-login.com"))
    conteos = prueba.escribir(ev)
    assert (conteos["candidatos"], conteos["senales"], conteos["errores_detector"]) == (1, 1, 0)
    [fila] = prueba.filas()
    assert fila.dominio == f"{n}-login.com"
    assert fila.detectado_en == fila.not_before == ev.not_before.replace(tzinfo=None)
    assert fila.evidencia[f"marca_token:{n}"] > 0 and fila.evidencia["engano:login"] > 0
    assert fila.evidencia["no_visto_24h"] > 0 and "llave_repetida" not in fila.evidencia
    assert fila.score == sum(fila.evidencia.values()) and fila.detector_version == prueba.det.version
    assert list(fila.sans) == list(ev.sans) and (fila.log_id, fila.idx) == (ev.log_id, 1)
    assert (fila.tbs_sha256, fila.spki_sha256) == (bytes.fromhex(ev.tbs_sha256), bytes.fromhex(ev.spki_sha256))


def test_senal_idempotente_precert_final_y_dos_logs(prueba):
    precert = prueba.ev(2, (f"{prueba.nombre}-seguridad.com",), entry_type="precert")
    final = replace(precert, idx=3, entry_type="x509")
    copia = replace(precert, idx=4, log_id=prueba.log_b, entry_type="x509")
    for e in (precert, final, copia):
        assert prueba.escribir(e)["senales"] == 1
    [fila] = prueba.filas()
    assert "no_visto_24h" in fila.evidencia  # su propia fila en por_dominio no cuenta como otro certificado


def test_oficial_no_escribe_senal(prueba):
    conteos = prueba.escribir(prueba.ev(5, (f"{prueba.nombre}.com.mx", f"www.{prueba.nombre}.com.mx")))
    assert (conteos["candidatos"], conteos["senales"]) == (0, 0)
    assert prueba.filas() == []


def test_llave_repetida_entre_dos_dominios(prueba):
    n = prueba.nombre
    a = prueba.ev(6, (f"{n}-login.com",))
    b = prueba.ev(7, (f"{n}-pago.com",), spki_sha256=a.spki_sha256)  # otro certificado, la misma llave
    prueba.escribir(a)
    prueba.escribir(b)
    prueba.escribir(replace(a, idx=8, log_id=prueba.log_b))  # la copia de A en el otro log llega después de B
    filas = {f.dominio: f for f in prueba.filas()}
    assert "llave_repetida" not in filas[f"{n}-login.com"].evidencia  # la primera evaluación se queda
    assert filas[f"{n}-pago.com"].evidencia["llave_repetida"] > 0


def test_llave_repetida_en_el_mismo_bloque_igual_que_en_bloques_separados(prueba):
    n = prueba.nombre
    c = prueba.ev(8, (f"{n}-verifica.com",))
    d = prueba.ev(9, (f"{n}-seguridad.com",), spki_sha256=c.spki_sha256)
    prueba.escribir(d, c)  # el orden de la lista no importa: cuenta el índice del log
    filas = {f.dominio: f for f in prueba.filas()}
    assert "llave_repetida" not in filas[f"{n}-verifica.com"].evidencia
    assert "llave_repetida" in filas[f"{n}-seguridad.com"].evidencia


def test_llave_repetida_no_cuenta_dominios_del_mismo_certificado(prueba):
    n = prueba.nombre
    prueba.escribir(prueba.ev(30, (f"{n}-login.com", f"{n}-pago.com")))
    filas = prueba.filas()
    assert len(filas) == 2 and not any("llave_repetida" in f.evidencia for f in filas)


def test_llave_repetida_no_depende_del_corte_de_bloque(prueba):
    # En una plataforma fuera de la PSL no suma no_visto_24h: cada uno llega solo a 3 (marca_token, OV).
    n = prueba.nombre
    a = prueba.ev(31, (f"{n}-portal.{PLATAFORMA}",), validation_type="OV")
    b = prueba.ev(32, (f"{n}-acceso.{PLATAFORMA}",), validation_type="OV", spki_sha256=a.spki_sha256)
    prueba.escribir(a, b)
    assert prueba.filas() == []  # igual que en dos bloques: ninguno era señal cuando llegó el otro


def test_no_visto_24h_falso_si_hay_otro_certificado_del_dominio(prueba):
    n = prueba.nombre
    viejo = prueba.ev(10, (f"{n}-pago.com",))
    nuevo = prueba.ev(11, (f"{n}-pago.com",), not_before=viejo.not_before + timedelta(minutes=5))
    prueba.escribir(viejo)
    prueba.escribir(nuevo)
    primera, segunda = sorted(prueba.filas(), key=lambda f: f.detectado_en)
    assert "no_visto_24h" in primera.evidencia and "no_visto_24h" not in segunda.evidencia


def test_plataforma_fuera_de_la_psl_no_suma_no_visto_24h(prueba):
    # plataforma-prueba.com está en plataformas.txt del catálogo de prueba pero no en la PSL: el dominio
    # de la señal es el subdominio y por_dominio no lo distingue del resto de la plataforma.
    conteos = prueba.escribir(prueba.ev(12, (f"{prueba.nombre}-login-seguridad.{PLATAFORMA}",)))
    [fila] = prueba.filas()
    assert conteos["senales"] == 1 and "no_visto_24h" not in fila.evidencia


def test_repetir_un_bloque_con_dos_certificados_del_dominio_da_lo_mismo(prueba):
    n = prueba.nombre
    x = prueba.ev(20, (f"{n}-login.com",))
    y = prueba.ev(21, (f"{n}-login.com",), not_before=x.not_before + timedelta(seconds=30))
    prueba.escribir(x, y)
    primera = sorted((f.detectado_en, f.score, sorted(f.evidencia.items())) for f in prueba.filas())
    prueba.escribir(x, y)  # el worker repite el bloque si algo falló después de escribirlo
    assert sorted((f.detectado_en, f.score, sorted(f.evidencia.items())) for f in prueba.filas()) == primera
    fx, fy = sorted(prueba.filas(), key=lambda f: f.detectado_en)
    assert "no_visto_24h" in fx.evidencia and "no_visto_24h" not in fy.evidencia  # como en dos bloques


def test_reintento_tras_falla_parcial_no_pierde_senales(prueba):
    # Solo marca_token (3, OV) más no_visto_24h (1) llega al umbral 4.
    n = prueba.nombre
    x = prueba.ev(22, (f"{n}-portal.com",), validation_type="OV")
    y = prueba.ev(23, (f"{n}-portal.com",), validation_type="OV", not_before=x.not_before + timedelta(seconds=30))
    Store(prueba.sesion).write_block([x, y])  # el primer intento escribió por_dominio y falló antes de senales
    prueba.escribir(x, y)
    [fila] = prueba.filas()
    assert fila.detectado_en == x.not_before.replace(tzinfo=None) and "no_visto_24h" in fila.evidencia


def test_una_senal_no_se_reescribe_con_avistamientos_posteriores(prueba):
    n = prueba.nombre
    precert = prueba.ev(24, (f"{n}-login.com",), entry_type="precert")
    otro = prueba.ev(25, (f"{n}-login.com",), not_before=precert.not_before + timedelta(minutes=1))
    final = replace(precert, idx=26, entry_type="x509")
    for e in (precert, otro, final):
        prueba.escribir(e)
    fila = next(f for f in prueba.filas() if f.detectado_en == precert.not_before.replace(tzinfo=None))
    assert "no_visto_24h" in fila.evidencia and fila.idx == 24


def test_reintento_no_cuenta_las_llaves_que_escribio_el_mismo_bloque(prueba):
    n = prueba.nombre
    c = prueba.ev(40, (f"{n}-verifica.com",))
    d = prueba.ev(41, (f"{n}-seguridad.com",), spki_sha256=c.spki_sha256)
    prueba.sesion.execute(  # el primer intento escribió la llave de D y falló antes de la señal de C
        "INSERT INTO ct.llaves_senal (spki_sha256, dominio, tbs_sha256, log_id, idx) VALUES (%s, %s, %s, %s, %s)",
        (bytes.fromhex(d.spki_sha256), f"{n}-seguridad.com", bytes.fromhex(d.tbs_sha256), d.log_id, d.idx))
    prueba.escribir(c, d)
    filas = {f.dominio: f for f in prueba.filas()}
    assert "llave_repetida" not in filas[f"{n}-verifica.com"].evidencia
    assert "llave_repetida" in filas[f"{n}-seguridad.com"].evidencia


def test_precert_y_final_en_el_mismo_bloque_dejan_la_primera_evaluacion(prueba):
    precert = prueba.ev(50, (f"{prueba.nombre}-login.com",), entry_type="precert")
    final = replace(precert, idx=51, entry_type="x509")
    assert prueba.escribir(final, precert)["senales"] == 2
    [fila] = prueba.filas()
    assert fila.idx == 50


# --- nivel «mención» (reglas 0.2.0, 7-dic) -------------------------------------------------------------------

def test_mencion_se_escribe_con_su_nivel_y_su_llave_no_cuenta(con_menciones):
    p = con_menciones
    n = p.nombre
    a = p.ev(60, (f"{n}-portal.com",))
    b = p.ev(61, (f"{n}-tienda.com",), spki_sha256=a.spki_sha256)
    conteos = p.escribir(a, b)
    assert (conteos["senales"], conteos["menciones"]) == (0, 2)
    filas = {f.dominio: f for f in p.filas()}
    assert {d: f.nivel for d, f in filas.items()} == {f"{n}-portal.com": "mencion", f"{n}-tienda.com": "mencion"}
    assert "llave_repetida" not in filas[f"{n}-tienda.com"].evidencia  # la llave de una mención no corrobora
    assert not list(p.sesion.execute("SELECT dominio FROM ct.llaves_senal WHERE spki_sha256 = %s",
                                     (bytes.fromhex(a.spki_sha256),)))


def test_senal_y_mencion_conviven_y_la_senal_corrobora(con_menciones):
    p = con_menciones
    n = p.nombre
    a = p.ev(62, (f"{n}-login.com",))                                    # marca + engaño: 4, señal
    b = p.ev(63, (f"{n}-tienda.com",), spki_sha256=a.spki_sha256)       # marca + llave de una señal: 5, señal
    c = p.ev(64, (f"{n}-portal.com",))                                   # solo la marca: 3, mención
    conteos = p.escribir(a, b, c)
    assert (conteos["senales"], conteos["menciones"]) == (2, 1)
    assert {f.dominio: (f.nivel, f.score) for f in p.filas()} == {
        f"{n}-login.com": ("senal", 4), f"{n}-tienda.com": ("senal", 5), f"{n}-portal.com": ("mencion", 3)}


def test_repetir_un_bloque_cuenta_la_mencion_como_mencion(con_menciones):
    p = con_menciones
    a = p.ev(65, (f"{p.nombre}-portal.com",))
    p.escribir(a)
    conteos = p.escribir(a)
    assert (conteos["senales"], conteos["menciones"]) == (0, 1)
    assert [f.nivel for f in p.filas()] == ["mencion"]
