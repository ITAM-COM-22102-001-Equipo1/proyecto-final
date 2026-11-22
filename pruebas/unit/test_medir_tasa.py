from datetime import datetime, timezone

import pytest

from pruebas.carga.medir_tasa import _markdown, cobertura, medir, resumen, ventanas


def lectura(log_id, segundo, tree_size, sth_s):
    return {"log_id": log_id, "leido_en": f"t{segundo}", "tree_size": tree_size, "sth_ms": sth_s * 1000}


def test_sth_repetido_no_cuenta_como_cero():
    # El STH cambia cada ~123 s pero se lee cada 30 s: las lecturas repetidas no son "0 eventos".
    lecturas = [lectura("e", 0, 1000, 0), lectura("e", 30, 1000, 0), lectura("e", 60, 1000, 0),
                lectura("e", 90, 1000, 0), lectura("e", 130, 1246, 123), lectura("e", 160, 1246, 123),
                lectura("e", 250, 1492, 246)]
    v = ventanas(lecturas, minimo_s=120)
    assert [round(x["eventos_por_segundo"], 2) for x in v] == [2.0, 2.0]
    assert all(x["eventos_por_segundo"] > 0 for x in v)


def test_ventanas_de_al_menos_120_s():
    # Cabezas nuevas cada 60 s: cada ventana junta dos para llegar a 120 s.
    lecturas = [lectura("p", s, 1000 + 250 * s, s) for s in range(0, 361, 60)]
    v = ventanas(lecturas, minimo_s=120)
    assert all(x["segundos"] >= 120 for x in v)
    assert len(v) == 3
    assert all(x["eventos_por_segundo"] == pytest.approx(250) for x in v)


def test_ventanas_separa_por_log():
    lecturas = [lectura("a", 0, 0, 0), lectura("b", 0, 0, 0), lectura("a", 120, 240, 120), lectura("b", 120, 600, 120)]
    por_log = {x["log_id"]: x["eventos_por_segundo"] for x in ventanas(lecturas, minimo_s=120)}
    assert por_log == {"a": 2.0, "b": 5.0}


def test_resumen_media_mediana_p95_minimo():
    v = [{"log_id": "e", "eventos_por_segundo": r} for r in (1.0, 2.0, 3.0, 4.0, 5.0)]
    r = resumen(v)["e"]
    assert (r["media"], r["mediana"], r["minimo"], r["ventanas"]) == (3.0, 3.0, 1.0, 5)
    assert 4.0 < r["p95"] <= 5.0


class LogFalso:
    def __init__(self, log_id, cabezas):
        self.log_id = log_id
        self.cabezas = iter(cabezas)

    def cabeza(self):
        return next(self.cabezas)


def test_medir_registra_lecturas_crudas_sin_red():
    log = LogFalso("e", [(10, 1_000), (10, 1_000), (20, 2_000)])
    esperas = []
    filas = medir({"e": log}, lecturas=3, intervalo_s=30, dormir=esperas.append)
    assert [(f["tree_size"], f["sth_ms"]) for f in filas] == [(10, 1_000), (10, 1_000), (20, 2_000)]
    assert esperas == [30, 30]


def leida(log_id, hora):
    return {"log_id": log_id, "leido_en": f"2026-11-17T{hora}:00+00:00", "tree_size": 1, "sth_ms": 1}


def test_cobertura_cuenta_lecturas_exitosas_y_el_periodo_con_datos():
    # 17-nov: la red se cayó a los 19 minutos y el resumen seguía diciendo "60 min".
    lecturas = [leida("e", "20:57"), leida("e", "21:16"), leida("p", "20:57")]
    c = cobertura(lecturas, esperadas=121, log_ids=["e", "p", "m"])
    assert c["e"] == {"exitosas": 2, "esperadas": 121, "desde": "20:57", "hasta": "21:16"}
    assert c["p"]["exitosas"] == 1
    assert c["m"] == {"exitosas": 0, "esperadas": 121, "desde": None, "hasta": None}


RES = {"e": {"media": 200.0, "mediana": 200.0, "p95": 250.0, "minimo": 150.0, "ventanas": 7}}
INICIO = datetime(2026, 11, 17, 20, 57, tzinfo=timezone.utc)
FIN = datetime(2026, 11, 17, 22, 2, tzinfo=timezone.utc)


def test_markdown_marca_corrida_incompleta():
    cob = {"e": {"exitosas": 31, "esperadas": 121, "desde": "20:57", "hasta": "21:16"}}
    texto = _markdown(RES, cob, INICIO, FIN, 60)
    assert "31 de 121" in texto
    assert "20:57 a 21:16" in texto
    assert "Corrida incompleta" in texto


def test_markdown_sin_aviso_con_al_menos_90_por_ciento():
    cob = {"e": {"exitosas": 109, "esperadas": 121, "desde": "20:57", "hasta": "21:57"}}
    assert "Corrida incompleta" not in _markdown(RES, cob, INICIO, FIN, 60)
