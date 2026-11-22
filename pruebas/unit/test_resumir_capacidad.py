import math
from datetime import datetime, timedelta, timezone

from pruebas.carga.resumir_capacidad import _criterio_lag, criterios_drenado, evaluar, saltos_y_drenado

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


INICIO = datetime(2026, 11, 21, 21, 0, tzinfo=timezone.utc)


def bloque(segundo, tree_size, next_index, log_id="elephant2027h1"):
    return {"ts": (INICIO + timedelta(seconds=segundo)).isoformat(), "log_id": log_id,
            "next_index": str(next_index), "tree_size": str(tree_size), "lag": str(tree_size - next_index)}


def test_saltos_y_drenado_cuenta_saltos_segundos_y_fraccion_drenando():
    bloques = [
        bloque(0, 1_000, 1_000),                                            # al día
        bloque(10, 27_000, 1_256), bloque(20, 27_000, 14_000), bloque(36, 27_000, 27_000),  # salto 1: 26 s
        bloque(130, 53_000, 27_256), bloque(170, 53_000, 52_900),           # salto 2: 40 s (lag 100 < 256)
        bloque(250, 80_000, 53_256), bloque(255, 80_000, 60_000),           # salto 3: en curso al terminar
    ]
    r = saltos_y_drenado(bloques)["elephant2027h1"]
    assert r["saltos"] == 3
    assert r["en_curso"] is True                    # el último salto no cuenta como "no drenado"
    assert r["drenado_mediana_s"] == 33.0
    assert r["drenado_max_s"] == 40.0
    assert r["entre_saltos_mediana_s"] == 120.0
    assert r["entradas_por_salto_mediana"] == 26_000
    assert r["fraccion_drenando"] == round((26 + 40 + 5) / 255, 3)   # el salto en curso suma sus 5 s


def simular_consumidor(tasa, segundos=3600, cada=120, por_checkpoint=26_000):
    """Lógica de refresco del Worker (ingesta/consumidor.py): solo vuelve a leer tree_size cuando ya alcanzó el
    tamaño anterior, en bloques de 256. El log publica `por_checkpoint` entradas cada `cada` segundos (como
    elephant). Devuelve las líneas "bloque" y el atraso real contra el log al terminar."""
    publicado = lambda s_: por_checkpoint * (math.floor(s_ / cada) + 1)
    bloques, ahora, leido = [], 0.0, 0
    visto = publicado(0)
    while ahora < segundos:
        if leido >= visto:
            if publicado(ahora) == visto:
                ahora = (math.floor(ahora / cada) + 1) * cada      # espera el siguiente checkpoint
                continue
            visto = publicado(ahora)
        n = min(256, visto - leido)
        ahora += n / tasa
        leido += n
        bloques.append({**bloque(ahora, visto, leido), "_s": ahora})
    return bloques, publicado(segundos) - leido


def lag_por_minuto(bloques):
    """Lo que vería ultimo_lag de muestrear_capacidad.sh: la última línea de los 5 minutos previos a cada muestra."""
    serie = []
    for m in range(1, 61):
        corte = m * 60 - 8
        previas = [b for b in bloques if corte - 300 <= b["_s"] <= corte]
        serie.append((m, int(previas[-1]["lag"]) if previas else None))
    return serie


def test_consumidor_sano_pasa_y_drena_una_fraccion_chica_del_tiempo():
    bloques, atraso = simular_consumidor(tasa=1_000)
    _, ok, _ = _criterio_lag("elephant2027h1", lag_por_minuto(bloques))
    assert ok
    assert saltos_y_drenado(bloques)["elephant2027h1"]["fraccion_drenando"] < 0.3   # la corrida real dio 0.219
    assert atraso <= 26_000


def test_consumidor_lento_aprueba_el_lag_minimo_pero_la_fraccion_drenando_lo_delata():
    # A 200 entradas/s contra 217/s del log, el lag de las líneas "bloque" vuelve a bajar en cada ciclo (se mide
    # contra un tree_size viejo) y el criterio del mínimo aprueba aunque el atraso real crece sin parar.
    bloques, atraso = simular_consumidor(tasa=200)
    _, ok, _ = _criterio_lag("elephant2027h1", lag_por_minuto(bloques))
    assert ok                                                          # el límite conocido del criterio
    assert atraso > 50_000
    por_log = saltos_y_drenado(bloques)
    assert por_log["elephant2027h1"]["fraccion_drenando"] > 0.95
    assert not criterios_drenado(por_log)[0][1]                        # y el criterio de la fracción lo reprueba


def test_consumidor_colgado_a_media_rafaga_cuenta_hasta_el_final_de_la_ventana():
    # Deja de escribir líneas a los 1,000 s con lag alto: el tiempo colgado cuenta como ocupado y se ve el silencio.
    bloques = [b for b in simular_consumidor(tasa=1_000)[0] if b["_s"] <= 1_000]
    bloques.append(bloque(1_001, int(bloques[-1]["tree_size"]) + 26_000, int(bloques[-1]["next_index"])))
    r = saltos_y_drenado(bloques, desde=INICIO, hasta=INICIO + timedelta(seconds=3_600))["elephant2027h1"]
    assert r["en_curso"] is True
    assert r["silencio_final_s"] == 2_599.0
    assert r["fraccion_drenando"] > 0.7


def test_criterio_lag_cuenta_las_muestras_vacias():
    serie = [(m, 0) for m in range(1, 51)] + [(m, None) for m in range(51, 61)]
    serie[50] = (51, 0)
    _, ok, detalle = _criterio_lag("elephant2027h1", serie)
    assert ok
    assert "muestras vacías: 0 de 10 al inicio, 9 de 10 al final" in detalle


def test_saltos_y_drenado_separa_por_log_y_lista_los_logs_sin_lineas():
    bloques = [bloque(0, 100, 100), bloque(5, 400, 300),
               bloque(0, 5_000, 5_000, "parcelyard2027h1"), bloque(1, 5_100, 5_100, "parcelyard2027h1")]
    r = saltos_y_drenado(bloques)
    assert r["elephant2027h1"]["saltos"] == 1 and r["elephant2027h1"]["en_curso"] is False
    assert r["parcelyard2027h1"]["saltos"] == 1
    solo_uno = saltos_y_drenado([b for b in bloques if b["log_id"] == "parcelyard2027h1"])
    assert solo_uno["elephant2027h1"]["filas"] == 0    # un consumidor sin líneas "bloque" no desaparece de la tabla


def drenado(fraccion, filas=100):
    return {"filas": filas, "fraccion_drenando": fraccion, "saltos": 3, "en_curso": False}


def test_criterio_drenado_pasa_con_menos_de_la_mitad_del_tiempo():
    criterios = criterios_drenado({"elephant2027h1": drenado(0.215), "parcelyard2027h1": drenado(0.198)})
    assert [ok for _, ok, _ in criterios] == [True, True]


def test_criterio_drenado_no_pasa_si_el_consumidor_casi_no_descansa():
    _, ok, detalle = criterios_drenado({"elephant2027h1": drenado(0.96), "parcelyard2027h1": drenado(0.2)})[0]
    assert not ok
    assert "0.96" in detalle


def test_criterio_drenado_no_pasa_sin_lineas_ni_sin_bloques():
    # Sin líneas "bloque" la fracción sale 0 (nunca drenó porque no hizo nada): eso no es pasar.
    assert not criterios_drenado({"elephant2027h1": drenado(0.0, filas=0), "parcelyard2027h1": drenado(0.2)})[0][1]
    # Sin <base>-bloques.csv (corridas anteriores al 21-nov) no hay con qué evaluar.
    assert [ok for _, ok, _ in criterios_drenado(None)] == [False, False]


def test_consumidor_que_muere_en_reposo_no_pasa_aunque_su_fraccion_sea_baja():
    # Sano hasta el segundo 2,786 y después ninguna línea: el silencio no es descanso.
    bloques = [b for b in simular_consumidor(tasa=1_000)[0] if b["_s"] <= 2_786]
    por_log = saltos_y_drenado(bloques, desde=INICIO, hasta=INICIO + timedelta(seconds=3_600))
    assert por_log["elephant2027h1"]["fraccion_drenando"] < 0.5
    _, ok, detalle = criterios_drenado(por_log)[0]
    assert not ok
    assert "sin líneas en los últimos" in detalle


def test_consumidor_con_lineas_solo_al_final_no_pasa():
    # Contenedor recreado a mitad de la corrida: docker logs solo tiene sus últimos 25 min.
    bloques = [b for b in simular_consumidor(tasa=200)[0] if b["_s"] >= 2_100]
    por_log = saltos_y_drenado(bloques, desde=INICIO, hasta=INICIO + timedelta(seconds=3_600))
    _, ok, detalle = criterios_drenado(por_log)[0]
    assert not ok
    assert "sin líneas en los primeros" in detalle


def test_consumidor_sano_con_la_ventana_completa_pasa():
    bloques = simular_consumidor(tasa=1_000)[0]
    por_log = saltos_y_drenado(bloques, desde=INICIO, hasta=INICIO + timedelta(seconds=3_600))
    assert criterios_drenado(por_log)[0][1]


def test_consumidor_mudo_a_media_ventana_no_pasa_aunque_se_ponga_al_dia():
    # Colgado del segundo 300 al 2,700 sin reinicio y después alcanza al log: los extremos se ven sanos.
    bloques = [b for b in simular_consumidor(tasa=1_000)[0] if not 300 < b["_s"] < 2_700]
    por_log = saltos_y_drenado(bloques, desde=INICIO, hasta=INICIO + timedelta(seconds=3_600))
    assert por_log["elephant2027h1"]["hueco_max_s"] > 2_000
    _, ok, detalle = criterios_drenado(por_log)[0]
    assert not ok
    assert "a media ventana" in detalle and "o el log no publicó" in detalle
