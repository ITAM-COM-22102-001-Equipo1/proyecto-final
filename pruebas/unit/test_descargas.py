"""Descargas con manifiesto de hashes (Plan 3, Tarea 2). Servidor falso con httpx.MockTransport: sin red."""

import base64
import hashlib
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from deteccion.feeds import USER_AGENT
from procesamiento import descargas
from procesamiento.descargas import (FUENTES, HOSTS_OFICIALES, ArchivoCambiado, Descarga, DescargaInvalida,
                                     DescargaRechazada, descargar, registrar, ultima, verificar)

AHORA = datetime(2026, 12, 10, 15, 30, tzinfo=timezone.utc)
CONTRATOS_73 = ",".join(f"c{i}" for i in range(73)).encode("cp1252") + b"\r\n" + b"1," * 72 + b"1\r\n"
LISTA_69B = "Información actualizada al corte\r\nListado completo\r\nNo,RFC\r\n".encode("cp1252")


@pytest.fixture
def destino(tmp_path, monkeypatch):
    """datos/privado/descargas dentro de tmp_path."""
    monkeypatch.setattr(descargas, "PRIVADO", tmp_path / "privado")
    return tmp_path / "privado" / "descargas"


def servidor(responder, peticiones):
    def manejar(peticion):
        peticiones.append(peticion)
        return responder(peticion)

    return httpx.Client(transport=httpx.MockTransport(manejar))


def responde(cuerpo, estado=200, **cabeceras):
    return lambda peticion: httpx.Response(estado, content=cuerpo, headers=cabeceras)


def md5_b64(cuerpo: bytes) -> str:
    return base64.b64encode(hashlib.md5(cuerpo).digest()).decode()


def archivos(carpeta):
    return [p for p in carpeta.rglob("*") if p.is_file()] if carpeta.exists() else []


def test_descarga_manda_user_agent_honesto(destino):
    peticiones = []
    d = descargar(FUENTES["contratos_2026"], destino, servidor(responde(CONTRATOS_73), peticiones), AHORA)
    assert [p.headers["User-Agent"] for p in peticiones] == [USER_AGENT] and "ITAM" in USER_AGENT
    assert not {"cookie", "from", "authorization"} & set(peticiones[0].headers)
    ruta = destino / "contratos_2026" / "2026-12-10-Contratos_ComprasMX_2026.csv"
    assert ruta.read_bytes() == CONTRATOS_73 and d.archivo == ruta.name


def test_69b_con_md5_distinto_falla(destino):
    with pytest.raises(DescargaInvalida):
        descargar(FUENTES["69b"], destino, servidor(responde(LISTA_69B, **{"Content-MD5": md5_b64(b"otro")}), []),
                  AHORA)
    assert archivos(destino) == []
    with pytest.raises(DescargaInvalida):  # sin cabecera tampoco pasa
        descargar(FUENTES["69b"], destino, servidor(responde(LISTA_69B), []), AHORA)
    d = descargar(FUENTES["69b"], destino, servidor(responde(LISTA_69B, **{"Content-MD5": md5_b64(LISTA_69B)}), []),
                  AHORA)
    assert d.bytes == len(LISTA_69B)


def test_contratos_con_72_columnas_falla(destino):
    cuerpo = ",".join(f"c{i}" for i in range(72)).encode("cp1252") + b"\r\n"
    with pytest.raises(DescargaInvalida, match="72"):
        descargar(FUENTES["contratos_2023"], destino, servidor(responde(cuerpo), []), AHORA)
    assert archivos(destino) == []


def test_censo_con_hash_distinto_falla(destino):
    assert FUENTES["censo2020"].sha256_fijo == "387965e04fa3aa0494fdd35a6e6fd16f2da02f35a87289955f2f9df8a6c5f39d"
    with pytest.raises(DescargaInvalida, match="sha256"):
        descargar(FUENTES["censo2020"], destino, servidor(responde(b"PK un xlsx falso"), []), AHORA)
    assert archivos(destino) == []


def test_descarga_queda_en_el_manifiesto(destino, tmp_path):
    manifiesto = tmp_path / "descargas.json"
    for dias in (0, 1):
        cliente = servidor(responde(LISTA_69B, **{"Content-MD5": md5_b64(LISTA_69B)}), [])
        registrar(manifiesto, descargar(FUENTES["69b"], destino, cliente, AHORA + timedelta(days=dias)))
    entradas = json.loads(manifiesto.read_text())
    assert len(entradas) == 2
    assert entradas[0] == {"nombre": "69b", "url": FUENTES["69b"].url, "archivo": "2026-12-10-Listado_completo_69-B.csv",
                           "bytes": len(LISTA_69B), "sha256": hashlib.sha256(LISTA_69B).hexdigest(),
                           "fecha": "2026-12-10T15:30:00+00:00"}
    assert entradas[1]["fecha"] == "2026-12-11T15:30:00+00:00"


def test_verificar_rechaza_archivo_distinto_al_manifiesto(destino, tmp_path):
    manifiesto = tmp_path / "descargas.json"
    d = descargar(FUENTES["contratos_2024"], destino, servidor(responde(CONTRATOS_73), []), AHORA)
    registrar(manifiesto, d)
    ruta = destino / "contratos_2024" / d.archivo
    verificar(ruta, "contratos_2024", manifiesto)
    ruta.write_bytes(CONTRATOS_73 + b"1," * 72 + b"2\r\n")  # el servidor cambió el archivo
    with pytest.raises(ArchivoCambiado):
        verificar(ruta, "contratos_2024", manifiesto)
    with pytest.raises(ArchivoCambiado):  # un archivo que nunca entró al manifiesto
        verificar(ruta.with_name("2026-12-09-Contratos_CompraNet_2024.csv"), "contratos_2024", manifiesto)


def test_ultima_da_la_mas_reciente(tmp_path):
    manifiesto = tmp_path / "descargas.json"
    base = Descarga("contratos_2025", FUENTES["contratos_2025"].url, "a.csv", 10, "0" * 64,
                    "2026-12-10T15:30:00+00:00")
    for d in (base, replace(base, archivo="c.csv", fecha="2026-12-16T09:00:00+00:00"),
              replace(base, archivo="b.csv", fecha="2026-12-12T09:00:00+00:00"),
              replace(base, nombre="69b", fecha="2026-12-20T09:00:00+00:00")):
        registrar(manifiesto, d)
    assert ultima("contratos_2025", manifiesto).archivo == "c.csv"
    with pytest.raises(KeyError):
        ultima("contratos_2023", manifiesto)


def test_fuentes_solo_hosts_oficiales(destino):
    assert set(FUENTES) == {"69b", "contratos_2023", "contratos_2024", "contratos_2025", "contratos_2026",
                            "censo2020", "directorio_gobmx"}
    hosts = {httpx.URL(f.url).host for f in FUENTES.values()}
    assert HOSTS_OFICIALES == hosts | {"www.gob.mx"}
    assert all(f.url.startswith("https://") for f in FUENTES.values())
    assert all(f.nombre == nombre for nombre, f in FUENTES.items())
    peticiones = []
    ajena = replace(FUENTES["censo2020"], url="https://ejemplo.invalid/cpv2020.xlsx")
    with pytest.raises(DescargaInvalida):
        descargar(ajena, destino, servidor(responde(b"x"), peticiones), AHORA)
    assert peticiones == []


def test_redireccion_fuera_de_la_lista_falla(destino):
    peticiones = []
    fuera = servidor(responde(b"", 302, Location="https://ejemplo.invalid/Contratos.csv"), peticiones)
    with pytest.raises(DescargaInvalida):
        descargar(FUENTES["contratos_2025"], destino, fuera, AHORA)
    assert len(peticiones) == 1 and archivos(destino) == []

    def dentro(peticion):  # una redirección dentro del mismo host oficial sí se sigue
        if peticion.url.path.endswith("viejo.csv"):
            return httpx.Response(200, content=CONTRATOS_73)
        return httpx.Response(301, headers={"Location": "/norah/viejo.csv"})

    peticiones = []
    d = descargar(FUENTES["contratos_2025"], destino, servidor(dentro, peticiones), AHORA)
    assert len(peticiones) == 2 and d.bytes == len(CONTRATOS_73)


@pytest.mark.parametrize("estado", [403, 429])
def test_403_no_reintenta_con_otro_agente(destino, estado):
    peticiones = []
    with pytest.raises(DescargaRechazada):
        descargar(FUENTES["contratos_2023"], destino, servidor(responde(b"", estado), peticiones), AHORA)
    assert [p.headers["User-Agent"] for p in peticiones] == [USER_AGENT]
    assert archivos(destino) == []


def test_descarga_fuera_de_privado_se_rechaza(destino, tmp_path):
    peticiones = []
    with pytest.raises(ValueError):
        descargar(FUENTES["contratos_2023"], tmp_path / "fuera", servidor(responde(CONTRATOS_73), peticiones), AHORA)
    assert peticiones == []
