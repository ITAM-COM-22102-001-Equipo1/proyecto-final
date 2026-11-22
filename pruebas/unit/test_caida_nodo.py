import copy
from datetime import datetime, timezone

from ingesta.store import BUCKET
from pruebas.recuperacion.caida_nodo import (
    LOGS,
    buckets_de,
    criterios,
    gossip_y_hints,
    lag,
    leer_eventos,
    mayor_silencio,
    parsear_du,
    reporte,
    resultado_preview,
    resumir_eventos,
    tramo_de_bucket,
)

CAIDA = datetime(2026, 11, 22, 3, 0, 0, tzinfo=timezone.utc)
VUELTA = datetime(2026, 11, 22, 3, 10, 0, tzinfo=timezone.utc)

# Salida real en la VM (22-nov, 02:43 UTC), bucket 15686 de elephant2027h1 con los 3 nodos arriba.
PREVIEW_EN_SYNC = """[2026-11-22 02:43:46,730] Starting repair command #1 (8a31c180-e61e-11f1-acd7-69c56eb63d2a), repairing keyspace ct with repair options (parallelism: parallel, primary range: false, incremental: false, job threads: 1, ColumnFamilies: [entradas], dataCenters: [], hosts: [], previewKind: ALL, # of ranges: 1, pull repair: false, force repair: false, optimise streams: false, ignore unreplicated keyspaces: false, repairPaxos: false, paxosOnly: false)
[2026-11-22 02:43:48,624] Repair session 8a3d5a40-e61e-11f1-acd7-69c56eb63d2a for range [(5863257101014577311,5863257101014577312]] finished (progress: 57%)
[2026-11-22 02:43:48,634] Previewed data was in sync
[2026-11-22 02:43:48,634] Repair preview completed successfully; Previewed data was in sync
[2026-11-22 02:43:48,636] Repair command #1 finished in 1 second
"""
# Aproximada (no hay una real): lo que importa es que no dice "in sync".
PREVIEW_DIFIERE = """[2026-11-22 03:20:00,000] Starting repair command #2 (...)
[2026-11-22 03:20:01,000] Repair preview completed successfully; Preview complete
Total estimated streaming: 1 ranges, 2 sstables, 12.5 KiB bytes
"""
PREVIEW_FALLA = "[2026-11-22 03:20:01,000] Repair command #3 failed with error Endpoint not alive: /10.77.0.12:7000\n"

# Formato real de Cassandra 5.0.9 en la VM (con 'T'; la línea del 21-nov a las 21:42 es copia literal del log de
# cassandra-1). Las demás siguen ese formato: un DOWN y un UP de la misma IP antes de la caída, otra IP que empieza
# igual (10.77.0.128) y una entrega parcial.
LOG_CASSANDRA_1 = """INFO  [GossipStage:1] 2026-11-21T21:42:21,585 Gossiper.java:1492 - InetAddress /10.77.0.12:7000 is now UP
INFO  [GossipStage:1] 2026-11-22T02:59:30,000 Gossiper.java:1492 - InetAddress /10.77.0.12:7000 is now DOWN
INFO  [GossipStage:1] 2026-11-22T02:59:40,000 Gossiper.java:1492 - InetAddress /10.77.0.12:7000 is now UP
INFO  [GossipStage:1] 2026-11-22T03:00:05,000 Gossiper.java:1492 - InetAddress /10.77.0.128:7000 is now DOWN
INFO  [GossipStage:1] 2026-11-22T03:00:09,512 Gossiper.java:1492 - InetAddress /10.77.0.12:7000 is now DOWN
INFO  [GossipStage:1] 2026-11-22T03:11:02,100 Gossiper.java:1492 - InetAddress /10.77.0.12:7000 is now UP
INFO  [HintsDispatcher:1] 2026-11-22T03:11:20,000 HintsDispatchExecutor.java:1 - Finished hinted handoff of file c6f84aa7-1.hints to endpoint /10.77.0.12:7000: c6f84aa7, partially
INFO  [HintsDispatcher:1] 2026-11-22T03:11:30,000 HintsDispatchExecutor.java:1 - Finished hinted handoff of file c6f84aa7-1.hints to endpoint /10.77.0.12:7000: c6f84aa7
INFO  [HintsDispatcher:2] 2026-11-22T03:11:40,000 HintsDispatchExecutor.java:1 - Finished hinted handoff of file c6f84aa7-2.hints to endpoint /10.77.0.12:7000: c6f84aa7
INFO  [CompactionExecutor:1] 2026-11-22T03:12:00,000 CompactionTask.java:1 - Compacted 4 sstables
"""


def evento(segundo: int, evento: str, nivel: str = "INFO", **campos) -> dict:
    ts = datetime.fromtimestamp(CAIDA.timestamp() + segundo, timezone.utc).isoformat(timespec="seconds")
    return {"ts": ts, "nivel": nivel, "evento": evento, **campos}


def en(segundo: float) -> datetime:
    return datetime.fromtimestamp(CAIDA.timestamp() + segundo, timezone.utc)


def datos_sanos() -> dict:
    """Lo que main() mide en una corrida en la que todo sale bien."""
    sano = {"reinicios": 0, "corriendo": True, "oom": False, "salud": "healthy"}
    return {
        "nombre": "2026-11-22-0259Z-caida-nodo", "ensayo": False, "nodo": "cassandra-2",
        "caida": "2026-11-22T03:00:00Z", "vuelta": "2026-11-22T03:10:00Z",
        "tiempos_s": {"vuelta": 600, "sano": 690, "hints_vacios": 780, "buckets_cerrados": 1100},
        "silencio": {"elephant2027h1": 156.0, "parcelyard2027h1": 9.0},
        "lag": {"elephant2027h1": (5_262, 0), "parcelyard2027h1": (812, 300)},
        "rango": {log: (10 * BUCKET + 5, 12 * BUCKET + 7) for log in LOGS},
        "buckets": {log: [10, 11, 12] for log in LOGS},
        "verificador": {log: {10: 0, 11: 0, 12: 0} for log in LOGS},
        "all": {log: {"esperados": 3 * BUCKET, "presentes": 3 * BUCKET, "huecos": [], "n_huecos": 0} for log in LOGS},
        "preview": {log: {10: "en sync", 11: "en sync", 12: "en sync"} for log in LOGS},
        "hints": {"pico": {"cassandra-1": 50 * 2**20, "cassandra-3": 48 * 2**20},
                  "final": {"cassandra-1": 0, "cassandra-3": 0}, "entregas": 4, "parciales": 0},
        "docker": {s: {"antes": dict(sano), "despues": dict(sano)}
                   for s in ("cassandra-1", "cassandra-2", "cassandra-3", "consumidor-elephant2027h1",
                             "consumidor-parcelyard2027h1", "verificador")},
        "gossip": {"cassandra-1": {"down_s": 9.5, "up_s": 662.1, "ultima_entrega_s": 700.0},
                   "cassandra-3": {"down_s": 10.1, "up_s": 661.0, "ultima_entrega_s": 705.0}},
        "eventos": {"errores": {}, "bloques": {"consumidor-elephant2027h1": {"bloques": 300, "entradas": 130_000},
                                               "consumidor-parcelyard2027h1": {"bloques": 500, "entradas": 128_000}}},
        "muestras": [],
    }


def que_no_pasan(d: dict) -> list[str]:
    return [criterio for criterio, pasa, _ in criterios(d) if not pasa]


DISPONIBILIDAD = ("Los consumidores siguieron confirmando bloques con el nodo caído (ninguno pasó 300 s o más sin "
                  "confirmar)")
HINTS = "Hints: se guardaron con el nodo caído, se entregaron y los directorios volvieron a 0"
REPLICAS = ("Las particiones de `entradas` escritas durante la prueba quedaron iguales en las 3 réplicas "
            "(`repair --preview`, que no repara)")
CONTENEDORES = "Ningún otro contenedor se reinició, murió por OOM o quedó parado"


def test_parsear_du():
    assert parsear_du("0\t/var/lib/cassandra/hints\n") == 0
    assert parsear_du("52428800\t/var/lib/cassandra/hints\n") == 52_428_800


def test_resultado_preview_solo_acepta_in_sync():
    assert resultado_preview(PREVIEW_EN_SYNC) == "en sync"
    assert resultado_preview(PREVIEW_DIFIERE) == "difiere"
    assert resultado_preview(PREVIEW_FALLA) == "error"
    assert resultado_preview("TIMEOUT: nodetool repair no respondió en 300 s\n") == "error"
    assert resultado_preview("") == "error"


def test_buckets_de_cubre_los_extremos():
    assert buckets_de(10 * BUCKET + 5, 12 * BUCKET + 7) == [10, 11, 12]
    assert buckets_de(10 * BUCKET, 11 * BUCKET) == [10]          # hasta es exclusivo
    assert buckets_de(10 * BUCKET + 5, 10 * BUCKET + 5) == []     # sin avance, nada que revisar


def test_tramo_de_bucket_solo_cuenta_lo_que_el_consumidor_confirmo():
    assert tramo_de_bucket(10, 0, 20 * BUCKET) == (10 * BUCKET, 11 * BUCKET)
    assert tramo_de_bucket(10, 10 * BUCKET + 100, 20 * BUCKET) == (10 * BUCKET + 100, 11 * BUCKET)
    assert tramo_de_bucket(10, 0, 10 * BUCKET + 500) == (10 * BUCKET, 10 * BUCKET + 500)   # bucket sin cerrar


def test_mayor_silencio_cuenta_las_orillas_y_el_tiempo_no_las_muestras():
    marcas = [en(20), en(140), en(260), en(500), en(590)]
    assert mayor_silencio(marcas, CAIDA, VUELTA) == 240.0                 # de 260 a 500
    assert mayor_silencio([en(10), en(20)], CAIDA, VUELTA) == 580.0       # un bloque al principio y luego nada
    assert mayor_silencio([en(400), en(590)], CAIDA, VUELTA) == 400.0     # parado desde el SIGKILL
    assert mayor_silencio([], CAIDA, VUELTA) == 600.0
    assert mayor_silencio([en(-30), en(650)], CAIDA, VUELTA) == 600.0     # fuera de la ventana no cuenta


def test_lag_es_cabeza_menos_checkpoint():
    m = {"cabeza_elephant2027h1": 350, "checkpoint_elephant2027h1": 100, "cabeza_parcelyard2027h1": None,
         "checkpoint_parcelyard2027h1": 5}
    assert lag(m, "elephant2027h1") == 250
    assert lag(m, "parcelyard2027h1") is None


def test_leer_eventos_ignora_lo_que_no_es_json_de_la_ingesta():
    texto = ('{"ts": "2026-11-22T03:00:01+00:00", "nivel": "INFO", "evento": "bloque"}\n'
             'Traceback (most recent call last):\n123\n{"otro": 1}\n')
    assert [e["evento"] for e in leer_eventos(texto)] == ["bloque"]


def test_resumir_eventos_agrupa_reintentos_y_cuenta_bloques_con_el_nodo_caido():
    eventos = {
        "consumidor-elephant2027h1": [
            evento(-30, "bloque", entradas=256),                                    # antes de la caída: no cuenta
            evento(3, "error_transitorio", "WARN", tipo="WriteTimeout", detalle="Error from server: code=1100"),
            evento(9, "error_transitorio", "WARN", tipo="WriteTimeout", detalle="otro"),
            evento(5, "error_transitorio", "WARN", tipo="NoHostAvailable"),
            evento(20, "bloque", entradas=256),
            evento(599, "bloque", entradas=100),
            evento(600, "bloque", entradas=50),                                     # ya volvió: no cuenta
        ],
        "verificador": [evento(40, "bucket_verificado", "INFO", faltantes=0),     # INFO: no es aviso
                        evento(41, "error_verificador", "WARN", tipo="ReadTimeout")],
    }
    r = resumir_eventos(eventos, CAIDA, VUELTA)
    assert r["bloques"]["consumidor-elephant2027h1"].pop("marcas") == [en(20), en(599)]
    assert r["errores"][("consumidor-elephant2027h1", "error_transitorio", "WriteTimeout")] == {
        "veces": 2, "primero_s": 3, "ultimo_s": 9, "detalle": "Error from server: code=1100"}
    assert r["errores"][("consumidor-elephant2027h1", "error_transitorio", "NoHostAvailable")]["veces"] == 1
    assert r["errores"][("verificador", "error_verificador", "ReadTimeout")]["veces"] == 1
    assert len(r["errores"]) == 3
    assert r["bloques"] == {"consumidor-elephant2027h1": {"bloques": 2, "entradas": 356}}


def test_gossip_y_hints_solo_cuenta_desde_la_caida_y_separa_entregas_parciales():
    g = gossip_y_hints(LOG_CASSANDRA_1, "10.77.0.12", CAIDA)
    assert g["down_s"] == 9.5                  # ni el DOWN de antes de la caída ni el de 10.77.0.128
    assert g["up_s"] == 662.1                  # ni los UP de antes de la caída
    assert g["entregas"] == 2 and g["parciales"] == 1
    assert g["ultima_entrega_s"] == 700.0
    assert len(g["lineas"]) == 8               # todas las de 10.77.0.12, para el crudo


def test_criterios_todo_sano_aprueba():
    assert que_no_pasan(datos_sanos()) == []


def test_criterios_consumidor_que_se_para_a_media_caida_no_pasa():
    d = datos_sanos()
    d["silencio"]["parcelyard2027h1"] = 300.0      # justo el umbral: no pasa
    assert que_no_pasan(d) == [DISPONIBILIDAD]
    d["silencio"]["parcelyard2027h1"] = 299.0
    d["lag"]["parcelyard2027h1"] = (None, None)    # sin cabezas: el lag es informativo
    assert que_no_pasan(d) == []
    detalle = [x for c, _, x in criterios(d) if c == DISPONIBILIDAD][0]
    assert detalle == ("elephant2027h1: 300 bloques, a lo más 156 s sin confirmar uno; lag al caer 5,262 y al "
                       "volver 0; parcelyard2027h1: 500 bloques, a lo más 299 s sin confirmar uno; lag al caer — y "
                       "al volver —")


def test_criterios_verificador_con_faltantes_o_sin_procesar_no_pasa():
    d = datos_sanos()
    d["verificador"]["elephant2027h1"][11] = 3
    d["verificador"]["parcelyard2027h1"][12] = None
    assert que_no_pasan(d) == ["elephant2027h1: 0 faltantes según el verificador (LOCAL_QUORUM)",
                               "parcelyard2027h1: 0 faltantes según el verificador (LOCAL_QUORUM)"]


def test_criterios_huecos_en_all_o_error_no_pasa():
    d = datos_sanos()
    d["all"]["elephant2027h1"] = {"esperados": 3 * BUCKET, "presentes": 3 * BUCKET - 1, "huecos": [655_400],
                                  "n_huecos": 1}
    d["all"]["parcelyard2027h1"] = {"error": "Unavailable: ..."}
    assert que_no_pasan(d) == ["elephant2027h1: conteo completo en ALL", "parcelyard2027h1: conteo completo en ALL"]


def test_criterios_sin_buckets_revisados_no_pasa():
    d = datos_sanos()
    d["verificador"]["elephant2027h1"] = {}
    d["all"]["elephant2027h1"] = {"esperados": 0, "presentes": 0, "huecos": [], "n_huecos": 0}
    d["preview"] = {log: {} for log in LOGS}
    assert len(que_no_pasan(d)) == 3


def test_criterios_hints_que_no_se_vaciaron_nunca_se_guardaron_o_no_se_entregaron_no_pasa():
    no_vaciados = datos_sanos()
    no_vaciados["tiempos_s"]["hints_vacios"] = None
    nunca = datos_sanos()
    nunca["hints"]["pico"] = {"cassandra-1": 0, "cassandra-3": 0}
    sin_entregas = datos_sanos()
    sin_entregas["hints"]["entregas"] = 0       # el directorio se vació sin una sola entrega completa
    for d in (no_vaciados, nunca, sin_entregas):
        assert que_no_pasan(d) == [HINTS]
    ensayo = copy.deepcopy(nunca)
    ensayo["ensayo"] = True                    # en el ensayo nadie se cae: no tiene por qué haber hints
    ensayo["hints"]["entregas"] = 0
    assert que_no_pasan(ensayo) == []


def test_criterios_un_hint_nuevo_al_final_no_tumba_la_entrega():
    d = datos_sanos()
    d["hints"]["final"]["cassandra-3"] = 1024   # un hint posterior (otro timeout); ya se habían vaciado
    assert que_no_pasan(d) == []


def test_criterios_replica_distinta_o_preview_fallido_no_pasa():
    for resultado in ("difiere", "error", "sin filas"):
        d = datos_sanos()
        d["preview"]["parcelyard2027h1"][11] = resultado
        assert que_no_pasan(d) == [REPLICAS]


def test_criterios_otro_contenedor_reiniciado_no_pasa_pero_el_nodo_matado_y_los_ya_parados_no_cuentan():
    d = datos_sanos()
    d["docker"]["cassandra-2"]["despues"]["reinicios"] = 1     # el que se mató: no cuenta
    parado = {"reinicios": 0, "corriendo": False, "oom": False, "salud": "-"}
    d["docker"]["neo4j"] = {"antes": dict(parado), "despues": dict(parado)}   # ya estaba parado
    assert que_no_pasan(d) == []
    d["docker"]["consumidor-elephant2027h1"]["despues"]["reinicios"] = 1
    d["docker"]["verificador"]["despues"] = None
    d["docker"]["cassandra-3"]["despues"]["oom"] = True
    assert que_no_pasan(d) == [CONTENEDORES]
    detalle = [x for c, _, x in criterios(d) if c == CONTENEDORES][0]
    assert detalle == "cassandra-3, consumidor-elephant2027h1, verificador (ya parados al empezar: neo4j)"


def test_reporte_da_el_veredicto_la_tabla_de_errores_y_las_muestras():
    d = datos_sanos()
    d["eventos"]["errores"][("consumidor-elephant2027h1", "error_transitorio", "WriteTimeout")] = {
        "veces": 2, "primero_s": 3, "ultimo_s": 9, "detalle": "Error from server: code=1100 | x"}
    d["muestras"] = [{"ts": "2026-11-22T03:05:00Z", "fase": "caído", "estado_cassandra-1": "UN",
                      "estado_cassandra-2": "DN", "estado_cassandra-3": "UN",
                      "hints_cassandra-1": 10 * 2**20, "hints_cassandra-3": None,
                      "checkpoint_elephant2027h1": 100, "cabeza_elephant2027h1": 350,
                      "checkpoint_parcelyard2027h1": 100, "cabeza_parcelyard2027h1": None}]
    texto = reporte(d, criterios(d))
    assert "**Veredicto: aprobada.**" in texto
    assert "(10.0 min después)" in texto
    assert "| consumidor-elephant2027h1 | error_transitorio | WriteTimeout | 2 | 3 | 9 | Error from server: code=1100 / x |" in texto
    assert "| 300 | caído | UN/DN/UN | 10.0 | — | 250 | — |" in texto
    assert "| `cassandra-1` termina su última entrega de hints | 700.0 |" in texto
    assert "ENSAYO" not in texto
    d["ensayo"] = True
    d["all"]["elephant2027h1"]["n_huecos"] = 1
    texto = reporte(d, criterios(d))
    assert "ENSAYO" in texto and "**Veredicto: no aprobada.**" in texto
