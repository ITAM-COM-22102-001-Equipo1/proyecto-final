"""Tablas versionadas de datos/estaticos/ que leen el procesamiento y el análisis."""

import csv
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ESTATICOS = RAIZ / "datos" / "estaticos"
POBLACION = ESTATICOS / "poblacion_censo2020.csv"


def cargar_poblacion(ruta: Path = POBLACION) -> dict[str, int]:
    """Clave INEGI de dos dígitos → población total del Censo de Población y Vivienda 2020."""
    with ruta.open(newline="", encoding="utf-8") as f:
        return {fila["cve_ent"]: int(fila["pob_2020"]) for fila in csv.DictReader(f)}
