"""Limpia la 69-B y los contratos de TI de la APF a datos/privado/limpios/, sin personas físicas.

    uv run python -m procesamiento.limpieza --descargas datos/privado/descargas --salida datos/privado/limpios \\
        --reporte pruebas/resultados/AAAA-MM-DD-limpieza.md [--fecha AAAA-MM-DD] [--conteo-69b]

Minimización (LFPDPPP, art. 12): un RFC de 13 o 14 caracteres (persona física o identificador no válido) se
descarta aquí, no al publicar. En la 69-B se descarta la fila; en los contratos el contrato se queda sin RFC ni
nombre, porque cuenta para el gasto de TI de la dependencia. Antes de leer cada archivo se revisa su sha256 contra
el manifiesto. Los CSV limpios solo se escriben dentro de datos/privado/. El reporte lleva solo conteos, pasados
por la regla de celdas; por pantalla salen solo conteos y rutas.
"""

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import astuple, dataclass, fields
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import Literal

from procesamiento.descargas import FUENTES, MANIFIESTO, ArchivoCambiado, ultima, verificar
from procesamiento.estaticos import FiltroTI, cargar_filtro_ti, sin_acentos

RAIZ = Path(__file__).resolve().parents[1]
PRIVADO = RAIZ / "datos" / "privado"
FUENTES_LIMPIEZA = ("69b", "contratos_2023", "contratos_2024", "contratos_2025", "contratos_2026")
CONTRATOS_CSV, LISTA_CSV = "contratos_ti.csv", "lista69b.csv"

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


def fecha_sat(texto: str, oficio: str | None = None) -> date | None:
    """Una fecha de la 69-B. Acepta dd/mm/aaaa, dd-mm-aaaa, un rango (toma la primera) y un número de Excel.
    Un año de 3 cifras («13-03-206») se resuelve con la fecha del oficio si cuadra: el año del oficio (o el
    siguiente) sin una cifra da el de 3, y la fecha cae en el año que sigue al oficio. Si no, None."""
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

def _rfc(texto: str) -> tuple[str, Literal["moral", "fisica", "suprimido", "invalido"]]:
    """RFC normalizado a [A-Z0-9&Ñ] y su tipo: 12 = moral; 13 o 14 = persona física o no válido (se descarta);
    solo X = suprimido por el SAT; otro largo = inválido."""
    r = re.sub(r"[^A-Z0-9&Ñ]", "", texto.upper())
    if r and set(r) == {"X"}:
        return r, "suprimido"
    if len(r) == 12:
        return r, "moral"
    return r, "fisica" if len(r) in (13, 14) else "invalido"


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


def _publicacion(v: list[str], i: int, conteos: Counter) -> date | None:
    """La fecha de la columna i; su oficio está a la izquierda. Una fecha escrita que no se lee se cuenta."""
    d = fecha_sat(v[i], v[i - 1])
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
            pag = {b: _publicacion(v, b + 1, conteos) for b in bloques}
            dof = {b: _publicacion(v, b + 3, conteos) for b in bloques}
            filas.append(Fila69B(rfc, situacion, _primera(pag[_PRESUNTOS], dof[_PRESUNTOS]), dof[_DEFINITIVOS],
                                 dof[_DESVIRTUADOS] or pag[_DESVIRTUADOS], dof[_SENTENCIAS] or pag[_SENTENCIAS],
                                 pag[_DEFINITIVOS]))
    return Lectura69B(filas, corte, conteos)


# D29 (pendiente de André): fecha de entrada a la lista. Por omisión, la recomendación del plan: el definitivo en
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


# D28 (pendiente de André). Por omisión, la recomendación del plan («sin_reversa»): un RFC con alguna fila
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
        """D30 (ii), por omisión la recomendación (pendiente de André): otra moneda no se suma ni se convierte."""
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


def _iterar_contratos(ruta: Path, anio: int, filtro: FiltroTI | None,
                      conteos: Counter) -> Iterator[tuple[Contrato, str]]:
    """Contratos de la APF (y de TI si hay filtro) con el tipo de su RFC, en el orden del archivo, sin quitar
    repetidos. cp1252 con errors="replace": los bytes que cp1252 no define se vuelven U+FFFD y se cuentan."""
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
            firma, inicio = _fecha(v[_FIRMA]), _fecha(v[_INICIO])
            if firma is None and v[_FIRMA].strip():
                conteos["firma_ilegible"] += 1
            fecha, fuente = (firma, "firma") if firma else (inicio, "inicio")
            importe = _importe(v[_IMPORTE])
            codigo = v[_CODIGO].strip()
            if fecha is None or importe is None or not codigo:
                conteos["sin_fecha" if fecha is None else "importe_invalido" if importe is None else "sin_codigo"] += 1
                continue
            rfc, tipo = _rfc(v[_RFC])
            proveedor = v[_PROVEEDOR].strip() if tipo == "moral" else None
            yield Contrato(codigo, anio, v[_CLAVE_INST].strip(), v[_SIGLAS].strip(), v[_INSTITUCION].strip(),
                           v[_CLAVE_UC].strip(), partidas, v[_PROCEDIMIENTO].strip(), v[_TITULO].strip(), fecha,
                           fuente, importe, v[_MONEDA_DRC].strip().upper(), rfc if tipo == "moral" else None,
                           proveedor), tipo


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


def escribir_limpios(salida: Path, contratos: list[Contrato], lectura: Lectura69B) -> None:
    """contratos_ti.csv y lista69b.csv (con la fecha de corte en cada fila), solo dentro de datos/privado/."""
    _revisar_privado(salida)
    salida.mkdir(parents=True, exist_ok=True)
    _escribir_csv(salida / CONTRATOS_CSV, [x.name for x in fields(Contrato)], map(astuple, contratos))
    _escribir_csv(salida / LISTA_CSV, ["corte"] + [x.name for x in fields(Fila69B)],
                  ([lectura.corte, *astuple(f)] for f in lectura.filas))


def cargar_limpios(directorio: Path) -> tuple[list[Contrato], Lectura69B]:
    """Lee lo que escribió escribir_limpios (para la carga a Neo4j). `conteos` vuelve vacío."""
    def dia(x: str) -> date | None:
        return date.fromisoformat(x) if x else None

    with (directorio / CONTRATOS_CSV).open(encoding="utf-8", newline="") as f:
        contratos = [Contrato(r["id"], int(r["anio_archivo"]), r["clave_institucion"], r["siglas"], r["institucion"],
                              r["clave_uc"], tuple(r["partidas"].split("|")) if r["partidas"] else (),
                              r["tipo_procedimiento"], r["titulo"], date.fromisoformat(r["fecha"]), r["fuente_fecha"],
                              Decimal(r["importe"]), r["moneda"], r["rfc"] or None, r["proveedor"] or None)
                     for r in csv.DictReader(f)]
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


# TODO(Tarea 1): cambiar _celda y _grupo por analisis.supresion.celda y analisis.supresion.grupo cuando lleguen a
# la rama (armar_reporte ya los recibe como parámetros). Estas copias siguen la regla vigente de
# deteccion.validacion: de 1 a 4 → "<5"; si solo una celda quedó así, la menor de las demás va como "x".
def _celda(n: int) -> int | str:
    return n if n == 0 or n >= 5 else "<5"


def _grupo(valores: dict[str, int]) -> dict[str, int | str]:
    salida = {k: _celda(v) for k, v in valores.items()}
    chicas = [k for k, v in valores.items() if 0 < v < 5]
    grandes = sorted((v, k) for k, v in valores.items() if v >= 5)
    if len(chicas) == 1 and grandes:
        salida[grandes[0][1]] = "x"
    return salida


def _pct(n: int, total: int, publicado_n: int | str, publicado_total: int | str) -> str:
    """Una proporción solo sale si sus dos conteos publicados son enteros."""
    if not total or not isinstance(publicado_n, int) or not isinstance(publicado_total, int):
        return "—"
    return f"{100 * n / total:.1f} %"


def _momento(fecha_contrato: date, fecha_listado: date | None) -> str:
    if fecha_listado is None:
        return "sin_fecha"
    return "despues" if fecha_contrato >= fecha_listado else "antes"


def conteo_d40(contratos: Iterable[Contrato], situaciones: dict[str, Fila69B]) -> dict[str, Counter]:
    """Por cada fecha de listado de D29: RFC definitivos con contrato, contratos, antes, después, sin fecha y
    cuántos cambian de «antes» a «después» frente a la opción por omisión. Solo números."""
    definitivos = {r: f for r, f in situaciones.items() if f.situacion == DEFINITIVO}
    suyos = [c for c in contratos if c.rfc in definitivos]
    salida = {}
    for fuente in FUENTES_LISTADO:
        n = Counter(rfc=len({c.rfc for c in suyos}), contratos=len(suyos),
                    fechados_por_inicio=sum(c.fuente_fecha == "inicio" for c in suyos))
        for c in suyos:
            momento = _momento(c.fecha, fecha_lista(definitivos[c.rfc], fuente))
            n[momento] += 1
            if momento == "despues" and _momento(c.fecha, fecha_lista(definitivos[c.rfc])) == "antes":
                n["cambian"] += 1
        salida[fuente] = n
    return salida


def armar_reporte(fecha: date, archivos: dict[str, str], lectura: Lectura69B, por_archivo: dict[str, Counter],
                  contratos: list[Contrato], repetidos: int, d40: dict[str, dict[str, Counter]] | None = None,
                  celda: Celda = _celda, grupo: Grupo = _grupo) -> str:
    """Markdown versionable: solo conteos, nombres de archivo y porcentajes. Un conteo suelto pasa por `celda`;
    un desglose cuyo total también sale pasa por `grupo`, para que la resta no despeje una celda chica."""
    c69 = lectura.conteos
    situaciones = [DEFINITIVO, SENTENCIA, PRESUNTO, DESVIRTUADO]
    situaciones += sorted(k for k in c69 if k not in {*situaciones, "filas", "suprimidos", "personas_fisicas",
                                                      "rfc_invalido", "fecha_ilegible", "columnas_distintas"})
    por_situacion = grupo({s: c69[s] for s in situaciones})
    por_tipo = grupo({"morales": len(lectura.filas), "suprimidos": c69["suprimidos"],
                      "fisicas": c69["personas_fisicas"], "invalido": c69["rfc_invalido"]})
    lineas = [f"# Limpieza de la 69-B y de los contratos de TI ({fecha.isoformat()})", "",
              "Generado con `python -m procesamiento.limpieza`. Solo conteos: de 1 a 4 sale «<5»; en un desglose "
              "cuyo total también sale, otra celda puede ir como «x» para que la resta no despeje la chica; un "
              "porcentaje sale «—» si alguno de sus conteos está oculto. Los CSV limpios viven solo en "
              "`datos/privado/limpios/` de la VM. Las personas físicas (RFC de 13 caracteres) y los identificadores "
              "de 14 se descartan al limpiar: en la 69-B se quita la fila; en los contratos se quitan el RFC y el "
              "nombre.", "",
              "## Archivos (verificados contra `datos/estaticos/descargas.json`)", ""]
    lineas += [f"- `{n}`: `{a}`" for n, a in archivos.items()]
    lineas += ["", f"## 69-B (corte al {lectura.corte.isoformat()})", "", "| Concepto | Filas |", "|---|---|",
               f"| filas leídas | {celda(c69['filas'])} |"]
    lineas += [f"| {s if i < 4 else f'otra situación {i - 3}'} | {por_situacion[s]} |"
               for i, s in enumerate(situaciones)]
    lineas += [f"| personas morales en el limpio | {por_tipo['morales']} |",
               f"| RFC suprimidos por el SAT | {por_tipo['suprimidos']} |",
               f"| personas físicas descartadas | {por_tipo['fisicas']} |",
               f"| RFC de largo inválido | {por_tipo['invalido']} |",
               f"| filas con otro número de columnas (no se leen) | {celda(c69['columnas_distintas'])} |",
               f"| fechas ilegibles (campos) | {celda(c69['fecha_ilegible'])} |", "",
               "## Contratos de TI de la APF", "",
               "Filas, APF y TI cuentan filas; lo demás, contratos que quedan tras quitar códigos repetidos.", "",
               "| Archivo | filas | APF | TI | TI / APF | repetidos | sin fecha | importe ilegible | firma ilegible "
               "| otras columnas | bytes reemplazados |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for nombre, n in por_archivo.items():
        ti, apf = celda(n["ti"]), celda(n["apf"])
        lineas.append(f"| `{nombre}` | {celda(n['filas'])} | {apf} | {ti} | {_pct(n['ti'], n['apf'], ti, apf)} | "
                      f"{celda(n['duplicados'])} | {celda(n['sin_fecha'])} | {celda(n['importe_invalido'])} | "
                      f"{celda(n['firma_ilegible'])} | {celda(n['columnas_distintas'])} | {n['reemplazos']} |")
    total = len(contratos)
    inicio = sum(c.fuente_fecha == "inicio" for c in contratos)
    sin_rfc = sum(c.rfc is None for c in contratos)
    t, por_fecha, s = celda(total), grupo({"firma": total - inicio, "inicio": inicio}), celda(sin_rfc)
    lineas += ["", "Los bytes reemplazados son bytes que cp1252 no define (se leen como U+FFFD); no son casos.", "",
               "| Contratos de TI, 2023-2026 unidos | Contratos | % |", "|---|---|---|",
               f"| únicos | {t} | |",
               f"| código repetido entre archivos (gana el más reciente) | {celda(repetidos)} | |",
               f"| fechados por firma | {por_fecha['firma']} | {_pct(total - inicio, total, por_fecha['firma'], t)} |",
               f"| fechados por inicio (firma vacía o ilegible) | {por_fecha['inicio']} | "
               f"{_pct(inicio, total, por_fecha['inicio'], t)} |",
               f"| sin RFC ni nombre (persona física o RFC no válido) | {s} | {_pct(sin_rfc, total, s, t)} |", "",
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
        lineas += ["", "## Conteo previo de D40 (Step 7b)", "",
                   "Definitivos según `situacion_para_consulta` con la regla por omisión (recomendación de D28, "
                   "pendiente de André). Momento: «después» si la fecha del contrato (firma; si falta, inicio) es "
                   "igual o posterior a la fecha de listado. «Cambian» = contratos que pasan de «antes» a «después» "
                   "frente al definitivo en el DOF. Ninguna cifra describe una falta de la dependencia.", ""]
        for conjunto, por_fuente in d40.items():
            lineas += [f"### {conjunto}", "",
                       "| Fecha de listado (D29) | RFC definitivos con contrato | Contratos | Antes | Después "
                       "| Sin fecha | Cambian | Fechados por inicio |", "|---|---|---|---|---|---|---|---|"]
            for fuente, n in por_fuente.items():
                m = grupo({k: n[k] for k in ("antes", "despues", "sin_fecha")})
                lineas.append(f"| {fuente} | {celda(n['rfc'])} | {celda(n['contratos'])} | {m['antes']} | "
                              f"{m['despues']} | {m['sin_fecha']} | {celda(n['cambian'])} | "
                              f"{celda(n['fechados_por_inicio'])} |")
            lineas.append("")
    return "\n".join(lineas).rstrip() + "\n"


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
        d40 = None
        if opciones.conteo_69b:
            situaciones = situacion_para_consulta(lectura.filas)
            con_rfc = {r for r, f in situaciones.items() if f.situacion == DEFINITIVO}
            todos = []
            for nombre in contratos_anio:  # segunda pasada sin filtro de TI; solo se guardan los de la 69-B
                ruta = _verificada(opciones.descargas, nombre, opciones.fecha)
                todos.append([c for c, _ in _iterar_contratos(ruta, int(nombre.rsplit("_", 1)[1]), None, Counter())
                              if c.rfc in con_rfc])
            d40 = {"Contratos APF sin filtro de TI": conteo_d40(unir_contratos(todos)[0], situaciones),
                   "Contratos APF de TI": conteo_d40(contratos, situaciones)}
    except (ArchivoCambiado, KeyError, ValueError) as e:
        print(f"falla: {type(e).__name__}: {e}"[:300], file=sys.stderr)
        return 1

    escribir_limpios(opciones.salida, contratos, lectura)
    print(f"69-B: {lectura.conteos['filas']} filas, {len(lectura.filas)} de personas morales "
          f"→ {opciones.salida / LISTA_CSV}")
    print(f"contratos de TI de la APF: {len(contratos)} únicos, {repetidos} repetidos entre archivos "
          f"→ {opciones.salida / CONTRATOS_CSV}")
    if opciones.reporte:
        hoy = datetime.now(timezone.utc).date()
        opciones.reporte.parent.mkdir(parents=True, exist_ok=True)
        opciones.reporte.write_text(armar_reporte(hoy, archivos, lectura, por_archivo, contratos, repetidos, d40),
                                    encoding="utf-8")
        print(f"reporte (solo conteos) → {opciones.reporte}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
