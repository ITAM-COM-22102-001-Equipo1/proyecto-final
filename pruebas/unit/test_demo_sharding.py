import pytest

from infra.demo_sharding import (
    TOKEN_MIN,
    fraccion_del_anillo,
    parsear_describering,
    parsear_status,
    parsear_tablestats,
    tokens_de_muestreo,
)

# Salidas reales de nodetool en la VM (21-nov), recortadas.
STATUS = """Datacenter: dc1
===============
Status=Up/Down
|/ State=Normal/Leaving/Joining/Moving
--  Address     Load        Tokens  Owns (effective)  Host ID                               Rack
UN  10.77.0.11  917.12 MiB  16      66.3%             4d2fb664-894a-4ed5-a49d-68c19f2a73d6  rack1
UN  10.77.0.13  908.68 MiB  16      71.2%             bf0b5c2f-3a5f-4230-84af-4974b9de7448  rack1
DN  10.77.0.12  908.9 MiB   16      62.5%             c6f84aa7-dab3-40fe-adf3-4b14e9788438  rack1
"""

TABLESTATS = """Total number of tables: 1
----------------
Keyspace: demo
\tRead Count: 0
\t\tTable: por_dominio
\t\tSSTable count: 1
\t\tSpace used (live): 15858
\t\tSpace used (total): 15858
\t\tNumber of partitions (estimate): 6712
\t\tMemtable cell count: 0
"""

DESCRIBERING = """Schema Version:d81449b5-63f5-377c-9e23-d99fe6e1e928
TokenRange:
\tTokenRange(start_token:-5891953013527569068, end_token:-5396613900412407093, endpoints:[10.77.0.13, 10.77.0.12], rpc_endpoints:[10.77.0.13, 10.77.0.12], endpoint_details:[EndpointDetails(host:10.77.0.13, datacenter:dc1, rack:rack1), EndpointDetails(host:10.77.0.12, datacenter:dc1, rack:rack1)])
\tTokenRange(start_token:8825346487337241620, end_token:-9190386105441641912, endpoints:[10.77.0.11, 10.77.0.13], rpc_endpoints:[10.77.0.11, 10.77.0.13], endpoint_details:[EndpointDetails(host:10.77.0.11, datacenter:dc1, rack:rack1), EndpointDetails(host:10.77.0.13, datacenter:dc1, rack:rack1)])
"""


def test_tokens_de_muestreo_cubren_el_anillo_parejo():
    tokens = tokens_de_muestreo(100)
    assert len(tokens) == 100
    assert tokens[0] == TOKEN_MIN == -(2**63)
    assert all(TOKEN_MIN <= t < 2**63 for t in tokens)
    pasos = {b - a for a, b in zip(tokens, tokens[1:])}
    assert len(pasos) == 1 and pasos.pop() == 2**64 // 100     # equidistantes: ninguna franja del anillo domina


def test_parsear_status_lee_owns_por_nodo_y_su_estado():
    assert parsear_status(STATUS) == {
        "10.77.0.11": ("UN", 66.3), "10.77.0.13": ("UN", 71.2), "10.77.0.12": ("DN", 62.5),
    }


def test_parsear_tablestats_lee_particiones_y_espacio():
    assert parsear_tablestats(TABLESTATS) == {"particiones": 6712, "espacio_bytes": 15858}


def test_parsear_tablestats_sin_la_tabla_falla_claro():
    with pytest.raises(ValueError, match="Number of partitions"):
        parsear_tablestats("Keyspace: demo\n")


def test_parsear_describering_lee_rangos_y_replicas():
    rangos = parsear_describering(DESCRIBERING)
    assert rangos == [
        (-5891953013527569068, -5396613900412407093, ("10.77.0.13", "10.77.0.12")),
        (8825346487337241620, -9190386105441641912, ("10.77.0.11", "10.77.0.13")),
    ]


def test_fraccion_del_anillo_cuenta_el_rango_que_da_la_vuelta():
    # Un anillo de 2 rangos que cubren todo: uno de 1/4 en (A, B) y el resto, que da la vuelta, en (B, C).
    cuarto = 2**62
    rangos = [(0, cuarto, ("a", "b")), (cuarto, 0, ("b", "c"))]
    f = fraccion_del_anillo(rangos)
    assert f == {"a": 0.25, "b": 1.0, "c": 0.75}
    assert sum(f.values()) == 2.0                              # RF 2: cada token vive en 2 nodos


def test_replicas_de_un_token_respeta_rangos_semiabiertos_y_la_vuelta():
    from infra.demo_sharding import replicas_de
    rangos = [(-100, 100, ("a", "b")), (100, -100, ("b", "c"))]     # (inicio, fin]: el segundo da la vuelta
    assert replicas_de(100, rangos) == ("a", "b")                   # el fin pertenece al rango
    assert replicas_de(-100, rangos) == ("b", "c")                  # el inicio no
    assert replicas_de(2**63 - 1, rangos) == ("b", "c")
    assert replicas_de(-(2**63), rangos) == ("b", "c")


def test_token_de_una_clave_es_el_que_calcula_cassandra():
    from infra.demo_sharding import token_de
    # En la VM, el 21-nov: `SELECT token(key) FROM system.local` (la clave de texto 'local') dio este valor.
    assert token_de("local") == -7564491331177403445


def test_validar_tramos_rechaza_los_que_no_dividen_a_los_dominios():
    from infra.demo_sharding import validar_tramos
    assert validar_tramos(10_000, None) == 10_000          # por omisión, uno por dominio
    assert validar_tramos(10_000, 2_000) == 2_000
    for tramos in (3_000, 20_000, 0):
        with pytest.raises(ValueError):
            validar_tramos(10_000, tramos)
