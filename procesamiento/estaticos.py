"""Tablas versionadas de datos/estaticos/ que leen el procesamiento y el análisis."""

import csv
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[1]
ESTATICOS = RAIZ / "datos" / "estaticos"
POBLACION = ESTATICOS / "poblacion_censo2020.csv"
FILTRO_TI = ESTATICOS / "contratos_ti.yaml"


def cargar_poblacion(ruta: Path = POBLACION) -> dict[str, int]:
    """Clave INEGI de dos dígitos → población total del Censo de Población y Vivienda 2020."""
    with ruta.open(newline="", encoding="utf-8") as f:
        return {fila["cve_ent"]: int(fila["pob_2020"]) for fila in csv.DictReader(f)}


def sin_acentos(texto: str) -> str:
    """Minúsculas, sin acentos ni tildes, con los espacios colapsados («Cómputo  Año» → «computo ano»)."""
    plano = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(plano.lower().split())


@dataclass(frozen=True)
class FiltroTI:
    partidas: frozenset[str]
    palabras: tuple[str, ...]  # ya sin acentos y en minúsculas
    usar_descripcion: bool  # D30 (i): si las palabras también se buscan en la descripción


def cargar_filtro_ti(ruta: Path = FILTRO_TI) -> FiltroTI:
    """Partidas del spec §5.4 y palabras clave de contratos_ti.yaml (D30)."""
    datos = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    if not isinstance(datos.get("usar_descripcion"), bool):
        raise ValueError(f"{ruta.name}: usar_descripcion debe ser true o false")
    return FiltroTI(frozenset(str(p) for p in datos["partidas"]),
                    tuple(sin_acentos(p) for p in datos["palabras"]), datos["usar_descripcion"])
