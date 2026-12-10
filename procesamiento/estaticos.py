"""Tablas versionadas de datos/estaticos/ que leen el procesamiento y el análisis."""

import csv
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

import yaml

from ingesta.dominios import dominio_registrado, normalizar_san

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


# --- mapa de dependencias a gob.mx (Tarea 5, D31) --------------------------------------------------------------

DEPENDENCIAS = ESTATICOS / "dependencias_gobmx.csv"
Orden = Literal["APF", "estatal", "municipal", "autonomo", "otro"]
EstadoRevision = Literal["propuesta", "revisado"]


@dataclass(frozen=True)
class Dependencia:
    dominio: str  # dominio registrado bajo gob.mx (la llave del mapa: única)
    clave: str  # clave_institucion en APF; EST-<cve_ent>-<siglas>, MUN-<dominio> u OTR-<dominio> en el resto
    siglas: str
    nombre: str
    orden: Orden
    estado_revision: EstadoRevision
    cve_ent: str | None = None  # clave INEGI de la entidad, solo con orden estatal (capa gobmx_estatal, D33)


COLUMNAS_DEPENDENCIAS = ("dominio", "clave", "siglas", "nombre", "orden", "cve_ent", "certificados", "fuente",
                         "estado_revision")
ORDENES = frozenset(get_args(Orden))
ESTADOS_REVISION = frozenset(get_args(EstadoRevision))


def _revisar_dependencia(r: dict[str, str], vistos: set[str]) -> None:
    d = r["dominio"]
    if d in vistos:
        raise ValueError(f"dominio repetido: {d}")
    if normalizar_san(d) != d or dominio_registrado(d) != d:
        raise ValueError(f"dominio no normalizado (minúsculas, sin comodín, dominio registrado): {d!r}")
    if r["orden"] not in ORDENES:
        raise ValueError(f"{d}: orden {r['orden']!r} no es uno de {sorted(ORDENES)}")
    cve = r["cve_ent"]
    if r["orden"] == "estatal" and not (len(cve) == 2 and cve.isdigit() and 1 <= int(cve) <= 32):
        raise ValueError(f"{d}: un estatal lleva cve_ent de dos dígitos entre 01 y 32, no {cve!r}")
    if r["orden"] != "estatal" and cve:
        raise ValueError(f"{d}: cve_ent solo va con orden estatal")
    if r["estado_revision"] not in ESTADOS_REVISION:
        raise ValueError(f"{d}: estado_revision {r['estado_revision']!r} no es propuesta ni revisado")
    if not r["clave"]:
        raise ValueError(f"{d}: clave vacía")
    if r["orden"] == "estatal" and (r["clave"] != (esperada := f"EST-{cve}-{r['siglas']}") or not r["siglas"]):
        raise ValueError(f"{d}: la clave de un estatal es EST-<cve_ent>-<siglas> ({esperada!r}), no {r['clave']!r}")
    vistos.add(d)


def cargar_dependencias(ruta: Path = DEPENDENCIAS, solo_revisadas: bool = True) -> dict[str, Dependencia]:
    """Dominio registrado → dependencia (D31). Revisa todas las filas, también las propuestas; con
    `solo_revisadas`, devuelve solo las que André marcó `revisado` (el resto cae en «Sin dependencia asignada»).

    La llave es el dominio: una institución con dos dominios lleva dos filas con la misma clave. Entre las filas
    revisadas, las que comparten clave deben decir lo mismo de la institución (siglas, nombre, orden y cve_ent),
    porque se cargan como un solo nodo `:Dependencia`; las propuestas no se cargan y no se comparan."""
    with ruta.open(newline="", encoding="utf-8") as f:
        lector = csv.DictReader(f)
        if tuple(lector.fieldnames or ()) != COLUMNAS_DEPENDENCIAS:
            raise ValueError(f"{ruta.name}: las columnas deben ser {','.join(COLUMNAS_DEPENDENCIAS)}")
        filas = list(lector)
    vistos: set[str] = set()
    por_clave: dict[str, tuple[str, tuple[str, str, str, str]]] = {}
    salida = {}
    for r in filas:
        _revisar_dependencia(r, vistos)
        if r["estado_revision"] == "revisado":
            datos = (r["siglas"], r["nombre"], r["orden"], r["cve_ent"])
            primero, previos = por_clave.setdefault(r["clave"], (r["dominio"], datos))
            if previos != datos:
                raise ValueError(f"la clave {r['clave']!r} lleva siglas, nombre, orden o cve_ent distintos en "
                                 f"{primero} y en {r['dominio']}")
        if not solo_revisadas or r["estado_revision"] == "revisado":
            salida[r["dominio"]] = Dependencia(r["dominio"], r["clave"], r["siglas"], r["nombre"], r["orden"],
                                               r["estado_revision"], r["cve_ent"] or None)
    return salida
