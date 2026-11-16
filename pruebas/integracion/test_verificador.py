from pruebas.integracion.conftest import insertar_idx

from ingesta.store import BUCKET
from ingesta.verificador import huecos, procesar_bucket, procesar_pendientes

FIN_0 = BUCKET  # primer índice del bucket 1
COLUMNAS = ("esperados", "presentes", "faltantes", "x509", "precert", "parse_errors", "ts_min", "ts_max")


def _fila(sesion, log_id, bucket):
    return sesion.execute("SELECT * FROM ct.conteos_bucket WHERE log_id = %s AND bucket = %s", (log_id, bucket)).one()


def test_detecta_hueco(sesion_ingestor, log_prueba):
    insertar_idx(sesion_ingestor, log_prueba, [0, 1, 2, 3, 4, 6, 7, 8, 9])
    assert huecos(sesion_ingestor, log_prueba, 0, 10) == [5]


def test_rango_que_cruza_buckets(sesion_ingestor, log_prueba):
    insertar_idx(sesion_ingestor, log_prueba, list(range(65530, 65540)))
    assert huecos(sesion_ingestor, log_prueba, 65530, 65540) == []


def test_bucket_completo_produce_una_fila(sesion_ingestor, log_prueba):
    insertar_idx(sesion_ingestor, log_prueba, range(FIN_0 - 10, FIN_0 - 3))
    insertar_idx(sesion_ingestor, log_prueba, range(FIN_0 - 3, FIN_0), entry_type="precert")
    conteo = procesar_bucket(sesion_ingestor, log_prueba, 0, inicio=FIN_0 - 10)
    fila = _fila(sesion_ingestor, log_prueba, 0)
    assert (fila.esperados, fila.presentes, fila.faltantes, fila.x509, fila.precert) == (10, 10, 0, 7, 3)
    assert fila.por_emisor_tipo == {"Let's Encrypt|x509": 7, "Let's Encrypt|precert": 3}
    assert conteo["faltantes"] == 0


def test_faltantes_se_cuentan(sesion_ingestor, log_prueba):
    insertar_idx(sesion_ingestor, log_prueba, [i for i in range(FIN_0 - 10, FIN_0) if i != FIN_0 - 5])
    procesar_bucket(sesion_ingestor, log_prueba, 0, inicio=FIN_0 - 10)
    fila = _fila(sesion_ingestor, log_prueba, 0)
    assert (fila.esperados, fila.presentes, fila.faltantes) == (10, 9, 1)


def test_reprocesar_bucket_da_la_misma_fila(sesion_ingestor, log_prueba):
    insertar_idx(sesion_ingestor, log_prueba, range(FIN_0 - 10, FIN_0))
    procesar_bucket(sesion_ingestor, log_prueba, 0, inicio=FIN_0 - 10)
    primera = _fila(sesion_ingestor, log_prueba, 0)
    procesar_bucket(sesion_ingestor, log_prueba, 0, inicio=FIN_0 - 10)
    segunda = _fila(sesion_ingestor, log_prueba, 0)
    assert [getattr(primera, c) for c in COLUMNAS] == [getattr(segunda, c) for c in COLUMNAS]
    filas = sesion_ingestor.execute("SELECT count(*) FROM ct.conteos_bucket WHERE log_id = %s", (log_prueba,)).one()[0]
    assert filas == 1


def test_bucket_incompleto_no_se_procesa(store, sesion_ingestor, log_prueba):
    insertar_idx(sesion_ingestor, log_prueba, range(FIN_0 - 10, FIN_0 - 4))
    store.crear_checkpoint(log_prueba, FIN_0 - 10, FIN_0)
    store.save_checkpoint(log_prueba, FIN_0 - 4, FIN_0)  # el checkpoint todavía no cubre el bucket 0
    assert procesar_pendientes(sesion_ingestor, log_prueba) == []
    assert _fila(sesion_ingestor, log_prueba, 0) is None
    insertar_idx(sesion_ingestor, log_prueba, range(FIN_0 - 4, FIN_0))
    store.save_checkpoint(log_prueba, FIN_0, FIN_0 + 100)
    assert procesar_pendientes(sesion_ingestor, log_prueba) == [0]
    assert procesar_pendientes(sesion_ingestor, log_prueba) == []  # cada bucket se procesa una sola vez
    assert _fila(sesion_ingestor, log_prueba, 0).faltantes == 0


def test_bucket_sin_filas_no_se_registra_como_perdido(store, sesion_ingestor, log_prueba, capsys):
    """Un bucket que ya caducó (o se perdió completo) no deja evidencia engañosa: solo un aviso."""
    store.crear_checkpoint(log_prueba, FIN_0 - 10, FIN_0)
    store.save_checkpoint(log_prueba, FIN_0, FIN_0)
    assert procesar_pendientes(sesion_ingestor, log_prueba) == []
    assert _fila(sesion_ingestor, log_prueba, 0) is None
    assert '"evento": "bucket_sin_filas"' in capsys.readouterr().out
