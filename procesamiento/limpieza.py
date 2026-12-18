"""Limpia la 69-B y los contratos de TI de la APF a datos/privado/limpios/, sin personas físicas.

Escribe tres CSV: `contratos_ti.csv` (los contratos de TI de la APF), `lista69b.csv` (las personas morales de la
69-B) y `contratos_69b_fuera_ti.csv` (consulta 5, D40: los contratos APF que no son de TI de los RFC que están en
la 69-B con cualquier situación, sin título ni nombre del proveedor; no se cargan al grafo).

    uv run python -m procesamiento.limpieza --descargas datos/privado/descargas --salida datos/privado/limpios \\
        --reporte pruebas/resultados/AAAA-MM-DD-limpieza.md [--fecha AAAA-MM-DD] [--conteo-69b]

Minimización (LFPDPPP, art. 12): un RFC que no tiene entera la forma de persona moral (persona física, de 13 o
14 caracteres, o un identificador mal leído) se descarta aquí, no al publicar. En la 69-B se descarta la fila; en
los contratos el contrato se queda sin RFC ni nombre, y su título sin ellos, porque cuenta para el gasto de TI de
la dependencia. Antes de leer cada archivo se revisa su sha256 contra el manifiesto. Los CSV limpios solo se
escriben dentro de datos/privado/. El reporte lleva solo conteos, pasados por la regla de celdas; por pantalla
salen solo conteos y rutas.
"""

import argparse
import csv
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import astuple, dataclass, fields, replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import Literal

from analisis import supresion
from procesamiento.descargas import FUENTES, MANIFIESTO, ArchivoCambiado, ultima, verificar
from procesamiento.estaticos import FiltroTI, cargar_filtro_ti, sin_acentos

RAIZ = Path(__file__).resolve().parents[1]
PRIVADO = RAIZ / "datos" / "privado"
FUENTES_LIMPIEZA = ("69b", "contratos_2023", "contratos_2024", "contratos_2025", "contratos_2026")
CONTRATOS_CSV, LISTA_CSV = "contratos_ti.csv", "lista69b.csv"
FUERA_TI_CSV = "contratos_69b_fuera_ti.csv"

DEFINITIVO, PRESUNTO, DESVIRTUADO, SENTENCIA = "Definitivo", "Presunto", "Desvirtuado", "Sentencia Favorable"
_SITUACIONES = {sin_acentos(s): s for s in (DEFINITIVO, PRESUNTO, DESVIRTUADO, SENTENCIA)}
_MESES = {m: i for i, m in enumerate(("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                                      "septiembre", "octubre", "noviembre", "diciembre"), start=1)} | {"setiembre": 9}
_EXCEL_0 = date(1899, 12, 30)  # día 0 de los números de serie de Excel


# --- fechas --------------------------------------------------------------------------------------------------

_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_DMA = re.compile(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})(?!\d)")
_DMA_3 = re.compile(r"(\d{1,2})[/-](\d{1,2})[/-](\d{3})")
_EN_LETRA = re.compile(r"(\d{1,2}) de ([a-z]+) de (\d{4})")


def _dia(anio, mes, dia) -> date | None:
    try:
        return date(int(anio), int(mes), int(dia))
    except ValueError:
        return None


def _fecha(texto: str) -> date | None:
    """aaaa-mm-dd (con hora o sin ella), dd/mm/aaaa o dd-mm-aaaa; con un rango, la primera."""
    t = texto.strip()
    if m := _ISO.match(t):
        return _dia(m[1], m[2], m[3])
    if m := _DMA.match(t):
        return _dia(m[3], m[2], m[1])
    return None


def _fecha_en_letra(texto: str) -> date | None:
    """«… de fecha 13 de marzo de 2016» → 2016-03-13."""
    m = _EN_LETRA.search(sin_acentos(texto))
    return _dia(m[3], _MESES[m[2]], m[1]) if m and m[2] in _MESES else None


INICIO_69B = date(2014, 1, 1)  # el art. 69-B del CFF rige desde 2014: una fecha anterior es un error de captura


def fecha_sat(texto: str, oficio: str | None = None, hasta: date | None = None) -> date | None:
    """Una fecha de la 69-B. Acepta dd/mm/aaaa, dd-mm-aaaa, un rango (toma la primera) y un número de Excel.
    Un año de 3 cifras («13-03-206») se resuelve con la fecha del oficio si cuadra: el año del oficio (o el
    siguiente) sin una cifra da el de 3, y la fecha cae en el año que sigue al oficio. Si no, None.

    Fuera de [2014-01-01, `hasta`] también da None (T4-7): «13/03/2106», «13/03/0216» o un número de Excel
    cualquiera («12345» es 1933) no son fechas de la lista. `hasta` es el corte al leer la lista; por omisión, hoy
    (UTC)."""
    d = _fecha_sat(texto, oficio)
    tope = hasta or datetime.now(timezone.utc).date()
    return d if d is not None and INICIO_69B <= d <= tope else None


def _fecha_sat(texto: str, oficio: str | None) -> date | None:
    t = texto.strip()
    if re.fullmatch(r"\d{5}", t):
        return _EXCEL_0 + timedelta(days=int(t))
    if (d := _fecha(t)) is not None:
        return d
    m = _DMA_3.fullmatch(t)
    o = _fecha_en_letra(oficio) if m and oficio else None
    if o is None:
        return None
    for anio in (o.year, o.year + 1):
        s = str(anio)
        if m[3] in {s[:i] + s[i + 1:] for i in range(len(s))}:
            d = _dia(anio, m[2], m[1])
            if d and o <= d <= o + timedelta(days=366):
                return d
    return None


# --- RFC -----------------------------------------------------------------------------------------------------

_RFC_MORAL = re.compile(r"[A-ZÑ&]{3}\d{6}[A-Z0-9]{3}")


def _rfc(texto: str) -> tuple[str, Literal["moral", "fisica", "suprimido", "invalido"]]:
    """El RFC (sin espacios a los lados, en mayúsculas) y su tipo. Falla cerrado (T4-4): es «moral» solo si el
    valor entero tiene la forma de persona moral (3 letras, 6 cifras, 3 de homoclave); antes se quitaba lo que no
    fuera [A-Z0-9&Ñ] y se miraba el largo, y una física con un carácter mal leído (U+FFFD, una Ñ en mojibake)
    quedaba en 12. Solo X = suprimido por el SAT; 13 o 14 caracteres = persona física (o no válido); lo demás,
    inválido. Todo lo que no es «moral» se descarta."""
    r = texto.strip().upper()
    if r and set(r) == {"X"}:
        return r, "suprimido"
    if _RFC_MORAL.fullmatch(r):
        return r, "moral"
    return r, "fisica" if len(r) in (13, 14) else "invalido"


# T4-5: redacción por omisión, pendiente de André (alternativa: título vacío). El título de un contrato cuyo RFC
# no es de persona moral pierde todo lo que tenga forma de RFC y el nombre del proveedor que se quitó (sin
# importar mayúsculas ni acentos). El filtro de TI ya corrió sobre el título original: filtrar no cambia.
PERSONA_FISICA = "[persona física]"
_RFC_EN_TEXTO = re.compile(r"(?<![A-Z0-9Ñ&])[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}(?![A-Z0-9Ñ&])", re.IGNORECASE)


def _plegar(texto: str) -> tuple[str, list[int]]:
    """Minúsculas sin acentos, carácter por carácter, con la posición original de cada carácter plegado."""
    plano, origen = [], []
    for i, c in enumerate(texto):
        for p in unicodedata.normalize("NFKD", c):
            if not unicodedata.combining(p):
                plano += p.lower()
                origen += [i] * len(p.lower())
    return "".join(plano), origen


def _redactar(titulo: str, *quitar: str) -> str:
    """El título sin RFC ni las cadenas de `quitar` (el RFC y el nombre tal como venían), cada tramo como
    «[persona física]». Una cadena de menos de 4 letras o cifras no se busca: taparía palabras sueltas."""
    plano, origen = _plegar(titulo)
    tramos = [m.span() for m in _RFC_EN_TEXTO.finditer(titulo)]
    for texto in quitar:
        palabras = re.findall(r"\w+", _plegar(texto)[0])
        if sum(map(len, palabras)) < 4:
            continue
        patron = r"(?<!\w)" + r"\W+".join(map(re.escape, palabras)) + r"(?!\w)"
        tramos += [(origen[m.start()], origen[m.end() - 1] + 1) for m in re.finditer(patron, plano)]
    unidos: list[tuple[int, int]] = []
    for a, b in sorted(tramos):
        if unidos and a <= unidos[-1][1]:
            unidos[-1] = (unidos[-1][0], max(b, unidos[-1][1]))
        else:
            unidos.append((a, b))
    for a, b in reversed(unidos):
        titulo = titulo[:a] + PERSONA_FISICA + titulo[b:]
    return titulo


# --- 69-B ----------------------------------------------------------------------------------------------------

COLUMNAS_69B = 20
# Bloques de 4 columnas (oficio SAT, publicación página SAT, oficio DOF, publicación DOF), desde el índice:
_PRESUNTOS, _DESVIRTUADOS, _DEFINITIVOS, _SENTENCIAS = 4, 8, 12, 16


@dataclass(frozen=True)
class Fila69B:
    """Una fila de la 69-B de una persona moral. Sin nombre: el cruce es solo por RFC."""
    rfc: str
    situacion: str
    fecha_presuncion: date | None  # primera exhibición: la más temprana entre página del SAT y DOF
    fecha_definitivo: date | None  # publicación del definitivo en el DOF
    fecha_desvirtuado: date | None  # DOF; si falta, página del SAT
    fecha_sentencia: date | None  # DOF; si falta, página del SAT
    fecha_pag_definitivo: date | None  # publicación del definitivo en la página del SAT


@dataclass(frozen=True)
class Lectura69B:
    filas: list[Fila69B]
    corte: date
    conteos: Counter[str]


def _revisar_encabezado_69b(encabezado: list[str]) -> None:
    e = [sin_acentos(x) for x in encabezado]
    malas = [] if len(e) == COLUMNAS_69B else ["número de columnas"]
    if not malas:
        malas += [i for i, palabra in ((1, "rfc"), (3, "situacion"), (13, "definitivo"), (15, "dof definitivo"))
                  if palabra not in e[i]]
        for b in (_PRESUNTOS, _DESVIRTUADOS, _DEFINITIVOS, _SENTENCIAS):
            malas += [i for i, medio in ((b + 1, "sat"), (b + 3, "dof"))
                      if not ("publicacion" in e[i] and medio in e[i])]
    if malas:
        raise ValueError(f"la 69-B no trae el encabezado esperado; revisar columnas {malas}")


def _corte(aviso: str) -> date:
    """«Información actualizada al 31 de octubre de 2026; …» → 2026-10-31."""
    m = re.search(r"al (\d{1,2}) de ([a-z]+) de (\d{4})", sin_acentos(aviso))
    d = _dia(m[3], _MESES.get(m[2], 0), m[1]) if m else None
    if d is None:
        raise ValueError("la primera línea de la 69-B no trae la fecha de corte («actualizada al …»)")
    return d


def _primera(*fechas: date | None) -> date | None:
    return min((d for d in fechas if d), default=None)


def _publicacion(v: list[str], i: int, conteos: Counter, tope: date) -> date | None:
    """La fecha de la columna i; su oficio está a la izquierda. Una fecha escrita que no se lee, o que cae fuera
    de [2014, fecha de lectura], se cuenta."""
    d = fecha_sat(v[i], v[i - 1], tope)
    if d is None and v[i].strip():
        conteos["fecha_ilegible"] += 1
    return d


_DESCARTE_69B = {"suprimido": "suprimidos", "fisica": "personas_fisicas", "invalido": "rfc_invalido"}


def leer_69b(ruta: Path) -> Lectura69B:
    """cp1252 estricto, finales de línea mezclados, 2 líneas de preámbulo y encabezado de 20 columnas. Solo
    quedan las personas morales; `conteos` trae filas, una clave por situación (de todas las filas),
    suprimidos, personas_fisicas, rfc_invalido y fecha_ilegible."""
    conteos: Counter[str] = Counter()
    filas = []
    with ruta.open(encoding="cp1252", newline="") as f:
        corte = _corte(f.readline())
        # El tope es la fecha de lectura, no el corte del preámbulo: el DOF publica los definitivos después de la
        # página del SAT, y la lista ya trae esas fechas (92 de noviembre con corte al 31-oct-2026).
        tope = datetime.now(timezone.utc).date()
        f.readline()  # título del listado
        lector = csv.reader(f)
        _revisar_encabezado_69b(next(lector))
        for v in lector:
            if not any(x.strip() for x in v):
                continue
            if len(v) != COLUMNAS_69B:
                conteos["columnas_distintas"] += 1
                continue
            conteos["filas"] += 1
            situacion = _SITUACIONES.get(sin_acentos(v[3]), v[3].strip())
            conteos[situacion] += 1
            rfc, tipo = _rfc(v[1])
            if tipo != "moral":
                conteos[_DESCARTE_69B[tipo]] += 1
                continue
            bloques = (_PRESUNTOS, _DESVIRTUADOS, _DEFINITIVOS, _SENTENCIAS)
            pag = {b: _publicacion(v, b + 1, conteos, tope) for b in bloques}
            dof = {b: _publicacion(v, b + 3, conteos, tope) for b in bloques}
            filas.append(Fila69B(rfc, situacion, _primera(pag[_PRESUNTOS], dof[_PRESUNTOS]), dof[_DEFINITIVOS],
                                 dof[_DESVIRTUADOS] or pag[_DESVIRTUADOS], dof[_SENTENCIAS] or pag[_SENTENCIAS],
                                 pag[_DEFINITIVOS]))
    return Lectura69B(filas, corte, conteos)


# D29 (decidida por André el 13-dic, la recomendación del plan): fecha de entrada a la lista: el definitivo en
# el DOF y, si falta, en la página del SAT.
FuenteListado = Literal["dof_definitivo", "pag_definitivo", "presuncion"]
FUENTES_LISTADO: tuple[FuenteListado, ...] = ("dof_definitivo", "pag_definitivo", "presuncion")


def fecha_lista(f: Fila69B, fuente: FuenteListado = "dof_definitivo") -> date | None:
    """Fecha de entrada a la lista según D29. Un presunto se compara siempre contra su presunción."""
    if f.situacion == PRESUNTO or fuente == "presuncion":
        return f.fecha_presuncion
    if fuente == "pag_definitivo":
        return f.fecha_pag_definitivo or f.fecha_definitivo
    return f.fecha_definitivo or f.fecha_pag_definitivo


# D28 (decidida por André el 13-dic, la recomendación del plan, «sin_reversa»): un RFC con alguna fila
# Sentencia Favorable o Desvirtuado queda con esa fila (no cuenta como definitivo ni presunto); si no, su fila
# Definitivo con la fecha de listado más temprana; si no, su Presunto más temprano. «mas_reciente» es la opción
# (b): la fila con la publicación más reciente.
ReglaD28 = Literal["sin_reversa", "mas_reciente"]
REVERSAS = frozenset({SENTENCIA, DESVIRTUADO})


def _ultima_publicacion(f: Fila69B) -> date:
    return max((d for d in (f.fecha_presuncion, f.fecha_definitivo, f.fecha_pag_definitivo, f.fecha_desvirtuado,
                            f.fecha_sentencia) if d), default=date.min)


def situacion_para_consulta(filas: Iterable[Fila69B], regla: ReglaD28 = "sin_reversa",
                            fuente: FuenteListado = "dof_definitivo") -> dict[str, Fila69B]:
    """Un RFC → la fila que usa la consulta 5 (D28). La relación EN_69B del grafo sigue siendo una por fila."""
    por_rfc: dict[str, list[Fila69B]] = defaultdict(list)
    for f in filas:
        por_rfc[f.rfc].append(f)
    salida = {}
    for rfc, fs in por_rfc.items():
        reversas = [f for f in fs if f.situacion in REVERSAS]
        definitivas = [f for f in fs if f.situacion == DEFINITIVO]
        presuntas = [f for f in fs if f.situacion == PRESUNTO]
        if regla == "mas_reciente":
            salida[rfc] = max(fs, key=_ultima_publicacion)
        elif reversas:
            salida[rfc] = max(reversas, key=_ultima_publicacion)
        elif definitivas:
            salida[rfc] = min(definitivas, key=lambda f: fecha_lista(f, fuente) or date.max)
        elif presuntas:
            salida[rfc] = min(presuntas, key=lambda f: f.fecha_presuncion or date.max)
        else:
            salida[rfc] = fs[0]
    return salida


# --- contratos -----------------------------------------------------------------------------------------------

COLUMNAS_CONTRATOS = 73
# Índices desde 0. Las columnas repetidas se nombran por posición: 45 moneda_drc, 55 moneda_contrato,
# 46 convenio_drc, 56 convenio_contrato (solo se usa moneda_drc, la del Importe DRC).
(_ORDEN, _CLAVE_INST, _SIGLAS, _INSTITUCION, _CLAVE_UC, _PARTIDA, _PROCEDIMIENTO, _CODIGO, _TITULO, _DESCRIPCION,
 _INICIO, _FIRMA, _IMPORTE, _MONEDA_DRC, _RFC, _PROVEEDOR) = 0, 4, 5, 6, 7, 12, 14, 35, 37, 38, 41, 43, 44, 45, 64, 65
_ENCABEZADO = {_ORDEN: "orden de gobierno", _CLAVE_INST: "institucion", _SIGLAS: "siglas", _PARTIDA: "partida",
               _CODIGO: "codigo", _TITULO: "titulo", _DESCRIPCION: "descripcion", _INICIO: "inicio",
               _FIRMA: "firma", _IMPORTE: "importe", _MONEDA_DRC: "moneda", 55: "moneda", 46: "convenio",
               56: "convenio", _RFC: "rfc"}


@dataclass(frozen=True)
class Contrato:
    id: str  # Código del contrato
    anio_archivo: int
    clave_institucion: str
    siglas: str
    institucion: str
    clave_uc: str
    partidas: tuple[str, ...]
    tipo_procedimiento: str
    titulo: str
    fecha: date
    fuente_fecha: Literal["firma", "inicio"]
    importe: Decimal
    moneda: str
    rfc: str | None  # None para personas físicas y RFC no válidos
    proveedor: str | None  # None cuando rfc es None

    @property
    def importe_mxn(self) -> Decimal | None:
        """D30 (ii), decidida por André el 13-dic: otra moneda no se suma ni se convierte."""
        return self.importe if self.moneda == "MXN" else None


@lru_cache(maxsize=8)
def _regex_palabras(palabras: tuple[str, ...]) -> re.Pattern:
    """Cada palabra es raíz del inicio de una palabra; en una frase, cada parte es raíz de la siguiente."""
    return re.compile("|".join(r"\b" + r"\w*\s+".join(map(re.escape, p.split())) for p in palabras))


def es_ti(partidas: tuple[str, ...], titulo: str, descripcion: str, filtro: FiltroTI) -> bool:
    """Alguna partida del filtro y alguna palabra clave en el título (y en la descripción si `usar_descripcion`)."""
    if not filtro.partidas.intersection(partidas) or not filtro.palabras:
        return False
    texto = sin_acentos(titulo) + (" | " + sin_acentos(descripcion) if filtro.usar_descripcion else "")
    return bool(_regex_palabras(filtro.palabras).search(texto))


def _importe(texto: str) -> Decimal | None:
    """1234.56 o 1,234.56 (con o sin $). Cualquier otro formato da None, para no leer mal una coma decimal."""
    t = texto.strip().replace("$", "").replace(" ", "")
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", t):
        t = t.replace(",", "")
    if not re.fullmatch(r"-?\d+(\.\d+)?", t):
        return None
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def _revisar_encabezado_contratos(encabezado: list[str]) -> None:
    e = [sin_acentos(x) for x in encabezado]
    if len(e) != COLUMNAS_CONTRATOS:
        raise ValueError(f"los contratos traen {len(e)} columnas, se esperaban {COLUMNAS_CONTRATOS}")
    malas = [i for i, palabra in _ENCABEZADO.items() if palabra not in e[i]]
    if malas:
        raise ValueError(f"los contratos no traen el encabezado esperado; revisar columnas {malas}")


def _reemplazos(campos: list[str]) -> int:
    return sum(x.count("�") for x in campos)


# T4-7: una fecha de contrato fuera de [año del archivo − 5, año del archivo + 1] es un error de captura
# («0023-05-01») y se trata como ilegible. 5 años atrás cubre un inicio anterior a la firma o un contrato
# plurianual; 1 adelante, una firma de diciembre que empieza en enero.
ANIOS_ANTES, ANIOS_DESPUES = 5, 1


def _fecha_contrato(texto: str, anio: int) -> date | None:
    d = _fecha(texto)
    if d is None or not date(anio - ANIOS_ANTES, 1, 1) <= d <= date(anio + ANIOS_DESPUES, 12, 31):
        return None
    return d


def _iterar_contratos(ruta: Path, anio: int, filtro: FiltroTI | None, conteos: Counter,
                      rfcs: frozenset[str] | None = None) -> Iterator[tuple[Contrato, str]]:
    """Contratos de la APF (y de TI si hay filtro) con el tipo de su RFC, en el orden del archivo, sin quitar
    repetidos. cp1252 con errors="replace": los bytes que cp1252 no define se vuelven U+FFFD y se cuentan. Con
    `rfcs`, solo las filas de esas personas morales, y los descartes (sin_fecha, importe_invalido, sin_codigo,
    firma_ilegible) se cuentan solo para ellas: la pasada sin filtro de TI de D40."""
    with ruta.open(encoding="cp1252", errors="replace", newline="") as f:
        lector = csv.reader(f)
        encabezado = next(lector)
        if n := _reemplazos(encabezado):
            conteos["reemplazos"] += n
        _revisar_encabezado_contratos(encabezado)
        for v in lector:
            if n := _reemplazos(v):
                conteos["reemplazos"] += n
            if not any(x.strip() for x in v):
                continue
            if len(v) != COLUMNAS_CONTRATOS:
                conteos["columnas_distintas"] += 1
                continue
            conteos["filas"] += 1
            if v[_ORDEN].strip().upper() != "APF":
                continue
            conteos["apf"] += 1
            partidas = tuple(p for p in (x.strip() for x in re.split(r"[,;]", v[_PARTIDA])) if p)
            if filtro is not None and not es_ti(partidas, v[_TITULO], v[_DESCRIPCION], filtro):
                continue
            conteos["ti"] += 1
            rfc, tipo = _rfc(v[_RFC])
            if rfcs is not None and (tipo != "moral" or rfc not in rfcs):
                continue
            firma, inicio = _fecha_contrato(v[_FIRMA], anio), _fecha_contrato(v[_INICIO], anio)
            if firma is None and v[_FIRMA].strip():
                conteos["firma_ilegible"] += 1
            fecha, fuente = (firma, "firma") if firma else (inicio, "inicio")
            importe = _importe(v[_IMPORTE])
            codigo = v[_CODIGO].strip()
            if fecha is None or importe is None or not codigo:
                conteos["sin_fecha" if fecha is None else "importe_invalido" if importe is None else "sin_codigo"] += 1
                continue
            titulo = v[_TITULO].strip()
            if tipo != "moral":
                titulo = _redactar(titulo, v[_RFC], v[_PROVEEDOR])
            yield Contrato(codigo, anio, v[_CLAVE_INST].strip(), v[_SIGLAS].strip(), v[_INSTITUCION].strip(),
                           v[_CLAVE_UC].strip(), partidas, v[_PROCEDIMIENTO].strip(), titulo, fecha, fuente,
                           importe, v[_MONEDA_DRC].strip().upper(), rfc if tipo == "moral" else None,
                           v[_PROVEEDOR].strip() if tipo == "moral" else None), tipo


def leer_contratos(ruta: Path, anio: int, filtro: FiltroTI) -> tuple[list[Contrato], Counter[str]]:
    """Solo `Orden de gobierno = APF` y TI. Un código repetido dentro del archivo se queda con la última fila.
    `conteos`: filas, apf y ti cuentan filas; duplicados, firma_vacia (fechados por inicio), no_mxn (con
    no_mxn_importe_<MONEDA>), persona_fisica y rfc_invalido cuentan los contratos que quedan."""
    conteos: Counter[str] = Counter()
    vistos: dict[str, tuple[Contrato, str]] = {}
    for c, tipo in _iterar_contratos(ruta, anio, filtro, conteos):
        if c.id in vistos:
            conteos["duplicados"] += 1
        vistos[c.id] = (c, tipo)
    for c, tipo in vistos.values():
        if c.fuente_fecha == "inicio":
            conteos["firma_vacia"] += 1
        if c.importe_mxn is None:
            conteos["no_mxn"] += 1
            conteos[f"no_mxn_importe_{c.moneda or 'sin_moneda'}"] += c.importe
        if tipo == "fisica":
            conteos["persona_fisica"] += 1
        elif tipo != "moral":
            conteos["rfc_invalido"] += 1
    return [c for c, _ in vistos.values()], conteos


def sin_rfc(contratos: Iterable[Contrato]) -> int:
    """Contratos sin RFC ni nombre (persona física o RFC no válido): cuentan para el gasto, no cruzan con la 69-B.
    Lo usan el reporte de la limpieza y la nota de la consulta 5."""
    return sum(c.rfc is None for c in contratos)


def unir_contratos(listas: Iterable[list[Contrato]]) -> tuple[list[Contrato], int]:
    """Une los años. Un código repetido entre archivos se queda con el del archivo más reciente; da cuántos."""
    mejor: dict[str, Contrato] = {}
    repetidos = 0
    for lista in listas:
        for c in lista:
            if c.id in mejor:
                repetidos += 1
                if c.anio_archivo < mejor[c.id].anio_archivo:
                    continue
            mejor[c.id] = c
    return list(mejor.values()), repetidos


# --- limpios en datos/privado/ -------------------------------------------------------------------------------

def _revisar_privado(ruta: Path) -> None:
    if not ruta.resolve().is_relative_to(PRIVADO.resolve()):
        raise ValueError(f"los limpios solo se escriben dentro de datos/privado/, no en {ruta}")


def _texto(x) -> str:
    if x is None:
        return ""
    return "|".join(x) if isinstance(x, tuple) else x.isoformat() if isinstance(x, date) else str(x)


def _escribir_csv(ruta: Path, encabezado: list[str], filas: Iterable[Iterable]) -> None:
    parcial = ruta.with_name(ruta.name + ".part")
    with parcial.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(encabezado)
        w.writerows([_texto(x) for x in fila] for fila in filas)
    parcial.replace(ruta)


def fuera_de_ti_en_69b(contratos_69b: Iterable[Contrato], ti: Iterable[Contrato]) -> list[Contrato]:
    """Consulta 5, conjunto «Contratos APF fuera de TI» (D40): de los contratos APF de RFC en la 69-B (la pasada
    sin filtro de TI), los que no están en `ti`. Los dos conjuntos no se traslapan (T4-1: publicar un conjunto y uno
    que lo contiene dejaría despejar por resta). Minimización: sin título ni nombre del proveedor (la consulta usa
    RFC, fecha, importe, moneda y dependencia)."""
    ids_ti = {c.id for c in ti}
    return [replace(c, titulo="", proveedor=None) for c in contratos_69b if c.id not in ids_ti]


def contratos_de_la_69b(rutas: Iterable[tuple[Path, int]], lectura: Lectura69B) -> list[Contrato]:
    """Los contratos APF (de TI o no) de las personas morales de la 69-B, con cualquier situación: un código
    repetido dentro de un archivo se queda con la última fila y entre archivos con el más reciente, como los de TI.
    Lo que se descarta (sin fecha, importe ilegible, sin código) no se cuenta aquí."""
    rfcs = frozenset(f.rfc for f in lectura.filas)
    listas = []
    for ruta, anio in rutas:
        por_id = {c.id: c for c, _ in _iterar_contratos(ruta, anio, None, Counter(), rfcs)}
        listas.append(list(por_id.values()))
    return unir_contratos(listas)[0]


def escribir_limpios(salida: Path, contratos: list[Contrato], lectura: Lectura69B,
                     fuera_ti: list[Contrato]) -> None:
    """contratos_ti.csv, lista69b.csv (con la fecha de corte en cada fila) y contratos_69b_fuera_ti.csv, solo
    dentro de datos/privado/."""
    _revisar_privado(salida)
    salida.mkdir(parents=True, exist_ok=True)
    _escribir_csv(salida / CONTRATOS_CSV, [x.name for x in fields(Contrato)], map(astuple, contratos))
    _escribir_csv(salida / FUERA_TI_CSV, [x.name for x in fields(Contrato)], map(astuple, fuera_ti))
    _escribir_csv(salida / LISTA_CSV, ["corte"] + [x.name for x in fields(Fila69B)],
                  ([lectura.corte, *astuple(f)] for f in lectura.filas))


def _leer_contratos_csv(ruta: Path) -> list[Contrato]:
    with ruta.open(encoding="utf-8", newline="") as f:
        return [Contrato(r["id"], int(r["anio_archivo"]), r["clave_institucion"], r["siglas"], r["institucion"],
                         r["clave_uc"], tuple(r["partidas"].split("|")) if r["partidas"] else (),
                         r["tipo_procedimiento"], r["titulo"], date.fromisoformat(r["fecha"]), r["fuente_fecha"],
                         Decimal(r["importe"]), r["moneda"], r["rfc"] or None, r["proveedor"] or None)
                for r in csv.DictReader(f)]


def cargar_fuera_ti(directorio: Path) -> list[Contrato]:
    """Lee contratos_69b_fuera_ti.csv (consulta 5, D40). Si falta, FileNotFoundError: vuelve a correr la limpieza."""
    return _leer_contratos_csv(directorio / FUERA_TI_CSV)


def cargar_limpios(directorio: Path) -> tuple[list[Contrato], Lectura69B]:
    """Lee contratos_ti.csv y lista69b.csv (para la carga a Neo4j). `conteos` vuelve vacío."""
    def dia(x: str) -> date | None:
        return date.fromisoformat(x) if x else None

    contratos = _leer_contratos_csv(directorio / CONTRATOS_CSV)
    with (directorio / LISTA_CSV).open(encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f))
    if not filas:
        raise ValueError(f"{LISTA_CSV} está vacío: no hay fecha de corte")
    lista = [Fila69B(r["rfc"], r["situacion"], dia(r["fecha_presuncion"]), dia(r["fecha_definitivo"]),
                     dia(r["fecha_desvirtuado"]), dia(r["fecha_sentencia"]), dia(r["fecha_pag_definitivo"]))
             for r in filas]
    return contratos, Lectura69B(lista, date.fromisoformat(filas[0]["corte"]), Counter())


# --- reporte (solo conteos) ----------------------------------------------------------------------------------

Celda = Callable[[int], int | str]
Grupo = Callable[[dict[str, int]], dict[str, int | str]]


# La supresión del reporte es la compartida (analisis.supresion). `grupo` puede juntar un desglose entero en
# «otras»; el reporte indexa por clave, así que cada clave que se juntó sale oculta («x»).
celda_reporte = supresion.celda


def grupo_reporte(valores: dict[str, int]) -> dict[str, int | str]:
    g = supresion.grupo(valores)
    return {k: g.get(k, supresion.SUPRIMIDA) for k in valores}


def _pct(n: int, total: int, publicado_n: int | str, publicado_total: int | str) -> str:
    """Una proporción solo sale si sus dos conteos publicados son enteros."""
    if not total or not isinstance(publicado_n, int) or not isinstance(publicado_total, int):
        return "—"
    return f"{100 * n / total:.1f} %"


def _momento(fecha_contrato: date, fecha_listado: date | None) -> str:
    if fecha_listado is None:
        return "sin_fecha"
    return "despues" if fecha_contrato >= fecha_listado else "antes"


POR_OMISION: FuenteListado = FUENTES_LISTADO[0]  # la fecha de listado por omisión de D29 (`fecha_lista`)
MOMENTOS = ("antes", "despues", "sin_fecha")


@dataclass(frozen=True)
class ConteoD40:
    """Conteo previo de D40 de un conjunto de contratos. `momentos` lleva, por cada combinación del momento del
    contrato con cada fecha de listado de `FUENTES_LISTADO` (en ese orden), cuántos contratos: es una partición
    de los contratos, así que el reporte la pasa entera por un solo `grupo`. Antes, después, sin fecha y
    «cambian» con cada fecha de listado son sumas de esa partición."""
    rfc: int
    contratos: int
    fechados_por_inicio: int
    momentos: Counter[tuple[str, ...]]

    def por_fuente(self, fuente: FuenteListado) -> Counter[str]:
        """antes, despues y sin_fecha con esa fecha de listado, y cambian (de «antes» con la por omisión a
        «después» con esta). Sin las claves en 0."""
        i = FUENTES_LISTADO.index(fuente)
        n: Counter[str] = Counter()
        for clave, k in self.momentos.items():
            n[clave[i]] += k
            if clave[0] == "antes" and clave[i] == "despues":
                n["cambian"] += k
        return +n


def conteo_d40(contratos: Iterable[Contrato], situaciones: dict[str, Fila69B]) -> ConteoD40:
    """RFC definitivos con contrato, sus contratos, cuántos fechados por inicio y su momento con cada fecha de
    listado de D29. Solo números."""
    definitivos = {r: f for r, f in situaciones.items() if f.situacion == DEFINITIVO}
    suyos = [c for c in contratos if c.rfc in definitivos]
    momentos = Counter(tuple(_momento(c.fecha, fecha_lista(definitivos[c.rfc], fuente)) for fuente in FUENTES_LISTADO)
                       for c in suyos)
    return ConteoD40(len({c.rfc for c in suyos}), len(suyos), sum(c.fuente_fecha == "inicio" for c in suyos),
                     momentos)


def d40_por_conjunto(todos: Iterable[Contrato], ti: list[Contrato],
                     situaciones: dict[str, Fila69B]) -> dict[str, ConteoD40]:
    """Dos conjuntos que no se traslapan: los contratos de TI y los demás de la APF. Si uno estuviera dentro del
    otro (TI dentro de toda la APF), la resta de sus celdas despejaría los de fuera de TI (T4-1)."""
    ids_ti = {c.id for c in ti}
    return {"Contratos APF de TI": conteo_d40(ti, situaciones),
            "Contratos APF fuera de TI": conteo_d40([c for c in todos if c.id not in ids_ti], situaciones)}


NO_SE_PUBLICA = "—"


def _suma(publicadas: dict[str, int | str], claves: set[str], total: int | str, celda: Celda) -> int | str:
    """La suma de unas celdas de un desglose que salió por `grupo` (con total `total`), solo si se deduce de lo
    publicado: es una sola celda (sale igual), se ven todas sus celdas, o se ven las demás y el total. Si no,
    «—»: publicarla agregaría una ecuación que podría despejar una oculta."""
    dentro = [publicadas[k] for k in claves]
    fuera = [v for k, v in publicadas.items() if k not in claves]
    if len(dentro) == 1:
        return dentro[0]
    if all(isinstance(v, int) for v in dentro):
        return celda(sum(dentro))
    if isinstance(total, int) and all(isinstance(v, int) for v in fuera):
        return celda(total - sum(fuera))
    return NO_SE_PUBLICA


DESCARTES = ("duplicados", "sin_fecha", "importe_invalido", "sin_codigo")  # filas que un archivo no deja pasar


def armar_reporte(fecha: date, archivos: dict[str, str], lectura: Lectura69B, por_archivo: dict[str, Counter],
                  contratos: list[Contrato], repetidos: int, d40: dict[str, ConteoD40] | None = None,
                  celda: Celda = celda_reporte, grupo: Grupo = grupo_reporte,
                  d40_descartes: Counter | None = None) -> str:
    """Markdown versionable: solo conteos, nombres de archivo y porcentajes. Un conteo suelto pasa por `celda`;
    las celdas que suman un total publicado (o que se deduce de lo publicado) pasan juntas por un solo `grupo`,
    para que la resta no despeje una celda chica, y una suma de celdas sale solo si ya se deduce de lo publicado
    (`_suma`). `d40_descartes`: lo que descartó la pasada sin filtro de TI de D40."""
    c69 = lectura.conteos
    situaciones = [DEFINITIVO, SENTENCIA, PRESUNTO, DESVIRTUADO]
    situaciones += sorted(k for k in c69 if k not in {*situaciones, "filas", "suprimidos", "personas_fisicas",
                                                      "rfc_invalido", "fecha_ilegible", "columnas_distintas"})
    por_situacion = grupo({s: c69[s] for s in situaciones})
    por_tipo = grupo({"morales": len(lectura.filas), "suprimidos": c69["suprimidos"],
                      "fisicas": c69["personas_fisicas"], "invalido": c69["rfc_invalido"]})
    lineas = [f"# Limpieza de la 69-B y de los contratos de TI ({fecha.isoformat()})", "",
              "Generado con `python -m procesamiento.limpieza`. Solo conteos: de 1 a 4 sale «<5»; en un desglose "
              "cuyo total también sale, otra celda puede ir como «x» para que la resta no despeje la chica; «—» "
              "es una cifra que no se publica porque, con las demás, despejaría una celda oculta (un porcentaje "
              "sale «—» si alguno de sus conteos está oculto). Los CSV limpios viven solo en "
              "`datos/privado/limpios/` de la VM. Un RFC que no tiene entera la forma de persona moral (las "
              "personas físicas, de 13 caracteres; los identificadores de 14 o mal leídos) se descarta al limpiar: "
              "en la 69-B se quita la fila; en los contratos se quitan el RFC y el nombre, y del título su RFC y "
              "su nombre.", "",
              "## Archivos (verificados contra `datos/estaticos/descargas.json`)", ""]
    lineas += [f"- `{n}`: `{a}`" for n, a in archivos.items()]
    lineas += ["", f"## 69-B (corte al {lectura.corte.isoformat()})", "", "| Concepto | Filas |", "|---|---|",
               f"| filas leídas | {celda(c69['filas'])} |"]
    lineas += [f"| {s if i < 4 else f'otra situación {i - 3}'} | {por_situacion[s]} |"
               for i, s in enumerate(situaciones)]
    lineas += [f"| personas morales en el limpio | {por_tipo['morales']} |",
               f"| RFC suprimidos por el SAT | {por_tipo['suprimidos']} |",
               f"| personas físicas descartadas | {por_tipo['fisicas']} |",
               f"| RFC con otra forma (no válido) | {por_tipo['invalido']} |",
               f"| filas con otro número de columnas (no se leen) | {celda(c69['columnas_distintas'])} |",
               f"| fechas ilegibles o fuera de [2014, fecha de lectura] (campos) | {celda(c69['fecha_ilegible'])} |", "",
               "## Contratos de TI de la APF", "",
               "Todo cuenta filas: «repetidos» son filas cuyo código ya salió en el mismo archivo; sin fecha, "
               "importe ilegible y sin código, filas de TI que no se cargan. La suma de TI de los archivos es igual "
               "a únicos + código repetido entre archivos + esos descartes: pasan juntos por la regla de celdas. "
               f"Una fecha de contrato fuera de [año del archivo − {ANIOS_ANTES}, año + {ANIOS_DESPUES}] cuenta "
               "como ilegible.", "",
               "| Archivo | filas | APF | TI | TI / APF | repetidos | sin fecha | importe ilegible | sin código "
               "| firma ilegible | otras columnas | bytes reemplazados |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    total = len(contratos)
    unidos = grupo({"unicos": total, "repetidos": repetidos}
                   | {f"{a}|{k}": n[k] for a, n in por_archivo.items() for k in DESCARTES})
    for nombre, n in por_archivo.items():
        # filas = fuera de la APF + APF que no es de TI + TI: un desglose de las filas del archivo
        g = grupo({"fuera_apf": n["filas"] - n["apf"], "no_ti": n["apf"] - n["ti"], "ti": n["ti"]})
        filas = celda(n["filas"])
        ti, apf = g["ti"], _suma(g, {"no_ti", "ti"}, filas, celda)
        d = {k: unidos[f"{nombre}|{k}"] for k in DESCARTES}
        lineas.append(f"| `{nombre}` | {filas} | {apf} | {ti} | {_pct(n['ti'], n['apf'], ti, apf)} | "
                      f"{d['duplicados']} | {d['sin_fecha']} | {d['importe_invalido']} | {d['sin_codigo']} | "
                      f"{celda(n['firma_ilegible'])} | {celda(n['columnas_distintas'])} | {n['reemplazos']} |")
    inicio = sum(c.fuente_fecha == "inicio" for c in contratos)
    n_sin_rfc = sin_rfc(contratos)
    t = unidos["unicos"]
    if isinstance(t, int):  # cada desglose de los únicos, con su complemento, por un solo grupo
        por_fecha = grupo({"firma": total - inicio, "inicio": inicio})
        s = grupo({"con_rfc": total - n_sin_rfc, "sin_rfc": n_sin_rfc})["sin_rfc"]
    else:  # los únicos no se ven: sus dos partes, sumadas, los despejarían
        por_fecha, s = {"firma": NO_SE_PUBLICA, "inicio": NO_SE_PUBLICA}, NO_SE_PUBLICA
    lineas += ["", "Los bytes reemplazados son bytes que cp1252 no define (se leen como U+FFFD); no son casos.", "",
               "| Contratos de TI, 2023-2026 unidos | Contratos | % |", "|---|---|---|",
               f"| únicos | {t} | |",
               f"| código repetido entre archivos (gana el más reciente) | {unidos['repetidos']} | |",
               f"| fechados por firma | {por_fecha['firma']} | {_pct(total - inicio, total, por_fecha['firma'], t)} |",
               f"| fechados por inicio (firma vacía o ilegible) | {por_fecha['inicio']} | "
               f"{_pct(inicio, total, por_fecha['inicio'], t)} |",
               f"| sin RFC ni nombre (persona física o RFC no válido) | {s} | {_pct(n_sin_rfc, total, s, t)} |", "",
               "## Contratos en otra moneda (D30 ii; no se suman ni se convierten)", "",
               "| Moneda | Contratos | Proveedores (personas morales) | Importe |", "|---|---|---|---|"]
    monedas = sorted({c.moneda for c in contratos if c.importe_mxn is None})
    for i, m in enumerate(monedas, start=1):
        suyos = [c for c in contratos if c.moneda == m]
        proveedores = len({c.rfc for c in suyos if c.rfc})
        importe = sum((c.importe for c in suyos), Decimal(0))
        monto = f"{importe:,.2f}" if proveedores >= 5 else "menos de 5 proveedores; no se publica el monto"
        nombre_moneda = m if re.fullmatch(r"[A-Z]{3}", m) else f"otra {i}"
        lineas.append(f"| {nombre_moneda} | {celda(len(suyos))} | {celda(proveedores)} | {monto} |")
    if not monedas:
        lineas.append("| — | 0 | 0 | — |")
    if d40 is not None:
        lineas += _seccion_d40(d40, d40_descartes, celda, grupo)
    return "\n".join(lineas).rstrip() + "\n"


_NOMBRE_MOMENTO = {"antes": "antes", "despues": "después", "sin_fecha": "sin fecha"}


def _seccion_d40(d40: dict[str, ConteoD40], descartes: Counter | None, celda: Celda, grupo: Grupo) -> list[str]:
    lineas = ["", "## Conteo previo de D40 (Step 7b)", "",
              "Definitivos según `situacion_para_consulta` con la regla por omisión (D28, decidida por André "
              "el 13-dic). Momento: «después» si la fecha del contrato (firma; si falta, inicio) es igual "
              "o posterior a la fecha de listado (el mismo día cuenta como «después»; D29, decidida por André el 13-dic). "
              "Los dos conjuntos no se traslapan (un contrato de TI no está en «fuera de TI»); un RFC con "
              "contratos en los dos cuenta en ambos, y su unión no se publica porque con las dos tablas despejaría "
              "cuántos tienen los dos. En cada conjunto, la tabla de momentos es una partición de sus contratos "
              "(cada renglón, el momento con cada fecha de listado) y pasa entera por la regla de celdas; las "
              "sumas por fecha de listado salen solo si se deducen de ella. «Cambian» = contratos que pasan de "
              f"«antes» con {POR_OMISION} a «después» con otra fecha. Ninguna cifra describe una falta de la "
              "dependencia.", ""]
    for conjunto, c in d40.items():
        combinaciones = sorted(c.momentos)
        clave = "|".join
        momentos = grupo({clave(k): c.momentos[k] for k in combinaciones})
        n = celda(c.contratos)
        inicio = grupo({"firma": c.contratos - c.fechados_por_inicio, "inicio": c.fechados_por_inicio})["inicio"]
        lineas += [f"### {conjunto}", "", "| RFC definitivos con contrato | Contratos | Fechados por inicio |",
                   "|---|---|---|", f"| {celda(c.rfc)} | {n} | {inicio} |", "",
                   f"| {' | '.join(FUENTES_LISTADO)} | Contratos |", "|---|---|---|---|"]
        lineas += [f"| {' | '.join(_NOMBRE_MOMENTO[m] for m in k)} | {momentos[clave(k)]} |" for k in combinaciones]
        if not combinaciones:
            lineas.append("| — | — | — | 0 |")
        lineas += ["", f"| Fecha de listado (D29) | Antes | Después | Sin fecha | Cambian frente a {POR_OMISION} |",
                   "|---|---|---|---|---|"]
        for i, fuente in enumerate(FUENTES_LISTADO):
            sumas = [_suma(momentos, {clave(k) for k in combinaciones if k[i] == m}, n, celda) for m in MOMENTOS]
            cambian = NO_SE_PUBLICA if fuente == POR_OMISION else _suma(
                momentos, {clave(k) for k in combinaciones if k[0] == "antes" and k[i] == "despues"}, n, celda)
            lineas.append(f"| {fuente} | {' | '.join(map(str, sumas))} | {cambian} |")
        lineas.append("")
    if descartes is not None:
        lineas += ["### Descartes de la pasada sin filtro de TI", "",
                   "Filas APF de los RFC definitivos que no entran en las tablas de arriba. Si no son 0, el conteo "
                   "de D40 se queda corto.", "", "| sin fecha | importe ilegible | sin código |", "|---|---|---|",
                   f"| {celda(descartes['sin_fecha'])} | {celda(descartes['importe_invalido'])} | "
                   f"{celda(descartes['sin_codigo'])} |", ""]
    return lineas


# --- CLI -----------------------------------------------------------------------------------------------------

def _ruta(descargas: Path, nombre: str, fecha: str | None) -> Path:
    archivo = f"{fecha}-{FUENTES[nombre].archivo}" if fecha else ultima(nombre, MANIFIESTO).archivo
    return descargas / nombre / archivo


def _verificada(descargas: Path, nombre: str, fecha: str | None) -> Path:
    """La ruta de la descarga, después de revisar su sha256 contra el manifiesto."""
    ruta = _ruta(descargas, nombre, fecha)
    verificar(ruta, nombre, MANIFIESTO)
    return ruta


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--descargas", type=Path, default=PRIVADO / "descargas")
    args.add_argument("--salida", type=Path, default=PRIVADO / "limpios")
    args.add_argument("--reporte", type=Path, help="Markdown con solo conteos (pruebas/resultados/…-limpieza.md)")
    args.add_argument("--fecha", help="AAAA-MM-DD de las descargas; por omisión, la última de cada fuente")
    args.add_argument("--conteo-69b", action="store_true",
                      help="agrega al reporte el conteo previo de D40 con cada fecha de listado de D29")
    opciones = args.parse_args(argv)
    _revisar_privado(opciones.salida)  # antes de leer nada
    filtro = cargar_filtro_ti()
    contratos_anio = [n for n in FUENTES_LIMPIEZA if n != "69b"]
    try:
        ruta69 = _verificada(opciones.descargas, "69b", opciones.fecha)
        lectura = leer_69b(ruta69)
        archivos, por_archivo, listas = {"69b": ruta69.name}, {}, []
        for nombre in contratos_anio:
            ruta = _verificada(opciones.descargas, nombre, opciones.fecha)
            lista, conteos = leer_contratos(ruta, int(nombre.rsplit("_", 1)[1]), filtro)
            archivos[nombre], por_archivo[nombre] = ruta.name, conteos
            listas.append(lista)
        contratos, repetidos = unir_contratos(listas)
        rutas = [(_verificada(opciones.descargas, n, opciones.fecha), int(n.rsplit("_", 1)[1])) for n in contratos_anio]
        fuera_ti = fuera_de_ti_en_69b(contratos_de_la_69b(rutas, lectura), contratos)
        d40, d40_descartes = None, None
        if opciones.conteo_69b:
            situaciones = situacion_para_consulta(lectura.filas)
            definitivos = frozenset(r for r, f in situaciones.items() if f.situacion == DEFINITIVO)
            todos, d40_descartes = [], Counter()
            for nombre in contratos_anio:  # segunda pasada sin filtro de TI, solo filas de RFC definitivos
                ruta = _verificada(opciones.descargas, nombre, opciones.fecha)
                anio = int(nombre.rsplit("_", 1)[1])
                todos.append([c for c, _ in _iterar_contratos(ruta, anio, None, d40_descartes, definitivos)])
            d40 = d40_por_conjunto(unir_contratos(todos)[0], contratos, situaciones)
    except (ArchivoCambiado, KeyError, ValueError) as e:
        print(f"falla: {type(e).__name__}: {e}"[:300], file=sys.stderr)
        return 1

    escribir_limpios(opciones.salida, contratos, lectura, fuera_ti)
    print(f"69-B: {lectura.conteos['filas']} filas, {len(lectura.filas)} de personas morales "
          f"→ {opciones.salida / LISTA_CSV}")
    print(f"contratos de TI de la APF: {len(contratos)} únicos, {repetidos} repetidos entre archivos "
          f"→ {opciones.salida / CONTRATOS_CSV}")
    print(f"contratos APF fuera de TI de RFC en la 69-B (cualquier situación): {supresion.celda(len(fuera_ti))} "
          f"→ {opciones.salida / FUERA_TI_CSV}")
    if opciones.reporte:
        hoy = datetime.now(timezone.utc).date()
        opciones.reporte.parent.mkdir(parents=True, exist_ok=True)
        opciones.reporte.write_text(armar_reporte(hoy, archivos, lectura, por_archivo, contratos, repetidos, d40,
                                                  d40_descartes=d40_descartes), encoding="utf-8")
        print(f"reporte (solo conteos) → {opciones.reporte}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
