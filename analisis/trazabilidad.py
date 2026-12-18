"""Trazabilidad: un certificado desde el log de CT hasta el JSON publicado (Plan 3, Tarea 12; spec §5.5 y §7).

    ~/.local/bin/uv run --env-file .env python -m analisis.trazabilidad --log L --idx N [--publicable] \\
        --reporte pruebas/resultados/AAAA-MM-DD-trazabilidad.md --privado datos/privado/trazabilidad.md

Seis pasos: log de CT → `entradas` → `por_dominio` → `senales` o `gob_mx` → nodo en Neo4j → bloque y celda del JSON.

- El primero vuelve a pedir la entrada (log, idx) al log oficial, una sola petición, y compara su `tbs_sha256` con el
  de `entradas`. Es una lectura del log, nunca del dominio. Si la fila de `entradas` ya no está, cuenta como
  encontrado sin comparar; si está pero sin huella (`parse_error`), como no encontrado. En los dos casos los pasos
  siguientes usan el certificado releído.
- `entradas` y `por_dominio` guardan 24 h: «no encontrado (caducó)» es un resultado normal. Un paso que falta, o que
  falla al leerse, se reporta y nunca lanza; de un error solo queda el tipo, porque su mensaje puede traer la clave.
- El último paso pide que el grafo tenga el certificado contado: una señal que el recuento bajó a mención
  (D32/D37, SAN de gob.mx) está en `senales`, pero no suma a ningún bloque.
- Sin `--publicable` (una señal), el reporte versionado trae solo la tabla, si se encontró, la marca, el día UTC y el
  bloque: con un hash, un serial o un índice, la búsqueda pública de CT devuelve el dominio. La cadena completa va
  solo a `--privado`, dentro de datos/privado/.
- Con `--publicable` (D35), el reporte versionado trae la cadena completa y `--privado` no se toca. Exige que todos
  los SAN terminen en .gob.mx y que el certificado no esté en `senales`; si no, sale con 1 sin escribir nada.

Por pantalla solo salen el número de pasos, los nombres de las tablas sin fila y las rutas.
"""

import argparse
import json
import os
import re
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from analisis.contrato import OTRAS_MARCAS, RAIZ, SIN_DEPENDENCIA
from analisis.exportar_agregados import SALIDA, _dentro, _escribir_atomico, _tabla
from deteccion.catalogo import cargar_catalogo
from deteccion.tasa_base import _utc
from deteccion.validacion import clave_del_dominio
from ingesta.dominios import dominio_registrado, normalizar_san
from ingesta.logs import RFC6962Log, cargar_logs, cliente_por_defecto, tile_path
from ingesta.modelo import Event
from ingesta.parser import ENTRADAS_POR_TILE, to_event
from ingesta.store import BUCKET, _sans_gob_mx
from procesamiento.cargar_neo4j import BASE, URI

PRIVADO = RAIZ / "datos" / "privado"
TTL = timedelta(hours=24)  # default_time_to_live de ct.entradas y ct.por_dominio (infra/cql/001_ingesta.cql)

# Cada lectura va por la clave primaria (en `senales`, por marca y `detectado_en`): nunca ALLOW FILTERING.
ENTRADAS = ("SELECT tbs_sha256, not_before, sans, issuer_cn, entry_type, log_timestamp FROM ct.entradas "
            "WHERE log_id = %s AND bucket = %s AND idx = %s")
POR_DOMINIO = ("SELECT fqdns, log_id, idx FROM ct.por_dominio "
               "WHERE dominio_registrado = %s AND not_before = %s AND tbs_sha256 = %s")
SENALES = ("SELECT dominio, tbs_sha256, score, nivel, evidencia, detector_version FROM ct.senales "
           "WHERE marca = %s AND detectado_en = %s")
GOB_MX = ("SELECT issuer_cn, validation_type, log_id, idx FROM ct.gob_mx "
          "WHERE dominio_registrado = %s AND fqdn = %s AND tbs_sha256 = %s")
NODO_SENAL = """
MATCH (d:Dominio {nombre: $dominio, senal: true})-[:EN_CERT]->(c:Certificado {tbs_sha256: $tbs, con_senal: true})
MATCH (d)-[:IMITA]->(m:Marca {nombre: $marca})
RETURN d.nombre AS dominio, m.nombre AS marca
"""
NODO_GOB_MX = """
MATCH (d:Dominio {nombre: $dominio})-[r:EN_CERT]->(c:Certificado {tbs_sha256: $tbs})
WHERE $fqdn IN r.fqdns
OPTIONAL MATCH (dep:Dependencia)-[:OPERA]->(d)
RETURN d.nombre AS dominio, dep.clave AS clave, dep.nombre AS dependencia, dep.orden AS orden, dep.cve_ent AS cve_ent
"""
# Los nombres de los pasos salen en el reporte de una señal: sin puntos, para que no parezcan un dominio.
LOG, GRAFO, JSON = "log de CT", "Neo4j", "JSON público"


@dataclass(frozen=True)
class Paso:
    tabla: str
    clave: dict[str, str]
    encontrado: bool
    detalle: str


@dataclass(frozen=True)
class Cadena:
    """Los 6 pasos con todo su detalle, y aparte lo único del caso que puede salir de una señal: la marca, el día
    UTC (`detectado_en`, el inicio de vigencia) y el bloque del JSON al que suma."""
    pasos: list[Paso]
    marca: str | None = None
    dia: str | None = None
    bloque: str | None = None


class NoPublicable(ValueError):
    """El certificado no puede salir en un reporte versionado. El mensaje nunca trae sus datos."""


class _SinCelda(Exception):
    """Por qué el certificado no suma a ninguna celda del JSON."""


@dataclass(frozen=True)
class _Cert:
    """Lo que hace falta para seguir un certificado, venga del log o de `entradas`."""
    tbs: bytes
    not_before: datetime
    sans: tuple[str, ...]


def _intentar(f: Callable, *args) -> tuple[object, str]:
    """(resultado, falla). Del error solo queda el tipo."""
    try:
        return f(*args), ""
    except Exception as error:  # noqa: BLE001 — un paso que falla se reporta, no detiene la cadena
        return None, f"no se pudo leer ({type(error).__name__})"


def _una(sesion, consulta: str, parametros: tuple):
    return next(iter(sesion.execute(consulta, parametros)), None)


def _un_registro(driver, cypher: str, **parametros) -> dict | None:
    registros = driver.execute_query(cypher, parametros, database_=BASE).records
    return dict(registros[0]) if registros else None


def _cert(tbs: bytes | None, not_before: datetime | None, sans: Iterable[str] | None) -> _Cert | None:
    """None si el certificado no se pudo parsear (`parse_error`): sin huella no hay nada que comparar ni seguir."""
    return None if tbs is None or not_before is None else _Cert(tbs, _utc(not_before), tuple(sans or ()))


def _z(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- pasos 1 a 3: log, entradas y por_dominio -----------------------------------------------------------------------

def _releer(log_id: str, idx: int, cliente: httpx.Client) -> tuple[Event | None, str]:
    """La entrada vuelta a pedir al log oficial, y cómo se pidió."""
    log = cargar_logs(client=cliente)[log_id]
    if isinstance(log, RFC6962Log):
        hasta, ruta = idx + 1, f"ct/v1/get-entries?start={idx}&end={idx}"  # solo esa entrada
    else:
        tile = idx // ENTRADAS_POR_TILE
        hasta, ruta = (tile + 1) * ENTRADAS_POR_TILE, tile_path(tile)
    raw = next((r for r in log.fetch(idx, hasta) if r.idx == idx), None)
    return None if raw is None else to_event(raw, log_id, datetime.now(timezone.utc)), ruta


def _paso_log(clave: dict, evento: Event | None, ruta: str, falla: str, fila, guardado: _Cert | None) -> Paso:
    if evento is None:
        return Paso(LOG, clave, False, falla or "el log no devolvió esa entrada")
    if evento.tbs_sha256 is None:
        return Paso(LOG, clave, False, f"releído con {ruta}, pero el certificado no se puede parsear")
    if guardado is None:  # con la fila pero sin huella, un «sí» diría que coinciden (la leyenda del reporte)
        igual = fila is None
        comparado = f"sin comparar ({'sin fila' if igual else 'fila sin huella'} en entradas)"
    else:
        igual = guardado.tbs.hex() == evento.tbs_sha256
        comparado = "igual al de entradas" if igual else "distinto del de entradas"
    return Paso(LOG, clave, igual, f"releído con {ruta}; tbs_sha256 {evento.tbs_sha256}, {comparado}")


def _ausente(evento: Event | None) -> str:
    """Por qué falta una fila en una tabla con TTL, según la hora en que el log registró la entrada."""
    if evento is None:
        return "no encontrado (la tabla guarda 24 h)"
    if datetime.now(timezone.utc) - evento.log_timestamp >= TTL:
        return "no encontrado (caducó: la tabla guarda 24 h)"
    return "no encontrado, y el log lo registró hace menos de 24 h"


def _paso_entradas(clave: dict, fila, falla: str, ausente: str) -> Paso:
    if fila is None:
        return Paso("entradas", clave, False, falla or ausente)
    cuando = f", registrado {_z(_utc(fila.log_timestamp))}" if fila.log_timestamp else ""
    return Paso("entradas", clave, True, f"{fila.entry_type}{cuando}; emisor {fila.issuer_cn}; "
                                         f"SAN: {', '.join(fila.sans or ())}")


def _paso_por_dominio(sesion, dominio: str | None, cert: _Cert, ausente: str) -> Paso:
    if dominio is None:
        return Paso("por_dominio", {}, False, "el certificado no tiene dominio registrado")
    clave = {"dominio_registrado": dominio, "not_before": _z(cert.not_before), "tbs_sha256": cert.tbs.hex()}
    fila, falla = _intentar(_una, sesion, POR_DOMINIO, (dominio, cert.not_before, cert.tbs))
    if fila is None:
        return Paso("por_dominio", clave, False, falla or ausente)
    return Paso("por_dominio", clave, True, f"FQDN: {', '.join(fila.fqdns or ())}; la fila la escribió "
                                            f"{fila.log_id}, idx {fila.idx}")


def _primer_registrado(sans: Iterable[str]) -> str | None:
    return next((d for s in sans if (n := normalizar_san(s)) and (d := dominio_registrado(n))), None)


# --- pasos 4 a 6: tabla permanente, grafo y JSON ---------------------------------------------------------------------

def _buscar_senal(sesion, marcas: Iterable[str], cert: _Cert) -> tuple[str, object] | None:
    """(marca, fila de `senales`) del certificado. Si está en varias marcas, una señal antes que una mención, la de
    mayor score y, si empatan, la primera marca."""
    filas = [(m, f) for m in marcas for f in sesion.execute(SENALES, (m, cert.not_before)) if f.tbs_sha256 == cert.tbs]
    return min(filas, key=lambda x: (x[1].nivel == "mencion", -x[1].score, x[0], x[1].dominio), default=None)


def _fecha(texto: str) -> datetime:
    return datetime.fromisoformat(texto)


def _celda_senal(doc: dict, marca: str, cuando: datetime) -> tuple[str, str, object]:
    """(bloque, celda, valor) de `marcas_por_dia`: la marca, u «otras» si es chica, en su día UTC, o en el único
    punto del régimen si la serie bajó a uno."""
    bloque = doc["marcas_por_dia"]
    cierre = doc["ventana_gob_mx"]["hasta"]  # un régimen abierto llega hasta el --hasta de la corrida
    rid = next((r["id"] for r in doc["regimenes"] if _fecha(r["desde"]) <= cuando < _fecha(r["hasta"] or cierre)),
               None)
    puntos = [(i, t["t"]) for i, t in enumerate(bloque["tiempos"]) if t["regimen"] == rid]
    dia = cuando.date().isoformat()
    i, t = next((p for p in puntos if p[1] == dia), puntos[0] if len(puntos) == 1 else (None, None))
    if i is None:
        raise _SinCelda("su día queda fuera de los regímenes de la corrida")
    serie = next((s for id_ in (marca, OTRAS_MARCAS) for s in bloque["series"] if s["id"] == id_), None)
    if serie is None:
        raise _SinCelda("la marca no tiene serie")
    return "marcas_por_dia", f"series[id={serie['id']}].puntos[t={t}]", serie["puntos"][i]


def _celda_gob_mx(doc: dict, nodo: dict, cuando: datetime) -> tuple[str, str, object]:
    """(bloque, celda, valor) de los subdominios de gob.mx: el renglón de su dependencia de la APF (o «Sin
    dependencia asignada») en `consulta_4`, o su entidad en `estados.gobmx_estatal`."""
    ventana = doc["ventana_gob_mx"]
    if not _fecha(ventana["desde"]) <= cuando < _fecha(ventana["hasta"]):
        raise _SinCelda("su not_before queda fuera de la ventana de gob_mx")
    if nodo["orden"] == "estatal":
        bloque, lista, campo, buscado, valor = ("estados", doc["estados"]["gobmx_estatal"], "cve", nodo["cve_ent"],
                                                "n")
        celda = f"gobmx_estatal[cve={buscado}].n"
    elif nodo["orden"] in ("APF", None):
        buscado = nodo["dependencia"] if nodo["orden"] else SIN_DEPENDENCIA
        bloque, lista, campo, valor = "consulta_4", doc["consulta_4"], "dependencia", "subdominios"
        celda = f"[dependencia={buscado}].subdominios"
    else:
        raise _SinCelda("su dependencia no es de la APF ni de un estado: no entra a ningún bloque")
    renglon = next((x for x in lista if x[campo] == buscado), None)
    if renglon is None:
        raise _SinCelda(f"{bloque} no trae su renglón")
    return bloque, celda, renglon[valor]


def _paso_json(doc: dict, nodo: dict | None, celda: Callable, *args) -> Paso:
    try:
        if nodo is None:
            raise _SinCelda("el grafo no lo tiene contado: no se puede decir que sume a una celda")
        if doc.get("sintetico") is not False:
            raise _SinCelda("no hay agregados reales: el archivo falta o es el ejemplo sintético")
        bloque, donde, valor = celda(doc, *args)
        if valor in (0, None):
            raise _SinCelda(f"la celda de {bloque} está en 0 o vacía: la corrida no lo contó")
    except _SinCelda as motivo:
        return Paso(JSON, {}, False, str(motivo))
    except Exception as error:  # noqa: BLE001 — un JSON con otra forma se reporta
        return Paso(JSON, {}, False, f"no se pudo leer ({type(error).__name__})")
    oculta = " (celda oculta por la regla de publicación)" if isinstance(valor, str) else ""
    return Paso(JSON, {"bloque": bloque, "celda": donde}, True, f"valor publicado: {valor}{oculta}")


def _por_senal(driver, doc: dict, cert: _Cert, marca: str, fila, plataformas: frozenset[str]) -> list[Paso]:
    tabla = Paso("senales", {"marca": marca, "detectado_en": _z(cert.not_before), "dominio": fila.dominio}, True,
                 f"nivel {fila.nivel or 'senal'}, score {fila.score}, evidencia {dict(fila.evidencia or {})}, "
                 f"detector {fila.detector_version}")
    dominio = clave_del_dominio(fila.dominio, plataformas) or fila.dominio  # la clave con que carga cargar_neo4j
    clave = {"dominio": dominio, "tbs_sha256": cert.tbs.hex()}
    nodo, falla = _intentar(lambda: _un_registro(driver, NODO_SENAL, dominio=dominio, tbs=cert.tbs.hex(), marca=marca))
    grafo = Paso(GRAFO, clave, nodo is not None, falla or (
        f"(:Dominio)-[:EN_CERT]->(:Certificado) y (:Dominio)-[:IMITA]->(:Marca {marca})" if nodo else
        "sin nodo con señal: es mención, el recuento la bajó a mención o llegó después de la carga"))
    return [tabla, grafo, _paso_json(doc, nodo, _celda_senal, marca, cert.not_before)]


def _por_gob_mx(sesion, driver, doc: dict, cert: _Cert, dominio: str, fqdn: str) -> list[Paso]:
    tbs = cert.tbs.hex()
    fila, falla = _intentar(_una, sesion, GOB_MX, (dominio, fqdn, cert.tbs))
    tabla = Paso("gob_mx", {"dominio_registrado": dominio, "fqdn": fqdn, "tbs_sha256": tbs}, fila is not None,
                 f"emisor {fila.issuer_cn}, validación {fila.validation_type}; la fila la escribió {fila.log_id}, "
                 f"idx {fila.idx}" if fila else falla or "no encontrado")
    nodo, falla = _intentar(lambda: _un_registro(driver, NODO_GOB_MX, dominio=dominio, tbs=tbs,
                                                 fqdn=fqdn.removeprefix("*.")))
    opera = f"(:Dependencia {nodo['dependencia']})-[:OPERA]->" if nodo and nodo["orden"] else ""
    grafo = Paso(GRAFO, {"dominio": dominio, "tbs_sha256": tbs}, nodo is not None, falla or (
        f"{opera}(:Dominio)-[:EN_CERT]->(:Certificado)" if nodo else "sin nodo: llegó después de la carga"))
    return [tabla, grafo, _paso_json(doc, nodo, _celda_gob_mx, nodo, cert.not_before)]


# --- la cadena -------------------------------------------------------------------------------------------------------

def _exigir_publicable(sesion, marcas: Iterable[str], certs: list[_Cert]) -> None:
    """Todos los SAN leídos (del log y de `entradas`) terminan en .gob.mx y ningún certificado está en `senales`. Lo
    que no se puede comprobar no se publica."""
    nombres = [normalizar_san(s) for c in certs for s in c.sans]
    if not nombres or not all(n is not None and n.endswith(".gob.mx") for n in nombres):
        raise NoPublicable("el certificado trae un SAN que no termina en .gob.mx, o no se le leyó ninguno")
    for cert in dict.fromkeys(certs):
        senal, falla = _intentar(_buscar_senal, sesion, marcas, cert)
        if senal is not None or falla:
            raise NoPublicable("el certificado está en senales, o no se pudo comprobar que no esté")


def cadena(sesion, driver, doc: dict, log_id: str, idx: int, publicable: bool, cliente: httpx.Client) -> Cadena:
    """La cadena con todo su detalle: solo para la copia privada o para un caso publicable. Con `publicable`, lanza
    `NoPublicable` antes de armar nada (`_exigir_publicable`)."""
    cat = cargar_catalogo()
    marcas = [m.id for m in cat.marcas]
    leido, falla_log = _intentar(_releer, log_id, idx, cliente)
    evento, ruta = leido or (None, "")
    bucket = idx // BUCKET
    fila, falla = _intentar(_una, sesion, ENTRADAS, (log_id, bucket, idx))
    guardado = None if fila is None else _cert(fila.tbs_sha256, fila.not_before, fila.sans)
    releido = None if evento is None or evento.tbs_sha256 is None else _cert(
        bytes.fromhex(evento.tbs_sha256), evento.not_before, evento.sans)
    if publicable:
        _exigir_publicable(sesion, marcas, [c for c in (guardado, releido) if c is not None])
    ausente = _ausente(evento)
    pasos = [_paso_log({"log_id": log_id, "idx": str(idx)}, evento, ruta, falla_log, fila, guardado),
             _paso_entradas({"log_id": log_id, "bucket": str(bucket), "idx": str(idx)}, fila, falla, ausente)]
    cert = guardado or releido
    if cert is None:
        sin = "sin certificado que seguir: no lo dieron ni el log ni entradas"
        return Cadena(pasos + [Paso(t, {}, False, sin) for t in ("por_dominio", "senales", GRAFO, JSON)])

    senal, falla = (None, "") if publicable else _intentar(_buscar_senal, sesion, marcas, cert)
    hilo = next(((d, f) for d, f in _sans_gob_mx(cert) if d != "gob.mx"), None)  # el ápice no entra al grafo
    marca = None
    if senal is not None:
        marca, encontrada = senal
        dominio = dominio_registrado(encontrada.dominio) or encontrada.dominio
        ultimos = _por_senal(driver, doc, cert, marca, encontrada, cat.plataformas)
    elif hilo is not None and not falla:  # sin leer `senales` no se sabe si es una señal con un SAN de gob.mx
        dominio = hilo[0]
        ultimos = _por_gob_mx(sesion, driver, doc, cert, *hilo)
    else:
        dominio, _ = _intentar(_primer_registrado, cert.sans)
        ultimos = [Paso("senales", {}, False, falla or "no encontrado: ni señal ni mención"),
                   Paso(GRAFO, {}, False, "sin una fila de senales o de gob_mx no hay nodo que buscar"),
                   _paso_json(doc, None, _celda_senal)]
    pasos += [_paso_por_dominio(sesion, dominio, cert, ausente), *ultimos]
    return Cadena(pasos, marca, cert.not_before.date().isoformat(), pasos[-1].clave.get("bloque"))


def seguir(sesion, driver, doc: dict, log_id: str, idx: int, publicable: bool, cliente: httpx.Client) -> list[Paso]:
    """Los 6 pasos. Sin `publicable`, cada uno lleva solo la tabla y si se encontró."""
    pasos = cadena(sesion, driver, doc, log_id, idx, publicable, cliente).pasos
    return pasos if publicable else [Paso(p.tabla, {}, p.encontrado, "") for p in pasos]


# --- reportes --------------------------------------------------------------------------------------------------------

def _si(p: Paso) -> str:
    return "sí" if p.encontrado else "no"


def _plano(texto: str) -> str:
    """Un valor de certificado en una celda de Markdown: en un renglón y con «|» y el «*» de los comodines escapados."""
    return re.sub(r"([|*])", r"\\\1", " ".join(texto.split()))


def reporte_completo(c: Cadena, titulo: str) -> str:
    """La cadena con claves y detalle: para un caso publicable o para datos/privado/."""
    lineas = [f"# {titulo}", "", "Cada paso busca el mismo certificado con la clave que dejó el anterior.", ""]
    lineas += _tabla(["paso", "tabla", "clave", "encontrado", "detalle"],
                     ((i, p.tabla, _plano("; ".join(f"{k} = {v}" for k, v in p.clave.items())) or None, _si(p),
                       _plano(p.detalle)) for i, p in enumerate(c.pasos, 1)))
    return "\n".join(lineas)


def reporte_redactado(c: Cadena) -> str:
    """Lo versionable de una señal: si cada paso se encontró, la marca, el día UTC y el bloque. Todo lo demás es texto
    fijo, así que dos casos con la misma marca, día y bloque dan el mismo reporte."""
    lineas = ["# Trazabilidad de un certificado, del log de CT al JSON público", "",
              "Sin los datos del caso: con una huella, un número de serie o un índice, la búsqueda pública de CT "
              "devuelve el nombre del dominio. La cadena completa no se versiona.", ""]
    lineas += _tabla(["paso", "tabla", "encontrado"], ((i, p.tabla, _si(p)) for i, p in enumerate(c.pasos, 1)))
    lineas += _tabla(["marca", "día (UTC)", "bloque del JSON"], [(c.marca, c.dia, c.bloque)])
    lineas += ["- log de CT: «sí» = la entrada se volvió a leer del log oficial y su huella coincide con la de "
               "entradas (si entradas dice «no», se releyó sin comparar).",
               "- entradas y por_dominio guardan 24 horas: después, «no» es lo normal (la fila caducó).",
               "- El día es el inicio de vigencia del certificado, no el día en que se vio.", ""]
    return "\n".join(lineas)


# --- CLI -------------------------------------------------------------------------------------------------------------

def _indice(texto: str) -> int:
    if not (texto.isascii() and texto.isdigit()):
        raise ValueError
    return int(texto)


def _leer_doc(ruta: Path) -> dict:
    doc = json.loads(ruta.read_text(encoding="utf-8"))
    return doc if isinstance(doc, dict) else {}


def main(argv: list[str] | None = None, *, sesion=None, driver=None, cliente: httpx.Client | None = None,
         raiz_privada: Path = PRIVADO) -> int:
    args = argparse.ArgumentParser(description="Sigue un certificado desde el log de CT hasta agregados.json.",
                                   allow_abbrev=False, exit_on_error=False)
    args.add_argument("--log", required=True, help="id de un log de ingesta/config.yaml")
    args.add_argument("--idx", type=_indice, required=True, help="índice de la entrada en ese log: un entero, desde 0")
    args.add_argument("--publicable", action="store_true",
                      help="reporte con la cadena completa; exige que todos los SAN terminen en .gob.mx (D35)")
    args.add_argument("--agregados", type=Path, default=SALIDA,
                      help="el JSON del último paso (en el ensayo, datos/privado/agregados-ensayo.json)")
    args.add_argument("--reporte", type=Path, required=True, help="reporte versionado")
    args.add_argument("--privado", type=Path, default=raiz_privada / "trazabilidad.md",
                      help="la cadena completa de una señal (con --publicable no se escribe)")
    try:  # los errores de argparse repiten lo tecleado, que puede ser el índice de una señal: aquí van sin eso
        opciones, sobran = args.parse_known_args(argv)
    except argparse.ArgumentError as error:
        args.error(f"{error.argument_name}: su valor falta, sobra o no es válido" if error.argument_name else
                   "--log, --idx y --reporte son obligatorios")
    if sobran:
        args.error("hay argumentos de más")
    if not _dentro(opciones.privado, raiz_privada):
        args.error(f"--privado debe estar dentro de {raiz_privada}")
    if opciones.reporte.resolve() == opciones.privado.resolve():
        args.error("--reporte y --privado son el mismo archivo")

    propio = driver is None
    cliente_propio = cliente is None
    cliente = cliente or cliente_por_defecto()
    try:
        if opciones.log not in cargar_logs(client=cliente):
            args.error("--log no está en ingesta/config.yaml")
        try:
            if sesion is None:
                from ingesta.conexion import conectar

                sesion = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
            if propio:
                from neo4j import GraphDatabase

                driver = GraphDatabase.driver(URI, auth=("neo4j", os.environ["NEO4J_PASS"]))
        except Exception as error:  # noqa: BLE001 — sin conexión no hay cadena que seguir
            print(f"ALTO: sin conexión a Cassandra o a Neo4j ({type(error).__name__}); no se escribe nada",
                  file=sys.stderr)
            return 1
        doc, falla = _intentar(_leer_doc, opciones.agregados)
        if falla:
            print(f"aviso: {opciones.agregados}: {falla}; el último paso sale sin encontrar", file=sys.stderr)
        try:
            c = cadena(sesion, driver, doc or {}, opciones.log, opciones.idx, opciones.publicable, cliente)
        except NoPublicable as error:
            print(f"ALTO: {error}; no se escribe nada", file=sys.stderr)
            return 1
    finally:
        if cliente_propio:
            cliente.close()
        if propio and driver is not None:
            driver.close()

    if opciones.publicable:
        _escribir_atomico(opciones.reporte, reporte_completo(
            c, "Trazabilidad de un certificado de gob.mx, del log de CT al JSON público"))
    else:
        _escribir_atomico(opciones.privado, reporte_completo(c, "Trazabilidad completa (PRIVADO: no se versiona)"))
        _escribir_atomico(opciones.reporte, reporte_redactado(c))
    faltan = [p.tabla for p in c.pasos if not p.encontrado]
    print(f"{len(c.pasos) - len(faltan)} de {len(c.pasos)} pasos encontrados"
          f"{'; sin encontrar: ' + ', '.join(faltan) if faltan else ''} → {opciones.reporte}"
          f"{'' if opciones.publicable else f' (cadena completa → {opciones.privado})'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
