"""Mapa por estado: niveles 1 y 2, desglose por servicio y capa de `gob_mx` estatal (Plan 3, Tarea 7; spec §5.6b).

Muestra a qué estado **apuntan** las señales, no desde dónde operan. Cuenta cada dominio con señal una vez, aunque
traiga varias marcas o varios certificados (la unidad del plan). El nivel y el estado salen de las columnas
`nivel_atribucion` y `estado` que escribe el detector: nivel 1 imita un portal estatal, nivel 2 nombra un estado
junto con un servicio estatal y el nivel 3 no se atribuye (va a `sin_estado`). Las menciones no cuentan.

La capa `gobmx_estatal` (D33, capa aparte) cuenta los subdominios de `gob_mx` (FQDN distintos, sin `*.`) bajo un
dominio que el mapa revisado de dependencias da como estatal, por su `cve_ent`. No es una señal y no se suma al mapa.

Solo cuenta: no imprime nada y no devuelve dominios.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml

from ingesta.dominios import normalizar_san
from procesamiento.estaticos import ESTATICOS, Dependencia
from procesamiento.senales import CertGobMx, SenalCompleta

ESTADOS = ESTATICOS / "estados.yaml"
SERVICIO = "servicio_estatal:"  # prefijo de la clave de evidencia que escribe el detector
NIVELES_CON_ESTADO = (1, 2)


@dataclass(frozen=True)
class FilaEstado:
    cve: str
    nombre: str
    nivel1: int
    nivel2: int


@dataclass(frozen=True)
class MapaEstados:
    filas: list[FilaEstado]  # las 32 entidades, por clave INEGI, aunque den 0
    sin_estado: int  # dominios con señal de nivel 3 (o sin una entidad válida)
    menciones_excluidas: int  # dominios que solo aparecen como mención
    por_servicio: dict[str, int]  # servicio estatal → dominios con señal (un servicio por dominio)
    gobmx_estatal: dict[str, int]  # cve_ent → subdominios de gob_mx de dependencias estatales


def catalogo_estados(ruta: Path = ESTADOS) -> tuple[dict[str, str], tuple[str, ...]]:
    """(clave INEGI → nombre de la entidad, servicios estatales), de `datos/estaticos/estados.yaml`."""
    datos = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    entidades = {str(e["clave"]): e["nombre"] for e in datos["estados"]}
    return dict(sorted(entidades.items())), tuple(datos["servicios_estatales"])


def mapa(senales: Iterable[SenalCompleta], gob_mx: list[CertGobMx], dependencias: dict[str, Dependencia],
         estados: Path = ESTADOS) -> MapaEstados:
    """El mapa con cada dominio con señal una vez.

    - Atribución: entre las filas «senal» del dominio, la más fuerte (nivel 1 antes que 2) con una entidad del
      catálogo; si ninguna, el dominio va a `sin_estado`. Hoy el detector da el mismo estado y nivel en todas las
      filas de un dominio; esto solo decide si algún día no.
    - Servicio: de las claves `servicio_estatal:<servicio>` de `evidencia` de cualquiera de sus filas «senal»; si
      trae más de uno, el primero en orden alfabético, para que `por_servicio` sume dominios distintos.
    - Menciones: los dominios que no tienen ninguna fila «senal».
    """
    entidades, servicios = catalogo_estados(estados)
    atribucion: dict[str, tuple[int, str] | None] = {}
    servicio_de: dict[str, set[str]] = {}
    mencionados: set[str] = set()
    for s in senales:
        if s.nivel == "mencion":
            mencionados.add(s.dominio)
            continue
        actual = atribucion.setdefault(s.dominio, None)
        if s.nivel_atribucion in NIVELES_CON_ESTADO and s.estado in entidades:
            nueva = (s.nivel_atribucion, s.estado)
            if actual is None or nueva < actual:
                atribucion[s.dominio] = nueva
        servicio_de.setdefault(s.dominio, set()).update(
            k.removeprefix(SERVICIO) for k in s.evidencia if k.startswith(SERVICIO))

    nivel1 = dict.fromkeys(entidades, 0)
    nivel2 = dict.fromkeys(entidades, 0)
    sin_estado = 0
    for valor in atribucion.values():
        if valor is None:
            sin_estado += 1
        elif valor[0] == 1:
            nivel1[valor[1]] += 1
        else:
            nivel2[valor[1]] += 1

    por_servicio = dict.fromkeys(servicios, 0)
    for encontrados in servicio_de.values():
        if encontrados:
            elegido = min(encontrados)
            por_servicio[elegido] = por_servicio.get(elegido, 0) + 1

    estatales = {d: dep.cve_ent for d, dep in dependencias.items() if dep.orden == "estatal" and dep.cve_ent}
    subdominios: dict[str, set[str]] = {}
    for g in gob_mx:
        cve = estatales.get(g.dominio_registrado)
        if cve is not None and (fqdn := normalizar_san(g.fqdn)) is not None:
            subdominios.setdefault(cve, set()).add(fqdn)
    gobmx_estatal = {cve: len(subdominios.get(cve, ())) for cve in entidades}

    return MapaEstados(
        filas=[FilaEstado(cve, nombre, nivel1[cve], nivel2[cve]) for cve, nombre in entidades.items()],
        sin_estado=sin_estado,
        menciones_excluidas=len(mencionados - set(atribucion)),
        por_servicio=por_servicio,
        gobmx_estatal=gobmx_estatal)
