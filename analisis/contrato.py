"""Contrato de `publico/agregados.json` (Plan 3, Tarea 1): esquema, despejes, fugas y vocabulario.

`validar(doc)` da la lista de problemas; vacía quiere decir publicable. Cada problema nombra la ruta y el tipo,
nunca el valor que lo disparó.
"""

import csv
import json
import re
import unicodedata
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import cache, cached_property
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

from analisis.supresion import MINIMO_MEDIANA, despejadas

VERSION_CONTRATO = "2.0.0"  # 2.0.0: consulta_2 va por día UTC en `tiempos` (D38); antes, `semanas`
RAIZ = Path(__file__).resolve().parents[1]
ESQUEMA = RAIZ / "publico" / "agregados.schema.json"
ESTATICOS = RAIZ / "datos" / "estaticos"

# Valores fijos que no vienen de un catálogo.
NACIONAL = "Nacional"  # renglón nacional de la consulta 5
OTRAS = "Otras"  # CA o dependencias que se juntan
SIN_DEPENDENCIA = "Sin dependencia asignada"  # subdominios gob.mx que nadie revisó (D31)
OTRAS_MARCAS = "otras"  # serie y renglón de las marcas chicas
SIN_MAPA = "sin_mapa"  # la CA de un CN que no está en emisores.csv (el mismo nombre del nodo `:CA` en Neo4j)
ESPECIALES = {"marca": {OTRAS_MARCAS}, "ca": {OTRAS, SIN_MAPA}, "dependencia": {NACIONAL, OTRAS, SIN_DEPENDENCIA}}
# Solo valen en un documento con `sintetico: true`.
DEL_EJEMPLO = {
    "ca": {f"CA de ejemplo {letra}" for letra in "ABCDE"},
    "dependencia": {f"Dependencia de ejemplo {i}" for i in range(1, 9)},
    "siglas": {f"EJ{i}" for i in range(1, 9)},
}
CERRADAS = ("marca", "ca", "dependencia", "siglas", "cve", "servicio")

# Patrones (sin distinguir mayúsculas).
DOMINIO = re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}\b", re.IGNORECASE | re.ASCII)
RFC = re.compile(r"\b[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}\b", re.IGNORECASE)
_PERMITIDO = "gob.mx"  # el literal `gob.mx`; en `*.gob.mx` el patrón también encuentra solo `gob.mx`
_LARGO_NOMBRE = 6  # un nombre más corto solo coincide con la cadena entera

# Sin acentos ni mayúsculas. «campaña(s)» solo vale precedida de «candidato(s) a».
VOCABULARIO_PROHIBIDO = ("fraude", "fraudulent", "estafa", "delito", "culpable", "sitio malicioso",
                         "phishing confirmado", "campana confirmada", "senal confirmada",
                         "falla de debida diligencia")
EXCEPCIONES = ("no es fraude confirmado", "no es un fraude confirmado", "no son fraude confirmado")
# Un nombre de módulo o de archivo (`procesamiento.campanas`, `campanas.py`) no es la palabra.
_CAMPANA = re.compile(r"(?<![./\w])campanas?(?!\w|\.py\b|/)")
_CANDIDATO = re.compile(r"\bcandidat[oa]s? a $")

# Ruta del total → rutas de sus partes. `[*]` recorre una lista; si el total también la recorre, la parte usa el
# mismo renglón. `[campo=valor]` y `[campo!=valor]` filtran; `{r}` toma el valor del total.
RELACIONES = {
    "estados.filas[*].total": ("estados.filas[*].nivel1", "estados.filas[*].nivel2"),
    "kpis[id=senales].valor": ("estados.filas[*].total", "estados.sin_estado"),
    "consulta_1.total": ("consulta_1.por_tamano[*].n",),
    "regimenes[id={r}].senales": ("consulta_3[regimen={r}].senales",),
    "kpis[id=subdominios_gobmx].valor": ("consulta_4[*].subdominios",),
    "kpis[id=contratos_ti].valor": ("consulta_4[*].contratos_ti",),
    "kpis[id=senales_con_servicio].valor": ("estados.por_servicio[*].n",),
    "kpis[id=subdominios_gobmx_estatal].valor": ("estados.gobmx_estatal[*].n",),
    f"consulta_5[dependencia={NACIONAL},situacion={{s}},momento={{m}}].contratos":
        (f"consulta_5[dependencia!={NACIONAL},situacion={{s}},momento={{m}}].contratos",),
    f"consulta_5[dependencia={NACIONAL},situacion={{s}},momento={{m}}].monto_mxn":
        (f"consulta_5[dependencia!={NACIONAL},situacion={{s}},momento={{m}}].monto_mxn",),
}
# Renglón, campo derivado, conteos de los que sale y mínimo de cada conteo: el derivado solo se ve si sus conteos
# se ven (y llegan al mínimo).
DERIVADOS = (
    ("estados.filas[*]", "por_100k", ("total",), 0),
    ("consulta_3[*]", "por_millon", ("senales",), 0),
    ("consulta_4[*]", "monto_ti_mxn", ("proveedores_ti",), 0),
    ("consulta_5[*]", "monto_mxn", ("proveedores",), 0),
    ("consulta_5[*]", "proporcion_gasto_ti", ("proveedores", "monto_mxn"), 0),
    ("consulta_1.por_marca[*]", "mediana_dominios", ("n",), MINIMO_MEDIANA),
    ("consulta_1.por_marca[*]", "mediana_duracion_dias", ("n",), MINIMO_MEDIANA),
)


def normalizar(texto: str) -> str:
    """Sin acentos, en minúsculas y con los espacios juntos."""
    sin_acentos = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(sin_acentos.casefold().split())


def _palabras(texto: str) -> str:
    """Normalizado y sin puntuación: «Proveedor, S.A.» → «proveedor s a»."""
    return " ".join(re.sub(r"[\W_]+", " ", normalizar(texto)).split())


@dataclass(frozen=True)
class Prohibidos:
    """Lo que nunca sale: dominios de `senales`, RFC y nombres de proveedores de los CSV limpios."""
    dominios: frozenset[str]
    rfc: frozenset[str]
    nombres: frozenset[str]

    @cached_property
    def _indice(self) -> tuple[frozenset[str], frozenset[str], frozenset[str], frozenset[str], int]:
        nombres = {_palabras(n) for n in self.nombres} - {""}
        largos = frozenset(n for n in nombres if len(n) >= _LARGO_NOMBRE)
        return (frozenset(d.strip().strip(".").lower() for d in self.dominios),
                frozenset(r.strip().upper() for r in self.rfc), largos, frozenset(nombres - largos),
                max((n.count(" ") + 1 for n in largos), default=0))


def fugas_en(texto: str, prohibidos: Prohibidos, *, dominios_por_patron: bool = False,
             exentos: frozenset[str] = frozenset()) -> list[str]:
    """Tipos de fuga en un texto: «dominio», «nombre» o «rfc».

    - Dominio: con `dominios_por_patron`, cualquiera menos `gob.mx`; siempre, uno de `prohibidos` por nombre completo
      (o un subdominio suyo).
    - RFC: el patrón (menos los `exentos`) o uno de `prohibidos`.
    - Nombre: uno de `prohibidos` como palabras completas, sin acentos ni puntuación.
    """
    dominios, rfcs, largos, cortos, maximo = prohibidos._indice
    tipos = set()
    for m in DOMINIO.finditer(texto):
        nombre = m.group().lower()
        etiquetas = nombre.split(".")
        if (dominios_por_patron and nombre != _PERMITIDO) or any(
                ".".join(etiquetas[i:]) in dominios for i in range(len(etiquetas) - 1)):
            tipos.add("dominio")
    if any(m.group().upper() not in exentos for m in RFC.finditer(texto)) or (
            rfcs and not rfcs.isdisjoint(re.findall(r"[A-ZÑ&0-9]+", texto.upper()))):
        tipos.add("rfc")
    palabras = _palabras(texto)
    if palabras in cortos:
        tipos.add("nombre")
    elif largos:
        p = palabras.split()
        if any(" ".join(p[i:i + n]) in largos for n in range(1, maximo + 1) for i in range(len(p) - n + 1)):
            tipos.add("nombre")
    return sorted(tipos)


def acusaciones(texto: str) -> list[str]:
    """Palabras del vocabulario prohibido en el texto (normalizadas), y «campana» si va sin «candidatos a»."""
    t = normalizar(texto)
    for frase in EXCEPCIONES:
        t = t.replace(frase, " ")
    salida = [p for p in VOCABULARIO_PROHIBIDO if re.search(rf"\b{re.escape(p)}", t)]
    if any(not _CANDIDATO.search(t[:m.start()]) for m in _CAMPANA.finditer(t)):
        salida.append("campana")
    return salida


# --- rutas ------------------------------------------------------------------------------------------------------

_TOKEN = re.compile(r"([^.\[\]]+)|\[([^\]]*)\]")
_CONDICION = re.compile(r"(\w+)(!?=)(.*)")


def _buscar(nodo, segmentos: list[tuple[str, str]], ruta: str, vinculos: dict) -> Iterator[tuple[str, object, dict]]:
    """(ruta concreta, valor, vínculos) de cada nodo que cumple el patrón."""
    if not segmentos:
        yield ruta, nodo, vinculos
        return
    (clave, filtro), resto = segmentos[0], segmentos[1:]
    if clave:
        if isinstance(nodo, dict) and clave in nodo:
            yield from _buscar(nodo[clave], resto, f"{ruta}.{clave}" if ruta else clave, vinculos)
        return
    if not isinstance(nodo, list):
        return
    for i, elemento in enumerate(nodo):
        nuevos = _filtrar(elemento, filtro, ruta, i, vinculos)
        if nuevos is not None:
            yield from _buscar(elemento, resto, f"{ruta}[{i}]", nuevos)


def _filtrar(elemento, filtro: str, ruta: str, i: int, vinculos: dict) -> dict | None:
    if filtro == "*":
        if vinculos.get(("*", ruta), i) != i:
            return None
        return {**vinculos, ("*", ruta): i}
    nuevos = dict(vinculos)
    for condicion in filtro.split(","):
        campo, operador, valor = _CONDICION.fullmatch(condicion).groups()
        actual = elemento.get(campo) if isinstance(elemento, dict) else None
        if valor.startswith("{"):
            if nuevos.setdefault(valor, actual) != actual:
                return None
        elif (actual == valor) != (operador == "="):
            return None
    return nuevos


def _patron(ruta: str) -> list[tuple[str, str]]:
    return _TOKEN.findall(ruta)


def _numero(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def despejes(doc: dict) -> list[str]:
    """Celdas ocultas que se despejan: (1) una sola parte oculta con el total visible; (2) un resto forzado (ver
    `supresion.despejadas`); (3) una tasa, proporción, monto o mediana visible con su conteo oculto. También un
    total oculto cuyas partes se ven todas, y un desglose que no cuadra con su total."""
    problemas = []
    for patron_total, patrones in RELACIONES.items():
        for ruta, total, vinculos in _buscar(doc, _patron(patron_total), "", {}):
            partes = [(r, v) for p in patrones for r, v, _ in _buscar(doc, _patron(p), "", vinculos)]
            if not partes:
                continue
            valores = [v for _, v in partes]
            if _numero(total):
                problemas += [f"despeje: {partes[i][0]} sale de {ruta}" for i in despejadas(total, valores)]
            elif all(_numero(v) for v in valores):
                problemas.append(f"despeje: {ruta} sale de la suma de sus partes")
    for patron, campo, conteos, minimo in DERIVADOS:
        for ruta, renglon, _ in _buscar(doc, _patron(patron), "", {}):
            if isinstance(renglon, dict) and renglon.get(campo) is not None and not all(
                    _numero(renglon.get(c)) and renglon[c] >= minimo for c in conteos):
                problemas.append(f"despeje: {ruta}.{campo} se ve con su conteo oculto")
    return problemas


# --- vocabulario cerrado ----------------------------------------------------------------------------------------

def vocabulario_base() -> dict[str, frozenset[str]]:
    """Lo que hoy dicen los catálogos versionados: marcas, entidades, servicios estatales y el `nombre_publico` de
    `emisores.csv` si ya existe. La Tarea 10 le suma las dependencias revisadas y las instituciones compradoras."""
    marcas = yaml.safe_load((ESTATICOS / "marcas.yaml").read_text())
    estados = yaml.safe_load((ESTATICOS / "estados.yaml").read_text())
    emisores = ESTATICOS / "emisores.csv"
    cas = set()
    if emisores.exists():
        with emisores.open(newline="") as f:
            cas = {fila["nombre_publico"] for fila in csv.DictReader(f) if fila.get("nombre_publico")}
    return {
        "marca": frozenset(m["id"] for m in marcas["marcas"]),
        "ca": frozenset(cas),
        "dependencia": frozenset(),
        "siglas": frozenset(),
        "cve": frozenset(e["clave"] for e in estados["estados"]),
        "servicio": frozenset(estados["servicios_estatales"]),
    }


def _cadenas(nodo, ruta: str = "") -> Iterator[tuple[str, str]]:
    """Todas las cadenas del documento, claves incluidas, con su ruta."""
    if isinstance(nodo, dict):
        for clave, valor in nodo.items():
            sub = f"{ruta}.{clave}" if ruta else str(clave)
            yield sub, str(clave)
            yield from _cadenas(valor, sub)
    elif isinstance(nodo, list):
        for i, valor in enumerate(nodo):
            yield from _cadenas(valor, f"{ruta}[{i}]")
    elif isinstance(nodo, str):
        yield ruta, nodo


def _cerradas(nodo, ruta: str = "") -> Iterator[tuple[str, str, object]]:
    """(ruta, clave, valor) de cada campo de vocabulario cerrado."""
    if isinstance(nodo, dict):
        for clave, valor in nodo.items():
            sub = f"{ruta}.{clave}" if ruta else clave
            if clave in CERRADAS:
                yield sub, clave, valor
            else:
                yield from _cerradas(valor, sub)
    elif isinstance(nodo, list):
        for i, valor in enumerate(nodo):
            yield from _cerradas(valor, f"{ruta}[{i}]")


@cache
def _validador() -> Draft202012Validator:
    return Draft202012Validator(json.loads(ESQUEMA.read_text()))


def validar(doc: dict, prohibidos: Prohibidos | None = None,
            vocabulario: Mapping[str, frozenset[str]] | None = None) -> list[str]:
    """Problemas que impiden publicar `doc`: esquema, despejes, dominios, RFC, `prohibidos`, vocabulario prohibido y
    vocabulario cerrado. Con `sintetico: false`, también cualquier rastro del ejemplo. Lista vacía = publicable."""
    prohibidos = prohibidos or Prohibidos(frozenset(), frozenset(), frozenset())
    sintetico = doc.get("sintetico") is True
    problemas = [f"esquema: {e.json_path}: {e.validator}" for e in _validador().iter_errors(doc)]
    if not problemas:  # los despejes suponen la forma del esquema
        problemas += despejes(doc)
    for ruta, texto in _cadenas(doc):
        problemas += [f"{ruta}: {tipo}" for tipo in fugas_en(texto, prohibidos, dominios_por_patron=True)]
        problemas += [f"{ruta}: vocabulario prohibido ({p})" for p in acusaciones(texto)]
        t = normalizar(texto)
        # la clave de primer nivel `sintetico` es del contrato, no un rastro del ejemplo
        if not sintetico and ruta != "sintetico" and ("sintetic" in t or "de ejemplo" in t):
            problemas.append(f"{ruta}: rastro del ejemplo sintético")
    permitido = dict(vocabulario if vocabulario is not None else vocabulario_base())
    for ruta, clave, valor in _cerradas(doc):
        validos = permitido.get(clave, frozenset()) | ESPECIALES.get(clave, set())
        if sintetico:
            validos |= DEL_EJEMPLO.get(clave, set())
        if valor is not None and valor not in validos:
            problemas.append(f"{ruta}: fuera del vocabulario cerrado")
    return problemas
