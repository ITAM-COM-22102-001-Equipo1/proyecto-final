from pruebas.integracion.conftest import evento, eventos_del_fixture

from ingesta.dominios import dominio_registrado, normalizar_san

POR_DOMINIO = "SELECT count(*) FROM ct.por_dominio WHERE dominio_registrado = %s AND not_before = %s AND tbs_sha256 = %s"


def _filas_por_dominio(sesion, ev):
    dominios = {dominio_registrado(f) for f in filter(None, map(normalizar_san, ev.sans))} - {None}
    return {d: sesion.execute(POR_DOMINIO, (d, ev.not_before, bytes.fromhex(ev.tbs_sha256))).one()[0] for d in dominios}


def _borrar_por_dominio(sesion, ev, dominio):
    sesion.execute("DELETE FROM ct.por_dominio WHERE dominio_registrado = %s AND not_before = %s AND tbs_sha256 = %s",
                   (dominio, ev.not_before, bytes.fromhex(ev.tbs_sha256)))


def test_write_block_es_idempotente(store, sesion_ingestor, log_prueba):
    evs = eventos_del_fixture(log_prueba)[:10]
    store.write_block(evs)
    antes = [_filas_por_dominio(sesion_ingestor, e) for e in evs]
    store.write_block(evs)
    n = sesion_ingestor.execute("SELECT count(*) FROM ct.entradas WHERE log_id = %s AND bucket = %s",
                                (log_prueba, evs[0].idx // 65536)).one()[0]
    assert n == 10
    despues = [_filas_por_dominio(sesion_ingestor, e) for e in evs]
    assert despues == antes
    assert all(c == 1 for filas in despues for c in filas.values())


def test_precert_y_x509_mismo_tbs_comparten_fila(store, sesion_ingestor, log_prueba):
    precert = evento(log_prueba, 10, entry_type="precert")
    final = evento(log_prueba, 11, tbs=precert.tbs_sha256)
    final = final.__class__(**{**final.__dict__, "not_before": precert.not_before})
    store.write_block([precert, final])
    assert _filas_por_dominio(sesion_ingestor, precert) == {"example.com": 1}
    _borrar_por_dominio(sesion_ingestor, precert, "example.com")


def test_bloque_que_cruza_bucket_va_en_dos_lotes(store, sesion_ingestor, log_prueba):
    # 256 filas con ~20 SANs cada una pasan de 50 KiB: si el lote mezclara las dos particiones,
    # Cassandra lo rechazaría con "Batch too large" (D10).
    sans = tuple(f"servicio-{i:02d}.example.com" for i in range(20))
    evs = [evento(log_prueba, idx, sans) for idx in range(65536 - 128, 65536 + 128)]
    conteos = store.write_block(evs)
    assert conteos["entradas"] == 256
    por_bucket = [sesion_ingestor.execute("SELECT count(*) FROM ct.entradas WHERE log_id = %s AND bucket = %s",
                                          (log_prueba, b)).one()[0] for b in (0, 1)]
    assert por_bucket == [128, 128]
    for e in evs:
        _borrar_por_dominio(sesion_ingestor, e, "example.com")


def test_gob_mx_guarda_solo_sans_de_gob_mx(store, sesion_ingestor, log_prueba):
    ev = evento(log_prueba, 20, ("*.prueba-huella.gob.mx", "otro.example.com"))
    conteos = store.write_block([ev])
    filas = list(sesion_ingestor.execute("SELECT fqdn, sans FROM ct.gob_mx WHERE dominio_registrado = %s",
                                         ("prueba-huella.gob.mx",)))
    try:
        assert conteos["gob_mx"] == 1
        assert [(f.fqdn, tuple(f.sans)) for f in filas] == [("*.prueba-huella.gob.mx", ev.sans)]
        assert sesion_ingestor.execute("SELECT count(*) FROM ct.gob_mx WHERE dominio_registrado = %s",
                                       ("example.com",)).one()[0] == 0
    finally:
        sesion_ingestor.execute("DELETE FROM ct.gob_mx WHERE dominio_registrado = %s", ("prueba-huella.gob.mx",))
        _borrar_por_dominio(sesion_ingestor, ev, "example.com")
        _borrar_por_dominio(sesion_ingestor, ev, "prueba-huella.gob.mx")


def test_parse_error_solo_va_a_entradas(store, sesion_ingestor, log_prueba):
    ev = evento(log_prueba, 30, parse_error=True)
    conteos = store.write_block([ev])
    fila = sesion_ingestor.execute("SELECT parse_error, raw_b64, tbs_sha256 FROM ct.entradas WHERE log_id = %s "
                                   "AND bucket = 0 AND idx = 30", (log_prueba,)).one()
    assert (fila.parse_error, fila.raw_b64, fila.tbs_sha256) == (True, "MAMBAQE=", None)
    assert (conteos["entradas"], conteos["por_dominio"], conteos["gob_mx"]) == (1, 0, 0)


def test_san_de_sufijo_publico_no_genera_fila_ni_error(store, log_prueba):
    conteos = store.write_block([evento(log_prueba, 40, ("*.web.app",))])
    assert (conteos["entradas"], conteos["por_dominio"], conteos["sin_dominio_registrado"]) == (1, 0, 1)


def test_checkpoint_roundtrip(store, log_prueba):
    store.save_checkpoint(log_prueba, 512, 1000)
    assert store.get_checkpoint(log_prueba) == (512, 1000)
    assert store.get_checkpoint("no-existe") is None


def test_crear_checkpoint_no_pisa(store, sesion_ingestor, log_prueba):
    assert store.crear_checkpoint(log_prueba, 256, 1000) is True
    assert store.crear_checkpoint(log_prueba, 512, 2000) is False
    assert store.get_checkpoint(log_prueba) == (256, 1000)
    fila = sesion_ingestor.execute("SELECT inicio FROM ct.checkpoints WHERE log_id = %s", (log_prueba,)).one()
    assert fila.inicio == 256


def test_gob_mx_apice_y_comodin(store, sesion_ingestor, log_prueba):
    """El ápice gob.mx va en la partición 'gob.mx' y el fqdn conserva el '*.' (cambio [21])."""
    ev = evento(log_prueba, 50, ("gob.mx", "*.gob.mx"))
    try:
        assert store.write_block([ev])["gob_mx"] == 2
        filas = sesion_ingestor.execute("SELECT fqdn FROM ct.gob_mx WHERE dominio_registrado = 'gob.mx' "
                                        "AND fqdn IN ('gob.mx', '*.gob.mx') AND tbs_sha256 = %s",
                                        (bytes.fromhex(ev.tbs_sha256),))
        assert sorted(f.fqdn for f in filas) == ["*.gob.mx", "gob.mx"]
    finally:
        for fqdn in ("gob.mx", "*.gob.mx"):
            sesion_ingestor.execute("DELETE FROM ct.gob_mx WHERE dominio_registrado = 'gob.mx' AND fqdn = %s "
                                    "AND tbs_sha256 = %s", (fqdn, bytes.fromhex(ev.tbs_sha256)))
