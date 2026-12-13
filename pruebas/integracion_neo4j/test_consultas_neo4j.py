"""Consultas 1, 3, 4 y 5 sobre el grafo cargado en el Neo4j de producción (Plan 3, Tareas 7 a 9).

Se corren EN LA VM, con la base en solo lectura y después de `python -m procesamiento.cargar_neo4j`:

    docker compose --profile analisis up -d --wait neo4j
    ~/.local/bin/uv run --env-file .env pytest -m neo4j pruebas/integracion_neo4j -v

Solo afirman conteos y booleanos: ningún dominio sale en un mensaje de error. Los nombres que leen se quedan en
memoria para comparar los dos motores.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from analisis.consultas import (combinar_q4, combinar_q5, consulta_1, consulta_4, consulta_5, gasto_ti, grupos,
                                proyeccion, senales_por_ca)
from procesamiento.campanas import cargar_exclusiones
from procesamiento.cargar_neo4j import FUENTE_D29, LIMPIOS, REGLA_D28
from procesamiento.estaticos import DEPENDENCIAS, cargar_dependencias
from procesamiento.limpieza import cargar_fuera_ti, cargar_limpios, sin_rfc, situacion_para_consulta

DESDE_GOBMX = datetime(2026, 11, 21, tzinfo=timezone.utc)  # inicio de la ventana de gob_mx (--desde-gobmx)
TOLERANCIA = Decimal("0.05")  # `importe_mxn` es float en Neo4j: la suma del servidor y la de Python difieren en centavos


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
    queda en un componente. Lo último vale por construcción desde la regla del 13-dic (decidida por André): una señal
    cuyo certificado trae un SAN de gob.mx cuenta como mención («probablemente oficial»), así que ese certificado ya
    no es `con_senal` y no entra a la proyección. Si falla, la regla no se aplicó al cargar (recarga) o una señal con
    dominio propio bajo gob.mx comparte certificado con otro dominio de gob.mx: hallazgo para André."""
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


def test_senales_por_ca_ventanas_contiguas_suman_el_total(solo_lectura):
    """La ventana de la consulta 3 (`desde <= not_before < hasta`): dos ventanas contiguas suman, CA por CA, lo de la
    ventana entera (ningún certificado se cuenta dos veces ni se pierde en el corte), la ventana entera cuenta cada
    certificado con señal una vez, y una ventana anterior a los datos sale vacía."""
    r = consulta(solo_lectura, "MATCH (c:Certificado {con_senal: true})-[:EMITIDO_POR]->(:CA) "
                               "RETURN min(c.not_before) AS primero, max(c.not_before) AS ultimo, "
                               "count(DISTINCT c) AS n")[0]
    assert r["n"] > 0
    primero, fin = r["primero"].to_native(), r["ultimo"].to_native() + timedelta(seconds=1)
    corte = primero + (fin - primero) / 2
    total = senales_por_ca(solo_lectura, primero, fin)
    antes, despues = senales_por_ca(solo_lectura, primero, corte), senales_por_ca(solo_lectura, corte, fin)
    assert sum(total.values()) == r["n"], f"{sum(total.values())} de {r['n']} certificados con señal"
    suma = {ca: antes.get(ca, 0) + despues.get(ca, 0) for ca in set(antes) | set(despues)}
    distintas = sum(suma.get(ca) != n for ca, n in total.items()) + len(set(suma) - set(total))
    assert distintas == 0, f"{distintas} CA cuyas dos ventanas no suman la entera"
    assert senales_por_ca(solo_lectura, primero - timedelta(days=1), primero) == {}


def test_exclusiones_no_estan_en_senales(solo_lectura):
    """Ningún sufijo de exclusiones_wcc.txt es un dominio con señal (si lo fuera, la exclusión ocultaría una
    señal propia)."""
    sufijos = sorted(cargar_exclusiones())
    r = consulta(solo_lectura, "MATCH (d:Dominio {senal: true}) WHERE d.nombre IN $sufijos RETURN count(d) AS n",
                 sufijos=sufijos)[0]
    assert r["n"] == 0


# --- consulta 4 (Tarea 8) ---------------------------------------------------------------------------------------

def _hasta_carga(driver) -> datetime:
    return consulta(driver, "MATCH (c:Carga {id: 'actual'}) RETURN c.hasta AS hasta")[0]["hasta"].to_native()


def _importe(valor) -> Decimal | None:
    return None if valor is None else Decimal(str(valor))


def test_consulta_4_cypher_coincide_con_python(solo_lectura):
    """El bloque `consulta_4` (todo en Cypher) da lo mismo que `combinar_q4` sobre lo leído suelto: los FQDN y
    certificados de la ventana de gob_mx por dominio, el mapa revisado (D31) y un renglón por contrato de TI."""
    hasta = _hasta_carga(solo_lectura).astimezone(timezone.utc)
    subdominios: dict[str, set[str]] = defaultdict(set)
    certificados: dict[str, set[str]] = defaultdict(set)
    for r in consulta(solo_lectura, "MATCH (d:Dominio)-[r:EN_CERT]->(c:Certificado) WHERE r.fqdns IS NOT NULL "
                                    "AND c.not_before >= $desde AND c.not_before < $hasta "
                                    "RETURN d.nombre AS dominio, r.fqdns AS fqdns, c.tbs_sha256 AS cert",
                      desde=DESDE_GOBMX, hasta=hasta):
        subdominios[r["dominio"]].update(r["fqdns"])
        certificados[r["dominio"]].add(r["cert"])
    contratos = [{"clave": r["clave"], "siglas": r["siglas"] or "", "dependencia": r["dependencia"] or "",
                  "rfc": r["rfc"], "importe_mxn": _importe(r["importe"])}
                 for r in consulta(solo_lectura, "MATCH (c:Contrato)-[:DE]->(dep:Dependencia {orden: 'APF'}) "
                                                 "OPTIONAL MATCH (p:Proveedor)-[:GANO]->(c) "
                                                 "RETURN dep.clave AS clave, dep.siglas AS siglas, "
                                                 "dep.nombre AS dependencia, p.rfc AS rfc, c.importe_mxn AS importe")]
    python = combinar_q4(subdominios, certificados, cargar_dependencias(DEPENDENCIAS, solo_revisadas=True),
                         gasto_ti(contratos))
    cypher = consulta_4(solo_lectura, DESDE_GOBMX, hasta)

    def sin_monto(f):
        return (f.clave, f.siglas, f.dependencia, f.subdominios, f.certificados, f.contratos_ti, f.proveedores_ti,
                f.proveedores_ti_mxn, f.dominios_revisados)

    assert len(python) == len(cypher), f"{len(python)} renglones en Python, {len(cypher)} en Cypher"
    pares = list(zip(sorted(python, key=lambda f: f.clave), sorted(cypher, key=lambda f: f.clave)))
    distintos = sum(sin_monto(a) != sin_monto(b) or abs(a.monto_ti_mxn - b.monto_ti_mxn) > TOLERANCIA
                    for a, b in pares)
    assert distintos == 0, f"{distintos} renglones distintos entre Cypher y Python"
    assert sum(f.subdominios for f in cypher) > 0


def test_consulta_4_suma_igual_a_contratos_cargados(solo_lectura):
    """La suma de `contratos_ti` es el número de :Contrato con DE a una dependencia APF: ningún contrato se cuenta
    dos veces ni se pierde (el renglón «Sin dependencia asignada» no lleva contratos)."""
    n = consulta(solo_lectura, "MATCH (c:Contrato)-[:DE]->(:Dependencia {orden: 'APF'}) "
                               "RETURN count(DISTINCT c) AS n")[0]["n"]
    filas = consulta_4(solo_lectura, DESDE_GOBMX, _hasta_carga(solo_lectura))
    assert n > 0 and sum(f.contratos_ti for f in filas) == n


# --- consulta 5 (Tarea 9) ---------------------------------------------------------------------------------------
# Leen datos/privado/limpios/ de la VM (la misma corrida de la limpieza que se cargó: sha256_limpios en :Carga, ver
# test_grafo_cargado_con_la_configuracion_actual). Solo afirman conteos de diferencias, nunca los valores.

def test_consulta_5_cypher_coincide_con_python(solo_lectura):
    """El bloque `consulta_5` (situación y fecha de listado de :Proveedor, calculadas al cargar) da lo mismo que
    `combinar_q5` con los contratos del grafo y la 69-B limpia pasada por `situacion_para_consulta` con REGLA_D28 y
    FUENTE_D29: también revisa que la carga aplicó D28 y D29."""
    contratos = [{"rfc": r["rfc"], "fecha": r["fecha"].to_native(), "importe_mxn": _importe(r["importe"]),
                  "clave": r["clave"]}
                 for r in consulta(solo_lectura, "MATCH (c:Contrato) OPTIONAL MATCH (p:Proveedor)-[:GANO]->(c) "
                                                 "OPTIONAL MATCH (c)-[:DE]->(d:Dependencia) RETURN p.rfc AS rfc, "
                                                 "c.fecha AS fecha, c.importe_mxn AS importe, d.clave AS clave")]
    _, lectura = cargar_limpios(LIMPIOS)
    gasto = sum((c["importe_mxn"] for c in contratos if c["importe_mxn"] is not None), Decimal(0))
    python = combinar_q5(contratos, situacion_para_consulta(lectura.filas, REGLA_D28, FUENTE_D29), {"00": gasto})
    cypher = consulta_5(solo_lectura)

    def conteos(f):
        return (f.clave, f.situacion, f.momento, f.contratos, f.proveedores, f.proveedores_mxn, f.conjunto)

    assert len(python) == len(cypher) == 6
    distintos = sum(conteos(a) != conteos(b) or abs(a.monto_mxn - b.monto_mxn) > TOLERANCIA
                    or abs(a.gasto_ti_mxn - b.gasto_ti_mxn) > TOLERANCIA for a, b in zip(python, cypher))
    assert distintos == 0, f"{distintos} renglones distintos entre Cypher y Python"


def test_consulta_5_proveedores_en_69b_son_subconjunto_de_proveedores_con_contrato(solo_lectura):
    """Todo :Proveedor con situación en la 69-B tiene contrato (la carga solo crea proveedores desde los contratos) y
    ningún renglón de la consulta 5 cuenta más proveedores que los listados con contrato."""
    huerfanos = consulta(solo_lectura, "MATCH (p:Proveedor) WHERE p.situacion_69b IS NOT NULL "
                                       "AND NOT (p)-[:GANO]->() RETURN count(p) AS n")[0]["n"]
    listados = consulta(solo_lectura, "MATCH (p:Proveedor)-[:GANO]->() WHERE p.situacion_69b IN "
                                      "['Definitivo', 'Presunto'] RETURN count(DISTINCT p) AS n")[0]["n"]
    con_contrato = consulta(solo_lectura, "MATCH (p:Proveedor)-[:GANO]->() RETURN count(DISTINCT p) AS n")[0]["n"]
    assert huerfanos == 0 and listados <= con_contrato
    assert sum(f.proveedores > listados for f in consulta_5(solo_lectura)) == 0


def test_contratos_sin_rfc_de_la_nota_son_los_del_grafo(solo_lectura):
    """El número de la nota de la consulta 5 (contratos de TI sin RFC ni nombre, de la limpieza) es el de los
    :Contrato sin GANO: el cruce con la 69-B no los puede alcanzar."""
    n = consulta(solo_lectura, "MATCH (c:Contrato) WHERE NOT ()-[:GANO]->(c) RETURN count(c) AS n")[0]["n"]
    assert n == sin_rfc(cargar_limpios(LIMPIOS)[0])


def test_fuera_de_ti_no_se_traslapa_con_el_grafo(solo_lectura):
    """Ningún contrato de contratos_69b_fuera_ti.csv está en el grafo (los de TI): los dos conjuntos de la consulta
    5 no se traslapan (T4-1)."""
    ids = sorted({c.id for c in cargar_fuera_ti(LIMPIOS)})
    n = consulta(solo_lectura, "MATCH (c:Contrato) WHERE c.id IN $ids RETURN count(c) AS n", ids=ids)[0]["n"]
    assert n == 0
