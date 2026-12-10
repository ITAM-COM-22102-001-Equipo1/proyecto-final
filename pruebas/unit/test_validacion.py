"""Validación del detector (Plan 2, Tarea 8): mutaciones sintéticas, oficiales, Tranco, precisión en los primeros K
y el cruce local de las señales con listas públicas de phishing.

Nombres sintéticos: etiquetas como `zq1…` o `q1…` y el TLD reservado `.invalid`. Ningún nombre sale de una lista.
"""

import csv
import gzip
import json
from collections import namedtuple
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from deteccion import validacion
from deteccion.detector import cargar_detector
from deteccion.tokens import esqueleto
from deteccion.validacion import (CLASES, HOMOGLIFOS, SenalLeida, agrupar, clave_del_dominio, cruzar,
                                  escribir_cruce_privado, escribir_reporte_cruce, hosts_de_archivo, leer_listas,
                                  leer_senales, main, mutaciones, precision_en_k, recall_sintetico,
                                  senales_en_oficiales, senales_en_tranco, wilson)
from ingesta.dominios import normalizar_san

PRUEBA = Path(__file__).resolve().parents[1] / "fixtures" / "catalogo_prueba"
UTC = timezone.utc
Fila = namedtuple("Fila", "marca detectado_en dominio nivel")


@pytest.fixture(scope="module")
def det():
    return cargar_detector(PRUEBA)


@pytest.fixture(scope="module")
def det_real():
    return cargar_detector()


# --- mutaciones y recall sintético --------------------------------------------------------------------------

def test_mutaciones_deterministas_y_por_clase():
    m = mutaciones("qmonedero.invalid", ["login", "pago"])
    assert tuple(m) == CLASES and all(m[clase] for clase in CLASES)
    assert m == mutaciones("qmonedero.invalid", ["login", "pago"])  # mismo orden también
    assert "qmoneder.invalid" in m["omision"]
    assert "qmmonedero.invalid" in m["repeticion"]
    assert "mqonedero.invalid" in m["transposicion"]
    assert "wmonedero.invalid" in m["sustitucion_teclado"]
    assert {"qm0nedero.invalid", "qmоnedero.invalid", "qrnonedero.invalid"} <= set(m["homoglifo"])
    assert "qmonedero.com" in m["cambio_tld"] and not any(x.endswith(".invalid") for x in m["cambio_tld"])
    assert {"qmonedero-login.com", "pago-qmonedero.com", "qmonedero.invalid.login.com"} <= set(m["marca_incrustada"])
    assert {"qmonedero.vercel.app", "qmonedero-login.vercel.app"} <= set(m["plataforma"])
    for clase, nombres in m.items():
        assert len(nombres) == len(set(nombres)), clase


def test_ninguna_mutacion_es_el_oficial():
    for oficial in ("qmonedero.invalid", "q1-pago.com.mx", "aa.gob.mx", "q-banco.fin.mx"):  # `-banco` no es válida
        for clase, nombres in mutaciones(oficial, ["login"]).items():
            for nombre in nombres:
                normalizado = normalizar_san(nombre)
                assert normalizado is not None, (clase, nombre)  # etiquetas válidas: nada como `-pago`
                assert normalizado != oficial, (clase, nombre)


def test_mutaciones_sin_punto_se_rechazan():
    with pytest.raises(ValueError):
        mutaciones("qmonedero", ["login"])


def test_homoglifos_son_confusables_de_unicode(det):
    for letra, sustitutos in HOMOGLIFOS.items():
        for sustituto in sustitutos:
            assert esqueleto(sustituto, det.cat.confusables) == esqueleto(letra, det.cat.confusables), sustituto


def test_recall_sintetico_por_clase(det):
    recall = recall_sintetico(det)
    assert tuple(recall) == CLASES
    for clase, (detectadas, total) in recall.items():
        assert 0 <= detectadas <= total, clase
    # 5 oficiales con etiqueta × 3 formas × 4 palabras de engaño. Fallan las 8 de `sat` sin `gob` pegado: es un
    # corto y necesita una palabra de su contexto en el mismo SAN (punto ciego a propósito).
    assert recall["marca_incrustada"] == (52, 60)
    assert recall["homoglifo"][0] > 0 and recall["plataforma"][0] > 0


def test_oficiales_reales_dan_cero_senales(det_real):
    assert senales_en_oficiales(det_real) == 0


def test_senales_en_tranco_cuenta_por_marca_hasta_el_top(det, tmp_path):
    lista = tmp_path / "tranco.csv"
    lista.write_text("1,bbva-zq1-login.com\n2,www.bbva.mx\n3,q1-nada.invalid\n4,hsbc-zq2-pago.com\n")
    assert senales_en_tranco(det, lista, top=3) == {"bbva": 1}
    assert senales_en_tranco(det, lista, top=10) == {"bbva": 1, "hsbc": 1}


def test_cli_tranco_imprime_conteos_y_nombres_solo_en_privado(det, tmp_path, monkeypatch, capsys):
    lista = tmp_path / "tranco.csv"
    lista.write_text("1,bbva-zq1-login.com\n2,www.bbva.mx\n3,q1-nada.invalid\n4,hsbc-zq2-pago.com\n")
    privado = tmp_path / "datos" / "privado"
    privado.mkdir(parents=True)
    monkeypatch.setattr(validacion, "PRIVADO", privado)
    muestra = privado / "tranco.csv"
    # sin sesión: el modo Tranco no toca Cassandra
    assert main(["--tranco", str(lista), "--top", "3", "--muestra", str(muestra)], det=det) == 0
    salida = capsys.readouterr().out
    assert "bbva: 1" in salida and "hsbc" not in salida and "zq1" not in salida
    filas = list(csv.DictReader(muestra.open()))
    assert [(f["rango"], f["dominio"], f["marca"]) for f in filas] == [("1", "bbva-zq1-login.com", "bbva")]
    assert int(filas[0]["score"]) >= 4 and "marca_token:bbva" in filas[0]["evidencia"]
    with pytest.raises(SystemExit):
        main(["--tranco", str(lista), "--muestra", str(tmp_path / "fuera.csv")], det=det)


# --- precisión en los primeros K ------------------------------------------------------------------------------

def test_precision_en_k_con_wilson(tmp_path):
    ruta = tmp_path / "etiquetas.csv"
    with ruta.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["marca", "dominio", "etiqueta"])
        etiquetas = ["suplantación"] * 30 + ["suplantacion"] * 10 + ["benigno"] * 10 + ["no sé"] * 4 + [""]
        for i, etiqueta in enumerate(etiquetas):
            w.writerow(["bbva", f"zq{i}.invalid", etiqueta])
    p, bajo, alto = precision_en_k(ruta)
    assert p == pytest.approx(0.80)
    assert bajo < 0.80 < alto
    assert (bajo, alto) == pytest.approx((0.6696, 0.8875), abs=1e-3)


def test_precision_en_k_rechaza_etiquetas_desconocidas(tmp_path):
    ruta = tmp_path / "etiquetas.csv"
    ruta.write_text("dominio,etiqueta\nzq1.invalid,quizas\n")
    with pytest.raises(ValueError, match="quizas"):
        precision_en_k(ruta)


def test_wilson_en_los_extremos():
    assert wilson(0, 10)[0] == 0.0 and wilson(10, 10)[1] == 1.0
    with pytest.raises(ValueError):
        wilson(0, 0)


# --- cruce con listas públicas --------------------------------------------------------------------------------

def _gz(ruta: Path, datos) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(gzip.compress(json.dumps(datos).encode()))
    return ruta


def test_hosts_de_openphish_toma_el_host_de_cada_url(tmp_path):
    ruta = tmp_path / "2026-12-08-0500Z.txt"
    ruta.write_text("https://login.zq1banco.com/a/b?x=1\n\n# comentario\nhttp://User@ZQ2PAGO.com.mx:8080/\n"
                    "zq3-sin-esquema.invalid/ruta\nhttps://192.0.2.7/x\nhttps://[no-es-host/\n")
    assert hosts_de_archivo(ruta) == {"login.zq1banco.com", "zq2pago.com.mx", "zq3-sin-esquema.invalid"}


@pytest.mark.parametrize("datos", [
    [{"domainname": "zq1banco.com", "ip": "192.0.2.1", "firstseen": "2026-12-08", "score": 3}, {"ip": "192.0.2.2"}],
    ["zq1banco.com"],
    {"fecha": "2026-12-08", "data": [{"Domain": "zq1banco.com."}]},
    [{"url": "https://zq1banco.com/login"}],
])
def test_hosts_de_sans_acepta_varios_esquemas(tmp_path, datos):
    assert hosts_de_archivo(_gz(tmp_path / "2026-12-08-0500Z.json.gz", datos)) == {"zq1banco.com"}


def test_hosts_de_json_por_lineas_y_sin_comprimir(tmp_path):
    ruta = tmp_path / "2026-12-08-0500Z.json"
    ruta.write_text('{"domainname": "zq1banco.com"}\n{"domainname": "zq2pago.com.mx"}\n')
    assert hosts_de_archivo(ruta) == {"zq1banco.com", "zq2pago.com.mx"}


def test_archivo_ilegible_lanza_value_error(tmp_path):
    ruta = tmp_path / "2026-12-08-0500Z.json.gz"
    ruta.write_bytes(b"\x1f\x8b-no-es-gzip")
    with pytest.raises(ValueError):
        hosts_de_archivo(ruta)


def test_clave_del_dominio_es_la_del_detector(det):
    plataformas = det.cat.plataformas
    assert clave_del_dominio("Login.ZQ1banco.com.mx", plataformas) == "zq1banco.com.mx"
    assert clave_del_dominio("a.zq3cuenta.vercel.app", plataformas) == "zq3cuenta.vercel.app"
    assert clave_del_dominio("a.zq7.plataforma-prueba.com", plataformas) == "zq7.plataforma-prueba.com"
    assert clave_del_dominio("a.q1.invalid", plataformas) == "a.q1.invalid"  # fuera de la PSL: el nombre entero
    assert clave_del_dominio("192.0.2.7", plataformas) is None


def test_leer_listas_guarda_la_primera_vista_por_fuente(det, tmp_path):
    op = tmp_path / "openphish"
    op.mkdir()
    (op / "2026-12-08-1700Z.txt").write_text("https://zq1banco.com/b\nhttps://x.zq2pago.com.mx/\n")
    (op / "2026-12-08-0500Z.txt").write_text("https://login.zq1banco.com/a\n")
    (op / "2026-12-08-1800Z.txt.part").write_text("https://zq9parcial.com/\n")
    (op / "notas.txt").write_text("https://zq8sin-fecha.com/\n")
    _gz(tmp_path / "sans-isc" / "2026-12-08-0500Z.json.gz", [{"domainname": "zq2pago.com.mx"}])
    (tmp_path / "sans-isc" / "2026-12-08-1700Z.json.gz").write_bytes(b"\x1f\x8broto")
    listas = leer_listas(tmp_path, det.cat.plataformas)
    assert sorted(listas) == ["openphish", "sans-isc"]
    a, b = datetime(2026, 12, 8, 5, tzinfo=UTC), datetime(2026, 12, 8, 17, tzinfo=UTC)
    assert listas["openphish"].archivos == [a, b] and listas["openphish"].ilegibles == 0
    assert listas["openphish"].primera_vista == {"zq1banco.com": a, "zq2pago.com.mx": b}
    assert listas["sans-isc"].archivos == [a] and listas["sans-isc"].ilegibles == 1


class SesionFalsa:
    def __init__(self, filas):
        self.filas, self.consultas = list(filas), []

    def execute(self, consulta, parametros=()):
        self.consultas.append((consulta, parametros))
        assert "ct.senales" in consulta
        return [f for f in self.filas if f.marca == parametros[0]
                and (len(parametros) == 1 or f.detectado_en >= parametros[1].replace(tzinfo=None))]


def test_leer_senales_por_marca_con_nivel_nulo_como_senal():
    t = datetime(2026, 12, 8, 1)  # el driver devuelve fechas sin zona, en UTC
    sesion = SesionFalsa([Fila("bbva", t, "zq1banco.com", None), Fila("hsbc", t, "zq2pago.com.mx", "mencion"),
                          Fila("otra", t, "zq3.com", "senal")])
    senales = leer_senales(sesion, ["bbva", "hsbc"])
    assert senales == [SenalLeida("bbva", "zq1banco.com", t.replace(tzinfo=UTC), "senal"),
                       SenalLeida("hsbc", "zq2pago.com.mx", t.replace(tzinfo=UTC), "mencion")]
    assert leer_senales(sesion, ["bbva"], desde=datetime(2026, 12, 9, tzinfo=UTC)) == []


def test_agrupar_un_dominio_con_dos_marcas_cuenta_una_vez(det):
    t = datetime(2026, 12, 8, 1, tzinfo=UTC)
    [d] = agrupar([SenalLeida("bbva", "zq1banco.com", t + timedelta(hours=3), "mencion"),
                   SenalLeida("hsbc", "zq1banco.com", t, "mencion"),
                   SenalLeida("bbva", "zq1banco.com", t + timedelta(days=1), "senal")], det.cat.plataformas)
    assert (d.dominio, d.marcas, d.detectado_en, d.nivel) == ("zq1banco.com", frozenset({"bbva", "hsbc"}), t, "senal")


def _escenario(raiz: Path) -> list[SenalLeida]:
    """Tres descargas de OpenPhish (8-dic 05:00 y 17:00, 9-dic 05:00) y una de SANS (8-dic 17:00); once dominios."""
    op = raiz / "openphish"
    op.mkdir(parents=True)
    (op / "2026-12-08-0500Z.txt").write_text(
        "https://zq1banco-login.com/a\nhttps://zq3cuenta.vercel.app/\nhttps://zq9otro.vercel.app/\n")
    (op / "2026-12-08-1700Z.txt").write_text(
        "https://zq1banco-login.com/b\nhttp://Secure.ZQ2PAGO.com.mx:8080/x\nhttps://zq7antes.com/\n"
        + "".join(f"https://zq6{x}-pago.com/\n" for x in "abcde"))
    (op / "2026-12-09-0500Z.txt").write_text("https://zq1banco-login.com/c\n")
    _gz(raiz / "sans-isc" / "2026-12-08-1700Z.json.gz", [{"domainname": "zq1banco-login.com", "score": 3}])
    t = datetime(2026, 12, 8, tzinfo=UTC)
    return [
        SenalLeida("bbva", "zq1banco-login.com", t + timedelta(hours=1), "senal"),    # en la primera: sin signo
        SenalLeida("hsbc", "zq2pago.com.mx", t + timedelta(hours=6), "mencion"),       # cota baja −1 h
        SenalLeida("hsbc", "zq3cuenta.vercel.app", t + timedelta(hours=9), "senal"),   # en la primera: sin signo
        SenalLeida("bbva", "zq4nunca.com", t - timedelta(days=1), "senal"),            # no aparece
        SenalLeida("bbva", "zq5tarde.com", t + timedelta(hours=30), "senal"),          # después de la última, no listado
        *(SenalLeida("banorte", f"zq6{x}-pago.com", t, "senal") for x in "abcde"),   # cota baja +5 h cada uno
        SenalLeida("bbva", "zq7antes.com", t + timedelta(hours=32), "senal"),          # listado antes de detectarse
    ]


def test_cruce_cuenta_coincidencias_por_nivel_marca_y_adelanto(det, tmp_path):
    senales = _escenario(tmp_path)
    cruces = {c.lista.fuente: c for c in cruzar(senales, leer_listas(tmp_path, det.cat.plataformas),
                                                 det.cat.plataformas)}
    op = cruces["openphish"]
    assert (len(op.revisados), len(op.coincidencias), op.posteriores) == (10, 9, 1)
    assert op.por_nivel() == {"senal": (8, 9), "mencion": (1, 1)}
    assert op.por_marca() == {"banorte": (5, 5), "bbva": (2, 3), "hsbc": (2, 2)}
    assert sorted(op.adelantos_h()) == [-1.0, 5.0, 5.0, 5.0, 5.0, 5.0]
    assert op.adelanto_mediano_h() == pytest.approx(5.0)
    assert (op.con_adelanto(), op.en_primera_descarga(), op.despues_de_la_ultima()) == (5, 2, 1)
    p, bajo, alto = op.proporcion()
    assert p == pytest.approx(9 / 10) and bajo < p < alto
    sans = cruces["sans-isc"]
    assert (len(sans.revisados), len(sans.coincidencias), sans.posteriores) == (9, 1, 2)
    assert sans.por_marca()["bbva"] == (1, 2) and sans.adelanto_mediano_h() is None


def test_reporte_cruce_no_contiene_dominios_y_suprime_celdas_por_marca(det, tmp_path):
    senales = _escenario(tmp_path / "feeds")
    cruces = cruzar(senales, leer_listas(tmp_path / "feeds", det.cat.plataformas), det.cat.plataformas)
    ruta = tmp_path / "reporte.md"
    escribir_reporte_cruce(cruces, ruta, detector_version="0.2.0+prueba", filas_leidas=len(senales), horas=None)
    texto = ruta.read_text()
    assert "cota inferior" in texto and "Wilson" in texto and "cota baja" in texto
    nombres = {s.dominio for s in senales} | {"zq9otro.vercel.app", "secure.zq2pago.com.mx"}
    for nombre in nombres:
        assert nombre not in texto and nombre.split(".")[0] not in texto, nombre
    assert "zq" not in texto.lower() and "http" not in texto and "vercel" not in texto
    for renglon in _celdas(texto):  # bbva tiene 3 revisados en OpenPhish: ni crudo ni con un corte más bajo
        for celda in renglon:
            assert not (celda.isdigit() and 1 <= int(celda) <= 4), renglon
    marcas = {r[0]: r[1:] for r in _celdas(texto.split("## Por marca", 1)[1])}
    assert marcas["banorte"] == ["5", "5", "0", "5"]  # 5 de 5: se publica
    assert marcas["bbva"] == ["<5"] * 4 and marcas["hsbc"] == ["<5", "<5", "0", "<5"]
    [adelanto] = [r for r in _celdas(texto.split("## Adelanto", 1)[1]) if r[0] == "openphish"]
    # 9 = 6 con signo + 2 en la primera + 1 después: con dos chicas, la resta solo da su suma.
    assert adelanto == ["openphish", "9", "6", "<5", "<5", "5.0", "5"]


def test_cruce_privado_se_niega_fuera_de_datos_privado(det, tmp_path, monkeypatch):
    senales = _escenario(tmp_path / "feeds")
    cruces = cruzar(senales, leer_listas(tmp_path / "feeds", det.cat.plataformas), det.cat.plataformas)
    with pytest.raises(ValueError, match="datos/privado"):
        escribir_cruce_privado(cruces, tmp_path / "cruce.csv")
    privado = tmp_path / "datos" / "privado"
    privado.mkdir(parents=True)
    monkeypatch.setattr(validacion, "PRIVADO", privado)
    escribir_cruce_privado(cruces, privado / "cruce.csv")
    filas = list(csv.DictReader((privado / "cruce.csv").open()))
    assert len(filas) == 10 and {"fuente", "dominio", "marcas", "adelanto_min_h", "adelanto_max_h"} <= set(filas[0])
    assert "zq1banco-login.com" in {f["dominio"] for f in filas}


def test_cli_cruce_feeds(det, tmp_path, monkeypatch):
    senales = _escenario(tmp_path / "feeds")
    sesion = SesionFalsa(Fila(s.marca, s.detectado_en.replace(tzinfo=None), s.dominio, s.nivel) for s in senales)
    privado = tmp_path / "datos" / "privado"
    privado.mkdir(parents=True)
    monkeypatch.setattr(validacion, "PRIVADO", privado)
    reporte, muestra = tmp_path / "resultados" / "cruce.md", privado / "cruce.csv"
    codigo = main(["--cruce-feeds", "--feeds", str(tmp_path / "feeds"), "--reporte", str(reporte),
                   "--muestra", str(muestra)], sesion=sesion, det=det)
    assert codigo == 0 and "openphish" in reporte.read_text() and muestra.exists()
    with pytest.raises(SystemExit):
        main(["--cruce-feeds", "--feeds", str(tmp_path / "feeds"), "--reporte", str(reporte),
              "--muestra", str(tmp_path / "fuera.csv")], sesion=sesion, det=det)
    with pytest.raises(SystemExit):
        main(["--reporte", str(reporte)], sesion=sesion, det=det)


# --- hallazgos de la auditoría ----------------------------------------------------------------------------------

A, B = datetime(2026, 12, 8, 5, tzinfo=UTC), datetime(2026, 12, 8, 17, tzinfo=UTC)


def _celdas(texto: str) -> list[list[str]]:
    """Las celdas de cada renglón de tabla del Markdown (sin encabezados ni separadores)."""
    renglones = [linea for linea in texto.splitlines() if linea.startswith("| ")]
    return [[c.strip() for c in r.strip("|").split("|")] for r in renglones]


def test_adelanto_solo_con_signo_conocido_y_cota_baja(det):
    lista = validacion.Lista("openphish", archivos=[A, B],
                             primera_vista={"zq1antes.com": A, "zq2medio.com": B, "zq3bien.com": B})
    senales = [SenalLeida("bbva", "zq1antes.com", A - timedelta(days=10), "senal"),  # ya en la primera: sin signo
               SenalLeida("bbva", "zq2medio.com", A + timedelta(hours=1), "senal"),  # entre −1 h y +11 h
               SenalLeida("bbva", "zq3bien.com", A - timedelta(hours=2), "senal")]   # al menos +2 h
    [c] = cruzar(senales, {"openphish": lista}, det.cat.plataformas)
    assert len(c.coincidencias) == 3
    assert c.adelanto_mediano_h() == pytest.approx(0.5)  # mediana de las cotas bajas −1 y 2
    assert (c.con_adelanto(), c.en_primera_descarga()) == (1, 1)
    assert sorted(c.adelantos_h()) == [-1.0, 2.0]


def test_dominio_ya_listado_cuenta_aunque_se_detecte_despues(det):
    lista = validacion.Lista("openphish", archivos=[A, B], primera_vista={"zq7antes.com": B})
    [c] = cruzar([SenalLeida("bbva", "zq7antes.com", B + timedelta(days=1), "senal")], {"openphish": lista},
                 det.cat.plataformas)
    assert (len(c.revisados), len(c.coincidencias), c.posteriores) == (1, 1, 0)
    assert c.adelantos_h() == [] and c.con_adelanto() == 0 and c.adelanto_mediano_h() is None


def _etiquetas_por_seleccion(ruta: Path) -> Path:
    with ruta.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["marca", "seleccion", "dominio", "etiqueta"])
        for i, (seleccion, etiqueta) in enumerate([("top", "suplantacion")] * 9 + [("top", "benigno")]
                                                  + [("azar", "suplantacion")] * 2 + [("azar", "benigno")] * 8
                                                  + [("azar", "no sé")]):
            w.writerow(["bbva", seleccion, f"zq{i}.invalid", etiqueta])
    return ruta


def test_precision_en_k_por_seleccion_no_mezcla_top_y_azar(tmp_path):
    ruta = _etiquetas_por_seleccion(tmp_path / "etiquetas.csv")
    with pytest.raises(ValueError, match="seleccion"):
        precision_en_k(ruta)  # top y azar juntos no son la precisión de nada
    assert precision_en_k(ruta, seleccion="top")[0] == pytest.approx(0.9)
    assert precision_en_k(ruta, seleccion="azar")[0] == pytest.approx(0.2)
    por_estrato = validacion.precision_por_seleccion(ruta)
    assert sorted(por_estrato) == ["azar", "top"]
    assert por_estrato["top"] == pytest.approx((0.9, *wilson(9, 10)))
    with pytest.raises(ValueError):
        precision_en_k(ruta, seleccion="todo")


def test_hosts_de_json_no_se_detiene_en_metadatos_del_envoltorio(tmp_path):
    datos = {"name": "zqfeed", "data": [{"domainname": "zq1banco.com"}, {"domainname": "zq2pago.com.mx"}]}
    assert hosts_de_archivo(_gz(tmp_path / "2026-12-08-0500Z.json.gz", datos)) == {"zq1banco.com", "zq2pago.com.mx"}


def test_descarga_sin_nombres_cuenta_como_ilegible(det, tmp_path):
    op = tmp_path / "openphish"
    op.mkdir()
    (op / "2026-12-08-0500Z.txt").write_text("<html>\n<body>Too Many Requests</body>\n</html>\n")
    (op / "2026-12-08-1700Z.txt").write_text("https://zq1banco.com/a\n")
    lista = leer_listas(tmp_path, det.cat.plataformas)["openphish"]
    assert (lista.archivos, lista.ilegibles, lista.primera_vista) == ([B], 1, {"zq1banco.com": B})


def test_reporte_no_publica_conteos_de_1_a_4_ni_lo_que_los_despeja(det, tmp_path):
    lista = validacion.Lista("openphish", archivos=[A, B], primera_vista={"zq1banco.com": B, "zq2pago.com": B})
    senales = [SenalLeida("bbva", "zq1banco.com", A - timedelta(hours=1), "senal"),
               SenalLeida("bbva", "zq2pago.com", A - timedelta(hours=1), "senal"),
               SenalLeida("hsbc", "zq3nada.com", A, "senal")]
    ruta = tmp_path / "r.md"
    escribir_reporte_cruce(cruzar(senales, {"openphish": lista}, det.cat.plataformas), ruta,
                           detector_version="0.2.0+prueba", filas_leidas=len(senales), horas=None)
    texto = ruta.read_text()
    for renglon in _celdas(texto):
        for celda in renglon:
            assert not (celda.isdigit() and 1 <= int(celda) <= 4), renglon
    for renglon in _celdas(texto):  # una proporción o un intervalo de Wilson despejan k y n
        assert not any(c.endswith("%") for c in renglon[1:]), renglon
    assert "Filas leídas de `ct.senales` (todas): <5" in texto and "mención: <5" in texto
    [adelanto] = [r for r in _celdas(texto.split("## Adelanto", 1)[1]) if r[0] == "openphish"]
    assert "—" in adelanto  # la mediana de 2 adelantos no se publica


def test_reporte_no_deja_despejar_una_celda_restando_del_total(det, tmp_path):
    seis = [f"zq{i}pago.com" for i in range(6)]
    lista = validacion.Lista("openphish", archivos=[A, B], primera_vista={d: B for d in [*seis, "zq9banco.com"]})
    senales = [SenalLeida("banorte", d, A - timedelta(hours=1), "senal") for d in seis]
    senales += [SenalLeida("bbva", "zq9banco.com", A - timedelta(hours=1), "mencion")]
    ruta = tmp_path / "r.md"
    escribir_reporte_cruce(cruzar(senales, {"openphish": lista}, det.cat.plataformas), ruta,
                           detector_version="0.2.0+prueba", filas_leidas=len(senales), horas=None)
    texto = ruta.read_text()
    # 7 en la lista: con «bbva <5» al lado de «banorte 6», 7 − 6 despejaría a bbva.
    marcas = {r[0]: r[1:] for r in _celdas(texto.split("## Por marca", 1)[1])}
    assert marcas["bbva"][:2] == ["<5", "<5"] and "6" not in marcas["banorte"][:2]
    niveles = {r[1]: r[2:] for r in _celdas(texto.split("## Por nivel", 1)[1].split("##", 1)[0]) if r[0] == "openphish"}
    assert niveles["mencion"][:2] == ["<5", "<5"] and "6" not in niveles["senal"][:2]
    assert "subdominio hermano" in texto  # la llave por dominio registrable, como límite declarado


def _guardias_de_privado(tmp_path: Path, monkeypatch) -> tuple[Path, list[Path]]:
    """PRIVADO dentro de tmp_path y rutas que solo parecen estar dentro: con `..` y por un enlace simbólico."""
    privado = tmp_path / "datos" / "privado"
    privado.mkdir(parents=True)
    fuera = tmp_path / "fuera"
    fuera.mkdir()
    (privado / "enlace").symlink_to(fuera, target_is_directory=True)
    monkeypatch.setattr(validacion, "PRIVADO", privado)
    return privado, [tmp_path / "cruce.csv", privado / ".." / "cruce.csv", privado / "enlace" / "cruce.csv"]


def test_cruce_privado_no_se_escapa_con_puntos_ni_enlaces(det, tmp_path, monkeypatch):
    lista = validacion.Lista("openphish", archivos=[A], primera_vista={"zq1banco.com": A})
    cruces = cruzar([SenalLeida("bbva", "zq1banco.com", A, "senal")], {"openphish": lista}, det.cat.plataformas)
    _, rutas = _guardias_de_privado(tmp_path, monkeypatch)
    for ruta in rutas:
        with pytest.raises(ValueError, match="datos/privado"):
            escribir_cruce_privado(cruces, ruta)
    assert not (tmp_path / "datos" / "cruce.csv").exists() and not (tmp_path / "fuera" / "cruce.csv").exists()


def test_cli_no_escribe_la_muestra_fuera_de_privado(det, tmp_path, monkeypatch):
    senales = _escenario(tmp_path / "feeds")
    sesion = SesionFalsa(Fila(s.marca, s.detectado_en.replace(tzinfo=None), s.dominio, s.nivel) for s in senales)
    _, rutas = _guardias_de_privado(tmp_path, monkeypatch)
    for ruta in rutas:
        with pytest.raises(SystemExit):
            main(["--cruce-feeds", "--feeds", str(tmp_path / "feeds"), "--reporte", str(tmp_path / "r.md"),
                  "--muestra", str(ruta)], sesion=sesion, det=det)
    assert not (tmp_path / "fuera" / "cruce.csv").exists()
