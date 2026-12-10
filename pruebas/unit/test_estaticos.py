"""Tablas estáticas versionadas (Plan 3, Tarea 2): población del Censo 2020 por entidad."""

from pathlib import Path

import yaml

from procesamiento.estaticos import cargar_poblacion

ESTADOS = Path(__file__).resolve().parents[2] / "datos" / "estaticos" / "estados.yaml"


def test_poblacion_32_entidades_suma_126014024():
    p = cargar_poblacion()
    claves = {e["clave"] for e in yaml.safe_load(ESTADOS.read_text())["estados"]}
    assert len(p) == 32 and set(p) == claves
    assert sum(p.values()) == 126_014_024
    assert p["09"] == 9_209_944 and p["15"] == 16_992_418 and p["06"] == 731_391
