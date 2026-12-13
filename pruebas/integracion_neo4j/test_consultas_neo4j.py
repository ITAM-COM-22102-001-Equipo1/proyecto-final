"""Consultas 1 y 3 sobre el grafo cargado en el Neo4j de producción (Plan 3, Tarea 7).

Se corren EN LA VM, con la base en solo lectura y después de `python -m procesamiento.cargar_neo4j`:

    docker compose --profile analisis up -d --wait neo4j
    ~/.local/bin/uv run --env-file .env pytest -m neo4j pruebas/integracion_neo4j -v

Solo afirman conteos y booleanos: ningún dominio sale en un mensaje de error. Los nombres que leen se quedan en
memoria para comparar los dos motores.
"""

from datetime import datetime, timezone

import pytest

from analisis.consultas import consulta_1, grupos, proyeccion, senales_por_ca
from procesamiento.campanas import cargar_exclusiones


def consulta(driver, cypher: str, **parametros) -> list:
    return driver.execute_query(cypher, parametros, database_="neo4j").records


def _senal_en_la_base(driver) -> int:
    return consulta(driver, "MATCH (d:Dominio {senal: true}) RETURN count(d) AS n")[0]["n"]


@pytest.mark.parametrize(("tope", "excluir"), [(None, False), (10, False), (10, True)],
                         ids=["sin_tope", "tope_10", "tope_10_y_llaves_de_excluidos"])
def test_wcc_gds_coincide_con_union_find(solo_lectura, tope, excluir):
    """Los dos motores dan los mismos componentes con cualquier tope por llave. Todo dominio con señal sale una
    vez en cada motor, también los que solo tienen certificados de plataforma (quedan solos)."""
    gds = grupos(solo_lectura, "gds", tope, excluir)
    python = grupos(solo_lectura, "python", tope, excluir)
    assert sorted((len(s), a) for s, a in gds) == sorted((len(s), a) for s, a in python)
    distintos = len({s for s, _ in gds} ^ {s for s, _ in python})
    assert distintos == 0, f"{distintos} componentes distintos entre GDS y union-find"
    total = _senal_en_la_base(solo_lectura)
    for motor, gs in (("gds", gds), ("python", python)):
        vistos = [d for s, _ in gs for d in s]
        assert len(vistos) == len(set(vistos)) == total, f"{motor}: {len(vistos)} dominios con señal de {total}"


def test_tope_por_llave_no_une_mas(solo_lectura):
    """Con el tope, ningún componente crece: hay al menos tantos componentes como sin él."""
    assert len(grupos(solo_lectura, "gds", 10)) >= len(grupos(solo_lectura, "gds", None))


def test_proyeccion_no_incluye_certs_de_gobmx(solo_lectura):
    """Ningún certificado sin señal (los de gob_mx) ni de plataforma entra, y ningún dominio de gob_mx sin señal
    queda en un componente. Si esto último falla, un certificado con señal trae un SAN bajo gob.mx: es un hallazgo
    para André, no algo que se arregle aquí."""
    with proyeccion(solo_lectura) as nombre:
        r = consulta(solo_lectura, "CALL gds.wcc.stream($g) YIELD nodeId WITH gds.util.asNode(nodeId) AS n "
                                   "RETURN sum(CASE WHEN n:Certificado AND NOT n.con_senal THEN 1 ELSE 0 END) AS "
                                   "certs_gobmx, sum(CASE WHEN n:Certificado AND n.plataforma THEN 1 ELSE 0 END) AS "
                                   "certs_plataforma, sum(CASE WHEN n:Dominio AND n.gob_mx AND NOT n.senal THEN 1 "
                                   "ELSE 0 END) AS dominios_gobmx", g=nombre)[0]
    assert (r["certs_gobmx"], r["certs_plataforma"], r["dominios_gobmx"]) == (0, 0, 0)


def test_llave_compartida_no_entra_a_la_proyeccion(solo_lectura):
    """D32/D37: ninguna :Llave {compartida: true} está en la proyección de GDS, con o sin el tope en el grafo."""
    for tope in (None, 10):
        with proyeccion(solo_lectura, tope) as nombre:
            r = consulta(solo_lectura, "CALL gds.wcc.stream($g) YIELD nodeId WITH gds.util.asNode(nodeId) AS n "
                                       "RETURN sum(CASE WHEN n:Llave AND n.compartida THEN 1 ELSE 0 END) AS n",
                         g=nombre)[0]
        assert r["n"] == 0, f"tope {tope}: {r['n']} llaves compartidas en la proyección"


def test_proyeccion_no_usa_prueba_acceso(solo_lectura):
    with proyeccion(solo_lectura) as nombre:
        r = consulta(solo_lectura, "CALL gds.wcc.stream($g) YIELD nodeId WITH gds.util.asNode(nodeId) AS n "
                                   "RETURN count(n) AS nodos, sum(CASE WHEN n:PruebaAcceso THEN 1 ELSE 0 END) AS "
                                   "prueba, sum(CASE WHEN n:Dominio OR n:Certificado OR n:Llave THEN 0 ELSE 1 END) "
                                   "AS otros", g=nombre)[0]
    assert r["nodos"] > 0 and r["prueba"] == 0 and r["otros"] == 0


def test_consultas_corren_en_solo_lectura(solo_lectura):
    campanas = consulta_1(solo_lectura, "gds")
    assert campanas and sum(c.dominios for c in campanas) == _senal_en_la_base(solo_lectura)
    assert sorted((c.dominios, c.acompanantes) for c in consulta_1(solo_lectura, "python")) == sorted(
        (c.dominios, c.acompanantes) for c in campanas)
    por_ca = senales_por_ca(solo_lectura, datetime(2026, 1, 1, tzinfo=timezone.utc),
                            datetime(2028, 1, 1, tzinfo=timezone.utc))
    assert por_ca and all(n > 0 for n in por_ca.values())
    acceso = solo_lectura.execute_query("SHOW DATABASE neo4j YIELD access RETURN access",
                                        database_="system").records[0]["access"]
    assert acceso == "read-only"
    sobrantes = consulta(solo_lectura, "CALL gds.graph.list() YIELD graphName "
                                       "WHERE graphName STARTS WITH 'campanas_' RETURN count(*) AS n")[0]["n"]
    assert sobrantes == 0, f"{sobrantes} proyecciones de candidatos a campaña sin borrar"


def test_exclusiones_no_estan_en_senales(solo_lectura):
    """Ningún sufijo de exclusiones_wcc.txt es un dominio con señal (si lo fuera, la exclusión ocultaría una
    señal propia)."""
    sufijos = sorted(cargar_exclusiones())
    r = consulta(solo_lectura, "MATCH (d:Dominio {senal: true}) WHERE d.nombre IN $sufijos RETURN count(d) AS n",
                 sufijos=sufijos)[0]
    assert r["n"] == 0
