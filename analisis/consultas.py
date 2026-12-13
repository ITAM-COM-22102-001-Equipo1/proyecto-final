"""Consultas 1 a 4 y mapa por estado (Plan 3, Tareas 7 y 8; spec §5.4, §5.5 y §5.6b).

    ~/.local/bin/uv run --env-file .env python -m analisis.consultas --regimenes analisis/regimenes.yaml \\
        --desde-gobmx 2026-11-21 --hasta 2026-12-16T15:00Z --privado datos/privado/consultas.json

- Consulta 1 (Neo4j + GDS): candidatos a campaña = componentes conexos (WCC) de la proyección de dominios que
  comparten certificado o llave (`analisis/consultas.cypher`). `motor="python"` es el plan B: lee la misma
  proyección y la une con `procesamiento.campanas.componentes`. Los dos motores dejan fuera las `:Llave
  {compartida: true}` (D32/D37: el tope de 10, contado al cargar sobre lo leído y antes del recuento) y no vuelven a
  contar dominios por llave en el grafo (`max_por_llave=None`; el parámetro queda para medir).
- Consulta 2 (Cassandra): dominios distintos con señal por marca y día UTC, dentro de cada régimen (D38, decidida
  por André el 13-dic: día a día). Cuenta lo mismo que `marcas_por_dia`, que lo calcula en memoria.
- Recuento (D32/D37 y la regla de gob.mx del 13-dic): el CLI lo aplica una vez sobre las filas leídas
  (`procesamiento.campanas.aplicar_recuento`) antes de `separar`, del mapa y de `marcas_por_dia`, y la consulta 2
  lo aplica con el mismo conjunto de llaves a lo que lee. Lo rebajado (por llave compartida o porque el certificado
  trae un SAN de gob.mx, «probablemente oficial») cuenta como mención.
- Consulta 3 (Neo4j + Cassandra): certificados con señal por CA frente a las entradas `precert` de esa CA (por
  operador de log, sumando sus tramos de vencimiento; se toma el operador con más).
- Consulta 4 (Neo4j): por dependencia APF, subdominios gob.mx con certificado nuevo en la ventana de gob_mx
  (--desde-gobmx → --hasta) junto a sus contratos de TI de 2023 a 2026 (`FilaQ4`). Los dominios sin fila revisada
  (D31) van a «Sin dependencia asignada»; los estatales, a la capa gobmx_estatal del mapa.
- Mapa por estado: `analisis.estados.mapa`.

Las series nunca unen dos regímenes (`analisis/regimenes.yaml`, D38). Todo se guarda crudo (enteros sin suprimir)
en `datos/privado/consultas.json`: los reportes versionados salen de `exportar_agregados.armar`, ya suprimidos,
nunca de aquí. Por pantalla solo salen conteos (por la celda) y la ruta del archivo privado.

El CLI se detiene sin escribir si `(:Carga {id: "actual"})` no coincide con la corrida
(`procesamiento.cargar_neo4j.diferencias_carga`: archivos de decisión, topes, regla del recuento, umbral, código,
`desde` = el del primer régimen y `hasta` = --hasta), o si --hasta está en el futuro.
"""

import argparse
import json
import os
import re
import sys
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

import yaml

from analisis.contrato import RAIZ, SIN_DEPENDENCIA
from analisis.estados import FilaEstado, MapaEstados, mapa
from analisis.supresion import celda, mediana_publicable
from deteccion.catalogo import Catalogo, cargar_catalogo
from deteccion.tasa_base import _utc
from procesamiento.campanas import (EXCLUSIONES, EXCLUIR_LLAVES_DE_EXCLUIDOS, MAX_DOMINIOS_POR_CERT,
                                    MAX_DOMINIOS_POR_LLAVE, REGLA_RECUENTO, UMBRAL_REVISION, Arista,
                                    aplicar_recuento, aristas, cargar_exclusiones, componentes, se_rebaja,
                                    se_rebaja_por_gobmx)
from procesamiento.cargar_neo4j import URI, configuracion_carga, diferencias_carga, hasta_utc
from procesamiento.emisores import EMISORES, leer_mapa
from procesamiento.estaticos import DEPENDENCIAS, Dependencia, cargar_dependencias
from procesamiento.senales import (Cobertura, SenalCompleta, cobertura, leer_gob_mx, leer_senales_completas, limpiar,
                                   separar)

ANALISIS = Path(__file__).resolve().parent
CYPHER = ANALISIS / "consultas.cypher"
CQL = ANALISIS / "consultas.cql"
REGIMENES = ANALISIS / "regimenes.yaml"
REVISION = ANALISIS / "revision_componentes.yaml"
PREGUNTAS = ANALISIS / "preguntas.yaml"
PRIVADO = RAIZ / "datos" / "privado"
BASE = "neo4j"

_LIMITES = ((3, 4), (5, 9), (10, 49), (50, 199), (UMBRAL_REVISION, None))
VEREDICTOS = frozenset({"candidata", "artefacto"})
MIN_ENTRADAS_Q3 = 100_000  # con menos entradas `precert` en el denominador, `por_millon` es None
_ID = re.compile(r"[a-z0-9][a-z0-9_.:-]*")  # el patrón `id` del esquema de agregados.json
_ENCABEZADO = re.compile(r"(?://|--)\s*([a-z0-9_]+):\s*")
_TRAMO = re.compile(r"(?P<operador>.+?)(?P<tramo>\d{4}(?:h[12])?)")  # elephant2027h1 → elephant, 2027h1
# D32/D37: el tope por llave se aplica al cargar (`:Llave.compartida`); en el grafo no se vuelve a contar, porque las
# filas rebajadas a mención ya no están y una llave cortada podría quedar bajo el tope. Solo para medir.
MAX_POR_LLAVE_EN_GRAFO: int | None = None


def cargar_bloques(ruta: Path) -> dict[str, str]:
    """Separa un archivo de consultas por sus líneas `// nombre:` (Cypher) o `-- nombre:` (CQL). Lo que va antes del
    primer bloque es el encabezado del archivo y no se devuelve. Un nombre repetido es un error."""
    bloques: dict[str, list[str]] = {}
    actual = None
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        if m := _ENCABEZADO.fullmatch(linea.strip()):
            actual = m.group(1)
            if actual in bloques:
                raise ValueError(f"{ruta.name}: el bloque {actual!r} está repetido")
            bloques[actual] = []
        elif actual is not None:
            bloques[actual].append(linea)
    return {k: "\n".join(v).strip() for k, v in bloques.items()}


# --- regímenes (D38) ------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Regimen:
    id: str
    desde: datetime
    hasta: datetime | None  # None = abierto; la corrida lo cierra con su --hasta (`cerrar_regimenes`)
    detector_version: str
    logs: tuple[str, ...]


def _fecha_utc(valor: object, campo: str, rid: str) -> datetime:
    texto = valor.isoformat() if isinstance(valor, datetime) else str(valor)
    try:
        fecha = datetime.fromisoformat(texto)
    except ValueError:
        raise ValueError(f"régimen {rid}: {campo} no es una fecha y hora ISO") from None
    if fecha.utcoffset() != timedelta(0):
        raise ValueError(f"régimen {rid}: {campo} va en UTC con zona (por ejemplo 2026-12-10T00:00:00Z)")
    return fecha.astimezone(timezone.utc)


def cargar_regimenes(ruta: Path = REGIMENES) -> list[Regimen]:
    """Los regímenes en orden. Revisa ids únicos (con el patrón del esquema), fechas UTC con zona, `desde < hasta`,
    que no se traslapen y que solo el último quede abierto."""
    datos = yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}
    salida: list[Regimen] = []
    for r in datos.get("regimenes") or []:
        rid = str(r.get("id", ""))
        if not _ID.fullmatch(rid) or any(x.id == rid for x in salida):
            raise ValueError(f"{ruta.name}: id de régimen inválido o repetido: {rid!r}")
        desde = _fecha_utc(r.get("desde"), "desde", rid)
        hasta = None if r.get("hasta") is None else _fecha_utc(r["hasta"], "hasta", rid)
        if hasta is not None and hasta <= desde:
            raise ValueError(f"{ruta.name}: régimen {rid}: hasta debe ser posterior a desde")
        logs = tuple(str(x) for x in r.get("logs") or ())
        if not logs or not r.get("detector_version"):
            raise ValueError(f"{ruta.name}: régimen {rid}: faltan logs o detector_version")
        if salida:
            previo = salida[-1]
            if previo.hasta is None or desde < previo.hasta:
                raise ValueError(f"{ruta.name}: el régimen {rid} empieza antes de que acabe {previo.id}")
        salida.append(Regimen(rid, desde, hasta, str(r["detector_version"]), logs))
    if not salida:
        raise ValueError(f"{ruta.name}: no hay regímenes")
    return salida


def cerrar_regimenes(regimenes: list[Regimen], hasta: datetime) -> list[Regimen]:
    """Los regímenes de la corrida: el abierto (o el que acaba después) se cierra en `hasta`, y uno que empieza en
    `hasta` o después no entra."""
    return [replace(r, hasta=hasta if r.hasta is None or r.hasta > hasta else r.hasta)
            for r in regimenes if r.desde < hasta]


def _exigir_cerrado(r: Regimen) -> None:
    if r.hasta is None:
        raise ValueError(f"el régimen {r.id} no tiene hasta: ciérralo con cerrar_regimenes y el --hasta de la "
                         "corrida")


# --- consulta 1: candidatos a campaña ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Campana:
    """Un componente de la proyección: `dominios` = dominios con señal; `acompanantes` = los demás (SAN sin señal
    que solo sirven de puente); `senales` = certificados con señal que lo unen (los de la proyección, sin los de
    plataforma); `marcas` = marcas que imitan sus dominios con señal; `desde`/`hasta` = primer y último `not_before`
    de los certificados con señal de esos dominios (también los de plataforma, que no unen pero sí fechan)."""
    dominios: int
    acompanantes: int
    senales: int
    marcas: frozenset[str]
    desde: datetime | None
    hasta: datetime | None

    @property
    def duracion_dias(self) -> float | None:
        if self.desde is None or self.hasta is None:
            return None
        return (self.hasta - self.desde).total_seconds() / 86400


Grupo = tuple[frozenset[str], int]  # (dominios con señal, acompañantes)


def componentes_proyeccion(senal: set[str], certs: dict[str, set[str]], llaves: dict[str, tuple[set[str], bool]],
                           max_por_llave: int | None = MAX_POR_LLAVE_EN_GRAFO,
                           excluir_llaves_de_excluidos: bool = EXCLUIR_LLAVES_DE_EXCLUIDOS) -> list[Grupo]:
    """El motor Python de la consulta 1, sobre la proyección ya leída de Neo4j.

    `senal`: los dominios con señal (todos entran, aunque queden solos). `certs`: certificado de la proyección →
    sus dominios. `llaves`: llave → (sus certificados de la proyección, si aparece en algún certificado de
    plataforma), sin las `compartida` (las quita `_grupos_python`). Topes opcionales: una llave que aparece en un
    certificado excluido (con `excluir_llaves_de_excluidos`) o que une más de `max_por_llave` dominios con señal no
    une nada.
    """
    nodos = set(senal)
    salida: list[Arista] = []
    for dominios in certs.values():
        primero, *resto = sorted(dominios)
        nodos.add(primero)
        nodos.update(resto)
        salida += [Arista(primero, d, "cert") for d in resto]
    for cs, de_excluido in llaves.values():
        dominios = set().union(*(certs[c] for c in cs if c in certs))
        if len(dominios) < 2 or (excluir_llaves_de_excluidos and de_excluido):
            continue
        if max_por_llave is not None and len(dominios & senal) > max_por_llave:
            continue
        primero, *resto = sorted(dominios)
        salida += [Arista(primero, d, "llave") for d in resto]
    return [(frozenset(c & senal), len(c - senal)) for c in componentes(nodos, salida)]


def _con_desfase_utc(v):
    """Una fecha con zona sale con desfase UTC (el mismo instante): Neo4j no da `>=` entre una zona nombrada
    ([UTC], la de `to_native()`, zoneinfo o pytz) y el desfase Z de lo cargado, y perdía los certificados con
    `not_before` justo en el corte."""
    return v.astimezone(timezone.utc) if isinstance(v, datetime) and v.tzinfo is not None else v


def _registros(driver, bloque: str, **parametros) -> list:
    parametros = {k: _con_desfase_utc(v) for k, v in parametros.items()}
    return driver.execute_query(cargar_bloques(CYPHER)[bloque], parametros, database_=BASE).records


@contextmanager
def proyeccion(driver, max_por_llave: int | None = MAX_POR_LLAVE_EN_GRAFO,
               excluir_llaves_de_excluidos: bool = EXCLUIR_LLAVES_DE_EXCLUIDOS) -> Iterator[str]:
    """Crea la proyección de GDS (agregación de Cypher, en memoria) con un nombre único y la borra al salir, aunque
    algo falle. Da el nombre."""
    nombre = f"campanas_{uuid.uuid4().hex}"
    try:
        _registros(driver, "proyeccion_campanas", nombre=nombre, max_por_llave=max_por_llave,
                   excluir_llaves_de_excluidos=excluir_llaves_de_excluidos)
        yield nombre
    finally:
        _registros(driver, "borrar_proyeccion", nombre=nombre)


def _grupos_gds(driver, max_por_llave: int | None, excluir_llaves_de_excluidos: bool) -> list[Grupo]:
    """`gds.wcc.stream` sobre la proyección: solo `stream`, nada que escriba."""
    with proyeccion(driver, max_por_llave, excluir_llaves_de_excluidos) as nombre:
        return [(frozenset(r["senal"]), r["acompanantes"]) for r in _registros(driver, "componentes_gds",
                                                                                nombre=nombre)]


def _grupos_python(driver, max_por_llave: int | None, excluir_llaves_de_excluidos: bool) -> list[Grupo]:
    senal = {r["dominio"] for r in _registros(driver, "dominios_senal")}
    certs = {r["cert"]: set(r["dominios"]) for r in _registros(driver, "certs_proyeccion")}
    llaves = {r["llave"]: (set(r["certs"]), r["de_excluido"]) for r in _registros(driver, "llaves_proyeccion")
              if not r["compartida"]}  # D32/D37: como `NOT coalesce(l.compartida, false)` en la proyección de GDS
    return componentes_proyeccion(senal, certs, llaves, max_por_llave, excluir_llaves_de_excluidos)


def grupos(driver, motor: Literal["gds", "python"] = "gds", max_por_llave: int | None = MAX_POR_LLAVE_EN_GRAFO,
           excluir_llaves_de_excluidos: bool = EXCLUIR_LLAVES_DE_EXCLUIDOS) -> list[Grupo]:
    """Los componentes con sus dominios con señal (nombres: solo para seguir consultando, nunca se imprimen)."""
    if motor == "gds":
        return _grupos_gds(driver, max_por_llave, excluir_llaves_de_excluidos)
    if motor == "python":
        return _grupos_python(driver, max_por_llave, excluir_llaves_de_excluidos)
    raise ValueError(f"motor desconocido: {motor!r}")


def _nativa(valor) -> datetime | None:
    if valor is None:
        return None
    return valor.to_native() if hasattr(valor, "to_native") else valor


def consulta_1(driver, motor: Literal["gds", "python"] = "gds", max_por_llave: int | None = MAX_POR_LLAVE_EN_GRAFO,
               excluir_llaves_de_excluidos: bool = EXCLUIR_LLAVES_DE_EXCLUIDOS) -> list[Campana]:
    """Los componentes de la proyección con sus atributos (vueltos a pedir a Neo4j). Solo lee."""
    gs = grupos(driver, motor, max_por_llave, excluir_llaves_de_excluidos)
    todos = sorted(set().union(*(s for s, _ in gs))) if gs else []
    atributos = {r["dominio"]: (r["marcas"], r["certs"]) for r in _registros(driver, "atributos_campanas",
                                                                               dominios=todos)}
    salida = []
    for senal, acompanantes in gs:
        marcas: set[str] = set()
        certs: dict[str, tuple[datetime | None, bool]] = {}
        for d in senal:
            ms, cs = atributos.get(d, ([], []))
            marcas.update(m for m in ms if m)
            for c in cs:
                if c and c.get("cert") is not None:
                    certs[c["cert"]] = (_nativa(c.get("not_before")), bool(c.get("plataforma")))
        fechas = [nb for nb, _ in certs.values() if nb is not None]
        salida.append(Campana(len(senal), acompanantes, sum(not p for _, p in certs.values()), frozenset(marcas),
                              min(fechas, default=None), max(fechas, default=None)))
    return sorted(salida, key=lambda c: (-c.dominios, -c.acompanantes, sorted(c.marcas), _iso(c.desde) or ""))


def cargar_revision(ruta: Path = REVISION) -> list[dict]:
    """`revision_componentes.yaml` (D32): lista de `{tamano_revisado, veredicto, nota}`; sin archivo, lista vacía.
    Un veredicto solo vale para un componente de más de `UMBRAL_REVISION` dominios con señal: un tamaño menor es un
    error de tecleo."""
    if not ruta.exists():
        return []
    datos = yaml.safe_load(ruta.read_text(encoding="utf-8")) or []
    if not isinstance(datos, list):
        raise ValueError(f"{ruta.name}: debe ser una lista")
    for i, r in enumerate(datos, 1):
        if not isinstance(r, dict) or not isinstance(r.get("tamano_revisado"), int):
            raise ValueError(f"{ruta.name}, entrada {i}: falta tamano_revisado (entero)")
        if r["tamano_revisado"] <= UMBRAL_REVISION:
            raise ValueError(f"{ruta.name}, entrada {i}: tamano_revisado debe pasar de {UMBRAL_REVISION} (solo se "
                             "revisan a mano los componentes de más de 200 dominios con señal)")
        if r.get("veredicto") not in VEREDICTOS:
            raise ValueError(f"{ruta.name}, entrada {i}: el veredicto debe ser candidata o artefacto")
    return datos


def revision_pendiente(campanas: list[Campana], ruta: Path = REVISION) -> bool:
    """True si algún componente pasa de `UMBRAL_REVISION` dominios con señal sin veredicto para su tamaño (D32)."""
    revisados = {r["tamano_revisado"] for r in cargar_revision(ruta)}
    return any(c.dominios > UMBRAL_REVISION and c.dominios not in revisados for c in campanas)


def _rangos(minimo: int) -> list[tuple[str, int, int | None]]:
    """(etiqueta, desde, hasta) de los rangos de tamaño; el primero empieza en `minimo`."""
    limites = ([(minimo, 2)] if minimo < 3 else []) + list(_LIMITES)
    salida = []
    for bajo, alto in limites:
        if alto is not None and alto < minimo:
            continue
        bajo = max(bajo, minimo)
        etiqueta = f"{bajo}+" if alto is None else (str(bajo) if bajo == alto else f"{bajo}-{alto}")
        salida.append((etiqueta, bajo, alto))
    return salida


RANGOS = tuple(e for e, _, _ in _rangos(3))


def _mediana(valores: list[float]) -> float | None:
    m = mediana_publicable(valores)
    return None if m is None else round(m, 2)


def resumen_campanas(campanas: list[Campana], minimo: int = 3, por: Literal["senales", "dominios"] = "senales",
                     revision: Iterable[dict] = ()) -> dict:
    """Totales de la consulta 1, sin suprimir (la supresión es de `exportar_agregados`).

    El tamaño, el mínimo, los rangos y la mediana usan la misma unidad (D37): `por="senales"`, dominios con señal
    (opción b); `por="dominios"`, todos los dominios del componente (opción a). Un componente con veredicto
    `artefacto` para su tamaño (dominios con señal, D32) sale de `total`, `por_tamano` y `por_marca` y se cuenta en
    `excluidos_por_revision`; `componente_mayor` es el mayor de todos, también de los excluidos.
    """
    def tam(c: Campana) -> int:
        return c.dominios if por == "senales" else c.dominios + c.acompanantes

    artefactos = {r["tamano_revisado"] for r in revision if r.get("veredicto") == "artefacto"}
    elegibles = [c for c in campanas if tam(c) >= minimo]
    cuentan = [c for c in elegibles if c.dominios not in artefactos]
    por_marca = []
    for marca in sorted(set().union(*(c.marcas for c in cuentan)) if cuentan else ()):
        lista = [c for c in cuentan if marca in c.marcas]
        duraciones = [d for c in lista if (d := c.duracion_dias) is not None]
        por_marca.append({"marca": marca, "n": len(lista), "mediana_dominios": _mediana([tam(c) for c in lista]),
                          "mediana_duracion_dias": _mediana(duraciones)})
    por_marca.sort(key=lambda x: (-x["n"], x["marca"]))
    return {
        "total": len(cuentan),
        "por_tamano": [{"rango": e, "n": sum(bajo <= tam(c) and (alto is None or tam(c) <= alto) for c in cuentan)}
                       for e, bajo, alto in _rangos(minimo)],
        "por_marca": por_marca,
        "componente_mayor": max((tam(c) for c in campanas), default=0),
        "excluidos_por_revision": len(elegibles) - len(cuentan),
        "unidad": por,
        "minimo": minimo,
    }


# --- consulta 2 y marcas por día --------------------------------------------------------------------------------

def _inicio(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


def _dias(r: Regimen) -> dict[str, dict]:
    """Día UTC («2026-12-10») → {completa, marcas} de cada día que toca el régimen. Completa = el día entero
    [00:00Z, 24:00Z) cae dentro del régimen; como la corrida cierra el régimen en su --hasta, un día completo
    también acaba antes de --hasta."""
    _exigir_cerrado(r)
    d = r.desde.date()
    ultimo = (r.hasta - timedelta(microseconds=1)).date()
    salida = {}
    while d <= ultimo:
        inicio = _inicio(d)
        salida[d.isoformat()] = {"completa": inicio >= r.desde and inicio + timedelta(days=1) <= r.hasta,
                                 "marcas": {}}
        d += timedelta(days=1)
    return salida


def _llenar(periodos: dict[str, dict], vistos: dict[tuple[str, str], set[str]], marcas: list[str]) -> dict:
    for etiqueta, p in periodos.items():
        p["marcas"] = {m: len(vistos.get((etiqueta, m), ())) for m in marcas}
    return periodos


def consulta_2(sesion, marcas: Iterable[str], regimenes: list[Regimen], compartidas: frozenset[bytes] = frozenset(),
               umbral: int | None = None) -> dict:
    """Por régimen, día UTC («2026-12-10») → {completa, marcas: marca → dominios distintos con nivel «senal»} (D38,
    decidida por André el 13-dic: día a día; cuenta lo mismo que `marcas_por_dia`). Una consulta por marca y
    régimen, con la ventana del régimen (`analisis/consultas.cql`). Una fila cuyo certificado trae un SAN de gob.mx
    cuenta como mención («probablemente oficial»); con `compartidas` (las llaves compartidas que el CLI contó sobre
    lo leído) y el `umbral` del catálogo, también una que llega al umbral solo por `llave_repetida` en una de esas
    llaves (D32/D37).

    `publico/CONTRATO.md` todavía describe `consulta_2` por semana; la Tarea 10 lleva estos días al campo `fecha`
    del esquema (este bloque no cambia el contrato público)."""
    if compartidas and umbral is None:
        raise ValueError("consulta_2 con llaves compartidas necesita el umbral del catálogo")
    cql = cargar_bloques(CQL)["consulta_2"]
    marcas = list(marcas)
    salida = {}
    for r in regimenes:
        periodos = _dias(r)
        vistos: dict[tuple[str, str], set[str]] = defaultdict(set)
        for marca in marcas:
            for f in sesion.execute(cql, (marca, r.desde, r.hasta)):
                cuando = _utc(f.detectado_en)
                if (f.nivel or "senal") == "mencion" or not r.desde <= cuando < r.hasta:
                    continue
                if compartidas and se_rebaja(f.nivel, f.spki_sha256, f.score, f.evidencia, compartidas, umbral):
                    continue
                if se_rebaja_por_gobmx(f.nivel, f.dominio, f.sans or ()):
                    continue
                vistos[(cuando.date().isoformat(), marca)].add(f.dominio)
        salida[r.id] = _llenar(periodos, vistos, marcas)
    return salida


def marcas_por_dia(senales: list[SenalCompleta], regimenes: list[Regimen], marcas: Iterable[str] = ()) -> dict:
    """Por régimen, día UTC → {completa, marcas: marca → dominios distintos con nivel «senal»}. Cada señal
    cuenta solo en el régimen que contiene su `detectado_en`; una anterior al primero no cuenta."""
    salida = {}
    for r in regimenes:
        periodos = _dias(r)
        vistos: dict[tuple[str, str], set[str]] = defaultdict(set)
        presentes = list(marcas)
        for s in senales:
            if s.nivel == "mencion" or not r.desde <= s.detectado_en < r.hasta:
                continue
            vistos[(s.detectado_en.date().isoformat(), s.marca)].add(s.dominio)
            if s.marca not in presentes:
                presentes.append(s.marca)
        salida[r.id] = _llenar(periodos, vistos, presentes)
    return salida


# --- consulta 3 -------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class FilaCA:
    regimen: str
    ca: str
    senales: int
    entradas: int
    por_millon: float | None


def operador_y_tramo(log_id: str) -> tuple[str, str]:
    """(operador, tramo de vencimiento) del id de un log: `parcelyard2027h1` → (`parcelyard`, `2027h1`). Un log sin
    tramo al final es su propio operador, con tramo vacío."""
    m = _TRAMO.fullmatch(log_id)
    return (m["operador"], m["tramo"]) if m else (log_id, "")


def combinar_q3(senales_por_ca: dict[str, int], cob: Cobertura, regimen: str,
                nombres: dict[str, str] | None = None) -> list[FilaCA]:
    """Numerador (certificados con señal de cada CA, por su nombre público) frente al denominador: las entradas
    `precert` de esa CA por operador de log, sumando sus tramos de vencimiento, en el operador donde tiene más. Los
    tramos (2027h1, 2027h2) de un operador guardan certificados distintos (cada uno va al tramo de su vencimiento),
    así que se suman; dos operadores reciben casi los mismos certificados, así que se toma el mayor (aproxima
    certificados distintos). `nombres` lleva la organización de `conteos_bucket` a su nombre público; varias
    organizaciones con el mismo nombre se suman antes del máximo. Sin `nombres`, la organización es el nombre.
    `por_millon` es None con menos de `MIN_ENTRADAS_Q3` entradas."""
    por_operador: Counter = Counter()
    for (log, organizacion, tipo), n in cob.por_emisor_log.items():
        if tipo == "precert":
            nombre = nombres.get(organizacion, organizacion) if nombres is not None else organizacion
            por_operador[(nombre, operador_y_tramo(log)[0])] += n
    maximo: dict[str, int] = {}
    for (nombre, _), n in por_operador.items():
        maximo[nombre] = max(maximo.get(nombre, 0), n)
    filas = []
    for ca, n in senales_por_ca.items():
        entradas = maximo.get(ca, 0)
        por_millon = None if entradas < MIN_ENTRADAS_Q3 else round(n / entradas * 1_000_000, 2)
        filas.append(FilaCA(regimen, ca, n, entradas, por_millon))
    return sorted(filas, key=lambda f: (-f.senales, f.ca))


def nombres_por_organizacion(ruta: Path = EMISORES) -> dict[str, str]:
    """Organización del emisor → nombre público de la CA, de `emisores.csv`. Una organización con dos nombres es un
    error: su denominador no sabría a qué CA ir."""
    nombres: dict[str, set[str]] = defaultdict(set)
    for organizacion, nombre in leer_mapa(ruta).values():
        nombres[organizacion].add(nombre)
    ambiguas = sum(len(v) > 1 for v in nombres.values())
    if ambiguas:
        raise ValueError(f"{ruta.name}: {ambiguas} organización(es) con más de un nombre_publico")
    return {o: next(iter(v)) for o, v in nombres.items()}


def senales_por_ca(driver, desde: datetime, hasta: datetime) -> dict[str, int]:
    """Certificados distintos con señal por CA con `desde <= not_before < hasta` (el `not_before` es el
    `detectado_en` de la señal)."""
    return {r["ca"]: r["senales"] for r in _registros(driver, "senales_por_ca", desde=desde, hasta=hasta)}


def consulta_3(driver, regimenes: list[Regimen], cob_por_regimen: dict[str, Cobertura],
               nombres: dict[str, str] | None = None) -> list[FilaCA]:
    """La consulta 3 de cada régimen, con su numerador y su cobertura: nunca se mezclan."""
    filas = []
    for r in regimenes:
        _exigir_cerrado(r)
        filas += combinar_q3(senales_por_ca(driver, r.desde, r.hasta), cob_por_regimen[r.id], r.id, nombres)
    return filas


# --- consulta 4 -------------------------------------------------------------------------------------------------

SIN_DEPENDENCIA_CLAVE = "sin_dependencia"  # clave de la fila «Sin dependencia asignada» (`contrato.SIN_DEPENDENCIA`)
CENTAVO = Decimal("0.01")


def a_decimal(valor) -> Decimal:
    """Un importe de Neo4j (float, o el entero 0 de una suma vacía) como Decimal a centavos. `:Contrato.importe_mxn`
    se guarda como float (Tarea 6): la suma puede traer error de menos de un centavo."""
    if valor is None:
        return Decimal(0).quantize(CENTAVO)
    return Decimal(str(valor)).quantize(CENTAVO)


@dataclass(frozen=True)
class GastoTI:
    """El gasto de TI de una dependencia APF (2023-2026): contratos, proveedores distintos (personas morales; los
    contratos de persona física no tienen proveedor), proveedores con algún contrato en MXN y suma en MXN (otra
    moneda no se suma, D30 ii)."""
    siglas: str
    dependencia: str
    contratos: int
    proveedores: int
    proveedores_mxn: int
    monto_mxn: Decimal


@dataclass(frozen=True)
class FilaQ4:
    """Un renglón crudo de la consulta 4 (sin suprimir; `exportar_agregados` aplica celda, grupo y montos).

    - `clave`: clave de institución APF, o `SIN_DEPENDENCIA_CLAVE` para «Sin dependencia asignada» (`dependencia` =
      `contrato.SIN_DEPENDENCIA`, `siglas` vacío): los dominios gob_mx sin fila revisada en el mapa (D31). Ese
      renglón solo lleva subdominios y certificados; sus cifras de contratos son 0. Siempre sale, aunque sea en 0.
    - `subdominios`: FQDN distintos (sin `*.`) con certificado emitido en la ventana de gob_mx. Un FQDN pertenece a
      un solo dominio registrado, así que los renglones suman el total de la ventana (sin los estatales).
      `certificados`: certificados distintos de la ventana; no suman (un certificado puede cubrir dominios de dos
      dependencias).
    - `contratos_ti`, `proveedores_ti`, `monto_ti_mxn`: contratos de TI de 2023 a 2026 (sin ventana: se muestran
      junto a los subdominios, nunca como cociente). `proveedores_ti_mxn` = proveedores con importe en MXN: es el
      conteo que decide si el monto se publica (5 o más), porque un proveedor solo en otra moneda no aporta al monto.
    - `dominios_revisados`: dominios del mapa revisado de la dependencia. Con 0, sus subdominios (si tiene) están en
      «Sin dependencia asignada»: «0 subdominios» quiere decir «sin dominio revisado», no «sin subdominios».
    Solo dependencias APF: las estatales van a la capa gobmx_estatal del mapa (D33). Orden: más subdominios, más
    contratos, clave; «Sin dependencia asignada» al final.
    """
    clave: str
    siglas: str
    dependencia: str
    subdominios: int
    certificados: int
    contratos_ti: int
    proveedores_ti: int
    monto_ti_mxn: Decimal
    proveedores_ti_mxn: int
    dominios_revisados: int


def gasto_ti(contratos: Iterable[dict]) -> dict[str, GastoTI]:
    """Clave → `GastoTI`, desde contratos sueltos (`clave`, `siglas`, `dependencia`, `rfc` o None, `importe_mxn` o
    None). Oráculo del bloque `consulta_4`: siglas y nombre son los del primer contrato de cada clave."""
    datos: dict[str, dict] = {}
    for c in contratos:
        d = datos.setdefault(c["clave"], {"siglas": c["siglas"], "dependencia": c["dependencia"], "contratos": 0,
                                          "proveedores": set(), "mxn": set(), "monto": Decimal(0)})
        d["contratos"] += 1
        if c["rfc"] is not None:
            d["proveedores"].add(c["rfc"])
        if c["importe_mxn"] is not None:
            d["monto"] += c["importe_mxn"]
            if c["rfc"] is not None:
                d["mxn"].add(c["rfc"])
    return {k: GastoTI(d["siglas"], d["dependencia"], d["contratos"], len(d["proveedores"]), len(d["mxn"]),
                       d["monto"]) for k, d in datos.items()}


def _sin_comodin(fqdn: str) -> str:
    f = fqdn.strip().lower()
    return f[2:] if f.startswith("*.") else f


def _orden_q4(f: FilaQ4) -> tuple:
    return (f.clave == SIN_DEPENDENCIA_CLAVE, -f.subdominios, -f.contratos_ti, f.clave)


def combinar_q4(subdominios: dict[str, set[str]], certificados: dict[str, set[str]],
                dependencias: dict[str, Dependencia], gasto: dict[str, GastoTI]) -> list[FilaQ4]:
    """Oráculo de la consulta 4 en Python (pura).

    `subdominios`: dominio registrado → FQDN de la ventana (con o sin `*.`); `certificados`: dominio registrado →
    certificados de la ventana; `dependencias`: el mapa revisado (dominio → `Dependencia`, D31); `gasto`: clave APF
    → `GastoTI`. Sale un renglón por cada dependencia APF del mapa revisado o con gasto, y uno de «Sin dependencia
    asignada» con los dominios sin fila revisada. Un dominio revisado que no es APF (estatal) no sale."""
    apf: dict[str, tuple[str, str, set[str]]] = {}
    for dominio, d in dependencias.items():
        if d.orden == "APF":
            apf.setdefault(d.clave, (d.siglas, d.nombre, set()))[2].add(dominio)

    def juntar(dominios: Iterable[str]) -> tuple[int, int]:
        dominios = list(dominios)
        fqdns = {_sin_comodin(f) for x in dominios for f in subdominios.get(x, ())}
        return len(fqdns), len({c for x in dominios for c in certificados.get(x, ())})

    filas = []
    for clave in set(apf) | set(gasto):
        g = gasto.get(clave)
        siglas, nombre, dominios = apf[clave] if clave in apf else (g.siglas, g.dependencia, set())
        n_sub, n_cert = juntar(dominios)
        filas.append(FilaQ4(clave, siglas, nombre, n_sub, n_cert, g.contratos if g else 0, g.proveedores if g else 0,
                            g.monto_mxn if g else Decimal(0), g.proveedores_mxn if g else 0, len(dominios)))
    sin_revisar = (set(subdominios) | set(certificados)) - set(dependencias)
    n_sub, n_cert = juntar(sin_revisar)
    filas.append(FilaQ4(SIN_DEPENDENCIA_CLAVE, "", SIN_DEPENDENCIA, n_sub, n_cert, 0, 0, Decimal(0), 0, 0))
    return sorted(filas, key=_orden_q4)


def consulta_4(driver, desde: datetime, hasta: datetime) -> list[FilaQ4]:
    """El bloque `consulta_4` (todo se agrega en Cypher), con `desde <= not_before < hasta` (la ventana de gob_mx).
    Las fechas pasan por `_registros`, que las manda con desfase UTC."""
    filas = [FilaQ4(r["clave"], r["siglas"], r["dependencia"], r["subdominios"], r["certificados"], r["contratos_ti"],
                    r["proveedores_ti"], a_decimal(r["monto_ti_mxn"]), r["proveedores_ti_mxn"],
                    r["dominios_revisados"])
             for r in _registros(driver, "consulta_4", desde=desde, hasta=hasta, sin_clave=SIN_DEPENDENCIA_CLAVE,
                                 sin_nombre=SIN_DEPENDENCIA)]
    return sorted(filas, key=_orden_q4)


# --- resultados -------------------------------------------------------------------------------------------------

@dataclass
class Resultados:
    """Lo que se guarda en `datos/privado/consultas.json`: enteros sin suprimir, sin dominios, RFC ni nombres. Las
    Tareas 8 y 9 llenan `consulta_4` y `consulta_5`. `configuracion` dice con qué motor y topes salió la
    consulta 1 y con qué regla se recontó (D32/D37); `limpieza` trae, además de `Limpieza`, las filas rebajadas a
    mención (`rebajadas_por_llave_compartida` y `rebajadas_por_gobmx`) y las llaves compartidas
    (`llaves_compartidas`). `consulta_2` y `marcas_por_dia` van por día UTC (D38); la Tarea 10 los lleva a `fecha`."""
    regimenes: list[Regimen] = field(default_factory=list)
    ventana_gob_mx: dict = field(default_factory=dict)
    cobertura: dict = field(default_factory=dict)
    limpieza: dict = field(default_factory=dict)
    menciones: dict = field(default_factory=dict)
    marcas_por_dia: dict = field(default_factory=dict)
    consulta_1: list[Campana] = field(default_factory=list)
    consulta_1_revisada: bool = False
    consulta_2: dict = field(default_factory=dict)
    consulta_3: list[FilaCA] = field(default_factory=list)
    consulta_4: list[FilaQ4] = field(default_factory=list)
    consulta_5: Any = None
    estados: MapaEstados | None = None
    configuracion: dict = field(default_factory=dict)


def _iso(t: datetime | None) -> str | None:
    return None if t is None else t.isoformat()


def _de_iso(t: str | None) -> datetime | None:
    return None if t is None else datetime.fromisoformat(t)


def a_json(r: Resultados) -> dict:
    return {
        **{k: v for k, v in asdict(r).items()
           if k not in ("regimenes", "consulta_1", "consulta_3", "consulta_4", "estados")},
        "regimenes": [{"id": x.id, "desde": _iso(x.desde), "hasta": _iso(x.hasta),
                       "detector_version": x.detector_version, "logs": list(x.logs)} for x in r.regimenes],
        "consulta_1": [{"dominios": c.dominios, "acompanantes": c.acompanantes, "senales": c.senales,
                        "marcas": sorted(c.marcas), "desde": _iso(c.desde), "hasta": _iso(c.hasta)}
                       for c in r.consulta_1],
        "consulta_3": [asdict(f) for f in r.consulta_3],
        "consulta_4": [{**asdict(f), "monto_ti_mxn": str(f.monto_ti_mxn)} for f in r.consulta_4],
        "estados": None if r.estados is None else asdict(r.estados),
    }


def de_json(d: dict) -> Resultados:
    e = d.get("estados")
    return Resultados(
        regimenes=[Regimen(x["id"], _de_iso(x["desde"]), _de_iso(x["hasta"]), x["detector_version"],
                           tuple(x["logs"])) for x in d.get("regimenes", [])],
        ventana_gob_mx=d.get("ventana_gob_mx", {}), cobertura=d.get("cobertura", {}),
        limpieza=d.get("limpieza", {}), menciones=d.get("menciones", {}),
        marcas_por_dia=d.get("marcas_por_dia", {}),
        consulta_1=[Campana(c["dominios"], c["acompanantes"], c["senales"], frozenset(c["marcas"]),
                            _de_iso(c["desde"]), _de_iso(c["hasta"])) for c in d.get("consulta_1", [])],
        consulta_1_revisada=d.get("consulta_1_revisada", False), consulta_2=d.get("consulta_2", {}),
        consulta_3=[FilaCA(**f) for f in d.get("consulta_3", [])],
        consulta_4=[FilaQ4(**{**f, "monto_ti_mxn": Decimal(f["monto_ti_mxn"])}) for f in d.get("consulta_4") or []],
        consulta_5=d.get("consulta_5"),
        estados=None if e is None else MapaEstados([FilaEstado(**f) for f in e["filas"]], e["sin_estado"],
                                                   e["menciones_excluidas"], e["por_servicio"], e["gobmx_estatal"]),
        configuracion=d.get("configuracion", {}))


def guardar(r: Resultados, ruta: Path, privado: Path = PRIVADO) -> None:
    """Escribe `r` en JSON, solo dentro de `privado` (datos/privado/); fuera lanza ValueError sin escribir nada."""
    if not ruta.resolve().is_relative_to(privado.resolve()):
        raise ValueError(f"los resultados crudos solo se escriben dentro de datos/privado/, no en {ruta}")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    parcial = ruta.with_name(ruta.name + ".part")
    parcial.write_text(json.dumps(a_json(r), ensure_ascii=False, indent=1), encoding="utf-8")
    parcial.replace(ruta)


def leer(ruta: Path) -> Resultados:
    return de_json(json.loads(ruta.read_text(encoding="utf-8")))


# --- CLI ------------------------------------------------------------------------------------------------------

def fecha_utc(texto: str) -> datetime:
    """`--hasta` y `--desde-gobmx`: una fecha (`2026-11-21`, medianoche UTC) o fecha y hora UTC con zona."""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):
        return _inicio(date.fromisoformat(texto))
    return hasta_utc(texto)


def _z(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _plano(limpieza) -> dict:
    """`Limpieza` como diccionario simple (`asdict` rehace un `Counter` contando sus pares, no copiándolo)."""
    return {f.name: dict(v) if isinstance(v := getattr(limpieza, f.name), Counter) else v for f in fields(limpieza)}


def main(argv: list[str] | None = None, *, driver=None, sesion=None, cat: Catalogo | None = None,
         raiz_privada: Path = PRIVADO) -> int:
    args = argparse.ArgumentParser(description="Consultas 1 a 4 y mapa por estado (Neo4j en solo lectura y "
                                               "Cassandra como analista); resultados crudos a datos/privado/.")
    args.add_argument("--regimenes", type=Path, default=REGIMENES)
    args.add_argument("--desde-gobmx", type=fecha_utc, required=True, help="inicio de la ventana de gob_mx (UTC)")
    args.add_argument("--hasta", type=fecha_utc, required=True,
                      help="fecha u hora UTC con zona (2026-12-16T15:00Z): la de la carga a Neo4j en la corrida final")
    args.add_argument("--privado", type=Path, required=True, help="datos/privado/consultas.json")
    args.add_argument("--motor", choices=("gds", "python"), default="gds", help="python = plan B sin GDS")
    args.add_argument("--emisores", type=Path, default=EMISORES)
    args.add_argument("--dependencias", type=Path, default=DEPENDENCIAS)
    args.add_argument("--exclusiones", type=Path, default=EXCLUSIONES)
    args.add_argument("--revision", type=Path, default=REVISION)
    opciones = args.parse_args(argv)
    if not opciones.privado.resolve().is_relative_to(raiz_privada.resolve()):
        args.error(f"--privado debe estar dentro de {raiz_privada}")
    hasta = opciones.hasta
    if hasta > datetime.now(timezone.utc):
        print(f"ALTO: --hasta ({_z(hasta)}) está en el futuro: marcaría como completos días que no han terminado",
              file=sys.stderr)
        return 1
    try:
        regimenes = cerrar_regimenes(cargar_regimenes(opciones.regimenes), hasta)
        nombres = nombres_por_organizacion(opciones.emisores)
        dependencias = cargar_dependencias(opciones.dependencias, solo_revisadas=True)
        exclusiones = cargar_exclusiones(opciones.exclusiones)
        revision = cargar_revision(opciones.revision)
    except ValueError as error:
        print(f"ALTO: {error}", file=sys.stderr)
        return 1
    if not regimenes:
        print("ALTO: ningún régimen empieza antes de --hasta", file=sys.stderr)
        return 1

    propio = driver is None
    if propio:
        from neo4j import GraphDatabase

        driver = GraphDatabase.driver(URI, auth=("neo4j", os.environ["NEO4J_PASS"]))
    try:
        acceso = driver.execute_query("SHOW DATABASE neo4j YIELD access RETURN access",
                                      database_="system").records[0]["access"]
        if acceso != "read-only":
            print(f"La base neo4j está en {acceso!r}: las consultas corren con la base en solo lectura "
                  "(`docker compose --profile analisis up -d --wait neo4j`)", file=sys.stderr)
            return 3
        cat = cat or cargar_catalogo()
        umbral = cat.reglas.umbral
        # `:Carga` debe ser la configuración de esta corrida (la misma comparación que
        # test_grafo_cargado_con_la_configuracion_actual) y la misma ventana de señales: si no, las consultas 1 y 3
        # (grafo) no hablan de las mismas filas que lo demás (Cassandra).
        registros = _registros(driver, "carga")
        carga = dict(registros[0]["carga"]) if registros else {}
        esperada = {**configuracion_carga(opciones.emisores, opciones.dependencias, opciones.exclusiones, umbral),
                    "desde": regimenes[0].desde, "hasta": hasta}
        distintas = diferencias_carga(carga, esperada)
        if distintas:
            print(f"ALTO: el grafo se cargó con otra configuración ({', '.join(distintas)}); recarga con "
                  f"`python -m procesamiento.cargar_neo4j --reemplazar --desde {_z(regimenes[0].desde)} "
                  f"--hasta {_z(hasta)}` (con los archivos y el código de esta corrida)", file=sys.stderr)
            return 1
        hasta_carga = _nativa(carga["hasta"])

        marcas = [m.id for m in cat.marcas]
        if sesion is None:
            from ingesta.conexion import conectar

            sesion = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
        leidas = leer_senales_completas(sesion, marcas, desde=regimenes[0].desde, hasta=hasta)
        # D32/D37: las llaves compartidas se cuentan sobre lo leído; después, todo usa las filas recontadas (también
        # sin las señales con SAN de gob.mx, «probablemente oficiales»).
        filas, compartidas, rebajadas, por_gobmx = aplicar_recuento(leidas, cat.plataformas, exclusiones, umbral)
        limpias, limpieza = limpiar(filas)
        _, excl = aristas(limpias, cat.plataformas, exclusiones, llaves_compartidas=compartidas)
        limpieza.certs_plataforma, limpieza.certs_multiinquilino = (excl["plataforma"] + excl["exclusion"],
                                                                    excl["multiinquilino"])
        senales, menciones = separar(filas)
        gob_mx = leer_gob_mx(sesion, desde=opciones.desde_gobmx, hasta=hasta)
        estados = mapa(filas, gob_mx, dependencias)
        campanas = consulta_1(driver, opciones.motor)
        revisada = not revision_pendiente(campanas, opciones.revision)
        coberturas = {r.id: cobertura(sesion, r.logs, r.desde, r.hasta) for r in regimenes}
        r = Resultados(
            regimenes=regimenes,
            ventana_gob_mx={"desde": _z(opciones.desde_gobmx), "hasta": _z(hasta)},
            cobertura={k: {"logs": len(next(x for x in regimenes if x.id == k).logs), "buckets": c.buckets,
                           "esperados": c.esperados, "faltantes": c.faltantes, "parse_errors": c.parse_errors}
                       for k, c in coberturas.items()},
            limpieza={**_plano(limpieza), "rebajadas_por_llave_compartida": rebajadas,
                      "rebajadas_por_gobmx": por_gobmx, "llaves_compartidas": len(compartidas)},
            menciones={"filas": len(menciones), "dominios": estados.menciones_excluidas},
            marcas_por_dia=marcas_por_dia(senales, regimenes, marcas),
            consulta_1=campanas,
            consulta_1_revisada=revisada,
            consulta_2=consulta_2(sesion, marcas, regimenes, compartidas, umbral),
            consulta_3=consulta_3(driver, regimenes, coberturas, nombres),
            consulta_4=consulta_4(driver, opciones.desde_gobmx, hasta),
            estados=estados,
            configuracion={"motor": opciones.motor, "max_por_cert": MAX_DOMINIOS_POR_CERT,
                           "max_por_llave": MAX_DOMINIOS_POR_LLAVE, "max_por_llave_en_grafo": MAX_POR_LLAVE_EN_GRAFO,
                           "regla_recuento": REGLA_RECUENTO, "umbral": umbral,
                           "excluir_llaves_de_excluidos": EXCLUIR_LLAVES_DE_EXCLUIDOS,
                           "desde_carga": _z(regimenes[0].desde), "hasta_carga": _z(hasta_carga)})
        guardar(r, opciones.privado, raiz_privada)
    finally:
        if propio:
            driver.close()

    resumen = resumen_campanas(campanas, revision=revision)  # el mismo total que el export
    faltantes = sum(c.faltantes for c in coberturas.values())
    print(f"{celda(len(filas))} filas de senales en {len(regimenes)} régimen(es); {celda(resumen['total'])} "
          f"candidatos a campaña (3 o más dominios con señal, motor {opciones.motor}); revisión D32 "
          f"{'al día' if revisada else 'pendiente'}; faltantes: {celda(faltantes)} → {opciones.privado}")
    if not revisada:
        print(f"D32: hay componentes de más de {UMBRAL_REVISION} dominios con señal sin veredicto en "
              f"{opciones.revision.name}; André los revisa antes de exportar", file=sys.stderr)
    if faltantes:
        print(f"ALTO: {celda(faltantes)} entradas faltantes en conteos_bucket; revisar antes de seguir",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

