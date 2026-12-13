"""El modelo del grafo cargado en el Neo4j de producción (Plan 3, Tarea 6, Step 4).

Se corren EN LA VM, con la base en solo lectura y después de `python -m procesamiento.cargar_neo4j`:

    docker compose --profile analisis up -d --wait neo4j
    ~/.local/bin/uv run --env-file .env pytest -m neo4j pruebas/integracion_neo4j -v

Solo afirman conteos y booleanos: ningún dominio, RFC ni nombre sale en un mensaje de error.
"""

from pathlib import Path

import pytest

from analisis.supresion import celda
from deteccion.catalogo import cargar_catalogo
from procesamiento.campanas import EXCLUSIONES, MAX_DOMINIOS_POR_CERT, MAX_DOMINIOS_POR_LLAVE, REGLA_RECUENTO
from procesamiento.cargar_neo4j import (CARGA, CLAVE_PROVEEDOR, CLAVES, CON_CELDA, ETIQUETAS, FUENTE_D29, REGLA_D28,
                                        RELACIONES, RFC_MORAL, _sha256, leer_conteos_reporte, version_codigo)
from procesamiento.emisores import EMISORES
from procesamiento.estaticos import DEPENDENCIAS
from pruebas.integracion_neo4j.test_neo4j_acceso import RESTRICCIONES

RESULTADOS = Path(__file__).resolve().parents[1] / "resultados"


def consulta(driver, cypher: str, **parametros) -> list:
    return driver.execute_query(cypher, parametros, database_="neo4j").records


def test_modelo_cargado_tiene_cada_etiqueta(solo_lectura):
    vacias = [e for e in ETIQUETAS if consulta(solo_lectura, f"MATCH (n:{e}) RETURN count(n) > 0 AS hay")[0]["hay"]
              is not True]
    assert vacias == [], f"etiquetas sin nodos: {vacias}"


def test_restricciones_del_modelo(solo_lectura):
    assert len(RESTRICCIONES) == 10
    assert {e[0]: p[0] for e, p in RESTRICCIONES.values()} == CLAVES
    registros = consulta(solo_lectura, "SHOW CONSTRAINTS YIELD name, type, labelsOrTypes, properties "
                                       "RETURN name, type, labelsOrTypes, properties")
    actuales = {r["name"]: (r["type"], r["labelsOrTypes"], r["properties"]) for r in registros}
    faltan = [n for n, (et, pr) in RESTRICCIONES.items() if actuales.get(n) != ("UNIQUENESS", et, pr)]
    assert faltan == [], f"aplica infra/neo4j/esquema.cypher con la base en escritura; faltan: {faltan}"


def test_cada_imita_apunta_a_una_marca_del_catalogo(solo_lectura):
    ids = [m.id for m in cargar_catalogo().marcas]
    r = consulta(solo_lectura, "MATCH (:Dominio)-[i:IMITA]->(m:Marca) "
                               "RETURN count(i) AS imita, sum(CASE WHEN m.nombre IN $ids THEN 0 ELSE 1 END) AS fuera",
                 ids=ids)[0]
    assert r["imita"] > 0 and r["fuera"] == 0
    sueltas = consulta(solo_lectura, "MATCH (m:Marca) WHERE NOT m.nombre IN $ids RETURN count(m) AS n", ids=ids)
    assert sueltas[0]["n"] == 0


def test_ningun_proveedor_con_rfc_de_13(solo_lectura):
    # D39 (a), decidida por André el 13-dic: con el RFC en claro, toda clave de :Proveedor tiene el patrón completo de
    # persona moral (12), no solo su largo. `=~` de Cypher compara la cadena entera.
    r = consulta(solo_lectura, f"MATCH (p:Proveedor) RETURN count(p) AS total, "
                               f"sum(CASE WHEN p.{CLAVE_PROVEEDOR} =~ $moral THEN 0 ELSE 1 END) AS otros",
                 moral=RFC_MORAL.pattern)[0]
    assert r["total"] > 0 and r["otros"] == 0


def test_apice_gob_mx_no_es_dominio(solo_lectura):
    r = consulta(solo_lectura, "MATCH (d:Dominio {nombre: 'gob.mx'}) RETURN count(d) AS n")[0]
    assert r["n"] == 0


def _ultimo_reporte() -> Path:
    reportes = sorted(RESULTADOS.glob("*-carga-neo4j.md"))
    if not reportes:
        pytest.fail("no hay pruebas/resultados/*-carga-neo4j.md: corre antes procesamiento.cargar_neo4j")
    return reportes[-1]


def test_conteos_de_la_base_coinciden_con_el_reporte(solo_lectura):
    """Por etiqueta y por relación, lo que hay en la base es lo que dice el último reporte de carga (Proveedor y
    EN_69B comparados por la celda, como salen en el reporte)."""
    reporte = leer_conteos_reporte(_ultimo_reporte().read_text())
    assert set(reporte) == set(ETIQUETAS) | set(RELACIONES)
    base = {e: consulta(solo_lectura, f"MATCH (n:{e}) RETURN count(n) AS n")[0]["n"] for e in ETIQUETAS}
    base |= {t: consulta(solo_lectura, f"MATCH ()-[r:{t}]->() RETURN count(r) AS n")[0]["n"] for t in RELACIONES}
    distintos = [k for k, n in base.items() if (celda(n) if k in CON_CELDA else n) != reporte[k]]
    assert distintos == [], f"la base no coincide con el reporte en: {distintos}"


def test_grafo_cargado_con_la_configuracion_actual(solo_lectura):
    """`:Carga` dice con qué archivos y opciones se calcularon los valores que dependen de una decisión: si alguno
    cambió desde la carga, hay que recargar antes de consultar."""
    [r] = consulta(solo_lectura, "MATCH (c:Carga {id: $id}) RETURN c", id=CARGA)
    c = dict(r["c"])
    actual = {"sha256_exclusiones_wcc": _sha256(EXCLUSIONES), "sha256_emisores": _sha256(EMISORES),
              "sha256_dependencias": _sha256(DEPENDENCIAS), "max_dominios_por_cert": MAX_DOMINIOS_POR_CERT,
              "max_dominios_por_llave": MAX_DOMINIOS_POR_LLAVE, "regla_recuento": REGLA_RECUENTO,
              "umbral": cargar_catalogo().reglas.umbral,
              "regla_d28": REGLA_D28, "fuente_d29": FUENTE_D29, "version_codigo": version_codigo()}
    distintos = [k for k, v in actual.items() if c.get(k) != v]
    assert distintos == [], f"el grafo se cargó con otra configuración; recarga con --reemplazar: {distintos}"
    assert c.get("hasta") is not None


def test_cada_llave_dice_si_es_compartida(solo_lectura):
    """D32/D37: toda :Llave trae `compartida` (booleano, del conjunto calculado antes del recuento)."""
    r = consulta(solo_lectura, "MATCH (l:Llave) RETURN count(l) AS total, "
                               "sum(CASE WHEN l.compartida IN [true, false] THEN 0 ELSE 1 END) AS sin_bandera")[0]
    assert r["total"] > 0 and r["sin_bandera"] == 0
