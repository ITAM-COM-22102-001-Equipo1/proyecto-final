"""Latencia de las consultas puntuales con una sesión y un reloj falsos (Plan 3, Tarea 11)."""

from collections import namedtuple
from datetime import datetime, timedelta, timezone

from ingesta.store import BUCKET
from pruebas.carga import latencia_puntual
from pruebas.carga.latencia_puntual import indices_recientes, medir, percentiles

AHORA = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
Checkpoint = namedtuple("Checkpoint", "next_index inicio")
Conteo = namedtuple("Conteo", "bucket ts_max")


def test_percentiles_conocidos():
    p = percentiles([float(i) for i in range(1, 101)])
    assert (p["p50"], p["p95"], p["p99"], p["max"]) == (50.5, 95.05, 99.01, 100.0)


class SesionCronometrada:
    """Cuenta las llamadas por consulta; las 2 primeras de cada una tardan 1 s y las demás 1 ms."""

    def __init__(self):
        self.reloj, self.llamadas = 0.0, {}

    def execute(self, consulta, parametros=()):
        n = self.llamadas[consulta] = self.llamadas.get(consulta, 0) + 1
        self.reloj += 1.0 if n <= 2 else 0.001


def test_medir_hace_n_lecturas_por_consulta_y_descarta_calentamiento(monkeypatch):
    sesion = SesionCronometrada()
    monkeypatch.setattr(latencia_puntual, "perf_counter", lambda: sesion.reloj)
    consultas = {"a": ("consulta-a", [(1,), (2,), (3,)]), "b": ("consulta-b", [(4,)])}
    res = medir(sesion, consultas, n=10, calentamiento=2)
    assert sesion.llamadas == {"consulta-a": 12, "consulta-b": 12}
    for nombre in ("a", "b"):
        assert res[nombre]["n"] == 10
        assert round(res[nombre]["max"], 6) == 1.0  # ms: el calentamiento de 1 s no entra


class SesionDeIndices:
    def __init__(self, conteos):
        self.conteos = conteos

    def execute(self, consulta, parametros=()):
        if "checkpoints" in consulta:
            return [Checkpoint(next_index=10 * BUCKET + 500, inicio=3 * BUCKET)]
        if "conteos_bucket" in consulta:
            return self.conteos
        raise AssertionError(consulta)


def test_indices_recientes_empieza_en_el_bucket_mas_viejo_de_la_ventana():
    viejo, reciente = AHORA - timedelta(hours=30), AHORA - timedelta(hours=5)
    sesion = SesionDeIndices([Conteo(6, viejo), Conteo(7, reciente), Conteo(8, reciente)])
    assert indices_recientes(sesion, "log-a", horas=20, ahora=AHORA) == (7 * BUCKET, 10 * BUCKET + 500)


def test_indices_recientes_sin_buckets_completos_usa_el_bucket_en_curso():
    sesion = SesionDeIndices([])
    assert indices_recientes(sesion, "log-a", horas=20, ahora=AHORA) == (10 * BUCKET, 10 * BUCKET + 500)


class SesionConFilas:
    """El parámetro (1,) trae 2 filas; los demás, ninguna."""

    def execute(self, consulta, parametros=()):
        return [("fila",), ("fila",)] if parametros == (1,) else []


def test_medir_cuenta_lecturas_con_filas():
    # Leer una partición vacía es más barato: el reporte tiene que decir cuántas lecturas trajeron algo.
    res = medir(SesionConFilas(), {"a": ("consulta-a", [(1,), (2,), (3,), (4,)])}, n=8, calentamiento=0)
    assert res["a"]["n"] == 8 and res["a"]["con_filas"] == 2 and res["a"]["filas"] == 4
