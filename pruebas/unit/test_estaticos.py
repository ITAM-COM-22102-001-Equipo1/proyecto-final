"""Tablas estáticas versionadas (Plan 3): población del Censo 2020 por entidad (Tarea 2) y mapa de dependencias a
gob.mx (Tarea 5). Los dominios de las pruebas del mapa son inventados (`zq…`) o portales estatales oficiales."""

import csv
from pathlib import Path

import pytest
import yaml

from procesamiento.estaticos import DEPENDENCIAS, Dependencia, cargar_dependencias, cargar_poblacion

ESTADOS = Path(__file__).resolve().parents[2] / "datos" / "estaticos" / "estados.yaml"


def test_poblacion_32_entidades_suma_126014024():
    p = cargar_poblacion()
    claves = {e["clave"] for e in yaml.safe_load(ESTADOS.read_text())["estados"]}
    assert len(p) == 32 and set(p) == claves
    assert sum(p.values()) == 126_014_024
    assert p["09"] == 9_209_944 and p["15"] == 16_992_418 and p["06"] == 731_391


# --- mapa de dependencias a gob.mx (Tarea 5) ------------------------------------------------------------------

COLUMNAS = "dominio,clave,siglas,nombre,orden,cve_ent,certificados,fuente,estado_revision".split(",")
APF = dict(dominio="zq1.gob.mx", clave="06ZQ1", siglas="ZQ1", nombre="Instituto Ficticio Uno", orden="APF",
           cve_ent="", certificados="7", fuente="siglas", estado_revision="revisado")
EST = dict(dominio="jalisco.gob.mx", clave="EST-14-JALISCO", siglas="JALISCO", nombre="Jalisco", orden="estatal",
           cve_ent="14", certificados="5", fuente="estados.yaml", estado_revision="propuesta")
OTR = dict(dominio="zq2.gob.mx", clave="OTR-zq2.gob.mx", siglas="", nombre="", orden="otro", cve_ent="",
           certificados="1", fuente="", estado_revision="propuesta")


def _csv(tmp_path, *filas):
    ruta = tmp_path / "dependencias_gobmx.csv"
    with ruta.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLUMNAS)
        w.writeheader()
        w.writerows(filas)
    return ruta


def test_dependencias_dominio_unico_y_normalizado(tmp_path):
    with pytest.raises(ValueError, match="repetido"):
        cargar_dependencias(_csv(tmp_path, APF, {**OTR, "dominio": APF["dominio"]}), solo_revisadas=False)
    for malo in ("ZQ1.gob.mx", "www.zq1.gob.mx", "gob.mx", "*.zq1.gob.mx", " zq1.gob.mx"):
        with pytest.raises(ValueError, match="normalizado"):
            cargar_dependencias(_csv(tmp_path, {**APF, "dominio": malo}), solo_revisadas=False)


def test_dependencias_orden_valido_y_cve_ent_solo_estatal(tmp_path):
    assert set(cargar_dependencias(_csv(tmp_path, APF, EST, OTR), solo_revisadas=False)) == {
        "zq1.gob.mx", "jalisco.gob.mx", "zq2.gob.mx"}
    for malo, mensaje in (({**APF, "orden": "federal"}, "orden"), ({**APF, "cve_ent": "14"}, "cve_ent"),
                          ({**EST, "cve_ent": ""}, "cve_ent"), ({**EST, "cve_ent": "33"}, "cve_ent"),
                          ({**EST, "cve_ent": "9"}, "cve_ent"), ({**OTR, "estado_revision": "ok"}, "estado_revision")):
        with pytest.raises(ValueError, match=mensaje):
            cargar_dependencias(_csv(tmp_path, malo), solo_revisadas=False)


def test_dependencias_clave_coherente(tmp_path):
    """Ruling contra el plan (antes test_dependencias_clave_unica): la llave del mapa es el dominio; varias filas
    pueden compartir clave (una institución con dos dominios) si dicen lo mismo de ella."""
    dos = {**APF, "dominio": "zq1bis.gob.mx"}
    deps = cargar_dependencias(_csv(tmp_path, APF, dos))
    assert {d: x.clave for d, x in deps.items()} == {"zq1.gob.mx": "06ZQ1", "zq1bis.gob.mx": "06ZQ1"}
    for campo, valor in (("siglas", "ZQ9"), ("nombre", "Instituto Ficticio Nueve"), ("orden", "autonomo")):
        with pytest.raises(ValueError, match="06ZQ1"):
            cargar_dependencias(_csv(tmp_path, APF, {**dos, campo: valor}))
    with pytest.raises(ValueError, match="clave"):
        cargar_dependencias(_csv(tmp_path, {**APF, "clave": ""}), solo_revisadas=False)
    # Una propuesta que no cuadra no se carga y no estorba (André la corrige al revisarla).
    assert set(cargar_dependencias(_csv(tmp_path, APF, {**dos, "nombre": "Otro", "estado_revision": "propuesta"}))) \
        == {"zq1.gob.mx"}


def test_clave_estatal_lleva_cve_ent_y_siglas(tmp_path):
    [d] = cargar_dependencias(_csv(tmp_path, EST), solo_revisadas=False).values()
    assert d.cve_ent == "14"
    [d] = cargar_dependencias(_csv(tmp_path, APF), solo_revisadas=False).values()
    assert d.cve_ent is None
    for clave in ("JALISCO", "EST-15-JALISCO", "EST-14-JAL", "EST-14-"):
        with pytest.raises(ValueError, match="EST-14-JALISCO"):
            cargar_dependencias(_csv(tmp_path, {**EST, "clave": clave}), solo_revisadas=False)


def test_solo_revisadas_ignora_propuestas(tmp_path):
    ruta = _csv(tmp_path, APF, EST, OTR)
    assert cargar_dependencias(ruta) == {
        "zq1.gob.mx": Dependencia("zq1.gob.mx", "06ZQ1", "ZQ1", "Instituto Ficticio Uno", "APF", "revisado", None)}
    assert len(cargar_dependencias(ruta, solo_revisadas=False)) == 3


def test_dependencias_reales_cargan():
    """El CSV real lo genera la semilla en la VM (Tarea 5 Step 2): hasta entonces esta prueba falla."""
    deps = cargar_dependencias(DEPENDENCIAS, solo_revisadas=False)
    assert deps and all(d.dominio.endswith(".gob.mx") for d in deps.values())
