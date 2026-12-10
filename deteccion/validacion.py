"""Validación del detector (Plan 2, Tarea 8) y cruce local de las señales con listas públicas de phishing.

- `mutaciones` y `recall_sintetico`: variantes de cada oficial del catálogo (typos, homoglifos, otro TLD, marca
  incrustada, plataforma) pasadas por el detector como un dominio nuevo y aislado. Salen de los mismos oficiales
  que usa el score, así que miden cobertura y no el recall real.
- `senales_en_oficiales`: los oficiales del catálogo no dan señal ni en el peor caso. Tiene que dar 0.
- `senales_en_tranco`: señales en el top de Tranco (sitios populares, probablemente legítimos). Sin Cassandra:

    uv run python -m deteccion.validacion --tranco datos/descargas/tranco-<ID>.csv --top 100000 \\
        --muestra datos/privado/tranco-<ID>.csv
- `precision_en_k`: precisión de las señales etiquetadas a mano, con su intervalo de Wilson al 95 %.
- `--cruce-feeds` (solo en la VM): lee `ct.senales` como `analista` (solo SELECT) y las listas que `deteccion.feeds`
  bajó a datos/privado/feeds/, y cuenta cuántos dominios con señal aparecen en cada lista y con cuánto adelanto:

    uv run --env-file .env python -m deteccion.validacion --cruce-feeds \\
        --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-cruce-feeds.md --muestra datos/privado/cruce-feeds.csv

El reporte lleva solo agregados (conteos, marcas del catálogo, horas): ningún dominio, URL ni pedazo de dominio.
Los dominios que coinciden solo se escriben dentro de datos/privado/ (no versionado). Nada de aquí resuelve ni
visita un dominio, ni baja una lista.
"""

import argparse
import csv
import gzip
import json
import math
import os
import re
import statistics
import sys
import zlib
from bisect import bisect_left
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import NormalDist
from urllib.parse import urlsplit

from deteccion.catalogo import Catalogo, es_oficial
from deteccion.detector import Detector, Senal, _etiqueta_oficial, _sin_acentos, cargar_detector
from deteccion.tasa_base import CELDA_MINIMA, _utc
from deteccion.tokens import partes
from ingesta.dominios import normalizar_san
from ingesta.modelo import Event

RAIZ = Path(__file__).resolve().parents[1]
PRIVADO = RAIZ / "datos" / "privado"
CLASES = ("omision", "repeticion", "transposicion", "sustitucion_teclado", "homoglifo", "cambio_tld",
          "marca_incrustada", "plataforma")
NIVELES = ("senal", "mencion")
Z_95 = NormalDist().inv_cdf(0.975)

_TECLADO = ("1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm")
# Sustitutos que confusables.txt (Unicode 18.0.0) lleva a la misma letra: el detector los ve por su esqueleto.
HOMOGLIFOS = {
    "a": ("а",),  # cirílica а
    "c": ("с",),  # cirílica с
    "d": ("ԁ",),  # cirílica ԁ
    "e": ("е",),  # cirílica е
    "h": ("һ",),  # cirílica һ
    "i": ("і",),  # cirílica і
    "j": ("ј",),  # cirílica ј
    "l": ("1",),
    "m": ("rn",),
    "o": ("о", "0"),  # cirílica о y el cero
    "p": ("р",),  # cirílica р
    "s": ("ѕ",),  # cirílica ѕ
    "x": ("х",),  # cirílica х
    "y": ("у",),  # cirílica у
}
TLDS_ALTERNOS = ("com", "mx", "com.mx", "net", "org", "info", "online", "site", "xyz", "top", "app", "shop")
# Hosting gratuito que la PSL trae como sufijo privado: el detector guarda <etiqueta>.<plataforma> como dominio.
PLATAFORMAS = ("vercel.app", "netlify.app", "github.io", "pages.dev", "web.app", "firebaseapp.com",
               "herokuapp.com", "workers.dev", "blogspot.com")
_T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


# --- certificados sintéticos ---------------------------------------------------------------------------------

def _evento(sans: Sequence[str], *, validacion: str = "DV", dias: int = 398) -> Event:
    """Un certificado sintético con esos SANs. Por omisión es neutro: DV de 398 días, así que `dv_corta` no suma."""
    return Event("validacion", 0, _T0, "x509", None, None, None, None, None, _T0, _T0 + timedelta(days=dias),
                 sans[0], tuple(sans), None, validacion, False, _T0, None)


def _senales(det: Detector, sans: Sequence[str], *, no_visto_24h: bool, llave_repetida: bool,
             validacion: str = "DV", dias: int = 398) -> list[Senal]:
    """Señales y menciones que daría un certificado con esos SANs."""
    salida = []
    for c in det.candidatos(_evento(sans, validacion=validacion, dias=dias)):
        s = det.finalizar(c, no_visto_24h=no_visto_24h, llave_repetida=llave_repetida)
        if s is not None:
            salida.append(s)
    return salida


# --- mutaciones y recall sintético ---------------------------------------------------------------------------

def _vecinos_de_teclado() -> dict[str, str]:
    """Teclas vecinas en QWERTY: a los lados, y arriba y abajo según el escalonado del teclado."""
    vecinos = {}
    for f, fila in enumerate(_TECLADO):
        for k, tecla in enumerate(fila):
            posiciones = ((f, k - 1), (f, k + 1), (f - 1, k), (f - 1, k + 1), (f + 1, k - 1), (f + 1, k))
            vecinos[tecla] = "".join(_TECLADO[i][j] for i, j in posiciones
                                     if 0 <= i < len(_TECLADO) and 0 <= j < len(_TECLADO[i]))
    return vecinos


_VECINOS = _vecinos_de_teclado()


def _validas(nombres: Iterable[str], original: str | None) -> list[str]:
    """Sin repetir (por su forma normalizada), sin nombres inválidos (`-pago.com`) y sin el original."""
    vistas: dict[str, str] = {}
    for nombre in nombres:
        normalizado = normalizar_san(nombre)
        if normalizado is not None and normalizado != original:
            vistas.setdefault(normalizado, nombre)
    return list(vistas.values())


def mutaciones(dominio: str, engano: Sequence[str]) -> dict[str, list[str]]:
    """Variantes de `dominio` por clase, siempre en el mismo orden.

    Las cinco primeras clases mutan la primera etiqueta y conservan el resto (`bbva.com.mx` → `bvva.com.mx`);
    `cambio_tld`, `marca_incrustada` y `plataforma` llevan esa etiqueta a otro sufijo. Los homoglifos quedan en
    Unicode (el detector los recibe como cualquier SAN). Quedan fuera los nombres inválidos y el propio `dominio`.
    """
    etiqueta, _, resto = dominio.partition(".")
    if not etiqueta or not resto:
        raise ValueError(f"se esperaba un dominio con sufijo, no {dominio!r}")
    n = len(etiqueta)
    etiquetas = {
        "omision": [etiqueta[:i] + etiqueta[i + 1:] for i in range(n)],
        "repeticion": [etiqueta[:i + 1] + etiqueta[i:] for i in range(n)],
        "transposicion": [etiqueta[:i] + etiqueta[i + 1] + etiqueta[i] + etiqueta[i + 2:] for i in range(n - 1)],
        "sustitucion_teclado": [etiqueta[:i] + v + etiqueta[i + 1:]
                                for i, c in enumerate(etiqueta) for v in _VECINOS.get(c, "")],
        "homoglifo": [etiqueta[:i] + h + etiqueta[i + 1:]
                      for i, c in enumerate(etiqueta) for h in HOMOGLIFOS.get(c, ())],
    }
    crudas = {clase: [f"{e}.{resto}" for e in lista] for clase, lista in etiquetas.items()}
    crudas["cambio_tld"] = [f"{etiqueta}.{tld}" for tld in TLDS_ALTERNOS if tld != resto]
    # Combosquatting (marca y palabra de engaño) y el oficial entero como subdominio de otro dominio.
    crudas["marca_incrustada"] = [x for e in engano
                                  for x in (f"{etiqueta}-{e}.com", f"{e}-{etiqueta}.com", f"{dominio}.{e}.com")]
    con_engano = [f"{etiqueta}-{engano[0]}"] if engano else []
    crudas["plataforma"] = [f"{x}.{p}" for p in PLATAFORMAS for x in (etiqueta, *con_engano)]
    original = normalizar_san(dominio)
    return {clase: _validas(crudas[clase], original) for clase in CLASES}


def _bases(cat: Catalogo) -> list[tuple[str, str]]:
    """(marca, dominio a mutar): la etiqueta que identifica a cada oficial, con lo que tiene a su derecha.

    Es la misma etiqueta contra la que el detector mide la distancia: `consultas.curp.gob.mx` → `curp.gob.mx`;
    `bancodelbienestar.fin.mx` (fin.mx no está en la PSL) se queda entero.
    """
    bases: dict[tuple[str, str], None] = {}
    for m in cat.marcas:
        for oficial in m.oficiales:
            etiqueta = _etiqueta_oficial(oficial, m.oficiales)
            if etiqueta is None:
                continue  # el oficial es un sufijo público (gob.mx)
            partes_ = oficial.split(".")
            i = len(partes_) - 1 - partes_[::-1].index(etiqueta)
            bases.setdefault((m.id, ".".join(partes_[i:])), None)
    return list(bases)


def recall_sintetico(det: Detector) -> dict[str, tuple[int, int]]:
    """Por clase, (detectadas, total).

    Una mutación cuenta como detectada si da señal (no mención) de la marca del oficial que la originó, como un
    dominio nuevo y aislado (`no_visto_24h=True`, `llave_repetida=False`) en un certificado neutro. Una mutación
    que cae en un oficial del catálogo no cuenta en ningún lado: no es suplantación.
    """
    engano = sorted(det.cat.engano)
    por_clase: dict[str, dict[tuple[str, str], bool]] = {clase: {} for clase in CLASES}
    for marca, base in _bases(det.cat):
        for clase, nombres in mutaciones(base, engano).items():
            for nombre in nombres:
                fqdn = normalizar_san(nombre)
                if (marca, fqdn) in por_clase[clase] or es_oficial(fqdn, det.cat):
                    continue
                senales = _senales(det, (fqdn,), no_visto_24h=True, llave_repetida=False)
                por_clase[clase][(marca, fqdn)] = any(s.marca == marca and s.nivel == "senal" for s in senales)
    return {clase: (sum(vistas.values()), len(vistas)) for clase, vistas in por_clase.items()}


def senales_en_oficiales(det: Detector) -> int:
    """Señales y menciones que dan los oficiales del catálogo (marcas, estados, portales de gobierno) con su `www.`.

    En el peor caso: DV de vigencia corta, no vistos y con la llave repetida. Tiene que dar 0.
    """
    dias = det.cat.reglas.dv_corta_dias
    return sum(len(_senales(det, (oficial, f"www.{oficial}"), no_visto_24h=True, llave_repetida=True, dias=dias))
               for oficial in sorted(det.cat.oficiales))


def _dominios_de_tranco(ruta: Path, top: int) -> Iterator[tuple[int, str]]:
    """(rango, dominio) de los primeros `top` sitios de una lista de Tranco (`rango,dominio` por línea)."""
    leidos = 0
    with ruta.open(newline="", encoding="utf-8") as f:
        for fila in csv.reader(f):
            if leidos >= top:
                return
            if fila and fila[-1].strip():
                leidos += 1
                rango = fila[0].strip()
                yield (int(rango) if len(fila) > 1 and rango.isdigit() else leidos), fila[-1].strip()


def senales_de_tranco(det: Detector, ruta_lista: Path, top: int) -> list[tuple[int, Senal]]:
    """(rango, señal) de los primeros `top` sitios de Tranco que darían señal (no mención) si estrenaran certificado.

    Como en el recall, cada sitio entra como dominio nuevo y aislado. Son sitios populares y probablemente
    legítimos: cada señal es un falso positivo o un oficial que le falta al catálogo.
    """
    return [(rango, s) for rango, dominio in _dominios_de_tranco(ruta_lista, top)
            for s in _senales(det, (dominio, f"www.{dominio}"), no_visto_24h=True, llave_repetida=False)
            if s.nivel == "senal"]


def senales_en_tranco(det: Detector, ruta_lista: Path, top: int) -> dict[str, int]:
    """Por marca, cuántos de los primeros `top` sitios de Tranco darían señal (no mención)."""
    return dict(sorted(Counter(s.marca for _, s in senales_de_tranco(det, ruta_lista, top)).items()))


def escribir_tranco_privado(senales: list[tuple[int, Senal]], ruta: Path) -> None:
    """Los sitios de Tranco con señal, para buscar oficiales que le faltan al catálogo. Solo dentro de datos/privado/."""
    if not ruta.resolve().is_relative_to(PRIVADO.resolve()):
        raise ValueError(f"los nombres de Tranco con señal solo se escriben dentro de datos/privado/, no en {ruta}")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["rango", "dominio", "marca", "score", "evidencia"])
        for rango, s in senales:
            w.writerow([rango, s.dominio, s.marca, s.score, " ".join(f"{k}={v}" for k, v in sorted(s.evidencia.items()))])


# --- precisión ------------------------------------------------------------------------------------------------

def wilson(exitos: int, n: int, z: float = Z_95) -> tuple[float, float]:
    """Intervalo de Wilson para una proporción (Wilson, JASA 1927): no sale de [0, 1] y se porta bien con n chico."""
    if n <= 0 or not 0 <= exitos <= n:
        raise ValueError(f"se necesitan 0 ≤ éxitos ≤ n y n > 0, no {exitos} de {n}")
    p, z2 = exitos / n, z * z
    denominador = 1 + z2 / n
    centro = (p + z2 / (2 * n)) / denominador
    margen = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denominador
    bajo = 0.0 if exitos == 0 else max(0.0, centro - margen)
    alto = 1.0 if exitos == n else min(1.0, centro + margen)
    return bajo, alto


_POSITIVAS = {"suplantacion"}
_NEGATIVAS = {"benigno"}
_SIN_JUICIO = {"", "no se", "nose", "no_se", "no-se"}


def _leer_etiquetas(ruta: Path) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    """Columnas y (número de línea, fila) del CSV etiquetado."""
    with ruta.open(newline="", encoding="utf-8") as f:
        lector = csv.DictReader(f)
        campos = list(lector.fieldnames or ())
        if "etiqueta" not in campos:
            raise ValueError(f"{ruta.name}: falta la columna `etiqueta`")
        return campos, list(enumerate(lector, start=2))


def _precision(filas: list[tuple[int, dict[str, str]]], nombre: str) -> tuple[float, float, float]:
    positivas = negativas = 0
    for linea, fila in filas:
        crudo = fila["etiqueta"] or ""
        valor = _sin_acentos(crudo).strip().lower()
        if valor in _POSITIVAS:
            positivas += 1
        elif valor in _NEGATIVAS:
            negativas += 1
        elif valor not in _SIN_JUICIO:
            raise ValueError(f"{nombre}, línea {linea}: etiqueta desconocida {crudo!r} (suplantación, benigno o no sé)")
    n = positivas + negativas
    if n == 0:
        raise ValueError(f"{nombre}: ninguna señal etiquetada como suplantación o benigno")
    return (positivas / n, *wilson(positivas, n))


def precision_en_k(etiquetas: Path, seleccion: str | None = None) -> tuple[float, float, float]:
    """(precisión, cota baja, cota alta) de las señales etiquetadas a mano, con el intervalo de Wilson al 95 %.

    La columna `etiqueta` dice suplantación, benigno o no sé. «No sé» y las vacías no cuentan en ningún lado;
    cualquier otro valor detiene el cálculo para no contar mal. Si el CSV es la muestra de `tasa_base` (columna
    `seleccion` con `top` y `azar`), hay que pedir un estrato: los de mayor score y los tomados al azar miden cosas
    distintas, y juntos no dan la precisión de ninguno. `azar` toma k por marca, no en proporción a cada marca.
    """
    campos, filas = _leer_etiquetas(etiquetas)
    if seleccion is not None:
        if "seleccion" not in campos:
            raise ValueError(f"{etiquetas.name}: no tiene la columna `seleccion`")
        filas = [(linea, fila) for linea, fila in filas if fila["seleccion"] == seleccion]
    elif "seleccion" in campos and len({fila["seleccion"] for _, fila in filas}) > 1:
        raise ValueError(f"{etiquetas.name}: mezcla varias `seleccion`; pide una (seleccion=\"top\" o \"azar\") "
                         "o usa precision_por_seleccion")
    return _precision(filas, etiquetas.name)


def precision_por_seleccion(etiquetas: Path) -> dict[str, tuple[float, float, float]]:
    """La precisión de cada estrato de la columna `seleccion` por separado; los que no tienen juicios se omiten."""
    campos, filas = _leer_etiquetas(etiquetas)
    if "seleccion" not in campos:
        raise ValueError(f"{etiquetas.name}: no tiene la columna `seleccion`")
    salida = {}
    for seleccion in sorted({fila["seleccion"] for _, fila in filas}):
        estrato = [(linea, fila) for linea, fila in filas if fila["seleccion"] == seleccion]
        try:
            salida[seleccion] = _precision(estrato, f"{etiquetas.name} ({seleccion})")
        except ValueError as e:
            if "ninguna señal etiquetada" not in str(e):
                raise
    return salida


# --- cruce con listas públicas: lectura de las descargas -------------------------------------------------------

_DESCARGA = re.compile(r"^(\d{4}-\d{2}-\d{2}-\d{4})Z\.(txt|json|json\.gz)$")
# Campos con el nombre en un JSON de forma desconocida, en orden de preferencia (SANS ISC trae `domainname`).
_CAMPOS_HOST = ("domainname", "domain", "domain_name", "dominio", "hostname", "host", "fqdn", "url", "name")

NOTAS = {
    "openphish": "URLs de phishing verificadas (feed comunitario); se toma el host de cada URL.",
    "sans-isc": ("dominios recién vistos, con un puntaje de anomalía: no es una lista de phishing, y una de sus "
                 "fuentes son los mismos logs de CT. Una coincidencia dice que ISC también vio el dominio, no que "
                 "sea phishing, así que su proporción no es una cota inferior de phishing."),
}


def _host(texto: str) -> str | None:
    """El FQDN normalizado de una URL o de un nombre suelto; None si no hay un nombre válido (IP, basura)."""
    texto = texto.strip()
    if "://" in texto:
        try:
            host = urlsplit(texto).hostname
        except ValueError:
            return None
    else:
        host = texto.split("/", 1)[0].rsplit("@", 1)[-1].split(":", 1)[0]
    fqdn = normalizar_san(host) if host else None
    return fqdn if fqdn and "." in fqdn else None  # una sola etiqueta no es un dominio (`zqfeed`, una fecha)


def _textos_json(datos: object) -> Iterator[str]:
    """Los textos con pinta de nombre en un JSON de forma desconocida.

    Acepta listas de textos, listas de objetos con un campo de nombre (`_CAMPOS_HOST`, sin importar mayúsculas)
    y objetos que envuelven esas listas. De cada objeto se toma su primer campo de nombre (no la IP ni otros
    textos) y se sigue por sus listas y objetos: el nombre de un envoltorio no tapa los registros que lleva dentro.
    """
    if isinstance(datos, str):
        yield datos
    elif isinstance(datos, list):
        for x in datos:
            yield from _textos_json(x)
    elif isinstance(datos, dict):
        campos = {str(k).lower(): v for k, v in datos.items()}
        campo = next((c for c in _CAMPOS_HOST if isinstance(campos.get(c), str)), None)
        if campo is not None:
            yield campos[campo]
        for valor in datos.values():
            if isinstance(valor, (list, dict)):
                yield from _textos_json(valor)


def _json(bruto: bytes) -> object:
    """Un documento JSON o, si no lo es, JSON por líneas."""
    texto = bruto.decode("utf-8", errors="replace")
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        try:
            return [json.loads(linea) for linea in texto.splitlines() if linea.strip()]
        except json.JSONDecodeError as e:
            raise ValueError(f"no es JSON ni JSON por líneas ({e})") from e


def hosts_de_archivo(ruta: Path) -> set[str]:
    """Los FQDN de una descarga: una URL o un nombre por línea (.txt) o un JSON (.json o .json.gz).

    Lanza ValueError si el archivo no se puede leer como tal.
    """
    bruto = ruta.read_bytes()
    if bruto[:2] == b"\x1f\x8b":
        try:
            bruto = gzip.decompress(bruto)
        except (OSError, EOFError, zlib.error) as e:
            raise ValueError(f"{ruta.name}: gzip ilegible ({e})") from e
    if ruta.name.endswith(".txt"):
        lineas = bruto.decode("utf-8", errors="replace").splitlines()
        textos: Iterable[str] = (x for x in lineas if not x.lstrip().startswith("#"))
    else:
        textos = _textos_json(_json(bruto))
    return {h for t in textos if (h := _host(t))}


def clave_del_dominio(nombre: str, plataformas: frozenset[str]) -> str | None:
    """La misma llave con la que el detector guarda `dominio` en `senales`.

    Es el dominio registrable según la PSL (con sus sufijos privados) o, en una plataforma de `plataformas.txt`,
    la etiqueta pegada a la plataforma; así un subdominio listado cuenta para su dominio, pero dos sitios de la
    misma plataforma no se confunden. Un nombre sin sufijo conocido se queda entero; None si no es válido.
    """
    fqdn = normalizar_san(nombre)
    if fqdn is None:
        return None
    p = partes(fqdn, plataformas)
    return p.dominio if p is not None else fqdn


@dataclass
class Lista:
    fuente: str
    archivos: list[datetime] = field(default_factory=list)  # descargas legibles, en orden
    primera_vista: dict[str, datetime] = field(default_factory=dict)  # clave del dominio → primera descarga
    ilegibles: int = 0


def _cuando(nombre: str) -> datetime | None:
    hallado = _DESCARGA.match(nombre)
    if hallado is None:
        return None
    try:
        return datetime.strptime(hallado.group(1), "%Y-%m-%d-%H%M").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def leer_listas(directorio: Path, plataformas: frozenset[str]) -> dict[str, Lista]:
    """Cada subcarpeta es una fuente y cada `<AAAA-MM-DD-HHMMZ>.<ext>`, una descarga (como las guarda feeds.py).

    Los `.part` y los nombres sin fecha se ignoran. Un archivo que no se puede leer, o del que no sale ningún
    nombre (una página de error guardada como lista), suma a `ilegibles` y no cuenta como descarga: si contara,
    pasaría por «la descarga previa sin el dominio» y daría adelantos falsos.
    """
    listas = {}
    for carpeta in sorted(p for p in directorio.iterdir() if p.is_dir()):
        lista = listas[carpeta.name] = Lista(carpeta.name)
        descargas = sorted((cuando, ruta) for ruta in carpeta.iterdir() if (cuando := _cuando(ruta.name)))
        for cuando, ruta in descargas:
            try:
                hosts = hosts_de_archivo(ruta)
            except (OSError, ValueError):
                hosts = set()
            if not hosts:
                lista.ilegibles += 1
                continue
            lista.archivos.append(cuando)
            for host in hosts:
                clave = clave_del_dominio(host, plataformas)
                if clave is not None:
                    lista.primera_vista.setdefault(clave, cuando)
    return listas


# --- cruce con listas públicas: señales y agregados ------------------------------------------------------------

@dataclass(frozen=True)
class SenalLeida:
    marca: str
    dominio: str
    detectado_en: datetime
    nivel: str  # «senal» o «mencion»; las filas de 0.1.0 no tienen nivel y cuentan como «senal»


def leer_senales(sesion, marcas: Iterable[str], desde: datetime | None = None) -> list[SenalLeida]:
    """Las filas de `ct.senales`, una partición por marca (como `tasa_base.medir_senales`)."""
    consulta = "SELECT marca, detectado_en, dominio, nivel FROM ct.senales WHERE marca = %s"
    salida = []
    for marca in marcas:
        if desde is None:
            filas = sesion.execute(consulta, (marca,))
        else:
            filas = sesion.execute(consulta + " AND detectado_en >= %s", (marca, desde))
        salida.extend(SenalLeida(f.marca, f.dominio, _utc(f.detectado_en), f.nivel or "senal") for f in filas)
    return salida


@dataclass(frozen=True)
class DominioSenalado:
    dominio: str
    marcas: frozenset[str]
    detectado_en: datetime  # la primera detección
    nivel: str  # «senal» si alguna de sus filas lo es


def agrupar(senales: Iterable[SenalLeida], plataformas: frozenset[str]) -> list[DominioSenalado]:
    """Un renglón por dominio: el mismo dominio con dos marcas o dos certificados cuenta una vez."""
    por_dominio: dict[str, DominioSenalado] = {}
    for s in senales:
        clave = clave_del_dominio(s.dominio, plataformas) or s.dominio
        previo = por_dominio.get(clave)
        if previo is None:
            por_dominio[clave] = DominioSenalado(clave, frozenset({s.marca}), s.detectado_en, s.nivel)
        else:
            nivel = "senal" if "senal" in (previo.nivel, s.nivel) else previo.nivel
            por_dominio[clave] = DominioSenalado(clave, previo.marcas | {s.marca},
                                                 min(previo.detectado_en, s.detectado_en), nivel)
    return sorted(por_dominio.values(), key=lambda d: d.dominio)


def _horas(delta: timedelta) -> float:
    return delta.total_seconds() / 3600


@dataclass(frozen=True)
class Coincidencia:
    """La lista agregó el dominio entre `descarga_previa` (la última descarga legible que no lo traía) y
    `primera_vista`; sin descarga previa (ya venía en la primera) no se sabe cuándo."""
    senalado: DominioSenalado
    primera_vista: datetime
    descarga_previa: datetime | None

    @property
    def en_primera_descarga(self) -> bool:
        return self.descarga_previa is None

    @property
    def adelanto_min_h(self) -> float | None:
        """Cota baja del adelanto (la conservadora): la lista lo agregó después de la descarga previa."""
        if self.descarga_previa is None:
            return None
        return _horas(self.descarga_previa - self.senalado.detectado_en)

    @property
    def adelanto_max_h(self) -> float:
        return _horas(self.primera_vista - self.senalado.detectado_en)


@dataclass
class Cruce:
    lista: Lista
    revisados: list[DominioSenalado]  # en la lista, o detectados a más tardar en la última descarga
    coincidencias: list[Coincidencia]
    posteriores: int  # detectados después de la última descarga y no listados: no tenían cómo aparecer

    def con_signo(self) -> list[Coincidencia]:
        """Las coincidencias con adelanto acotado: hay una descarga previa sin el dominio y se detectó a más tardar
        en la última descarga. Lo que ya venía en la primera descarga y lo detectado después no entra."""
        if not self.lista.archivos:
            return []
        ultima = self.lista.archivos[-1]
        return [c for c in self.coincidencias
                if c.descarga_previa is not None and c.senalado.detectado_en <= ultima]

    def adelantos_h(self) -> list[float]:
        """La cota baja del adelanto de cada coincidencia con signo."""
        return [c.adelanto_min_h for c in self.con_signo()]

    def adelanto_mediano_h(self) -> float | None:
        adelantos = self.adelantos_h()
        return statistics.median(adelantos) if adelantos else None

    def con_adelanto(self) -> int:
        """Detectados a más tardar en la descarga que aún no los traía: el adelanto es positivo seguro."""
        return sum(a >= 0 for a in self.adelantos_h())

    def en_primera_descarga(self) -> int:
        return sum(c.en_primera_descarga for c in self.coincidencias)

    def despues_de_la_ultima(self) -> int:
        """Coincidencias detectadas después de la última descarga (la lista los traía antes)."""
        return len(self.coincidencias) - len(self.con_signo()) - self.en_primera_descarga()

    def proporcion(self) -> tuple[float, float, float] | None:
        n, k = len(self.revisados), len(self.coincidencias)
        return (k / n, *wilson(k, n)) if n else None

    def por_nivel(self) -> dict[str, tuple[int, int]]:
        """Nivel → (en la lista, revisados)."""
        en = Counter(c.senalado.nivel for c in self.coincidencias)
        revisados = Counter(d.nivel for d in self.revisados)
        return {nivel: (en[nivel], revisados[nivel]) for nivel in NIVELES}

    def por_marca(self) -> dict[str, tuple[int, int]]:
        """Marca → (en la lista, revisados). Un dominio con dos marcas cuenta en las dos."""
        en, revisados = Counter(), Counter()
        for d in self.revisados:
            revisados.update(d.marcas)
        for c in self.coincidencias:
            en.update(c.senalado.marcas)
        return {marca: (en[marca], revisados[marca]) for marca in sorted(revisados)}


def cruzar(senales: Iterable[SenalLeida], listas: dict[str, Lista], plataformas: frozenset[str]) -> list[Cruce]:
    """Un cruce por fuente. Se revisan los dominios que la lista trae, se hayan detectado cuando sea, y los
    detectados a más tardar en su última descarga; los demás no tenían cómo aparecer."""
    dominios = agrupar(senales, plataformas)
    cruces = []
    for fuente in sorted(listas):
        lista = listas[fuente]
        ultima = lista.archivos[-1] if lista.archivos else None
        revisados = [d for d in dominios
                     if d.dominio in lista.primera_vista or (ultima is not None and d.detectado_en <= ultima)]
        coincidencias = []
        for d in revisados:
            primera = lista.primera_vista.get(d.dominio)
            if primera is not None:
                i = bisect_left(lista.archivos, primera)
                coincidencias.append(Coincidencia(d, primera, lista.archivos[i - 1] if i > 0 else None))
        cruces.append(Cruce(lista, revisados, coincidencias, len(dominios) - len(revisados)))
    return cruces


# --- cruce con listas públicas: salidas ------------------------------------------------------------------------

_SUPRIMIDA = "x"
MINIMO_MEDIANA = 5


def _celda(n: int) -> str:
    """Ningún conteo de 1 a 4 se publica: con tan pocos, la marca y la lista bastarían para encontrarlos."""
    return f"<{CELDA_MINIMA}" if 0 < n < CELDA_MINIMA else str(n)


def _grupo(valores: dict[str, int]) -> dict[str, str]:
    """Celdas de un desglose cuyo total también se publica.

    De 1 a 4 van como «<5»; si solo una quedó así, la menor de las demás (distinta de 0) va como «x», para que
    la resta del total no despeje la chica.
    """
    salida = {k: _celda(v) for k, v in valores.items()}
    chicas = [k for k, v in valores.items() if 0 < v < CELDA_MINIMA]
    grandes = sorted((v, k) for k, v in valores.items() if v >= CELDA_MINIMA)
    if len(chicas) == 1 and grandes:
        salida[grandes[0][1]] = _SUPRIMIDA
    return salida


def _proporcion(en: int, revisados: int, *celdas: str) -> tuple[str, str]:
    """(proporción, intervalo de Wilson), solo si sus dos conteos se publican: con k y n chicos, el intervalo los
    despeja."""
    if not revisados or not all(c.isdigit() for c in celdas):
        return "—", "—"
    _, bajo, alto = (en / revisados, *wilson(en, revisados))
    return f"{en / revisados:.1%}", f"{bajo:.1%} – {alto:.1%}"


def _fecha(cuando: datetime | None) -> str:
    return f"{cuando:%Y-%m-%d %H:%MZ}" if cuando else "—"


def escribir_reporte_cruce(cruces: list[Cruce], ruta: Path, *, detector_version: str, filas_leidas: int,
                           horas: int | None) -> None:
    """Markdown con solo agregados: ningún dominio, URL ni pedazo de dominio, de las señales ni de las listas."""
    total = len(cruces[0].revisados) + cruces[0].posteriores if cruces else 0
    ventana = f"de las últimas {horas} h" if horas else "todas"
    lineas = [
        f"# Cruce de señales con listas públicas de phishing ({datetime.now(timezone.utc):%Y-%m-%d %H:%MZ})",
        "",
        f"- Detector en uso `{detector_version}`. Filas leídas de `ct.senales` ({ventana}): {_celda(filas_leidas)}. "
        f"Dominios distintos con señal o mención: {_celda(total)}.",
        "- Llave del cruce: el `dominio` con el que el detector guarda la señal (el registrable según la PSL, con sus "
        "sufijos privados, o la etiqueta pegada a una plataforma de `plataformas.txt`). Cada nombre de una lista se "
        "lleva a la misma llave, así que un subdominio listado cuenta para todo su dominio registrable: si la lista "
        "trae un subdominio hermano del que dio la señal, cuenta como coincidencia. Es a propósito (el registrable "
        "tiene un solo dueño; las plataformas se separan por etiqueta), pero puede contar de más.",
        "- Se revisan los dominios que la lista trae, se hayan detectado cuando sea, y los detectados a más tardar "
        "en su última descarga; los demás no tenían cómo aparecer.",
        "- **Cota inferior.** Una lista de phishing solo ve una parte: lo que alguien reportó, se verificó y seguía "
        "activo cuando se descargó. Un dominio que no aparece no queda absuelto, así que la proporción (con su "
        "intervalo de Wilson al 95 %) es una cota inferior de cuántas señales son phishing.",
        "- Adelanto: la lista agregó el dominio entre la última descarga que no lo traía y la primera que sí, así "
        "que se publica la **cota baja**: esa descarga previa − `detectado_en` (el `not_before` del certificado), "
        "en horas. Solo cuenta como positivo si el certificado salió a más tardar en esa descarga previa. No entran "
        "lo que ya venía en la primera descarga (sin descarga previa, el signo no se conoce) ni lo detectado "
        "después de la última. Una lista que rota pudo traerlo antes y soltarlo; eso no se ve.",
        f"- Ningún conteo de 1 a {CELDA_MINIMA - 1} se publica: va como «<{CELDA_MINIMA}». En un desglose con su "
        f"total, si una sola celda quedó así, otra va como «{_SUPRIMIDA}» para que no se despeje restando. La "
        f"proporción y su intervalo solo se publican si sus dos conteos se publican, y la mediana del adelanto solo "
        f"con {MINIMO_MEDIANA} o más.",
        "- Fuentes y términos: `datos/estaticos/FUENTES.md`. El cruce es local: ningún dominio salió de la VM.",
        "",
        "## Listas",
        "",
        "| Lista | Descargas legibles | Ilegibles | Primera | Última | Dominios distintos |",
        "|---|---|---|---|---|---|",
    ]
    for c in cruces:
        a = c.lista.archivos
        lineas.append(f"| {c.lista.fuente} | {_celda(len(a))} | {_celda(c.lista.ilegibles)} | "
                      f"{_fecha(a[0] if a else None)} | {_fecha(a[-1] if a else None)} | "
                      f"{_celda(len(c.lista.primera_vista))} |")
    lineas.append("")
    lineas += [f"- `{c.lista.fuente}`: {NOTAS[c.lista.fuente]}" for c in cruces if c.lista.fuente in NOTAS]
    lineas += ["", "## Coincidencias", "",
               "| Lista | Revisados | En la lista | Proporción | IC 95 % (Wilson) | Detectados después de la última "
               "descarga |", "|---|---|---|---|---|---|"]
    for c in cruces:
        en, revisados = _celda(len(c.coincidencias)), _celda(len(c.revisados))
        proporcion, intervalo = _proporcion(len(c.coincidencias), len(c.revisados), en, revisados)
        lineas.append(f"| {c.lista.fuente} | {revisados} | {en} | {proporcion} | {intervalo} | "
                      f"{_celda(c.posteriores)} |")
    lineas += ["", "## Por nivel", "", "| Lista | Nivel | Revisados | En la lista | Proporción |",
               "|---|---|---|---|---|"]
    for c in cruces:
        niveles = c.por_nivel()
        revisados = _grupo({n: r for n, (_, r) in niveles.items()})
        en = _grupo({n: e for n, (e, _) in niveles.items()})
        for nivel, (e, r) in niveles.items():
            proporcion, _ = _proporcion(e, r, en[nivel], revisados[nivel])
            lineas.append(f"| {c.lista.fuente} | {nivel} | {revisados[nivel]} | {en[nivel]} | {proporcion} |")
    lineas += ["", "## Adelanto", "",
               "| Lista | Coincidencias | Con signo conocido | Ya en la primera descarga | Detectados después de la "
               "última descarga | Adelanto mediano (h, cota baja) | Con adelanto > 0 seguro |",
               "|---|---|---|---|---|---|---|"]
    for c in cruces:
        partes_ = _grupo({"con_signo": len(c.con_signo()), "primera": c.en_primera_descarga(),
                          "despues": c.despues_de_la_ultima()})
        mediana = c.adelanto_mediano_h()
        publicable = mediana is not None and len(c.con_signo()) >= MINIMO_MEDIANA
        lineas.append(f"| {c.lista.fuente} | {_celda(len(c.coincidencias))} | {partes_['con_signo']} | "
                      f"{partes_['primera']} | {partes_['despues']} | {f'{mediana:.1f}' if publicable else '—'} | "
                      f"{_celda(c.con_adelanto())} |")
    marcas = sorted({m for c in cruces for m in c.por_marca()})
    columnas = []  # por lista, (en la lista, revisados) de cada marca, ya suprimidos
    for c in cruces:
        tabla = c.por_marca()
        columnas.append((_grupo({m: tabla.get(m, (0, 0))[0] for m in marcas}),
                         _grupo({m: tabla.get(m, (0, 0))[1] for m in marcas})))
    lineas += ["", "## Por marca", "",
               "Un dominio con dos marcas cuenta en las dos.", "",
               "| Marca | " + " | ".join(f"{c.lista.fuente}: en la lista | {c.lista.fuente}: revisados"
                                        for c in cruces) + " |",
               "|---|" + "---|---|" * len(cruces)]
    for marca in marcas:
        lineas.append(f"| {marca} | " + " | ".join(f"{en[marca]} | {rev[marca]}" for en, rev in columnas) + " |")
    lineas.append("")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text("\n".join(lineas))


def escribir_cruce_privado(cruces: list[Cruce], ruta: Path) -> None:
    """Los dominios que coinciden, con su fuente y su adelanto. Solo dentro de datos/privado/."""
    if not ruta.resolve().is_relative_to(PRIVADO.resolve()):
        raise ValueError(f"los dominios que coinciden solo se escriben dentro de datos/privado/, no en {ruta}")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["fuente", "dominio", "marcas", "nivel", "detectado_en", "descarga_previa", "primera_vista",
                    "adelanto_min_h", "adelanto_max_h"])
        for c in cruces:
            for x in sorted(c.coincidencias, key=lambda x: x.senalado.dominio):
                d = x.senalado
                w.writerow([c.lista.fuente, d.dominio, " ".join(sorted(d.marcas)), d.nivel,
                            d.detectado_en.isoformat(), x.descarga_previa.isoformat() if x.descarga_previa else "",
                            x.primera_vista.isoformat(),
                            "" if x.adelanto_min_h is None else f"{x.adelanto_min_h:.1f}", f"{x.adelanto_max_h:.1f}"])


# --- CLI ------------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None, *, sesion=None, det: Detector | None = None) -> int:
    args = argparse.ArgumentParser(description="Validación del detector: cruce local de ct.senales con las listas "
                                               "públicas de phishing de datos/privado/feeds/ (solo agregados).")
    args.add_argument("--cruce-feeds", action="store_true", help="cruza las señales con las listas descargadas")
    args.add_argument("--reporte", type=Path,
                      help="Markdown con solo agregados (pruebas/resultados/AAAA-MM-DD-HHMMZ-cruce-feeds.md)")
    args.add_argument("--muestra", type=Path, help="CSV privado con los dominios que coinciden; solo dentro de "
                                                   "datos/privado/")
    args.add_argument("--feeds", type=Path, help="carpeta de las descargas (por omisión, datos/privado/feeds/)")
    args.add_argument("--horas", type=int, help="solo las señales de las últimas N horas (por omisión, todas)")
    args.add_argument("--tranco", type=Path, help="lista de Tranco (rango,dominio): imprime las señales por marca "
                                                  "en su top; no toca Cassandra")
    args.add_argument("--top", type=int, default=100_000, help="con --tranco, cuántos sitios (por omisión, 100,000)")
    opciones = args.parse_args(argv)
    if opciones.cruce_feeds == bool(opciones.tranco):
        args.error("falta la acción, o sobra una: --cruce-feeds o --tranco")
    if opciones.cruce_feeds and opciones.reporte is None:
        args.error("--cruce-feeds necesita --reporte")
    if opciones.muestra and not opciones.muestra.resolve().is_relative_to(PRIVADO.resolve()):
        args.error("--muestra debe estar dentro de datos/privado/")
    if opciones.tranco:
        det = det or cargar_detector()
        senales = senales_de_tranco(det, opciones.tranco, opciones.top)
        if opciones.muestra:
            escribir_tranco_privado(senales, opciones.muestra)
        print(f"detector {det.version}; top {opciones.top:,} de Tranco; señales: {len(senales)}")
        for marca, n in sorted(Counter(s.marca for _, s in senales).items()):
            print(f"{marca}: {n}")
        return 0
    feeds = opciones.feeds or PRIVADO / "feeds"
    if not feeds.is_dir():
        print(f"no existe la carpeta de listas {feeds}", file=sys.stderr)
        return 1

    det = det or cargar_detector()
    listas = leer_listas(feeds, det.cat.plataformas)
    if not any(lista.archivos for lista in listas.values()):
        print(f"no hay descargas legibles en {feeds}", file=sys.stderr)
        return 1
    if sesion is None:
        from ingesta.conexion import conectar

        sesion = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
    desde = datetime.now(timezone.utc) - timedelta(hours=opciones.horas) if opciones.horas else None
    senales = leer_senales(sesion, [m.id for m in det.cat.marcas], desde)
    cruces = cruzar(senales, listas, det.cat.plataformas)
    escribir_reporte_cruce(cruces, opciones.reporte, detector_version=det.version, filas_leidas=len(senales),
                           horas=opciones.horas)
    if opciones.muestra:
        escribir_cruce_privado(cruces, opciones.muestra)
    for c in cruces:
        print(f"{c.lista.fuente}: {_celda(len(c.coincidencias))} de {_celda(len(c.revisados))} dominios revisados "
              "en la lista", flush=True)
    print(f"→ {opciones.reporte}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
