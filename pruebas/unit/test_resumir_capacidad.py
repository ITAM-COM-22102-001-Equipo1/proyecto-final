from pruebas.carga.resumir_capacidad import evaluar, saltos_y_drenado

GIB = 2**30


def host(lags_elephant, lags_parcelyard=None):
    """Filas de <base>-host.csv con todo sano salvo el lag, que viene de cada prueba."""
    lags_parcelyard = lags_parcelyard or [200] * len(lags_elephant)
    return [
        {"minuto": str(m), "ts": f"2026-11-21T21:{m:02d}:00Z", "us": "10", "sy": "5", "id": "85", "wa": "0",
         "st": "0", "mem_available_mb": "9000", "swap_usado_mb": "0",
         "lag_elephant2027h1": "" if e is None else str(e), "lag_parcelyard2027h1": str(p)}
        for m, (e, p) in enumerate(zip(lags_elephant, lags_parcelyard), start=1)
    ]


CONTENEDORES = [
    {"minuto": "1", "ts": "t", "contenedor": "huella-cassandra-1-1", "cpu_pct": "5", "mem_uso": "x", "mem_pct": "5",
     "anon_bytes": str(int(1.4 * GIB)), "oom": "0", "oom_kill": "0", "reinicios": "0", "iniciado": "t"},
]


def criterio_lag(criterios, log_id):
    return next(c for c in criterios if c[0].startswith(f"lag de {log_id}"))


def test_lag_en_serrucho_pasa_aunque_la_muestra_final_caiga_en_un_salto():
    # Elephant publica cada ~2 min un salto de ~26,000 entradas que el consumidor drena en segundos.
    # Como en la corrida real: el minuto 10 cae en un valle (0) y el último minuto justo después de un salto.
    serrucho = [26_000 if i % 2 == 0 else 0 for i in range(59)] + [9_236]
    assert serrucho[9] == 0
    _, ok, detalle = criterio_lag(evaluar(CONTENEDORES, host(serrucho), []), "elephant2027h1")
    assert ok
    assert "no pasaba" in detalle  # el criterio original (final <= minuto 10 + 1,000) queda a la vista


def test_lag_que_crece_sin_volver_a_bajar_no_pasa():
    # Un consumidor que se atrasa: el lag nunca regresa a cerca de 0.
    creciente = [m * 500 for m in range(60)]
    _, ok, _ = criterio_lag(evaluar(CONTENEDORES, host(creciente), []), "elephant2027h1")
    assert not ok


def test_lag_de_parcelyard_estable_pasa():
    _, ok, _ = criterio_lag(evaluar(CONTENEDORES, host([0] * 60, [150, 30, 1800] * 20), []), "parcelyard2027h1")
    assert ok


def test_lag_con_serie_corta_no_pasa():
    # Con menos de 20 minutos las dos ventanas de 10 se enciman y no hay comparación.
    _, ok, detalle = criterio_lag(evaluar(CONTENEDORES, host([0] * 15), []), "elephant2027h1")
    assert not ok
    assert "serie corta" in detalle


def test_lag_sin_datos_no_pasa():
    _, ok, _ = criterio_lag(evaluar(CONTENEDORES, host([None] * 60), []), "elephant2027h1")
    assert not ok


def bloque(segundo, tree_size, next_index, log_id="elephant2027h1"):
    return {"ts": f"2026-11-21T21:{segundo // 60:02d}:{segundo % 60:02d}+00:00", "log_id": log_id,
            "next_index": str(next_index), "tree_size": str(tree_size), "lag": str(tree_size - next_index)}


def test_saltos_y_drenado_cuenta_saltos_drenados_y_segundos():
    bloques = [
        bloque(0, 1_000, 1_000),                                            # al día
        bloque(10, 27_000, 1_256), bloque(20, 27_000, 14_000), bloque(36, 27_000, 27_000),  # salto 1: 26 s
        bloque(130, 53_000, 27_256), bloque(170, 53_000, 52_900),           # salto 2: 40 s (lag 100 < 256)
        bloque(250, 80_000, 53_256), bloque(255, 80_000, 60_000),           # salto 3: no termina
    ]
    r = saltos_y_drenado(bloques)["elephant2027h1"]
    assert r["saltos"] == 3
    assert r["drenados"] == 2
    assert r["drenado_mediana_s"] == 33.0
    assert r["drenado_max_s"] == 40.0
    assert r["entre_saltos_mediana_s"] == 120.0
    assert r["entradas_por_salto_mediana"] == 26_000


def test_saltos_y_drenado_separa_por_log():
    bloques = [bloque(0, 100, 100), bloque(5, 400, 300),
               bloque(0, 5_000, 5_000, "parcelyard2027h1"), bloque(1, 5_100, 5_100, "parcelyard2027h1")]
    r = saltos_y_drenado(bloques)
    assert r["elephant2027h1"]["saltos"] == 1 and r["elephant2027h1"]["drenados"] == 1
    assert r["parcelyard2027h1"]["saltos"] == 1 and r["parcelyard2027h1"]["drenados"] == 1
