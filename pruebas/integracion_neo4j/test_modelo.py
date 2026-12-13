"""El modelo del grafo cargado en el Neo4j de producción (Plan 3, Tarea 6, Step 4).

Se corren EN LA VM, con la base en solo lectura y después de `python -m procesamiento.cargar_neo4j`:

    docker compose --profile analisis up -d --wait neo4j
    ~/.local/bin/uv run --env-file .env pytest -m neo4j pruebas/integracion_neo4j -v

Solo afirman conteos y booleanos: ningún dominio, RFC ni nombre sale en un mensaje de error.
"""

from datetime import timezone
from pathlib import Path

import pytest

from analisis.consultas import cargar_regimenes
from analisis.supresion import celda
from deteccion.catalogo import cargar_catalogo
from procesamiento.campanas import EXCLUSIONES
from procesamiento.cargar_neo4j import (CARGA, CLAVE_PROVEEDOR, CLAVES, CON_CELDA, ETIQUETAS, RELACIONES, RFC_MORAL,
                                        configuracion_carga, diferencias_carga, leer_conteos_reporte)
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
    cambió desde la carga, hay que recargar antes de consultar. Es la misma comparación que hace el CLI de
    `analisis.consultas` (`diferencias_carga`), que además compara `hasta` con su --hasta."""
    [r] = consulta(solo_lectura, "MATCH (c:Carga {id: $id}) RETURN c", id=CARGA)
    c = dict(r["c"])
    actual = configuracion_carga(EMISORES, DEPENDENCIAS, EXCLUSIONES, cargar_catalogo().reglas.umbral)
    actual["desde"] = cargar_regimenes()[0].desde  # --desde de la carga = desde del primer régimen
    distintos = diferencias_carga(c, actual)
    assert distintos == [], f"el grafo se cargó con otra configuración; recarga con --reemplazar: {distintos}"
    assert c.get("hasta") is not None


def test_ninguna_senal_antes_del_desde_de_la_carga(solo_lectura):
    """`--desde` corta las señales: ninguna IMITA ni ningún certificado con señal es anterior al primer régimen (los
    certificados de gob_mx sí pueden serlo: la consulta 4 tiene su propia ventana)."""
    desde = cargar_regimenes()[0].desde.astimezone(timezone.utc)
    r = consulta(solo_lectura, "OPTIONAL MATCH ()-[i:IMITA]->() WHERE i.detectado_en < $desde "
                               "WITH count(i) AS imita "
                               "OPTIONAL MATCH (x:Certificado {con_senal: true}) WHERE x.not_before < $desde "
                               "RETURN imita, count(x) AS certs", desde=desde)[0]
    assert (r["imita"], r["certs"]) == (0, 0), f"{r['imita']} IMITA y {r['certs']} certificados antes del régimen"


def test_ningun_certificado_con_senal_lleva_san_de_gobmx(solo_lectura):
    """Decidido por André el 13-dic: una señal cuyo certificado trae un SAN de gob.mx cuenta como mención
    («probablemente oficial»), así que su certificado no queda `con_senal`. La excepción es una señal cuyo dominio
    propio está bajo gob.mx (la regla no la toca)."""
    r = consulta(solo_lectura, "MATCH (c:Certificado {con_senal: true}) "
                               "WHERE any(f IN c.fqdns WHERE f ENDS WITH '.gob.mx') "
                               "AND NOT EXISTS { (c)<-[:EN_CERT]-(d:Dominio {senal: true}) "
                               "WHERE d.nombre ENDS WITH '.gob.mx' } "
                               "RETURN count(c) AS n")[0]
    assert r["n"] == 0, f"{r['n']} certificados con señal y un SAN de gob.mx"


def test_cada_llave_dice_si_es_compartida(solo_lectura):
    """D32/D37: toda :Llave trae `compartida` (booleano, del conjunto calculado antes del recuento)."""
    r = consulta(solo_lectura, "MATCH (l:Llave) RETURN count(l) AS total, "
                               "sum(CASE WHEN l.compartida IN [true, false] THEN 0 ELSE 1 END) AS sin_bandera")[0]
    assert r["total"] > 0 and r["sin_bandera"] == 0
