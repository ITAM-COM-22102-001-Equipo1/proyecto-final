"""Tasa base del detector: cuántos candidatos daría con 24 h de CT real, antes de fijar pesos (Plan 2, Tarea 4).

    uv run --env-file .env python -m deteccion.tasa_base --horas 24 --fraccion 0.25 \\
        --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-tasa-base.md \\
        --muestra datos/privado/tasa-base-AAAA-MM-DD.csv --k 20
    uv run --env-file .env python -m deteccion.tasa_base --senales --horas 24 --hasta 2026-12-10T17:00Z --reporte ...

Se conecta como `analista` (solo SELECT) con CASS_ANALISTA_PASS. Lee buckets completos de `entradas` (uno de
cada round(1/fracción) para gastar menos CPU) y los pasa por el detector con el catálogo en uso. Con --senales
resume la tabla `senales` en el mismo formato (Tarea 7), con conteos por nivel, estado y versión del detector.

La ventana es [hasta - horas, hasta), con --hasta en UTC explícito (por omisión, ahora). En `senales` la clave
detectado_en es el not_before del certificado, que algunas CA atrasan ~1 h: una ventana que termina «ahora» todavía
puede recibir filas, así que para un reporte que se versiona conviene fijar el final y correrlo después.

El reporte lleva solo agregados: conteos por marca, por regla y por sufijo público; nunca dominios. La muestra
con nombres solo se escribe dentro de datos/privado/ (no versionado) y se queda en la VM.
"""

import argparse
import csv
import json
import os
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from analisis.supresion import CELDA_MINIMA
from deteccion.detector import Detector, cargar_detector
from ingesta.dominios import EXT
from ingesta.modelo import Event
from ingesta.store import BUCKET

RAIZ = Path(__file__).resolve().parents[1]
PRIVADO = RAIZ / "datos" / "privado"
SCORES = range(3, 9)  # columnas ≥3 … ≥8
ALERTA_POR_DIA = 20_000  # por marca al umbral vigente: si se pasa, la clave de `senales` debe partirse por día
SEMILLA = 20261202


def _utc(valor: datetime | None) -> datetime | None:
    """El driver devuelve fechas sin zona (en UTC)."""
    if valor is None or valor.tzinfo is not None:
        return valor
    return valor.replace(tzinfo=timezone.utc)


def _hexa(valor: bytes | None) -> str | None:
    return valor.hex() if valor is not None else None


# --- lectura ------------------------------------------------------------------------------------------------

def buckets_de_la_ventana(sesion, log_id: str, horas: int, fraccion: float, ahora: datetime | None = None) -> list[int]:
    """Buckets completos (los que ya tienen fila en conteos_bucket) cuyo ts_max cae en [ahora - horas, ahora)."""
    hasta = ahora or datetime.now(timezone.utc)
    desde = hasta - timedelta(hours=horas)
    filas = sesion.execute("SELECT bucket, ts_min, ts_max FROM ct.conteos_bucket WHERE log_id = %s", (log_id,))
    en_ventana = sorted(f.bucket for f in filas if f.ts_max is not None and desde <= _utc(f.ts_max) < hasta)
    paso = max(1, round(1 / fraccion))
    return en_ventana[::paso]


def eventos_de_bucket(sesion, log_id: str, bucket: int) -> Iterator[Event]:
    filas = sesion.execute(
        "SELECT log_id, bucket, idx, log_timestamp, entry_type, tbs_sha256, spki_sha256, serial, issuer_dn, issuer_cn, "
        "not_before, not_after, subject_cn, sans, key_type, validation_type, parse_error, ingest_ts, raw_b64 "
        "FROM ct.entradas WHERE log_id = %s AND bucket = %s", (log_id, bucket))
    for f in filas:
        yield Event(f.log_id, f.idx, _utc(f.log_timestamp), f.entry_type, _hexa(f.tbs_sha256), _hexa(f.spki_sha256),
                    _hexa(f.serial), f.issuer_dn, f.issuer_cn, _utc(f.not_before), _utc(f.not_after), f.subject_cn,
                    tuple(f.sans or ()), f.key_type, f.validation_type, bool(f.parse_error), _utc(f.ingest_ts),
                    f.raw_b64)


# --- medición -----------------------------------------------------------------------------------------------

@dataclass
class Hallazgo:
    marca: str
    dominio: str
    fqdns: tuple[str, ...]
    puntos: dict[str, int]
    spki: str | None
    dia: date
    sufijo: str
    extra_alta: int = 0  # lo que sumarían no_visto_24h y llave_repetida (cota alta)
    nivel: str = "senal"  # «senal» o «mencion»; solo lo llena medir_senales
    estado: str | None = None  # clave del estado atribuido
    nivel_atribucion: int | None = None  # 1, 2 o 3


@dataclass
class Medicion:
    fuente: str  # "entradas" o "senales"
    detector_version: str
    umbral: int
    horas_cubiertas: float
    eventos: int = 0
    us_por_evento: float = 0.0
    rangos: dict[tuple[str, int], list[int]] = field(default_factory=dict)  # (log, bucket) → [idx mín, idx máx, filas]
    hallazgos: dict[tuple[str, str], Hallazgo] = field(default_factory=dict)
    marcas: tuple[str, ...] = ()
    dias: tuple[date, ...] = ()
    versiones: Counter = field(default_factory=Counter)  # filas de `senales` por detector_version
    desde: datetime | None = None  # ventana [desde, hasta): detectado_en en `senales`, ts_max del bucket en `entradas`
    hasta: datetime | None = None

    def score(self, dominio: str, marca: str, cota: str) -> int:
        return _score(self.hallazgos[(dominio, marca)], cota)


def _score(h: Hallazgo, cota: str) -> int:
    return sum(h.puntos.values()) + (h.extra_alta if cota == "alta" else 0)


def _sufijo(dominio: str) -> str:
    return EXT(dominio).suffix or "?"


def _fqdns_del_dominio(ev: Event, dominio: str) -> tuple[str, ...]:
    return tuple(s for s in ev.sans if s.lower().lstrip("*.").endswith(dominio))


def medir(eventos: Iterable[Event], det: Detector, horas_cubiertas: float) -> Medicion:
    """Pasa los eventos por el detector y junta un hallazgo por (dominio, marca), con el mayor score visto."""
    m = Medicion("entradas", det.version, det.cat.reglas.umbral, horas_cubiertas,
                 marcas=tuple(x.id for x in det.cat.marcas))
    pesos = det.cat.reglas.pesos
    dias, tiempos = set(), []
    for ev in eventos:
        m.eventos += 1
        rango = m.rangos.setdefault((ev.log_id, ev.idx // BUCKET), [ev.idx, ev.idx, 0])
        rango[0], rango[1], rango[2] = min(rango[0], ev.idx), max(rango[1], ev.idx), rango[2] + 1
        dia = ev.log_timestamp.astimezone(timezone.utc).date()
        dias.add(dia)
        inicio = time.perf_counter_ns()
        candidatos = det.candidatos(ev)
        tiempos.append(time.perf_counter_ns() - inicio)
        for c in candidatos:
            clave = (c.dominio, c.marca)
            previo = m.hallazgos.get(clave)
            if previo is None or c.score_parcial > sum(previo.puntos.values()):
                m.hallazgos[clave] = Hallazgo(c.marca, c.dominio, _fqdns_del_dominio(ev, c.dominio), dict(c.puntos),
                                              ev.spki_sha256, previo.dia if previo else dia, _sufijo(c.dominio))
    dominios_por_llave = defaultdict(set)
    for h in m.hallazgos.values():
        if h.spki:
            dominios_por_llave[h.spki].add(h.dominio)
    for h in m.hallazgos.values():
        repetida = h.spki is not None and len(dominios_por_llave[h.spki]) > 1
        h.extra_alta = pesos["no_visto_24h"] + (pesos["llave_repetida"] if repetida else 0)
    m.dias = tuple(sorted(dias))
    m.us_por_evento = statistics.fmean(tiempos) / 1000 if tiempos else 0.0
    return m


def medir_senales(sesion, det: Detector, horas: int, ahora: datetime | None = None) -> Medicion:
    """Resume la tabla `senales` en [ahora - horas, ahora) con el formato de `medir` (las dos cotas coinciden).

    Un hallazgo por (dominio, marca): se queda la fila cuya evidencia suma más (en empate, la primera que llega,
    la de detectado_en más reciente). Su nivel es «senal» si alguna de sus filas lo es o no tiene nivel (las
    filas de 0.1.0); si no, «mencion».
    """
    hasta = ahora or datetime.now(timezone.utc)
    desde = hasta - timedelta(hours=horas)
    m = Medicion("senales", det.version, det.cat.reglas.umbral, horas, marcas=tuple(x.id for x in det.cat.marcas),
                 desde=desde, hasta=hasta)
    dias = set()
    for marca in m.marcas:
        filas = sesion.execute(
            "SELECT marca, detectado_en, dominio, score, evidencia, sans, spki_sha256, nivel, estado, "
            "nivel_atribucion, detector_version FROM ct.senales WHERE marca = %s AND detectado_en >= %s "
            "AND detectado_en < %s", (marca, desde, hasta))
        for f in filas:
            m.eventos += 1
            m.versiones[f.detector_version or "sin versión"] += 1
            dia = _utc(f.detectado_en).date()
            dias.add(dia)
            nivel = f.nivel or "senal"
            puntos = dict(f.evidencia or {})
            clave = (f.dominio, f.marca)
            previo = m.hallazgos.get(clave)
            if previo is None or sum(puntos.values()) > sum(previo.puntos.values()):
                if previo is not None and previo.nivel == "senal":
                    nivel = "senal"
                m.hallazgos[clave] = Hallazgo(
                    f.marca, f.dominio, tuple(f.sans or ()), puntos, _hexa(f.spki_sha256), dia, _sufijo(f.dominio),
                    nivel=nivel, estado=f.estado, nivel_atribucion=f.nivel_atribucion)
            elif nivel == "senal":
                previo.nivel = "senal"
    m.dias = tuple(sorted(dias))
    return m


# --- agregados ----------------------------------------------------------------------------------------------

def por_marca_y_score(m: Medicion, cota: str) -> dict[str, list[int]]:
    tabla = {marca: [0] * len(SCORES) for marca in m.marcas}
    for h in m.hallazgos.values():
        s = _score(h, cota)
        for i, minimo in enumerate(SCORES):
            if s >= minimo:
                tabla[h.marca][i] += 1
    return tabla


def por_regla(m: Medicion) -> Counter:
    return Counter(clave.split(":", 1)[0] for h in m.hallazgos.values() for clave in h.puntos)


def sufijos(m: Medicion, n: int = 15) -> list[tuple[str, int]]:
    return Counter(h.sufijo for h in m.hallazgos.values()).most_common(n)


def sensibilidad_dv(m: Medicion, cota: str) -> dict[str, int]:
    """Cuántos hallazgos llegan al umbral con el peso actual de dv_corta y sin él."""
    con = sin = 0
    for h in m.hallazgos.values():
        s = _score(h, cota)
        dv = sum(v for k, v in h.puntos.items() if k.startswith("dv_corta"))
        con += s >= m.umbral
        sin += s - dv >= m.umbral
    return {"con_dv_corta": con, "sin_dv_corta": sin}


def celdas_debajo_de_5(m: Medicion, cota: str) -> tuple[int, int]:
    """(celdas marca × día con menos de 5 al umbral, total de celdas)."""
    cuenta = Counter((h.marca, h.dia) for h in m.hallazgos.values() if _score(h, cota) >= m.umbral)
    total = len(m.marcas) * len(m.dias)
    debajo = sum(1 for marca in m.marcas for dia in m.dias if cuenta[(marca, dia)] < CELDA_MINIMA)
    return debajo, total


def por_dia_al_umbral(m: Medicion, cota: str) -> dict[str, float]:
    """Hallazgos por marca al umbral, llevados a 24 h según las horas cubiertas."""
    factor = 24 / m.horas_cubiertas if m.horas_cubiertas else 0
    cuenta = Counter(h.marca for h in m.hallazgos.values() if _score(h, cota) >= m.umbral)
    return {marca: cuenta[marca] * factor for marca in m.marcas}


def por_marca_y_nivel(m: Medicion) -> dict[str, Counter]:
    tabla = {marca: Counter() for marca in m.marcas}
    for h in m.hallazgos.values():
        tabla.setdefault(h.marca, Counter())[h.nivel] += 1
    return tabla


def _atribucion_por_dominio(m: Medicion) -> dict[str, tuple[str | None, int | None, str]]:
    """Dominio → (estado, nivel de atribución, nivel), una vez por dominio aunque lo detecten varias marcas.

    Un dominio que imita a un estado suele ser candidato de gobmx (estructura_gob) y de gobierno-estatal a la
    vez; contar pares (dominio, marca) lo duplicaría. Se toma la atribución más fuerte de sus candidatos (nivel
    de atribución menor; sin nivel, al final) y el dominio es «senal» si alguno de sus candidatos lo es.
    """
    por_dominio = defaultdict(list)
    for h in m.hallazgos.values():
        por_dominio[h.dominio].append(h)
    resultado = {}
    for dominio, hs in por_dominio.items():
        fuerte = min(hs, key=lambda h: (h.nivel_atribucion is None, h.nivel_atribucion or 0, h.estado is None))
        nivel = "senal" if any(h.nivel == "senal" for h in hs) else "mencion"
        resultado[dominio] = (fuerte.estado, fuerte.nivel_atribucion, nivel)
    return resultado


def por_estado_y_nivel(m: Medicion) -> dict[str, Counter]:
    """Clave de estado → dominios por nivel; las claves ordenadas y «sin estado» al final."""
    tabla = defaultdict(Counter)
    for estado, _atribucion, nivel in _atribucion_por_dominio(m).values():
        tabla[estado][nivel] += 1
    orden = sorted(e for e in tabla if e is not None) + ([None] if None in tabla else [])
    return {e if e is not None else "sin estado": tabla[e] for e in orden}


def por_nivel_de_atribucion(m: Medicion) -> dict[str, int]:
    """Nivel de atribución → dominios (uno por dominio, como en por_estado_y_nivel)."""
    cuenta = Counter(atribucion for _estado, atribucion, _nivel in _atribucion_por_dominio(m).values())
    return {**{str(n): cuenta[n] for n in (1, 2, 3)}, "sin nivel": cuenta[None]}


def alertas(m: Medicion) -> list[str]:
    return [marca for marca, n in por_dia_al_umbral(m, "alta").items() if n > ALERTA_POR_DIA]


# --- salidas ------------------------------------------------------------------------------------------------

def escribir_reporte(m: Medicion, ruta: Path) -> None:
    """Markdown con solo agregados: ningún dominio, FQDN ni término observado."""
    filas_leidas = sum(r[2] for r in m.rangos.values())
    lineas = [
        f"# Tasa base del detector ({datetime.now(timezone.utc):%Y-%m-%d %H:%MZ})",
        "",
        f"- Fuente: `{m.fuente}`. Detector `{m.detector_version}`, umbral {m.umbral}.",
        f"- Horas cubiertas: {m.horas_cubiertas:.1f}. Días UTC: {', '.join(map(str, m.dias)) or '—'}.",
        f"- Eventos leídos: {m.eventos}. Filas de `entradas`: {filas_leidas}. µs por evento: {m.us_por_evento:.1f}.",
        f"- Candidatos únicos por (dominio, marca): {len(m.hallazgos)}.",
    ]
    if m.desde and m.hasta:
        clave = ("`detectado_en` (= not_before del certificado)" if m.fuente == "senales"
                 else "`ts_max` del bucket (log_timestamp de su última entrada)")
        lineas.append(f"- Ventana por {clave}: [{_iso_z(m.desde)}, {_iso_z(m.hasta)}) UTC.")
    lineas += [
        "",
        "Cota baja: el score sin las reglas que consultan la base. Cota alta: suma +1 de «no visto» a todos y +2 si",
        "la llave aparece en otro dominio de la muestra. El score real de cada señal cae entre las dos.",
        "",
    ]
    if m.rangos:
        lineas += ["## Cobertura", "", "| Log | Buckets | Índices | Filas |", "|---|---|---|---|"]
        por_log = defaultdict(list)
        for (log, _bucket), r in sorted(m.rangos.items()):
            por_log[log].append(r)
        for log, rs in por_log.items():
            lineas.append(f"| {log} | {len(rs)} | {min(r[0] for r in rs)}–{max(r[1] for r in rs)} | "
                          f"{sum(r[2] for r in rs)} |")
        lineas.append("")
    for cota in ("baja", "alta"):
        tabla = por_marca_y_score(m, cota)
        dia = por_dia_al_umbral(m, cota)
        lineas += [f"## Por marca, cota {cota} (cuántos llegan a cada score)", "",
                   "| Marca | " + " | ".join(f"≥{s}" for s in SCORES) + f" | Por día al umbral {m.umbral} |",
                   "|---|" + "---|" * (len(SCORES) + 1)]
        for marca, cuentas in tabla.items():
            lineas.append(f"| {marca} | " + " | ".join(map(str, cuentas)) + f" | {dia[marca]:.0f} |")
        lineas.append("")
    if m.fuente == "senales":
        lineas += _secciones_de_senales(m)
    lineas += ["## Por regla (hallazgos donde disparó)", "", "| Regla | Hallazgos |", "|---|---|"]
    lineas += [f"| {regla} | {n} |" for regla, n in por_regla(m).most_common()]
    lineas += ["", "## Sufijo público (top 15)", "", "| Sufijo | Hallazgos |", "|---|---|"]
    lineas += [f"| {s} | {n} |" for s, n in sufijos(m)]
    lineas += ["", "## Sensibilidad a `dv_corta`", "", "| Cota | Al umbral con dv_corta | Sin dv_corta |", "|---|---|---|"]
    for cota in ("baja", "alta"):
        s = sensibilidad_dv(m, cota)
        lineas.append(f"| {cota} | {s['con_dv_corta']} | {s['sin_dv_corta']} |")
    lineas += ["", f"## Celdas marca × día con menos de {CELDA_MINIMA} al umbral", ""]
    for cota in ("baja", "alta"):
        debajo, total = celdas_debajo_de_5(m, cota)
        lineas.append(f"- Cota {cota}: {debajo} de {total} celdas" + (f" ({debajo / total:.0%})." if total else "."))
    hay = alertas(m)
    lineas += ["", "## Alerta de volumen", "",
               f"Marcas con más de {ALERTA_POR_DIA:,} hallazgos por día al umbral (cota alta): "
               + (", ".join(hay) + ". **Partir la clave de `senales` por día antes de la Tarea 6.**" if hay else "ninguna."),
               ""]
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text("\n".join(lineas))


def _iso_z(instante: datetime) -> str:
    return instante.astimezone(timezone.utc).replace(tzinfo=None).isoformat() + "Z"


def _secciones_de_senales(m: Medicion) -> list[str]:
    """Conteos por nivel, por estado y por versión del detector; solo agregados."""
    lineas = ["## Por marca y nivel", "", "| Marca | Señales | Menciones |", "|---|---|---|"]
    tabla = por_marca_y_nivel(m)
    lineas += [f"| {marca} | {c['senal']} | {c['mencion']} |" for marca, c in tabla.items()]
    total = sum(tabla.values(), Counter())
    lineas += [f"| **Total** | {total['senal']} | {total['mencion']} |", ""]
    lineas += ["## Por estado (atribución)", "",
               "Aquí cada dominio cuenta una vez aunque lo detecten varias marcas (gobmx y gobierno-estatal): con la",
               "atribución más fuerte de sus candidatos, y como señal si alguno de ellos lo es.", "",
               "| Estado | Señales | Menciones |", "|---|---|---|"]
    lineas += [f"| {estado} | {c['senal']} | {c['mencion']} |" for estado, c in por_estado_y_nivel(m).items()]
    lineas += ["", "| Nivel de atribución | Dominios |", "|---|---|"]
    lineas += [f"| {nivel} | {n} |" for nivel, n in por_nivel_de_atribucion(m).items()]
    lineas += ["", "## Versión del detector en las filas", "", "| Versión | Filas |", "|---|---|"]
    lineas += [f"| {version} | {n} |" for version, n in sorted(m.versiones.items())]
    if any(version != m.detector_version for version in m.versiones):
        lineas += ["", "**Aviso:** hay filas escritas por otra versión del detector que la del catálogo en uso "
                       f"(`{m.detector_version}`); sus scores y niveles no se comparan uno a uno."]
    lineas.append("")
    return lineas


def escribir_muestra_privada(m: Medicion, ruta: Path, k: int) -> None:
    """Por marca, los k de mayor score y k al azar (semilla fija). Solo dentro de datos/privado/."""
    if not ruta.resolve().is_relative_to(PRIVADO.resolve()):
        raise ValueError(f"la muestra con dominios solo se escribe dentro de datos/privado/, no en {ruta}")
    azar = random.Random(SEMILLA)
    por_marca = defaultdict(list)
    for h in m.hallazgos.values():
        por_marca[h.marca].append(h)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["marca", "seleccion", "dominio", "fqdns", "score_baja", "score_alta", "puntos", "dia"])
        for marca, hs in sorted(por_marca.items()):
            mejores = sorted(hs, key=lambda h: (-_score(h, "alta"), h.dominio))[:k]
            resto = [h for h in hs if h not in mejores]
            al_azar = azar.sample(resto, min(k, len(resto)))
            for seleccion, grupo in (("top", mejores), ("azar", al_azar)):
                for h in grupo:
                    w.writerow([marca, seleccion, h.dominio, " ".join(h.fqdns), _score(h, "baja"), _score(h, "alta"),
                                json.dumps(h.puntos, ensure_ascii=False), h.dia.isoformat()])


# --- CLI ----------------------------------------------------------------------------------------------------

def _logs(sesion) -> list[str]:
    return sorted(f.log_id for f in sesion.execute("SELECT log_id FROM ct.checkpoints"))


def instante_utc(texto: str) -> datetime:
    """--hasta: fecha y hora ISO-8601 con la zona UTC escrita («Z» o «+00:00»); nada sin zona ni de otra zona."""
    if "T" not in texto or not texto.endswith(("Z", "+00:00")):
        raise argparse.ArgumentTypeError(f"{texto!r}: se espera fecha y hora en UTC explícito, "
                                         "p. ej. 2026-12-10T17:00Z o 2026-12-10T17:00+00:00")
    try:
        instante = datetime.fromisoformat(texto)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{texto!r}: no es una fecha y hora ISO-8601 en UTC") from None
    return instante.astimezone(timezone.utc)


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description="Tasa base del detector sobre entradas reales (o resumen de senales).")
    args.add_argument("--horas", type=int, default=24)
    args.add_argument("--fraccion", type=float, default=0.25)
    args.add_argument("--reporte", type=Path, required=True)
    args.add_argument("--muestra", type=Path, help="CSV privado; solo dentro de datos/privado/")
    args.add_argument("--k", type=int, default=20)
    args.add_argument("--senales", action="store_true", help="resume la tabla senales en vez de leer entradas")
    args.add_argument("--hasta", type=instante_utc, default=None,
                      help="final de la ventana, exclusivo, en UTC explícito (2026-12-10T17:00Z); por omisión, ahora")
    opciones = args.parse_args(argv)
    if opciones.muestra and not opciones.muestra.resolve().is_relative_to(PRIVADO.resolve()):
        args.error("--muestra debe estar dentro de datos/privado/")

    from ingesta.conexion import conectar

    sesion = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
    det = cargar_detector()
    hasta = opciones.hasta or datetime.now(timezone.utc)
    if opciones.senales:
        m = medir_senales(sesion, det, opciones.horas, ahora=hasta)
    else:
        planes = {log: buckets_de_la_ventana(sesion, log, opciones.horas, 1.0, ahora=hasta) for log in _logs(sesion)}
        elegidos = {log: buckets_de_la_ventana(sesion, log, opciones.horas, opciones.fraccion, ahora=hasta)
                    for log in planes}
        total, tomados = sum(map(len, planes.values())), sum(map(len, elegidos.values()))
        horas_cubiertas = opciones.horas * (tomados / total) if total else 0
        print(f"buckets en la ventana: {total}; se leen {tomados} ({horas_cubiertas:.1f} h equivalentes)", flush=True)
        eventos = (ev for log, buckets in elegidos.items() for b in buckets for ev in eventos_de_bucket(sesion, log, b))
        m = medir(eventos, det, horas_cubiertas)
        m.desde, m.hasta = hasta - timedelta(hours=opciones.horas), hasta
    escribir_reporte(m, opciones.reporte)
    if opciones.muestra:
        escribir_muestra_privada(m, opciones.muestra, opciones.k)
    print(f"{m.eventos} eventos, {len(m.hallazgos)} candidatos únicos → {opciones.reporte}")
    hay = alertas(m)
    if hay:
        print(f"ALERTA: más de {ALERTA_POR_DIA} por día al umbral en {hay}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
