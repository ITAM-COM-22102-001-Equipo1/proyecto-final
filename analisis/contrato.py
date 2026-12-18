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

from analisis.supresion import CELDA_MINIMA, MINIMO_MEDIANA, TOLERANCIA, acotar, despejadas, fijas, rango

# Versión: el número mayor sube cuando cambia la forma (un campo nuevo, quitado o con otro tipo); el menor, cuando
# solo se aflojan o se aprietan reglas sin cambiar la forma. Cada cambio lleva su línea en publico/CONTRATO.md.
# 2.0.0: consulta_2 va por día UTC en `tiempos` (D38); antes, `semanas`.
# 3.0.0: consulta_5 lleva `conjunto` (TI o fuera de TI, D40) y la consulta 4 el renglón sin dominio revisado.
VERSION_CONTRATO = "3.0.0"
RAIZ = Path(__file__).resolve().parents[1]
ESQUEMA = RAIZ / "publico" / "agregados.schema.json"
ESTATICOS = RAIZ / "datos" / "estaticos"

# Valores fijos que no vienen de un catálogo.
NACIONAL = "Nacional"  # renglón nacional de la consulta 5
OTRAS = "Otras"  # CA o dependencias que se juntan
SIN_DEPENDENCIA = "Sin dependencia asignada"  # subdominios gob.mx que nadie revisó (D31)
SIN_REVISAR = "Dependencias sin dominio revisado"  # contratos de TI de las dependencias APF fuera de la tabla
OTRAS_MARCAS = "otras"  # serie y renglón de las marcas chicas
SIN_MAPA = "sin_mapa"  # la CA de un CN que no está en emisores.csv (el mismo nombre del nodo `:CA` en Neo4j)
ESPECIALES = {"marca": {OTRAS_MARCAS}, "ca": {OTRAS, SIN_MAPA},
              "dependencia": {NACIONAL, OTRAS, SIN_DEPENDENCIA, SIN_REVISAR}}
CONJUNTOS_Q5 = ("ti", "fuera_ti")  # contratos APF de TI y fuera de TI: no se traslapan y su unión no se publica
SITUACIONES_Q5 = ("definitivo", "presunto")
MOMENTOS_Q5 = ("despues", "antes", "sin_fecha")
RENGLONES_Q5 = len(CONJUNTOS_Q5) * len(SITUACIONES_Q5) * len(MOMENTOS_Q5)  # 12: cada conjunto trae sus 6, también en 0
# Unidades de operación (enteros sin suprimir) y de porcentaje: solo valen para estos KPI (auditoría I5).
KPI_OPERACION = frozenset({"entradas", "faltantes", "parse_errors"})
UNIDADES_OPERACION = frozenset({"entradas", "errores"})
KPI_POR_CIENTO = "celdas_ocultas_pct."
# Solo valen en un documento con `sintetico: true`.
DEL_EJEMPLO = {
    "ca": {f"CA de ejemplo {letra}" for letra in "ABCDE"},
    "dependencia": {f"Dependencia de ejemplo {i}" for i in range(1, 9)},
    "siglas": {f"EJ{i}" for i in range(1, 9)},
}
CERRADAS = ("marca", "ca", "dependencia", "siglas", "cve", "servicio")

# Patrones (sin distinguir mayúsculas). Los de siempre, en ASCII sobre el texto tal cual:
DOMINIO = re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}\b", re.IGNORECASE | re.ASCII)
RFC = re.compile(r"\b[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}\b", re.IGNORECASE)
# Y los del tablero (lib/huella/fuga.ts, auditorías I3 e I4), sobre el texto ya preparado por `preparar`: etiquetas
# con letras y dígitos de cualquier alfabeto, cualquier cosa que no sea letra después del TLD, y el RFC con guion o
# espacio entre sus partes y fronteras Unicode. `fugas_en` usa los dos juegos: atrapa todo lo que atrapa el tablero.
_LETRA = r"(?:[^\W_]|-)"  # \p{L}, \p{N} o guion
DOMINIO_ESTRICTO = re.compile(rf"(?<![\w-]){_LETRA}+(?:\.{_LETRA}+)*\.(?:xn--[a-z0-9-]+|[a-z]{{2,}})(?![a-z])",
                              re.IGNORECASE)
# Entre las partes del RFC: espacio, guion, guion tipográfico (U+2010, U+2011), guion de cifra y guion largo
# (U+2012, U+2013) o diagonal (M5). Los seis dígitos son una fecha plausible: mes 01 a 12, día 01 a 31 (M4).
_SEP_RFC = "[\\s\\-\u2010\u2011\u2012\u2013/]"
_FECHA_RFC = r"\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])"
RFC_ESTRICTO = re.compile(rf"(?<![^\W_])[A-ZÑ&]{{3,4}}{_SEP_RFC}?{_FECHA_RFC}{_SEP_RFC}?[A-Z0-9]{{3}}(?![^\W_])",
                          re.IGNORECASE)
_SEPARADORES = re.compile(_SEP_RFC)
# Puntos disfrazados: «[.]», «(.)», «{.}», «[dot]», «(punto)», « punto com», « dot com», «·» y « . » (M5).
_DISFRAZ = re.compile(r"\[\.\]|\(\.\)|\{\.\}|[\[({](?:dot|punto)[\])}]|\s+(?:dot|punto)\s+(?=(?:com|net|org|mx)\b)"
                      r"|\u00b7|\s+\.\s+(?=[^\W\d_])", re.IGNORECASE)
_PUNTOS = re.compile("[。｡]")  # punto ideográfico y su forma de medio ancho (NFKC no los vuelve «.»)
_PERMITIDO = "gob.mx"  # el literal `gob.mx`; en `*.gob.mx` el patrón también encuentra solo `gob.mx`
_LARGO_NOMBRE = 6  # un nombre más corto solo coincide con la cadena entera

# Sin acentos ni mayúsculas. «campaña(s)» solo vale precedida de «candidato(s) a». Las tres listas son las del
# tablero (lib/huella/fuga.ts, auditoría I2): si una cambia, la otra también.
VOCABULARIO_PROHIBIDO = ("fraude", "fraudulent", "estafa", "delito", "culpable", "sitio malicioso",
                         "phishing confirmad", "phishings confirmad", "campana confirmad", "campanas confirmad",
                         "senal confirmad", "senales confirmad", "falla de debida diligencia",
                         # el contexto de la 69-B (auditoría M3)
                         "efos", "operaciones simuladas", "sitio falso", "sitios falso", "lista negra", "confirmamos")
# Como subcadena, sin frontera a la izquierda: «defraudaron», «ciberfraude», «estafadores», «delitos».
SUBCADENAS_PROHIBIDAS = ("fraud", "delito", "estafa")
# Raíces con frontera a la izquierda: «maliciosos», «delincuentes», «corrupción»… pero no «anticorrupción» ni
# «discriminar». «suplanta» y «víctima» NO van: el corpus real las usa.
RAICES_PROHIBIDAS = ("malicios", "defraud", "delincuen", "delict", "crimin", "ilicit", "ilegal", "corrup",
                     "fantasma", "facturer", "evasion", "lavado",
                     # el contexto de la 69-B (auditoría M3)
                     "simulador", "evasor", "evad", "crimen", "apocrif", "fachada", "sancionad", "inhabilitad")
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
    # el renglón sin dominio revisado no tiene subdominios (null: nadie los buscó) y no entra a esta relación
    "kpis[id=subdominios_gobmx].valor": (f"consulta_4[dependencia!={SIN_REVISAR}].subdominios",),
    "kpis[id=contratos_ti].valor": ("consulta_4[*].contratos_ti",),
    "kpis[id=senales_con_servicio].valor": ("estados.por_servicio[*].n",),
    "kpis[id=subdominios_gobmx_estatal].valor": ("estados.gobmx_estatal[*].n",),
    # Con D40 (1) solo hay renglón nacional y estas dos no tienen partes; quedan por si vuelve el desglose. Cada
    # conjunto con el suyo: la unión de los dos nunca se publica.
    f"consulta_5[dependencia={NACIONAL},conjunto={{c}},situacion={{s}},momento={{m}}].contratos":
        (f"consulta_5[dependencia!={NACIONAL},conjunto={{c}},situacion={{s}},momento={{m}}].contratos",),
    f"consulta_5[dependencia={NACIONAL},conjunto={{c}},situacion={{s}},momento={{m}}].monto_mxn":
        (f"consulta_5[dependencia!={NACIONAL},conjunto={{c}},situacion={{s}},momento={{m}}].monto_mxn",),
}
# Desigualdades Σ izquierda ≤ Σ derecha que los datos cumplen aunque no se publiquen como total (auditoría I3): cada
# proveedor tiene al menos un contrato en su renglón; cada candidato a campaña trae al menos una marca, así que cada
# `por_marca.n` cabe en el total y el total cabe en su suma. Con `por_renglon`, una desigualdad por cada valor de la
# izquierda (la derecha usa el mismo renglón); si no, una sola con todos.
COTAS = (
    ("consulta_4[*].proveedores_ti", "consulta_4[*].contratos_ti", True),
    ("consulta_5[*].proveedores", "consulta_5[*].contratos", True),
    ("consulta_1.por_marca[*].n", "consulta_1.total", True),
    ("consulta_1.total", "consulta_1.por_marca[*].n", False),
)
# Lo que quien ataca puede suponer aunque no esté garantizado: un nivel 2 trae un servicio estatal en el nombre, pero
# el servicio va en la evidencia de la marca estatal y esa fila puede no llegar a señal. Solo sirve para buscar
# celdas despejadas, y se descarta si el documento lo contradice (entonces nadie puede suponerlo).
SUPUESTAS = (
    ("estados.filas[*].nivel2", "kpis[id=senales_con_servicio].valor", False),
)
# Renglón, campo derivado, conteos de los que sale y mínimo de cada conteo: el derivado solo se ve si sus conteos
# se ven (y llegan al mínimo). Un monto pide 5 proveedores publicados: con menos, no se publica.
DERIVADOS = (
    ("estados.filas[*]", "por_100k", ("total",), 0),
    ("consulta_3[*]", "por_millon", ("senales",), 0),
    ("consulta_4[*]", "monto_ti_mxn", ("proveedores_ti",), CELDA_MINIMA),
    ("consulta_5[*]", "monto_mxn", ("proveedores",), CELDA_MINIMA),
    ("consulta_5[*]", "proporcion_gasto_ti", ("proveedores", "monto_mxn"), 0),
    ("consulta_1.por_marca[*]", "mediana_dominios", ("n",), MINIMO_MEDIANA),
    ("consulta_1.por_marca[*]", "mediana_duracion_dias", ("n",), MINIMO_MEDIANA),
)


def _sin_invisibles(texto: str) -> str:
    """Sin caracteres de formato (\\p{Cf}: ancho cero, guion blando, marcas bidi): no se ven y parten palabras."""
    return "".join(c for c in texto if unicodedata.category(c) != "Cf")


# Letras cirílicas y griegas que se ven como latinas (auditoría M3): «frаude» con «а» cirílica. Se aplican después de
# quitar acentos y antes de pasar a minúsculas, cada mayúscula y minúscula por cómo se ve.
CONFUNDIBLES = {
    # cirílico
    "а": "a", "в": "b", "е": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p", "с": "c", "т": "t", "у": "y",
    "х": "x", "і": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "һ": "h", "ӏ": "l", "ԛ": "q", "ԝ": "w",
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C", "Т": "T", "У": "Y",
    "Х": "X", "І": "I", "Ј": "J", "Ѕ": "S", "Ԁ": "D", "Һ": "H", "Ӏ": "I", "Ԛ": "Q", "Ԝ": "W",
    # griego
    "α": "a", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t", "υ": "u", "χ": "x",
    "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K", "Μ": "M", "Ν": "N", "Ο": "O", "Ρ": "P",
    "Τ": "T", "Υ": "Y", "Χ": "X",
}
_CONFUNDIBLES = str.maketrans(CONFUNDIBLES)


def normalizar(texto: str) -> str:
    """Sin invisibles ni acentos, con las letras cirílicas y griegas que se ven como latinas vueltas latinas, en
    minúsculas y con los espacios juntos (como `normalizar` del tablero)."""
    sin_acentos = "".join(c for c in unicodedata.normalize("NFKD", _sin_invisibles(texto))
                          if not unicodedata.category(c).startswith("M"))
    return " ".join(sin_acentos.translate(_CONFUNDIBLES).casefold().split())


def preparar(texto: str) -> str:
    """Para buscar dominios y RFC: NFKC (anchos completos), sin invisibles y con los puntos disfrazados («[.]»,
    «(dot)», «[punto]», el punto ideográfico) vueltos puntos (`prepararDominios` del tablero)."""
    return _PUNTOS.sub(".", _DISFRAZ.sub(".", _sin_invisibles(unicodedata.normalize("NFKC", texto))))


def _rfc_canonico(rfc: str) -> str:
    return _SEPARADORES.sub("", rfc).upper()


def _palabras(texto: str) -> str:
    """Normalizado, sin puntuación y con las letras sueltas seguidas juntas: «Proveedor, S.A. de C.V.» →
    «proveedor sa de cv», igual que «PROVEEDOR SA DE CV» (auditoría M2)."""
    salida: list[str] = []
    suelta = False
    for p in re.sub(r"[\W_]+", " ", normalizar(texto)).split():
        if len(p) == 1 and p.isalpha() and suelta:
            salida[-1] += p
        else:
            salida.append(p)
        suelta = len(p) == 1 and p.isalpha()
    return " ".join(salida)


# Razones sociales al final de un nombre, ya en `_palabras` (auditoría M2): el nombre también se busca sin ella.
_RAZON_SOCIAL = re.compile(r" (?:sa|sab|sapi|sas|s de rl|sc|spr de rl|sc de rl|s en c)(?: de cv)?(?: sofom enr| er)?$"
                           r"| (?:ac|snc|iap|abp)$")


def _sin_razon_social(nombre: str) -> str:
    return _RAZON_SOCIAL.sub("", nombre)


@dataclass(frozen=True)
class Prohibidos:
    """Lo que nunca sale: dominios de `senales`, RFC y nombres de proveedores de los CSV limpios."""
    dominios: frozenset[str]
    rfc: frozenset[str]
    nombres: frozenset[str]
    permitidos: frozenset[str] = frozenset()  # instituciones: un nombre sin razón social que sea una no se busca

    @cached_property
    def _indice(self) -> tuple[frozenset[str], frozenset[str], frozenset[str], frozenset[str], int]:
        nombres = {_palabras(n) for n in self.nombres} - {""}
        permitidos = {_palabras(n) for n in self.permitidos}
        # sin razón social, solo si le quedan dos palabras o más: «acme soluciones» sí, «zqsoft» suelta no (una sola
        # palabra coincidiría con texto común)
        cortados = {c for n in nombres if (c := _sin_razon_social(n)) != n and " " in c and len(c) >= _LARGO_NOMBRE}
        nombres |= cortados - permitidos
        largos = frozenset(n for n in nombres if len(n) >= _LARGO_NOMBRE)
        return (frozenset(d.strip().strip(".").lower() for d in self.dominios),
                frozenset(r.strip().upper() for r in self.rfc), largos, frozenset(nombres - largos),
                max((n.count(" ") + 1 for n in largos), default=0))


def fugas_en(texto: str, prohibidos: Prohibidos, *, dominios_por_patron: bool = False,
             exentos: frozenset[str] = frozenset()) -> list[str]:
    """Tipos de fuga en un texto: «dominio», «nombre» o «rfc».

    - Dominio: con `dominios_por_patron`, cualquiera menos `gob.mx`; siempre, uno de `prohibidos` por nombre completo
      (o un subdominio suyo).
    - RFC: el patrón (menos los `exentos`, comparados sin separadores) o uno de `prohibidos`.
    - Nombre: uno de `prohibidos` como palabras completas, sin acentos ni puntuación.

    Dominios y RFC se buscan con los patrones de siempre sobre el texto tal cual y con los del tablero sobre el texto
    preparado (`preparar`): basta con que uno los encuentre.
    """
    dominios, rfcs, largos, cortos, maximo = prohibidos._indice
    tipos = set()
    listo = preparar(texto)
    candidatos = {m.group().lower() for m in DOMINIO.finditer(texto)}
    candidatos |= {m.group().lower() for m in DOMINIO_ESTRICTO.finditer(listo)}
    for nombre in candidatos:
        etiquetas = nombre.split(".")
        if (dominios_por_patron and nombre != _PERMITIDO) or any(
                ".".join(etiquetas[i:]) in dominios for i in range(len(etiquetas) - 1)):
            tipos.add("dominio")
    encontrados = {m.group().upper() for m in RFC.finditer(texto)}
    encontrados |= {_rfc_canonico(m.group()) for m in RFC_ESTRICTO.finditer(listo)}
    fichas = set(re.findall(r"[A-ZÑ&0-9]+", texto.upper())) | set(re.findall(r"[A-ZÑ&0-9]+", listo.upper()))
    if any(r not in exentos for r in encontrados) or (rfcs and not rfcs.isdisjoint(fichas | encontrados)):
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
    salida += [p for p in SUBCADENAS_PROHIBIDAS if p in t and not any(p in s for s in salida)]
    salida += [p for p in RAICES_PROHIBIDAS if re.search(rf"(?<!\w){re.escape(p)}", t)]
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


def _instancias(doc: dict) -> list[tuple[str, object, list[tuple[str, object]]]]:
    """(ruta del total, total, [(ruta de la parte, valor)]) de cada relación de `RELACIONES` con partes."""
    salida = []
    for patron_total, patrones in RELACIONES.items():
        for ruta, total, vinculos in _buscar(doc, _patron(patron_total), "", {}):
            partes = [(r, v) for p in patrones for r, v, _ in _buscar(doc, _patron(p), "", vinculos)]
            if partes:
                salida.append((ruta, total, partes))
    return salida


def _cotas(doc: dict, cotas) -> tuple[list[tuple[list[str], list[str]]], dict[str, tuple[float, float]]]:
    """Las desigualdades concretas de `COTAS` o `SUPUESTAS` en el documento, y el rango de cada celda que tocan."""
    desigualdades, rangos = [], {}
    for izquierda, derecha, por_renglon in cotas:
        menores = list(_buscar(doc, _patron(izquierda), "", {}))
        grupos = [[m] for m in menores] if por_renglon else [menores]
        for grupo in grupos:
            vinculos = grupo[0][2] if por_renglon else {}
            mayores = list(_buscar(doc, _patron(derecha), "", vinculos))
            if not grupo or not mayores:
                continue
            rangos.update((r, rango(v)) for r, v, _ in (*grupo, *mayores))
            desigualdades.append(([r for r, _, _ in grupo], [r for r, _, _ in mayores]))
    return desigualdades, rangos


def despejes(doc: dict) -> list[str]:
    """Celdas ocultas que se despejan: (1) una sola parte oculta con el total visible; (2) un resto forzado (ver
    `supresion.despejadas`); (3) una tasa, proporción, monto o mediana visible con su conteo oculto; (4) una celda
    oculta que la resta conjunta de todas las relaciones deja en un solo valor (`supresion.acotar`: el total oculto
    de una fila acotado por sus niveles dentro de la relación nacional, auditoría C1; un total oculto que acota sus
    partes, auditoría I4). También un total oculto cuyas partes se ven todas, y un desglose que no cuadra con su
    total (también con todas las partes visibles, auditoría I5)."""
    problemas = []
    instancias = _instancias(doc)
    rangos = {}
    for ruta, total, partes in instancias:
        rangos[ruta] = rango(total)
        rangos.update((r, rango(v)) for r, v in partes)
    desigualdades = []
    for ruta, _, partes in instancias:  # total = Σ partes: dos desigualdades
        desigualdades += [([r for r, _ in partes], [ruta]), ([ruta], [r for r, _ in partes])]
    seguras, rangos_seguras = _cotas(doc, COTAS)
    supuestas, rangos_supuestas = _cotas(doc, SUPUESTAS)
    rangos |= rangos_seguras | rangos_supuestas
    cotas = acotar(rangos, desigualdades + seguras)
    if supuestas:
        con_supuestas = acotar(rangos, desigualdades + seguras + supuestas)
        if not any(alto < bajo - TOLERANCIA for bajo, alto in con_supuestas.values()):
            cotas = con_supuestas
    for ruta, total, partes in instancias:
        valores = [v for _, v in partes]
        if _numero(total):
            if all(_numero(v) for v in valores):
                if abs(total - sum(valores)) > TOLERANCIA:
                    problemas.append(f"despeje: {ruta} no cuadra con la suma de sus partes")
                continue
            limites = {i: cotas[r] for i, (r, v) in enumerate(partes) if not _numero(v)}
            problemas += [f"despeje: {partes[i][0]} sale de {ruta}" for i in despejadas(total, valores, limites)]
        elif all(_numero(v) for v in valores):
            problemas.append(f"despeje: {ruta} sale de la suma de sus partes")
    ocultas = {r for ruta, total, partes in instancias for r, v in ((ruta, total), *partes) if not _numero(v)}
    ocultas |= {r for r, (bajo, alto) in (rangos_seguras | rangos_supuestas).items() if alto != bajo}
    vistas = {p.split(" ")[1] for p in problemas}
    for ruta in fijas({r: cotas[r] for r in ocultas}):
        if ruta not in vistas:
            bajo, alto = cotas[ruta]
            problemas.append(f"despeje: {ruta} sale de las cotas conjuntas" if alto >= bajo else
                             f"despeje: {ruta} no cuadra con sus relaciones")
    q1 = doc.get("consulta_1")
    if isinstance(q1, dict) and not _numero(q1.get("total")):  # auditoría I3 (b): un n grande acota el total
        problemas += [f"despeje: consulta_1.por_marca[{i}].n acota el total oculto"
                      for i, x in enumerate(q1.get("por_marca") or [])
                      if isinstance(x, dict) and _numero(x.get("n")) and x["n"] >= CELDA_MINIMA]
    for patron, campo, conteos, minimo in DERIVADOS:
        for ruta, renglon, _ in _buscar(doc, _patron(patron), "", {}):
            if isinstance(renglon, dict) and renglon.get(campo) is not None and not all(
                    _numero(renglon.get(c)) and renglon[c] >= minimo for c in conteos):
                problemas.append(f"despeje: {ruta}.{campo} se ve con su conteo oculto")
    return problemas


# --- vocabulario cerrado ----------------------------------------------------------------------------------------

def vocabulario_base() -> dict[str, frozenset[str]]:
    """Lo que hoy dicen los catálogos versionados: marcas, entidades, servicios estatales y el `nombre_publico` de
    `emisores.csv` si ya existe, y el nombre y las siglas de las filas revisadas del catálogo de dependencias
    (`dependencias_gobmx.csv`, D31). El export le suma las instituciones compradoras de los contratos limpios."""
    marcas = yaml.safe_load((ESTATICOS / "marcas.yaml").read_text())
    estados = yaml.safe_load((ESTATICOS / "estados.yaml").read_text())
    emisores = ESTATICOS / "emisores.csv"
    cas = set()
    if emisores.exists():
        with emisores.open(newline="") as f:
            cas = {fila["nombre_publico"] for fila in csv.DictReader(f) if fila.get("nombre_publico")}
    catalogo = ESTATICOS / "dependencias_gobmx.csv"
    revisadas = []
    if catalogo.exists():
        with catalogo.open(newline="", encoding="utf-8") as f:
            revisadas = [fila for fila in csv.DictReader(f) if fila.get("estado_revision") == "revisado"]
    return {
        "marca": frozenset(m["id"] for m in marcas["marcas"]),
        "ca": frozenset(cas),
        "dependencia": frozenset(fila["nombre"] for fila in revisadas if fila["nombre"]),
        "siglas": frozenset(fila["siglas"] for fila in revisadas if fila["siglas"]),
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


def _kpis_coherentes(doc: dict) -> list[str]:
    """La unidad decide el tipo del valor (en el esquema): un KPI de casos con unidad de operación saldría sin
    suprimir. `entradas`/`errores` solo para las métricas de operación; `por_ciento` solo para `celdas_ocultas_pct.*`
    (auditoría I5)."""
    problemas = []
    for i, k in enumerate(doc.get("kpis") or []):
        if not isinstance(k, dict):
            continue
        id_, unidad = str(k.get("id", "")), k.get("unidad")
        if (unidad in UNIDADES_OPERACION) != (id_ in KPI_OPERACION) or \
                (unidad == "por_ciento") != id_.startswith(KPI_POR_CIENTO):
            problemas.append(f"kpis[{i}]: unidad que no corresponde al indicador")
    return problemas


def _q5_sin_repetidos(doc: dict) -> list[str]:
    """Un renglón por conjunto, situación y momento: un renglón repetido podría ser la unión de los dos conjuntos."""
    vistos, problemas = set(), []
    for i, f in enumerate(doc.get("consulta_5") or []):
        if not isinstance(f, dict):
            continue
        clave = (f.get("dependencia"), f.get("conjunto"), f.get("situacion"), f.get("momento"))
        if clave in vistos:
            problemas.append(f"consulta_5[{i}]: renglón repetido")
        vistos.add(clave)
    return problemas


def _series_iguales(doc: dict) -> list[str]:
    """marcas_por_dia y consulta_2 cuentan lo mismo: los mismos tiempos y las mismas series, en el mismo orden. Una
    serie que está en un bloque y en el otro va dentro de «Otras marcas» se despeja restando (auditoría I3 c)."""
    a, b = doc.get("marcas_por_dia"), doc.get("consulta_2")
    if not (isinstance(a, dict) and isinstance(b, dict)):
        return []
    problemas = []
    if a.get("tiempos") != b.get("tiempos"):
        problemas.append("consulta_2.tiempos: distintos de los de marcas_por_dia")
    if [s.get("id") for s in a.get("series") or []] != [s.get("id") for s in b.get("series") or []]:
        problemas.append("consulta_2.series: distintas de las de marcas_por_dia")
    return problemas


def _completos(doc: dict, vocabulario: Mapping[str, frozenset[str]]) -> list[str]:
    """Lo que el esquema no puede decir (auditoría M7): series que no son marcas del catálogo, una consulta 5 sin sus
    12 renglones (un renglón que falta es la diferencia de dos que sí están), claves de entidad o ids de KPI
    repetidos, el KPI de señales ausente (es el total de las relaciones del mapa) y una validación que no cuadra con
    su k."""
    problemas = []
    marcas = vocabulario.get("marca", frozenset()) | ESPECIALES["marca"]
    for bloque in ("marcas_por_dia", "consulta_2"):
        for i, serie in enumerate((doc.get(bloque) or {}).get("series") or []):
            if isinstance(serie, dict) and serie.get("id") not in marcas:
                problemas.append(f"{bloque}.series[{i}].id: fuera del catálogo de marcas")
    q5 = [f for f in doc.get("consulta_5") or [] if isinstance(f, dict)]
    claves = {(f.get("conjunto"), f.get("situacion"), f.get("momento")) for f in q5}
    todas = {(c, s, m) for c in CONJUNTOS_Q5 for s in SITUACIONES_Q5 for m in MOMENTOS_Q5}
    if q5 and (len(q5) != RENGLONES_Q5 or claves != todas):
        problemas.append(f"consulta_5: no trae sus {RENGLONES_Q5} renglones (conjunto × situación × momento)")
    estados = doc.get("estados") or {}
    for ruta in ("filas", "gobmx_estatal"):
        cves = [f.get("cve") for f in estados.get(ruta) or [] if isinstance(f, dict)]
        if len(cves) != len(set(cves)):
            problemas.append(f"estados.{ruta}: cve repetida")
    ids = [k.get("id") for k in doc.get("kpis") or [] if isinstance(k, dict)]
    if len(ids) != len(set(ids)):
        problemas.append("kpis: id repetido")
    if "senales" not in ids:
        problemas.append("kpis: falta el KPI senales")
    v = doc.get("validacion")
    if isinstance(v, dict):
        k, p = v.get("k"), v.get("precision_en_k")
        if not (isinstance(k, int) and k >= CELDA_MINIMA and isinstance(p, (int, float))):
            problemas.append("validacion: k menor que 5")
        else:
            aciertos = p * k  # la precisión en k es aciertos / k; con 4 decimales, a lo más k × 0.00005 de error
            if abs(aciertos - round(aciertos)) > k * 0.00005 + 1e-9:
                problemas.append("validacion: precision_en_k no es un número de aciertos entre k")
            if not (v.get("ic95_bajo", 0) <= p <= v.get("ic95_alto", 1)):
                problemas.append("validacion: precision_en_k fuera de su intervalo")
            if not (isinstance(v.get("etiquetadas"), int) and v["etiquetadas"] >= k):
                problemas.append("validacion: menos etiquetadas que k")
    return problemas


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
    problemas += _kpis_coherentes(doc) + _q5_sin_repetidos(doc) + _series_iguales(doc) + _completos(doc, permitido)
    for ruta, clave, valor in _cerradas(doc):
        validos = permitido.get(clave, frozenset()) | ESPECIALES.get(clave, set())
        if sintetico:
            validos |= DEL_EJEMPLO.get(clave, set())
        if valor is not None and valor not in validos:
            problemas.append(f"{ruta}: fuera del vocabulario cerrado")
    return problemas
