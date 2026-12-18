"""Descarga de listas públicas de phishing a datos/privado/feeds/ (Tarea 5, validación por cruce local)."""

from datetime import datetime, timezone

import httpx
import pytest

from deteccion.feeds import FUENTES, USER_AGENT, main

AHORA = datetime(2026, 12, 8, 5, 7, tzinfo=timezone.utc)
CUERPOS = {"openphish": b"https://ejemplo-de-prueba.invalid/a\n", "sans-isc": b"\x1f\x8b-gzip-de-prueba"}


def cliente(estado_por_fuente=None, vistas=None):
    """Un cliente httpx que responde cada URL de FUENTES con su cuerpo de prueba (o con el estado pedido)."""
    estado_por_fuente = estado_por_fuente or {}
    por_url = {url: nombre for nombre, (url, _) in FUENTES.items()}

    def responder(peticion):
        nombre = por_url[str(peticion.url)]
        if vistas is not None:
            vistas.append(peticion.headers["User-Agent"])
        estado = estado_por_fuente.get(nombre, 200)
        return httpx.Response(estado, content=CUERPOS[nombre] if estado == 200 else b"")

    return httpx.Client(transport=httpx.MockTransport(responder))


def test_guarda_cada_lista_con_su_fecha_y_user_agent_honesto(tmp_path):
    vistas = []
    assert main(["--destino", str(tmp_path)], cliente=cliente(vistas=vistas), ahora=AHORA, privado=tmp_path) == 0
    assert (tmp_path / "openphish" / "2026-12-08-0507Z.txt").read_bytes() == CUERPOS["openphish"]
    assert (tmp_path / "sans-isc" / "2026-12-08-0507Z.json.gz").read_bytes() == CUERPOS["sans-isc"]
    assert vistas == [USER_AGENT] * len(FUENTES) and "ITAM" in USER_AGENT


def test_una_falla_no_deja_archivo_ni_detiene_las_demas(tmp_path):
    codigo = main(["--destino", str(tmp_path)], cliente=cliente({"openphish": 503}), ahora=AHORA, privado=tmp_path)
    assert codigo == 1
    assert not (tmp_path / "openphish").exists() or not any((tmp_path / "openphish").iterdir())
    assert (tmp_path / "sans-isc" / "2026-12-08-0507Z.json.gz").exists()


def test_respuesta_vacia_no_se_guarda(tmp_path):
    vacio = httpx.Client(transport=httpx.MockTransport(lambda p: httpx.Response(200, content=b"")))
    assert main(["--destino", str(tmp_path)], cliente=vacio, ahora=AHORA, privado=tmp_path) == 1
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_destino_fuera_de_privado_se_rechaza(tmp_path):
    with pytest.raises(SystemExit):
        main(["--destino", str(tmp_path / "fuera")], cliente=cliente(), ahora=AHORA, privado=tmp_path / "privado")
