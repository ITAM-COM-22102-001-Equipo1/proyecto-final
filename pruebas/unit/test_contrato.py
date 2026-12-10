import copy
import json
from pathlib import Path

import pytest

from analisis.contrato import Prohibidos, despejes, validar, vocabulario_base
from pruebas.ficticios import DOMINIO_UNO, PROVEEDOR_UNO, RFC_UNO

EJEMPLO = Path(__file__).resolve().parents[2] / "publico" / "agregados.ejemplo.json"
PROHIBIDOS = Prohibidos(dominios=frozenset({DOMINIO_UNO}), rfc=frozenset({RFC_UNO}),
                        nombres=frozenset({PROVEEDOR_UNO}))


@pytest.fixture
def doc():
    return json.loads(EJEMPLO.read_text())


def _con_nota(doc: dict, texto: str) -> dict:
    otro = copy.deepcopy(doc)
    otro["notas"].append({"id": "prueba", "texto": texto})
    return otro


def _textos(nodo):
    """Todos los pares (clave, valor) de cadenas del documento."""
    if isinstance(nodo, dict):
        for k, v in nodo.items():
            if isinstance(v, str):
                yield k, v
            yield from _textos(v)
    elif isinstance(nodo, list):
        for v in nodo:
            yield from _textos(v)


def test_ejemplo_sintetico_es_valido(doc):
    assert validar(doc) == []
    assert doc["sintetico"] is True


def test_esquema_rechaza_conteo_3(doc):
    doc["consulta_1"]["total"] = 3
    problemas = validar(doc)
    assert problemas and any("consulta_1" in p for p in problemas)


def test_validar_detecta_dominio_rfc_y_prohibidos(doc):
    con_fugas = _con_nota(_con_nota(doc, f"visto en {DOMINIO_UNO}"), f"proveedor {RFC_UNO}")
    con_fugas["consulta_4"][0]["dependencia"] = PROVEEDOR_UNO
    vocabulario = {**vocabulario_base(), "dependencia": vocabulario_base()["dependencia"] | {PROVEEDOR_UNO}}
    assert len(validar(con_fugas, PROHIBIDOS, vocabulario)) == 3
    assert validar(_con_nota(doc, "subdominios *.gob.mx"), PROHIBIDOS) == []
    assert len(validar(_con_nota(doc, "subdominios de sat.gob.mx"), PROHIBIDOS)) == 1


def test_nota_con_nombre_de_archivo_falla(doc):
    assert len(validar(_con_nota(doc, "sale de agregados.json"))) == 1


def test_validar_rechaza_fraude_y_campana_sin_candidato(doc):
    assert len(validar(_con_nota(doc, "campaña de fraude"))) == 2
    assert validar(_con_nota(doc, "candidatos a campaña")) == []
    assert validar(_con_nota(doc, "una señal no es fraude confirmado")) == []


def test_ca_fuera_del_vocabulario_falla(doc):
    doc["consulta_3"][0]["ca"] = "CA Inventada"
    problemas = validar(doc)
    assert len(problemas) == 1 and "consulta_3" in problemas[0]


def test_sin_mapa_es_vocabulario_de_ca(doc):
    """La CA de un CN sin fila en emisores.csv se llama como el nodo `:CA` que arma la carga; el export no puede
    fallar por ella, sea sintético o real."""
    from procesamiento.cargar_neo4j import SIN_MAPA

    doc["consulta_3"][0]["ca"] = SIN_MAPA
    assert validar(doc) == []
    doc["sintetico"] = False
    assert not any(p.startswith("consulta_3[0].ca") for p in validar(doc))


def test_ejemplo_no_nombra_ca_ni_dependencias_reales(doc):
    assert doc["notas"][0]["texto"].startswith("DATOS SINTÉTICOS: ninguna cifra de este archivo es real")
    for clave, valor in _textos(doc):
        if clave == "nombre":
            assert valor.endswith(" (sintético)"), valor
        if clave == "ca":
            assert valor.startswith("CA de ejemplo ") or valor == "Otras", valor
        if clave == "dependencia":
            assert valor.startswith("Dependencia de ejemplo ") or valor in ("Nacional", "Otras",
                                                                            "Sin dependencia asignada"), valor
        if clave == "siglas":
            assert valor.startswith("EJ"), valor


def test_real_no_trae_rastros_del_ejemplo(doc):
    doc["sintetico"] = False
    problemas = validar(doc)
    assert any("sintético" in p for p in problemas)
    # Las CA y dependencias de ejemplo solo valen con `sintetico: true`.
    assert all("sintético" in p or "vocabulario cerrado" in p for p in problemas)


def test_ninguna_celda_se_despeja_en_el_ejemplo(doc):
    assert despejes(doc) == []


def test_despejes_encuentra_cada_inciso(doc):
    fila = doc["estados"]["filas"][0]
    # (1) una sola parte oculta con el total visible
    uno = copy.deepcopy(doc)
    uno["estados"]["filas"][0].update(nivel1="<5", nivel2=20, total=23, por_100k=None)
    assert any("estados.filas[0]" in p for p in despejes(uno))
    # (2) resto forzado: dos «<5» que suman 2
    dos = copy.deepcopy(doc)
    dos["consulta_1"]["por_tamano"] = [{"rango": "3", "n": "<5"}, {"rango": "4-5", "n": "<5"},
                                       {"rango": "6+", "n": 20}]
    dos["consulta_1"]["total"] = 22
    assert any("consulta_1.total" in p for p in despejes(dos))
    # (3) una tasa visible con su conteo oculto
    tres = copy.deepcopy(doc)
    tres["estados"]["filas"][0].update(nivel1="<5", nivel2="<5", total="<5", por_100k=0.1)
    assert any("por_100k" in p for p in despejes(tres))
    assert fila == doc["estados"]["filas"][0]
