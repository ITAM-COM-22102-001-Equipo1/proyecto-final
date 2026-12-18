"""Las 5 consultas y el mapa por estado (Plan 3, Tareas 7 a 9; spec §5.4, §5.5, §5.6b y §7).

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
- Consulta 3 (Neo4j + Cassandra): certificados con señal por CA frente a las entradas de esa CA (por operador de
  log y por tipo, `precert` o final, sumando sus tramos de vencimiento; se toma el conteo mayor, `combinar_q3`).
- Consulta 4 (Neo4j): por dependencia APF, subdominios gob.mx con certificado nuevo en la ventana de gob_mx
  (--desde-gobmx → --hasta) junto a sus contratos de TI de 2023 a 2026 (`FilaQ4`). Los dominios sin fila revisada
  (D31) van a «Sin dependencia asignada»; los estatales, a la capa gobmx_estatal del mapa.
- Consulta 5 (Neo4j + limpios): contratos de proveedores (personas morales, cruce solo por RFC exacto) que están en
  la 69-B como definitivo o presunto (aparte: presunto no es definitivo), por momento frente a la fecha de listado,
  solo la fila nacional (D40). Dos conjuntos que no se traslapan y nunca se suman: «ti» (el grafo) y «fuera_ti»
  (`contratos_69b_fuera_ti.csv`, que no está en el grafo). `FilaQ5` y `Consulta5`.
- Mapa por estado: `analisis.estados.mapa`.

Las series nunca unen dos regímenes (`analisis/regimenes.yaml`, D38). Todo se guarda crudo (enteros sin suprimir)
en `datos/privado/consultas.json`: los reportes versionados salen de `exportar_agregados.armar`, ya suprimidos,
nunca de aquí. Por pantalla solo salen conteos (por la celda) y la ruta del archivo privado.

El CLI se detiene sin escribir si `(:Carga {id: "actual"})` no coincide con la corrida
(`procesamiento.cargar_neo4j.diferencias_carga`: archivos de decisión, huella de los limpios, topes, regla del
recuento, umbral, código, `desde` = el del primer régimen y `hasta` = --hasta), si --hasta está en el futuro o si
faltan los limpios (--limpios, por omisión datos/privado/limpios).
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
from typing import Literal

import yaml

from analisis.contrato import NACIONAL, RAIZ, SIN_DEPENDENCIA
from analisis.estados import FilaEstado, MapaEstados, mapa
from analisis.supresion import celda, mediana_publicable
from deteccion.catalogo import Catalogo, cargar_catalogo
from deteccion.tasa_base import _utc
from procesamiento.campanas import (EXCLUSIONES, EXCLUIR_LLAVES_DE_EXCLUIDOS, MAX_DOMINIOS_POR_CERT,
                                    MAX_DOMINIOS_POR_LLAVE, REGLA_RECUENTO, UMBRAL_REVISION, Arista,
                                    aplicar_recuento, aristas, cargar_exclusiones, componentes, se_rebaja,
                                    se_rebaja_por_gobmx)
from procesamiento.cargar_neo4j import (FUENTE_D29, REGLA_D28, URI, configuracion_carga, diferencias_carga,
                                        hasta_utc)
from procesamiento.emisores import EMISORES, leer_mapa
from procesamiento.estaticos import DEPENDENCIAS, Dependencia, cargar_dependencias
from procesamiento.limpieza import (DEFINITIVO, PRESUNTO, Contrato, Fila69B, cargar_fuera_ti, cargar_limpios,
                                    fecha_lista, sin_rfc, situacion_para_consulta)
from procesamiento.senales import (Cobertura, SenalCompleta, cobertura, leer_gob_mx, leer_senales_completas, limpiar,
                                   separar)

ANALISIS = Path(__file__).resolve().parent
CYPHER = ANALISIS / "consultas.cypher"
CQL = ANALISIS / "consultas.cql"
REGIMENES = ANALISIS / "regimenes.yaml"
INICIOS = ANALISIS / "inicios_buckets.yaml"
REVISION = ANALISIS / "revision_componentes.yaml"
PREGUNTAS = ANALISIS / "preguntas.yaml"
PRIVADO = RAIZ / "datos" / "privado"
BASE = "neo4j"

_LIMITES = ((3, 4), (5, 9), (10, 49), (50, 199), (UMBRAL_REVISION, None))
VEREDICTOS = frozenset({"candidata", "artefacto"})
MIN_ENTRADAS_Q3 = 100_000  # con menos entradas en el denominador, `por_millon` es None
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
        raise ValueError(f"{rid}: {campo} no es una fecha y hora ISO") from None
    if fecha.utcoffset() != timedelta(0):
        raise ValueError(f"{rid}: {campo} va en UTC con zona (por ejemplo 2026-12-10T00:00:00Z)")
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


def cargar_inicios(ruta: Path = INICIOS) -> dict[tuple[str, int], datetime]:
    """(log, bucket) → inicio real de los buckets revisados (D48). Exige los tres campos, la fecha en UTC con zona y
    que ninguno se repita."""
    datos = yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}
    salida: dict[tuple[str, int], datetime] = {}
    for x in datos.get("inicios") or []:
        log, bucket = x.get("log"), x.get("bucket")
        if not isinstance(log, str) or not log or type(bucket) is not int or bucket < 0:
            raise ValueError(f"{ruta.name}: cada inicio lleva log y bucket (entero de 0 en adelante)")
        if (log, bucket) in salida:
            raise ValueError(f"{ruta.name}: {log}, bucket {bucket}, está repetido")
        salida[log, bucket] = _fecha_utc(x.get("inicio"), "inicio", f"{log}/{bucket}")
    return salida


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
               umbral: int | None = None, solo: frozenset[tuple[str, str, str]] | None = None) -> dict:
    """Por régimen, día UTC («2026-12-10») → {completa, marcas: marca → dominios distintos con nivel «senal»} (D38,
    decidida por André el 13-dic: día a día; cuenta lo mismo que `marcas_por_dia`). Una consulta por marca y
    régimen, con la ventana del régimen (`analisis/consultas.cql`). Una fila cuyo certificado trae un SAN de gob.mx
    cuenta como mención («probablemente oficial»); con `compartidas` (las llaves compartidas que el CLI contó sobre
    lo leído) y el `umbral` del catálogo, también una que llega al umbral solo por `llave_repetida` en una de esas
    llaves (D32/D37). Con `solo` (marca, día UTC, dominio) cuenta solo esas filas: el CLI le pasa las de la lectura
    de `marcas_por_dia`, para que una fila que llegó entre las dos lecturas no haga que los dos bloques difieran
    (auditoría I3 c).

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
                if solo is not None and (marca, cuando.date().isoformat(), f.dominio) not in solo:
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
    """Numerador (certificados con señal de cada CA, por su nombre público) frente al denominador, que aproxima los
    certificados distintos de esa CA: se cuenta por operador de log y por tipo (`precert` o final), y se toma el
    conteo mayor. Los tramos (2027h1, 2027h2) de un operador guardan certificados distintos (cada uno va al tramo de
    su vencimiento), así que se suman; dos operadores, o el precert y su final, son en buena parte el mismo
    certificado, así que no. Solo con precerts, una CA que manda casi todo como final (Let's Encrypt) salía con una
    tasa unas cinco veces más alta (medido en pruebas/resultados/*-traslape-operadores.md). `nombres` lleva la
    organización de `conteos_bucket` a su nombre público; varias organizaciones con el mismo nombre se suman antes
    del máximo. Sin `nombres`, la organización es el nombre.
    `por_millon` es None con menos de `MIN_ENTRADAS_Q3` entradas."""
    conteos: Counter = Counter()
    for (log, organizacion, tipo), n in cob.por_emisor_log.items():
        nombre = nombres.get(organizacion, organizacion) if nombres is not None else organizacion
        conteos[(nombre, operador_y_tramo(log)[0], tipo)] += n
    maximo: dict[str, int] = {}
    for (nombre, _, _), n in conteos.items():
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


# --- consulta 5 -------------------------------------------------------------------------------------------------

SITUACIONES_Q5 = ("definitivo", "presunto")
MOMENTOS_Q5 = ("despues", "antes", "sin_fecha")
CONJUNTO_TI, CONJUNTO_FUERA_TI = "ti", "fuera_ti"
CLAVE_NACIONAL = "00"
_SITUACION_Q5 = {DEFINITIVO: "definitivo", PRESUNTO: "presunto"}  # Desvirtuado y Sentencia Favorable no cuentan


@dataclass(frozen=True)
class FilaQ5:
    """Un renglón crudo de la consulta 5 (sin suprimir; `exportar_agregados` aplica celda, montos y la frase «menos
    de 5 proveedores; no se publica el monto»).

    - `conjunto`: `"ti"` = contratos APF de TI (del grafo); `"fuera_ti"` = contratos APF que no son de TI (de
      `contratos_69b_fuera_ti.csv`, no están en el grafo). No se traslapan y su unión NUNCA se publica (T4-1: un
      conjunto junto con uno que lo contiene deja despejar una celda por resta).
    - `clave` = "00" y `dependencia` = `contrato.NACIONAL`: con D40 (1) solo hay renglón nacional.
    - `situacion`: `"definitivo"` o `"presunto"` (D28 sin reversa: un RFC con fila Desvirtuado o Sentencia
      Favorable no cuenta). Presunto no es definitivo: van en renglones aparte.
    - `momento`: `"despues"` si la fecha del contrato (firma; si falta, inicio) es igual o posterior a la fecha de
      listado (D29: el definitivo en el DOF y, si falta, en la página del SAT; el presunto, su presunción),
      `"antes"` si es anterior, `"sin_fecha"` si el proveedor no tiene fecha de listado. Describe fechas, nada más.
    - `contratos`, `proveedores` (personas morales distintas, cruce solo por RFC exacto), `proveedores_mxn` (los que
      tienen algún contrato en MXN: decide si el monto se publica), `monto_mxn` (suma en MXN; otra moneda no se suma).
    - `gasto_ti_mxn`: gasto total de TI de la APF en MXN (denominador de `proporcion_gasto_ti`), solo en `"ti"`; en
      `"fuera_ti"` es None (no hay proporción).
    Cada conjunto trae siempre sus 6 renglones (2 situaciones × 3 momentos), también en 0.
    """
    clave: str
    dependencia: str
    situacion: str
    momento: str
    contratos: int
    proveedores: int
    monto_mxn: Decimal
    gasto_ti_mxn: Decimal | None
    proveedores_mxn: int
    conjunto: str


@dataclass(frozen=True)
class Consulta5:
    """`Resultados.consulta_5`: `filas` (los 6 renglones de «ti» y luego los 6 de «fuera_ti», ver `FilaQ5`),
    `contratos_ti_sin_rfc` (contratos de TI sin RFC ni nombre: persona física o RFC no válido; el cruce cubre solo
    personas morales y la nota del bloque da este número por la celda; es el «sin RFC ni nombre» de la limpieza) y
    las reglas de D28 y D29 con que se calculó."""
    filas: list[FilaQ5]
    contratos_ti_sin_rfc: int
    regla_d28: str
    fuente_d29: str


def clasificar_momento(fecha_contrato: date, fecha_lista: date | None) -> Literal["despues", "antes", "sin_fecha"]:
    """«despues» si `fecha_contrato >= fecha_lista` (el mismo día cuenta como después), «antes» si es anterior,
    «sin_fecha» sin fecha de listado. La misma regla que el conteo previo de D40 de `procesamiento.limpieza`."""
    if fecha_lista is None:
        return "sin_fecha"
    return "despues" if fecha_contrato >= fecha_lista else "antes"


def _rejilla(celdas: dict, gasto: Decimal | None, conjunto: str) -> list[FilaQ5]:
    filas = []
    for situacion in SITUACIONES_Q5:
        for momento in MOMENTOS_Q5:
            c = celdas.get((situacion, momento), {})
            filas.append(FilaQ5(CLAVE_NACIONAL, NACIONAL, situacion, momento, c.get("contratos", 0),
                                c.get("proveedores", 0), c.get("monto", Decimal(0)), gasto, c.get("proveedores_mxn", 0),
                                conjunto))
    return filas


def combinar_q5(contratos: Iterable[dict], situaciones: dict[str, Fila69B], gasto_ti: dict[str, Decimal] | None,
                conjunto: str = CONJUNTO_TI) -> list[FilaQ5]:
    """Oráculo de la consulta 5 en Python (pura), solo la fila nacional (D40).

    `contratos`: `rfc` (o None), `fecha`, `importe_mxn` (o None) y `clave`. `situaciones`: RFC → fila de la 69-B que
    usa la consulta (`situacion_para_consulta` con REGLA_D28 y FUENTE_D29). `gasto_ti`: {"00": gasto total de TI}, o
    None en el conjunto de fuera de TI. El cruce es por RFC exacto: un contrato sin RFC (persona física) nunca
    cruza."""
    celdas: dict[tuple[str, str], dict] = {}
    for c in contratos:
        fila = situaciones.get(c["rfc"]) if c["rfc"] is not None else None
        if fila is None or fila.situacion not in _SITUACION_Q5:
            continue
        clave = (_SITUACION_Q5[fila.situacion], clasificar_momento(c["fecha"], fecha_lista(fila, FUENTE_D29)))
        x = celdas.setdefault(clave, {"contratos": 0, "rfc": set(), "mxn": set(), "monto": Decimal(0)})
        x["contratos"] += 1
        x["rfc"].add(c["rfc"])
        if c["importe_mxn"] is not None:
            x["monto"] += c["importe_mxn"]
            x["mxn"].add(c["rfc"])
    for x in celdas.values():
        x["proveedores"], x["proveedores_mxn"] = len(x.pop("rfc")), len(x.pop("mxn"))
    gasto = None if gasto_ti is None else gasto_ti.get(CLAVE_NACIONAL, Decimal(0))
    return _rejilla(celdas, gasto, conjunto)


def filas_q5_fuera_ti(fuera_ti: Iterable[Contrato], lista69b: Iterable[Fila69B]) -> list[FilaQ5]:
    """El conjunto «Contratos APF fuera de TI» (D40), desde `contratos_69b_fuera_ti.csv` y `lista69b.csv`, con la
    misma regla que el grafo (D28 y D29 de `procesamiento.cargar_neo4j`)."""
    contratos = [{"rfc": c.rfc, "fecha": c.fecha, "importe_mxn": c.importe_mxn, "clave": c.clave_institucion}
                 for c in fuera_ti]
    return combinar_q5(contratos, situacion_para_consulta(lista69b, REGLA_D28, FUENTE_D29), None,
                       CONJUNTO_FUERA_TI)


def consulta_5(driver) -> list[FilaQ5]:
    """El conjunto «Contratos APF de TI» desde el grafo: el bloque `consulta_5` agrega en Cypher con
    `:Proveedor.situacion_69b` y `fecha_lista` (calculadas al cargar con REGLA_D28 y FUENTE_D29); aquí solo se
    completa la rejilla con ceros."""
    registros = _registros(driver, "consulta_5")
    gasto = a_decimal(registros[0]["gasto_ti"] if registros else 0)
    celdas = {(r["situacion"], r["momento"]): {"contratos": r["contratos"], "proveedores": r["proveedores"],
                                                "proveedores_mxn": r["proveedores_mxn"],
                                                "monto": a_decimal(r["monto_mxn"])}
              for r in registros if r["situacion"] is not None}
    return _rejilla(celdas, gasto, CONJUNTO_TI)


def armar_consulta_5(driver, contratos_ti: list[Contrato], lista69b: list[Fila69B],
                     fuera_ti: list[Contrato]) -> Consulta5:
    """Los dos conjuntos de la consulta 5 y el número de contratos de TI sin RFC (de los limpios, cuya huella
    coincide con la del grafo: `sha256_limpios` en :Carga)."""
    return Consulta5(consulta_5(driver) + filas_q5_fuera_ti(fuera_ti, lista69b), sin_rfc(contratos_ti), REGLA_D28,
                     FUENTE_D29)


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
    consulta_5: Consulta5 | None = None
    estados: MapaEstados | None = None
    configuracion: dict = field(default_factory=dict)


def _iso(t: datetime | None) -> str | None:
    return None if t is None else t.isoformat()


def _de_iso(t: str | None) -> datetime | None:
    return None if t is None else datetime.fromisoformat(t)


def a_json(r: Resultados) -> dict:
    return {
        **{k: v for k, v in asdict(r).items()
           if k not in ("regimenes", "consulta_1", "consulta_3", "consulta_4", "consulta_5", "estados")},
        "regimenes": [{"id": x.id, "desde": _iso(x.desde), "hasta": _iso(x.hasta),
                       "detector_version": x.detector_version, "logs": list(x.logs)} for x in r.regimenes],
        "consulta_1": [{"dominios": c.dominios, "acompanantes": c.acompanantes, "senales": c.senales,
                        "marcas": sorted(c.marcas), "desde": _iso(c.desde), "hasta": _iso(c.hasta)}
                       for c in r.consulta_1],
        "consulta_3": [asdict(f) for f in r.consulta_3],
        "consulta_4": [{**asdict(f), "monto_ti_mxn": str(f.monto_ti_mxn)} for f in r.consulta_4],
        "consulta_5": None if r.consulta_5 is None else {
            **{k: v for k, v in asdict(r.consulta_5).items() if k != "filas"},
            "filas": [{**asdict(f), "monto_mxn": str(f.monto_mxn),
                       "gasto_ti_mxn": None if f.gasto_ti_mxn is None else str(f.gasto_ti_mxn)}
                      for f in r.consulta_5.filas]},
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
        consulta_5=_consulta_5_de_json(d.get("consulta_5")),
        estados=None if e is None else MapaEstados([FilaEstado(**f) for f in e["filas"]], e["sin_estado"],
                                                   e["menciones_excluidas"], e["por_servicio"], e["gobmx_estatal"]),
        configuracion=d.get("configuracion", {}))


def _consulta_5_de_json(c: dict | None) -> Consulta5 | None:
    if c is None:
        return None
    filas = [FilaQ5(**{**f, "monto_mxn": Decimal(f["monto_mxn"]),
                       "gasto_ti_mxn": None if f["gasto_ti_mxn"] is None else Decimal(f["gasto_ti_mxn"])})
             for f in c["filas"]]
    return Consulta5(filas, c["contratos_ti_sin_rfc"], c["regla_d28"], c["fuente_d29"])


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
    args = argparse.ArgumentParser(description="Las 5 consultas y el mapa por estado (Neo4j en solo lectura y "
                                               "Cassandra como analista); resultados crudos a datos/privado/.")
    args.add_argument("--regimenes", type=Path, default=REGIMENES)
    args.add_argument("--inicios", type=Path, default=INICIOS, help="inicio real de los buckets revisados (D48)")
    args.add_argument("--desde-gobmx", type=fecha_utc, required=True, help="inicio de la ventana de gob_mx (UTC)")
    args.add_argument("--hasta", type=fecha_utc, required=True,
                      help="fecha u hora UTC con zona (2026-12-16T15:00Z): la de la carga a Neo4j en la corrida final")
    args.add_argument("--privado", type=Path, required=True, help="datos/privado/consultas.json")
    args.add_argument("--motor", choices=("gds", "python"), default="gds", help="python = plan B sin GDS")
    args.add_argument("--emisores", type=Path, default=EMISORES)
    args.add_argument("--dependencias", type=Path, default=DEPENDENCIAS)
    args.add_argument("--exclusiones", type=Path, default=EXCLUSIONES)
    args.add_argument("--revision", type=Path, default=REVISION)
    args.add_argument("--limpios", type=Path, default=PRIVADO / "limpios",
                      help="los CSV de procesamiento.limpieza (consulta 5: contratos fuera de TI y 69-B)")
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
        inicios = cargar_inicios(opciones.inicios)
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
    try:
        contratos_ti, lectura = cargar_limpios(opciones.limpios)
        fuera_ti = cargar_fuera_ti(opciones.limpios)
    except (OSError, ValueError, KeyError) as error:
        print(f"ALTO: no se leen los limpios de {opciones.limpios} ({type(error).__name__}); corre "
              "`python -m procesamiento.limpieza` y recarga el grafo", file=sys.stderr)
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
        esperada = {**configuracion_carga(opciones.emisores, opciones.dependencias, opciones.exclusiones, umbral,
                                          opciones.limpios),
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
        coberturas = {r.id: cobertura(sesion, r.logs, r.desde, r.hasta, inicios) for r in regimenes}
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
            consulta_2=consulta_2(sesion, marcas, regimenes, compartidas, umbral,
                                  solo=frozenset((s.marca, s.detectado_en.date().isoformat(), s.dominio)
                                                 for s in senales)),
            consulta_3=consulta_3(driver, regimenes, coberturas, nombres),
            consulta_4=consulta_4(driver, opciones.desde_gobmx, hasta),
            consulta_5=armar_consulta_5(driver, contratos_ti, lectura.filas, fuera_ti),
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
    c5 = {conjunto: sum(f.contratos for f in r.consulta_5.filas if f.conjunto == conjunto)
          for conjunto in (CONJUNTO_TI, CONJUNTO_FUERA_TI)}
    print(f"consulta 4: {len(r.consulta_4)} renglones (dependencias APF y «{SIN_DEPENDENCIA}»); consulta 5: "
          f"{celda(c5[CONJUNTO_TI])} contratos APF de TI y {celda(c5[CONJUNTO_FUERA_TI])} fuera de TI con proveedor "
          "en la 69-B (definitivo o presunto)")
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

