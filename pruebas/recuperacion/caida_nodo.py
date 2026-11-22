"""Caída de un nodo (Tarea 7 Step 6c; cambios [27] y [34] de la revisión del 16-nov).

Mata un nodo de Cassandra con SIGKILL, lo deja caído unos minutos con la ingesta real corriendo, lo arranca otra vez y
comprueba que no se perdió nada. SIGKILL y no `docker stop`: una falla real no avisa, así que el clúster tarda unos
segundos en notarla y las escrituras de ese lapso pueden dar timeout (en el spike del 16-nov `docker stop` también
mataba con SIGKILL). Se corre EN LA VM, desde la raíz del repo y fuera de la sesión SSH, para que un corte de red no
deje el nodo caído:

    (nohup setsid ~/.local/bin/uv run --env-file .env python pruebas/recuperacion/caida_nodo.py --minutos 10 \\
        > /tmp/caida.log 2>&1 < /dev/null &)

Con --ensayo hace todo menos matar el nodo: sirve para probar el script sin tocar producción.

Seguridad: no toca nada si no están los 3 nodos UN, si hay hints pendientes, si falta algún consumidor o el verificador,
o si ya hay otra corrida (candado en /tmp/caida_nodo.lock); lo revisa al empezar y otra vez justo antes del SIGKILL. Si
otro nodo cae, se reinicia o deja de verse mientras tanto, o si el nodo matado vuelve solo, aborta y arranca el nodo
enseguida. El `finally` arranca el nodo pase lo que pase (con reintentos y sin dejarse interrumpir), y un vigilante
aparte (`sleep; docker start` con reintentos) lo arranca aunque el script muera con `kill -9`; el vigilante hereda el
candado, así que mientras viva no puede empezar otra corrida. Si la VM se reinicia a media prueba, nada de eso corre: `docker compose start cassandra-2` a mano (y un
`nodetool repair -full ct` si el nodo pasó más de 3 h caído, porque después de eso los otros dejan de guardarle hints).

Criterio (cambio [34]): 0 huecos y conteo completo en ALL después de los hints; los timeouts y reintentos se
reportan, no se exige 0 errores. Además: ningún consumidor pasó 300 s o más sin confirmar un bloque con el nodo caído
(el umbral de silencio de la compuerta de capacidad), los hints se guardaron y se entregaron, las particiones de `entradas` escritas durante la prueba quedaron iguales en
las 3 réplicas y ningún otro contenedor se reinició.

Qué se revisa: los buckets de `entradas` que tocan [checkpoint al empezar, checkpoint cuando se vaciaron los hints),
que contienen todo lo que se escribió con el nodo caído. Se espera a que esos buckets se cierren y a que el verificador
de producción los procese. Después:
- `repair --preview` (solo compara las réplicas, no repara) partición por partición. Va antes del conteo en ALL porque
  una lectura en ALL repara las réplicas que difieren y borraría la evidencia. Las lecturas del verificador (en
  LOCAL_QUORUM) también pueden reparar lo que leen: el preview muestra que el nodo quedó al día; que fue por los hints
  lo muestran el directorio de hints y las líneas "Finished hinted handoff".
- el conteo en ALL de cada índice de esos buckets que el consumidor ya confirmó.

Escribe pruebas/resultados/<inicio>-caida-nodo.md (reporte), -muestras.csv (una fila cada ~30 s) y -crudo.txt
(salidas de nodetool y las líneas de gossip y hints de los otros nodos).
"""

import argparse
import csv
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))  # se corre como script: así encuentra los paquetes `ingesta` e `infra`

from cassandra import ConsistencyLevel  # noqa: E402
from cassandra.query import SimpleStatement  # noqa: E402

from infra.demo_sharding import NODOS, parsear_status  # noqa: E402
from ingesta.store import BUCKET  # noqa: E402

EXPUESTO = "cassandra-1"   # el único nodo con puerto en 127.0.0.1 (infra/compose.yml): el script se conecta por él
LOGS = ("elephant2027h1", "parcelyard2027h1")
INGESTA = (*(f"consumidor-{log}" for log in LOGS), "verificador")
DIR_HINTS = "/var/lib/cassandra/hints"
CANDADO = "/tmp/caida_nodo.lock"
CADA_S = 30
MIB = 2**20
FASES_CON_HINTS = ("caído", "volviendo", "hints")
SILENCIO_MAX_S = 300   # el mismo umbral de silencio de la compuerta de capacidad (pruebas/carga/resumir_capacidad.py)


class Abortar(Exception):
    """Algo fuera del plan (otro nodo cayó, el SIGKILL no tomó): se arranca el nodo y se termina."""


# --- Funciones puras (pruebas/unit/test_caida_nodo.py) -------------------------------------------------------

def parsear_du(texto: str) -> int:
    """`du -sb <dir>` -> bytes."""
    return int(texto.split()[0])


def resultado_preview(texto: str) -> str:
    """Salida de `nodetool repair --preview` -> 'en sync', 'difiere' o 'error'."""
    if "Previewed data was in sync" in texto:
        return "en sync"
    if "Repair preview completed successfully" in texto:
        return "difiere"   # la salida trae lo que habría que transmitir entre réplicas
    return "error"


def buckets_de(desde: int, hasta: int) -> list[int]:
    """Buckets de `entradas` que tocan los índices [desde, hasta)."""
    return list(range(desde // BUCKET, (hasta - 1) // BUCKET + 1)) if hasta > desde else []


def tramo_de_bucket(bucket: int, inicio_consumidor: int, next_index: int) -> tuple[int, int]:
    """Índices [lo, hi) del bucket que el consumidor ya confirmó: desde su primer checkpoint y antes de next_index."""
    return max(bucket * BUCKET, inicio_consumidor), min((bucket + 1) * BUCKET, next_index)


def mayor_silencio(marcas: list[datetime], desde: datetime, hasta: datetime) -> float:
    """El mayor lapso sin bloques confirmados en [desde, hasta), contando las dos orillas (segundos)."""
    puntos = [desde, *sorted(t for t in marcas if desde <= t < hasta), hasta]
    return max((b - a).total_seconds() for a, b in zip(puntos, puntos[1:]))


def lag(muestra: dict, log: str) -> int | None:
    cabeza, cp = muestra.get(f"cabeza_{log}"), muestra.get(f"checkpoint_{log}")
    return None if cabeza is None or cp is None else max(0, cabeza - cp)


def leer_eventos(texto: str) -> list[dict]:
    """Las líneas JSON de un consumidor o del verificador; lo demás se ignora."""
    eventos = []
    for linea in texto.splitlines():
        try:
            evento = json.loads(linea)
        except json.JSONDecodeError:
            continue
        if isinstance(evento, dict) and "evento" in evento and "ts" in evento:
            eventos.append(evento)
    return eventos


def resumir_eventos(por_servicio: dict[str, list[dict]], caida: datetime, vuelta: datetime) -> dict:
    """Avisos y errores agrupados por (servicio, evento, tipo), con la primera y la última vez en segundos desde la
    caída y el primer detalle (dice si vino de Cassandra o del log de CT), y los bloques que cada servicio confirmó
    con el nodo caído ([caida, vuelta))."""
    errores: dict[tuple[str, str, str], dict] = {}
    bloques: dict[str, dict] = {}
    for servicio, eventos in por_servicio.items():
        for e in eventos:
            ts = datetime.fromisoformat(e["ts"])
            if e["evento"] == "bloque":
                if caida <= ts < vuelta:
                    b = bloques.setdefault(servicio, {"bloques": 0, "entradas": 0, "marcas": []})
                    b["bloques"] += 1
                    b["entradas"] += e.get("entradas", 0)
                    b["marcas"].append(ts)
                continue
            if e.get("nivel") not in ("WARN", "ERROR"):
                continue
            s = round((ts - caida).total_seconds())
            g = errores.setdefault((servicio, e["evento"], e.get("tipo", "-")),
                                   {"veces": 0, "primero_s": s, "ultimo_s": s, "detalle": str(e.get("detalle", ""))})
            g["veces"] += 1
            g["primero_s"], g["ultimo_s"] = min(g["primero_s"], s), max(g["ultimo_s"], s)
    return {"errores": errores, "bloques": bloques}


_HORA_CASSANDRA = re.compile(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2}),(\d{3})")   # 5.0.9 escribe la 'T'


def gossip_y_hints(texto: str, ip: str, caida: datetime) -> dict:
    """Del log de un nodo vivo: cuándo marcó al caído DOWN y UP, cuándo terminó su última entrega de hints (segundos
    desde la caída) y cuántos archivos de hints le entregó completos y a medias. Cassandra escribe la hora en UTC."""
    con_ip = re.compile(rf"(?<![\d.]){re.escape(ip)}(?!\d)")   # 10.77.0.12 no debe coincidir con 10.77.0.128
    lineas = [x for x in texto.splitlines() if con_ip.search(x) and
              any(p in x for p in ("is now DOWN", "is now UP", "hinted handoff"))]

    def segundos(x: str) -> float | None:
        m = _HORA_CASSANDRA.search(x)
        if not m:
            return None
        t = datetime.strptime(f"{m.group(1)} {m.group(2)}.{m.group(3)}", "%Y-%m-%d %H:%M:%S.%f")
        return round((t.replace(tzinfo=timezone.utc) - caida).total_seconds(), 1)

    despues = [(s, x) for x in lineas if (s := segundos(x)) is not None and s >= 0]
    entregas = [s for s, x in despues if "Finished hinted handoff" in x and not x.rstrip().endswith("partially")]
    return {"down_s": next((s for s, x in despues if "is now DOWN" in x), None),
            "up_s": next((s for s, x in despues if "is now UP" in x), None),
            "entregas": len(entregas),
            "parciales": sum("Finished hinted handoff" in x and x.rstrip().endswith("partially") for _, x in despues),
            "ultima_entrega_s": max(entregas, default=None), "lineas": lineas}


def criterios(d: dict) -> list[tuple[str, bool, str]]:
    """(criterio, pasa, detalle) a partir de lo medido en main()."""
    filas = []
    detalles, siguieron = [], True
    for log in LOGS:
        silencio = d["silencio"][log]
        siguieron &= silencio < SILENCIO_MAX_S
        bloques = d["eventos"]["bloques"].get(f"consumidor-{log}", {}).get("bloques", 0)
        al_caer, al_volver = d["lag"][log]
        detalles.append(f"{log}: {bloques} bloques, a lo más {silencio:.0f} s sin confirmar uno; lag al caer "
                        f"{'—' if al_caer is None else f'{al_caer:,}'} y al volver "
                        f"{'—' if al_volver is None else f'{al_volver:,}'}")
    filas.append((f"Los consumidores siguieron confirmando bloques con el nodo caído (ninguno pasó {SILENCIO_MAX_S} s "
                  "o más sin confirmar)", siguieron, "; ".join(detalles)))
    for log in LOGS:
        v = d["verificador"][log]   # {bucket: faltantes, o None si todavía no tiene fila}
        sin_fila = [b for b, f in v.items() if f is None]
        con_faltantes = {b: f for b, f in v.items() if f}
        detalle = f"{len(v)} buckets"
        detalle += f"; sin procesar: {sin_fila}" if sin_fila else ""
        detalle += f"; con faltantes: {con_faltantes}" if con_faltantes else ""
        filas.append((f"{log}: 0 faltantes según el verificador (LOCAL_QUORUM)",
                      bool(v) and not sin_fila and not con_faltantes, detalle))
    for log in LOGS:
        a = d["all"][log]
        if "error" in a:
            filas.append((f"{log}: conteo completo en ALL", False, f"error: {a['error']}"))
            continue
        detalle = f"{a['presentes']:,} de {a['esperados']:,}"
        detalle += f"; {a['n_huecos']:,} huecos, los primeros: {a['huecos'][:5]}" if a["n_huecos"] else ""
        filas.append((f"{log}: conteo completo en ALL",
                      a["esperados"] > 0 and a["presentes"] == a["esperados"] and not a["n_huecos"], detalle))
    h = d["hints"]
    escritos = d["ensayo"] or (any((b or 0) > 0 for b in h["pico"].values()) and h["entregas"] >= 1)
    vaciados = d["tiempos_s"]["hints_vacios"] is not None
    filas.append(("Hints: se guardaron con el nodo caído, se entregaron y los directorios volvieron a 0",
                  escritos and vaciados,
                  "pico: " + ", ".join(f"{s} {(b or 0) / MIB:.1f} MiB" for s, b in h["pico"].items())
                  + f"; archivos entregados: {h['entregas']} completos y {h['parciales']} a medias"
                  + ("; en 0 dos muestras seguidas" if vaciados else "; no llegaron a 0")
                  + "; en la última muestra: "
                  + ", ".join(f"{s} {'—' if b is None else f'{b / MIB:.1f} MiB'}" for s, b in h["final"].items())))
    resultados = [r for log in LOGS for r in d["preview"][log].values()]
    filas.append(("Las particiones de `entradas` escritas durante la prueba quedaron iguales en las 3 réplicas "
                  "(`repair --preview`, que no repara)",
                  bool(resultados) and all(r == "en sync" for r in resultados),
                  ", ".join(f"{n} {r}" for r, n in Counter(resultados).items()) + f" de {len(resultados)} particiones"))
    cambiaron, ya_parados = [], []
    for servicio, x in sorted(d["docker"].items()):
        if servicio == d["nodo"]:
            continue
        antes, despues = x["antes"], x["despues"]
        if antes is not None and not antes["corriendo"] and despues is not None and not despues["corriendo"]:
            ya_parados.append(servicio)   # ya estaba parado al empezar: no es efecto de la prueba
            continue
        if (antes is None or despues is None or not despues["corriendo"] or despues["oom"]
                or despues["reinicios"] != antes["reinicios"]):
            cambiaron.append(servicio)
    detalle = ", ".join(cambiaron) or f"ninguno de {len(d['docker']) - 1 - len(ya_parados)}"
    detalle += f" (ya parados al empezar: {', '.join(ya_parados)})" if ya_parados else ""
    filas.append(("Ningún otro contenedor se reinició, murió por OOM o quedó parado", not cambiaron, detalle))
    return filas


def _celda(texto: str, largo: int = 80) -> str:
    texto = " ".join(texto.split()).replace("|", "/")
    return texto if len(texto) <= largo else texto[:largo - 1] + "…"


def reporte(d: dict, filas: list[tuple[str, bool, str]]) -> str:
    aprobada = all(pasa for _, pasa, _ in filas)
    nodo = d["nodo"]
    t = {clave: "—" if v is None else str(v) for clave, v in d["tiempos_s"].items()}
    s = []
    s.append(f"# Caída de un nodo: {d['nombre']}\n")
    if d["ensayo"]:
        s.append("**ENSAYO: no se mató ningún nodo.** Solo prueba el script; no es evidencia de la caída.\n")
    s.append(f"Nodo: `{nodo}` ({NODOS[nodo]}). " + ("" if d["ensayo"] else
             f"Muerto con SIGKILL a las {d['caida']} y arrancado otra vez a las {d['vuelta']} "
             f"({int(d['tiempos_s']['vuelta']) / 60:.1f} min después). ")
             + "Keyspace `ct` con RF 3; los consumidores y el verificador escriben y leen en LOCAL_QUORUM (2 de 3 "
             "réplicas), así que con un nodo caído deben seguir sin perder nada.\n")
    s.append("| Criterio | Resultado | Detalle |\n|---|---|---|")
    for criterio, pasa, detalle in filas:
        s.append(f"| {criterio} | {'pasa' if pasa else 'no pasa'} | {detalle} |")
    s.append(f"\n**Veredicto: {'aprobada' if aprobada else 'no aprobada'}.**\n")
    s.append("Criterio del cambio [34] de la revisión: 0 huecos y conteo completo en ALL después de los hints; los "
             "timeouts y los reintentos se reportan y no se exige 0 errores (con 2 réplicas vivas, una pausa de más de "
             "2 s da WriteTimeout aunque la fila sí se escriba; el consumidor reintenta el bloque completo y, como cada "
             "escritura es un upsert con clave determinista, repetirlo no duplica). Los demás criterios se agregaron "
             "para mostrar que la ingesta siguió y que el nodo recuperó lo que se perdió.\n")

    s.append("## Línea de tiempo\n")
    s.append("Segundos desde el SIGKILL. Gossip y hints salen del log de Cassandra (con milisegundos); \"sano\", "
             f"\"hints en 0\" y \"buckets cerrados\" salen del muestreo, cada ~{CADA_S} s.\n")
    s.append("| Momento | s |\n|---|---|")
    s.append("| SIGKILL | 0 |")

    def de_gossip(clave: str, texto: str) -> None:
        for observador, g in d["gossip"].items():
            s.append(f"| `{observador}` {texto} | {'—' if g[clave] is None else g[clave]} |")

    de_gossip("down_s", "lo marca DOWN")
    s.append(f"| `docker compose start` | {t['vuelta']} |")
    de_gossip("up_s", "lo marca UP")
    s.append(f"| Sano: healthcheck y `UN` en `nodetool status` | {t['sano']} |")
    de_gossip("ultima_entrega_s", "termina su última entrega de hints")
    s.append(f"| Hints en 0 en los otros dos nodos (primera de dos muestras seguidas) | {t['hints_vacios']} |")
    s.append(f"| Buckets cerrados y procesados por el verificador | {t['buckets_cerrados']} |")

    s.append("\n## Errores y reintentos\n")
    s.append("Avisos y errores de los consumidores y del verificador desde el inicio de la prueba. Con un "
             "`error_transitorio`, el consumidor espera y reintenta el bloque completo (descarga y escritura); el "
             "detalle dice si el error vino de Cassandra o del log de CT.\n")
    errores = d["eventos"]["errores"]
    if errores:
        s.append("| Servicio | Evento | Tipo | Veces | Primera vez (s) | Última vez (s) | Primer detalle |")
        s.append("|---|---|---|---|---|---|---|")
        for (servicio, evento, tipo), g in sorted(errores.items()):
            s.append(f"| {servicio} | {evento} | {tipo} | {g['veces']} | {g['primero_s']} | {g['ultimo_s']} | "
                     f"{_celda(g['detalle'])} |")
    else:
        s.append("Ninguno.")
    s.append("")
    for servicio, b in sorted(d["eventos"]["bloques"].items()):
        s.append(f"- `{servicio}` confirmó {b['bloques']} bloques ({b['entradas']:,} entradas) con el nodo caído.")

    s.append("\n## Buckets revisados\n")
    s.append("| Log | Índices escritos durante la prueba | Buckets | Verificador: faltantes | ALL | `repair --preview` |")
    s.append("|---|---|---|---|---|---|")
    for log in LOGS:
        desde, hasta = d["rango"][log]
        buckets = d["buckets"][log]
        faltantes = sum(f or 0 for f in d["verificador"][log].values())
        a = d["all"][log]
        en_all = f"error: {a['error']}" if "error" in a else f"{a['presentes']:,} de {a['esperados']:,}"
        prev = Counter(d["preview"][log].values())
        s.append(f"| {log} | [{desde:,}, {hasta:,}) | {buckets[0] if buckets else '—'}–{buckets[-1] if buckets else '—'} "
                 f"({len(buckets)}) | {faltantes} | {en_all} | {', '.join(f'{n} {r}' for r, n in prev.items())} |")

    s.append("\n## Muestras\n")
    s.append(f"Cada ~{CADA_S} s (`{d['nombre']}-muestras.csv`). Estado de cada nodo según `nodetool status` en "
             f"`{EXPUESTO}`; lag = cabeza del log menos el checkpoint del consumidor.\n")
    otros = [x for x in NODOS if x != nodo]
    caida = datetime.fromisoformat(d["caida"])
    s.append("| s | Fase | Nodos (1/2/3) | " + " | ".join(f"Hints en {x} (MiB)" for x in otros) + " | "
             + " | ".join(f"Lag {log}" for log in LOGS) + " |")
    s.append("|---|---|---|" + "---|" * (len(otros) + len(LOGS)))
    for f in d["muestras"]:
        segundos = round((datetime.fromisoformat(f["ts"]) - caida).total_seconds())
        hints = [("—" if f[f"hints_{x}"] is None else f"{f[f'hints_{x}'] / MIB:.1f}") for x in otros]
        lags = []
        for log in LOGS:
            cabeza, cp = f[f"cabeza_{log}"], f[f"checkpoint_{log}"]
            lags.append("—" if cabeza is None or cp is None else f"{max(0, cabeza - cp):,}")
        nodos = "/".join(f.get(f"estado_{x}") or "—" for x in NODOS)
        s.append(f"| {segundos} | {f['fase']} | {nodos} | " + " | ".join(hints) + " | " + " | ".join(lags) + " |")
    return "\n".join(s) + "\n"


# --- Contra el clúster y Docker -------------------------------------------------------------------------------

def ahora() -> datetime:
    return datetime.now(timezone.utc)


def iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds").replace("+00:00", "Z")


def docker(*args: str, check: bool = True, timeout: float = 60) -> str:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check, timeout=timeout).stdout


def nodetool(servicio: str, *args: str, check: bool = True, timeout: float = 60) -> str:
    """Con check=False, un error o un timeout se devuelven como texto (y el preview los toma como 'error')."""
    try:
        r = subprocess.run(["docker", "compose", "exec", "-T", servicio, "nodetool", *args],
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        if check:
            raise
        return f"TIMEOUT: nodetool {' '.join(args)} no respondió en {timeout:g} s\n"
    if check and r.returncode:
        raise subprocess.CalledProcessError(r.returncode, r.args, r.stdout, r.stderr)
    return r.stdout + r.stderr


def contenedores() -> dict[str, str]:
    """{servicio: id} de los contenedores del proyecto, corriendo o no (incluye Neo4j si está prendido)."""
    filas = [linea.split() for linea in docker("compose", "ps", "-a", "--format", "{{.Service}} {{.ID}}").splitlines()
             if linea.strip()]
    repetidos = [s for s, n in Counter(s for s, _ in filas).items() if n > 1]
    if repetidos:
        sys.exit(f"Hay servicios con más de un contenedor ({repetidos}; ¿un `compose run` sin --rm?): "
                 "bórralos con `docker compose rm`; no se tocó nada")
    return dict(filas)


def estado_docker(contenedor: str) -> dict | None:
    formato = ("{{.RestartCount}} {{.State.Running}} {{.State.OOMKilled}} "
               "{{if .State.Health}}{{.State.Health.Status}}{{else}}-{{end}}")
    try:
        reinicios, corriendo, oom, salud = docker("inspect", "-f", formato, contenedor).split()
    except (subprocess.SubprocessError, OSError, ValueError):
        return None
    return {"reinicios": int(reinicios), "corriendo": corriendo == "true", "oom": oom == "true", "salud": salud}


def bytes_hints(servicio: str) -> int | None:
    try:
        return parsear_du(docker("compose", "exec", "-T", servicio, "du", "-sb", DIR_HINTS))
    except (subprocess.SubprocessError, OSError, ValueError, IndexError):
        return None


class Corrida:
    def __init__(self, nodo: str, base: Path, sesion, logs_ct: dict, ids: dict[str, str]):
        self.nodo, self.base, self.sesion, self.logs_ct, self.ids = nodo, base, sesion, logs_ct, ids
        self.otros = [s for s in NODOS if s != nodo]
        self.crudo: list[str] = []
        self.muestras: list[dict] = []
        self.t_caida: datetime | None = None
        self.antes: dict[str, dict | None] = {}
        self.matado = False
        self._sin_ver = 0
        campos = ["ts", "segundos", "fase", *(f"estado_{s}" for s in NODOS), *(f"hints_{s}" for s in self.otros),
                  *(f"checkpoint_{log}" for log in LOGS), *(f"cabeza_{log}" for log in LOGS)]
        self._csv = open(f"{base}-muestras.csv", "w", newline="")   # se escribe fila por fila: sobrevive a un corte
        self._escritor = csv.DictWriter(self._csv, fieldnames=campos)
        self._escritor.writeheader()

    def log(self, mensaje: str) -> None:
        try:
            print(f"{iso(ahora())} {mensaje}", flush=True)
        except OSError:   # stdout roto: la prueba sigue, la evidencia va a los archivos
            pass

    def nt(self, servicio: str, *args: str, check: bool = True, timeout: float = 60) -> str:
        salida = nodetool(servicio, *args, check=check, timeout=timeout)
        self.crudo.append(f"##### {iso(ahora())} {servicio}: nodetool {' '.join(args)}\n{salida}")
        return salida

    def escribir_crudo(self) -> None:
        Path(f"{self.base}-crudo.txt").write_text("\n".join(self.crudo) + "\n")

    def reintentar(self, que: str, funcion, *args, intentos: int = 6, pausa: float = 10):
        """Lecturas a Cassandra con reintentos: un ReadTimeout suelto no tira la corrida (ni la evidencia)."""
        for intento in range(1, intentos + 1):
            try:
                return funcion(*args)
            except Exception as e:  # noqa: BLE001
                self.log(f"{que}: intento {intento} de {intentos} falló ({type(e).__name__}: {str(e)[:150]})")
                if intento == intentos:
                    raise
                time.sleep(pausa)

    def checkpoints(self) -> dict[str, tuple[int, int]]:
        """{log: (next_index, inicio)}; inicio es el primer índice que leyó el consumidor."""
        filas = {f.log_id: (f.next_index, f.inicio)
                 for f in self.sesion.execute("SELECT log_id, next_index, inicio FROM ct.checkpoints")}
        return {log: filas[log] for log in LOGS}

    def docker_de(self, servicio: str) -> dict | None:
        return estado_docker(self.ids[servicio])

    def muestra(self, fase: str) -> dict:
        t = ahora()
        fila = {"ts": iso(t), "segundos": round((t - self.t_caida).total_seconds()) if self.t_caida else "",
                "fase": fase}
        try:
            estados = parsear_status(nodetool(EXPUESTO, "status", "ct"))
        except (subprocess.SubprocessError, OSError):
            estados = None
        for s in NODOS:
            fila[f"estado_{s}"] = "error" if estados is None else estados.get(NODOS[s], ("ausente",))[0]
        for s in self.otros:
            fila[f"hints_{s}"] = bytes_hints(s)
        try:
            cps = self.checkpoints()
        except Exception:  # noqa: BLE001 - una muestra fallida no detiene la prueba
            cps = {}
        for log in LOGS:
            fila[f"checkpoint_{log}"] = cps[log][0] if log in cps else None
            try:
                fila[f"cabeza_{log}"] = self.logs_ct[log].tree_size()
            except Exception:  # noqa: BLE001
                fila[f"cabeza_{log}"] = None
        self._escritor.writerow(fila)
        self._csv.flush()
        self.muestras.append(fila)
        self.log(f"{fase}: s={fila['segundos']} nodos={'/'.join(fila[f'estado_{s}'] for s in NODOS)} "
                 + " ".join(f"hints_{s}={fila[f'hints_{s}']}" for s in self.otros))
        return fila

    def esperar(self, fase: str, listo, max_s: float) -> bool:
        """Toma una muestra cada CADA_S hasta que listo(fila) sea verdad o pasen max_s segundos."""
        limite = time.monotonic() + max_s
        while True:
            fila = self.muestra(fase)
            try:
                if listo(fila):
                    return True
            except Abortar:
                raise
            except Exception as e:  # noqa: BLE001 - se reintenta en la siguiente muestra
                self.log(f"{fase}: no se pudo revisar ({type(e).__name__}: {e})")
            resto = limite - time.monotonic()
            if resto <= 0:
                return False
            time.sleep(min(CADA_S, resto))

    def vigilar(self, fila: dict) -> bool:
        """Durante la caída: aborta si otro nodo cae, se reinicia o deja de verse dos muestras seguidas (no se sigue
        con uno solo vivo), o si el nodo matado volvió a correr antes de tiempo (la prueba ya no mediría la caída)."""
        sin_ver = False
        for s in self.otros:
            estado, antes = self.docker_de(s), self.antes.get(s)
            if fila[f"estado_{s}"] == "DN" or (estado is not None and (
                    not estado["corriendo"] or estado["oom"]
                    or (antes is not None and estado["reinicios"] != antes["reinicios"]))):
                raise Abortar(f"{s} también cayó o se reinició (status {fila[f'estado_{s}']}, docker {estado})")
            sin_ver |= estado is None or fila[f"estado_{s}"] in ("error", "ausente")
        self._sin_ver = self._sin_ver + 1 if sin_ver else 0
        if self._sin_ver >= 2:
            raise Abortar("dos muestras seguidas sin ver el estado de los otros nodos")
        if self.matado:
            estado = self.docker_de(self.nodo)
            if estado is not None and estado["corriendo"]:
                raise Abortar(f"{self.nodo} volvió a correr antes de tiempo (¿Docker o un vigilante viejo?)")
        return False

    def precondiciones(self) -> None:
        """3 nodos UN, sin hints pendientes y la ingesta corriendo; si no, se sale sin tocar nada."""
        estados = parsear_status(self.nt(EXPUESTO, "status", "ct"))
        if len(estados) != len(NODOS) or any(e != "UN" for e, _ in estados.values()):
            sys.exit(f"No están los {len(NODOS)} nodos UN ({estados}): no se tocó nada")
        hints = {s: bytes_hints(s) for s in NODOS}
        if any(b != 0 for b in hints.values()):
            sys.exit(f"Hay hints pendientes ({hints}): espera a que se entreguen; no se tocó nada")
        parados = [s for s in (*NODOS, *INGESTA) if not (self.docker_de(s) or {}).get("corriendo")]
        if parados:
            sys.exit(f"No están corriendo: {parados}; no se tocó nada")

    def verificador(self, log: str, buckets: list[int]) -> dict[int, int | None]:
        if not buckets:
            return {}
        filas = self.sesion.execute(
            "SELECT bucket, faltantes FROM ct.conteos_bucket WHERE log_id = %s AND bucket >= %s AND bucket <= %s",
            (log, buckets[0], buckets[-1]))
        hechos = {f.bucket: f.faltantes for f in filas}
        return {b: hechos.get(b) for b in buckets}

    def comparar_replicas(self, log: str, buckets: list[int]) -> dict[int, str]:
        """`repair --preview` de cada partición (log, bucket) de `entradas`, en el rango de tokens (t - 1, t]."""
        resultados = {}
        for b in buckets:
            try:
                fila = self.reintentar(f"token de {log}/{b}", lambda: self.sesion.execute(
                    "SELECT token(log_id, bucket) AS t FROM ct.entradas WHERE log_id = %s AND bucket = %s LIMIT 1",
                    (log, b)).one())
            except Exception:  # noqa: BLE001
                resultados[b] = "error"
                continue
            if fila is None:
                resultados[b] = "sin filas"
                continue
            # Murmur3 nunca le da a una clave el token mínimo (-2**63), así que t - 1 siempre es válido.
            salida = self.nt(EXPUESTO, "repair", "--preview", "--full", "--skip-paxos",
                             "-st", str(fila.t - 1), "-et", str(fila.t), "ct", "entradas", check=False, timeout=300)
            resultados[b] = resultado_preview(salida)
        return resultados

    def contar_en_all(self, log: str, buckets: list[int], inicio_consumidor: int, next_index: int) -> dict:
        consulta = SimpleStatement("SELECT idx FROM ct.entradas WHERE log_id = %s AND bucket = %s "
                                   "AND idx >= %s AND idx < %s", consistency_level=ConsistencyLevel.ALL,
                                   fetch_size=5000)
        esperados = presentes = 0
        huecos: list[int] = []
        try:
            for b in buckets:
                lo, hi = tramo_de_bucket(b, inicio_consumidor, next_index)
                if hi <= lo:
                    continue
                vistos = self.reintentar(f"ALL de {log}/{b}", lambda: {
                    f.idx for f in self.sesion.execute(consulta, (log, b, lo, hi), timeout=120)})
                esperados += hi - lo
                presentes += len(vistos)
                huecos.extend(i for i in range(lo, hi) if i not in vistos)
        except Exception as e:  # noqa: BLE001 - p. ej. Unavailable si el nodo no volvió
            return {"error": f"{type(e).__name__}: {str(e)[:200]}"}
        return {"esperados": esperados, "presentes": presentes, "huecos": huecos[:20], "n_huecos": len(huecos)}


def arrancar(c: Corrida, nodo: str) -> bool:
    """Arranca el nodo y comprueba que quedó corriendo; reintenta y, si Compose falla, usa `docker start`."""
    for intento in range(1, 11):
        # `docker start` primero: no espera a las dependencias de Compose (depends_on)
        for comando in (["docker", "start", c.ids[nodo]], ["docker", "compose", "start", nodo]):
            try:
                subprocess.run(comando, capture_output=True, text=True, timeout=120)
            except (subprocess.SubprocessError, OSError):
                pass
            estado = c.docker_de(nodo)
            if estado is not None and estado["corriendo"]:
                c.log(f"{nodo} arrancado ({' '.join(comando[:3])}, intento {intento})")
                return True
        time.sleep(5)
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--nodo", default="cassandra-2", choices=[n for n in NODOS if n != EXPUESTO],
                        help=f"el nodo que se mata ({EXPUESTO} no: el script se conecta por él)")
    parser.add_argument("--minutos", type=float, default=10, help="cuánto tiempo queda caído")
    parser.add_argument("--ensayo", action="store_true", help="todo menos matar el nodo")
    parser.add_argument("--espera-max", type=float, default=20,
                        help="minutos máximos de cada espera: que el nodo vuelva, que se vacíen los hints y que se "
                             "cierren los buckets")
    args = parser.parse_args(argv)
    os.chdir(RAIZ)   # docker compose toma COMPOSE_FILE del .env de la raíz
    candado = open(CANDADO, "w")   # vive hasta que termine el proceso
    try:
        fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(f"Ya hay otra corrida ({CANDADO}): no se tocó nada")

    def cortar(senal, _frame):
        sys.exit(f"señal {senal}")   # SystemExit: así corre el finally que arranca el nodo

    for senal in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(senal, cortar)

    from ingesta.conexion import conectar
    from ingesta.logs import cargar_logs

    inicio = ahora()
    nombre = f"{inicio:%Y-%m-%d-%H%MZ}-caida-nodo" + ("-ensayo" if args.ensayo else "")
    base = RAIZ / "pruebas" / "resultados" / nombre
    ids = contenedores()
    sesion = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
    c = Corrida(args.nodo, base, sesion, cargar_logs(), ids)
    try:
        return correr(c, args, inicio, nombre, base, ids, candado)
    finally:
        c.escribir_crudo()   # aunque la corrida se caiga a la mitad
        sesion.cluster.shutdown()


def vigilante_externo(cid: str, espera_s: int, candado) -> subprocess.Popen:
    """Proceso aparte que arranca el nodo si el script muere sin pasar por el finally (kill -9): duerme, y luego
    insiste hasta que el contenedor corra. Hereda el candado: mientras viva, no empieza otra corrida."""
    guion = (f"sleep {espera_s}; for i in $(seq 1 40); do "
             f"[ \"$(docker inspect -f '{{{{.State.Running}}}}' {cid} 2>/dev/null)\" = true ] && exit 0; "
             f"timeout 120 docker start {cid} >/dev/null 2>&1; sleep 15; done")
    return subprocess.Popen(["sh", "-c", guion], start_new_session=True, pass_fds=(candado.fileno(),),
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def correr(c: Corrida, args, inicio: datetime, nombre: str, base: Path, ids: dict[str, str], candado) -> int:
    c.precondiciones()
    antes = {s: estado_docker(i) for s, i in ids.items()}
    c.antes = antes
    cp_inicio = c.checkpoints()
    c.log(f"inicio {nombre}; checkpoints {cp_inicio}")

    c.esperar("base", lambda f: False, 60)
    c.precondiciones()   # otra vez, justo antes del SIGKILL
    cp_caida = c.checkpoints()
    c.log(f"checkpoints al caer {cp_caida}")
    c.t_caida = ahora()
    vigilante = None
    plan_completo = False
    try:
        if not args.ensayo:
            # Si el script muere sin pasar por el finally (kill -9), esto arranca el nodo 5 min después de lo previsto.
            vigilante = vigilante_externo(ids[args.nodo], int(args.minutos * 60) + 300, candado)
            c.log(f"SIGKILL a {args.nodo} (vigilante pid {vigilante.pid})")
            c.matado = True   # antes del kill: si falla a medias, el finally igual lo arranca
            docker("compose", "kill", "-s", "SIGKILL", args.nodo)
            time.sleep(15)
            estado = c.docker_de(args.nodo)
            if estado is None or estado["corriendo"]:
                raise Abortar(f"{args.nodo} sigue corriendo 15 s después del SIGKILL (¿Docker lo reinició?)")
        c.esperar("ensayo" if args.ensayo else "caído", c.vigilar, args.minutos * 60)
        c.nt(EXPUESTO, "status", "ct", check=False)   # evidencia cruda: el nodo en DN
        cp_vuelta = c.reintentar("checkpoints al volver", c.checkpoints)
        t_vuelta = ahora()
        plan_completo = True
    finally:
        if c.matado:   # pase lo que pase, el nodo se arranca otra vez, sin dejarse interrumpir
            senales = {s: signal.signal(s, signal.SIG_IGN) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
            arrancado = arrancar(c, args.nodo)
            if arrancado and not plan_completo:
                # Salida anormal: un kill que quedó en vuelo (p. ej. tras un timeout) puede llegar tarde. Se vigila
                # 90 s más, y el vigilante externo sigue vivo por si acaso.
                fin = time.monotonic() + 90
                while arrancado and time.monotonic() < fin:
                    time.sleep(10)
                    estado = c.docker_de(args.nodo)
                    if estado is not None and not estado["corriendo"]:
                        arrancado = arrancar(c, args.nodo)
            if plan_completo and arrancado and vigilante is not None:
                try:
                    os.killpg(vigilante.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            for s, manejador in senales.items():
                signal.signal(s, manejador)
            if not arrancado:
                aviso = (f"NODO CAÍDO: {args.nodo} no arrancó después de 10 intentos; el vigilante externo sigue "
                         f"intentando. A mano: docker compose start {args.nodo}\n")
                Path(f"{base}-NODO-CAIDO.txt").write_text(aviso)
                sys.stderr.write(aviso)
                raise SystemExit(2)   # sin seguir con las esperas

    def sano(fila):
        estado = c.docker_de(args.nodo)
        return fila[f"estado_{args.nodo}"] == "UN" and estado is not None and estado["salud"] in ("healthy", "-")

    tiempos = {"caida": c.t_caida, "vuelta": t_vuelta}
    if c.esperar("volviendo", sano, args.espera_max * 60):
        tiempos["sano"] = ahora()
    c.nt(EXPUESTO, "status", "ct", check=False)
    if "sano" not in tiempos:
        aviso = (f"NODO SIN VOLVER: {args.nodo} no quedó sano (healthcheck y UN) en {args.espera_max:g} min; "
                 f"docker: {c.docker_de(args.nodo)}. Revisa `docker compose logs {args.nodo}`.\n")
        Path(f"{base}-NODO-CAIDO.txt").write_text(aviso)
        c.log(aviso.strip())
        return 2
    racha: list[dict] = []

    def hints_vacios(fila):   # dos muestras seguidas en 0: los hints en memoria se escriben a disco cada 10 s
        if all(fila[f"hints_{s}"] == 0 for s in c.otros):
            racha.append(fila)
        else:
            racha.clear()
        return len(racha) >= 2

    if c.esperar("hints", hints_vacios, args.espera_max * 60):
        tiempos["hints_vacios"] = datetime.fromisoformat(racha[0]["ts"])
    cp_hints = c.reintentar("checkpoints con los hints entregados", c.checkpoints)
    rango = {log: (cp_inicio[log][0], cp_hints[log][0]) for log in LOGS}
    buckets = {log: buckets_de(*rango[log]) for log in LOGS}
    c.log(f"checkpoints con los hints entregados {cp_hints}; buckets a revisar: {buckets}")

    def cerrados(_f):
        cps = c.checkpoints()
        return all(not buckets[log] or (cps[log][0] >= (buckets[log][-1] + 1) * BUCKET
                                         and None not in c.verificador(log, buckets[log]).values()) for log in LOGS)

    if c.esperar("buckets", cerrados, args.espera_max * 60):
        tiempos["buckets_cerrados"] = ahora()

    for s in NODOS:   # el preview compara SSTables: lo que esté en memoria se baja a disco antes
        c.nt(s, "flush", "ct", "entradas", check=False, timeout=300)
    preview = {log: c.comparar_replicas(log, buckets[log]) for log in LOGS}   # antes que ALL, que repara
    verificador = {log: c.reintentar(f"verificador de {log}", c.verificador, log, buckets[log]) for log in LOGS}
    cp_final = c.reintentar("checkpoints antes de contar en ALL", c.checkpoints)
    en_all = {log: c.contar_en_all(log, buckets[log], cp_final[log][1], cp_final[log][0]) for log in LOGS}
    c.log(f"preview {preview}; verificador {verificador}; "
          f"ALL { {log: {k: v for k, v in a.items() if k != 'huecos'} for log, a in en_all.items()} }")

    desde = iso(inicio)
    eventos = {}
    for s in INGESTA:
        try:
            eventos[s] = leer_eventos(docker("compose", "logs", "--no-log-prefix", "--since", desde, s, timeout=120))
        except subprocess.SubprocessError as e:
            c.log(f"no se pudieron leer los logs de {s}: {e}")
            eventos[s] = []
    gossip = {}
    for s in c.otros:
        try:
            texto = docker("compose", "logs", "--no-log-prefix", "--since", desde, s, timeout=120)
        except subprocess.SubprocessError as e:
            c.log(f"no se pudieron leer los logs de {s}: {e}")
            texto = ""
        g = gossip_y_hints(texto, NODOS[args.nodo], c.t_caida)
        c.crudo.append(f"##### {s}: líneas de gossip y hints sobre {NODOS[args.nodo]}\n" + "\n".join(g["lineas"]))
        gossip[s] = g
    despues = {s: estado_docker(i) for s, i in ids.items()}

    de_la_caida = [f for f in c.muestras if f["fase"] in ("caído", "ensayo")]
    resumen = resumir_eventos(eventos, c.t_caida, t_vuelta)
    d = {
        "nombre": nombre, "ensayo": args.ensayo, "nodo": args.nodo,
        "caida": iso(c.t_caida), "vuelta": iso(t_vuelta),
        "tiempos_s": {clave: round((tiempos[clave] - c.t_caida).total_seconds()) if clave in tiempos else None
                      for clave in ("vuelta", "sano", "hints_vacios", "buckets_cerrados")},
        "silencio": {log: mayor_silencio(resumen["bloques"].get(f"consumidor-{log}", {}).get("marcas", []),
                                         c.t_caida, t_vuelta) for log in LOGS},
        "lag": {log: (lag(de_la_caida[0], log), lag(de_la_caida[-1], log)) if de_la_caida else (None, None)
                for log in LOGS},
        "rango": rango, "buckets": buckets, "verificador": verificador, "all": en_all, "preview": preview,
        "hints": {"pico": {s: max((f[f"hints_{s}"] or 0 for f in c.muestras if f["fase"] in FASES_CON_HINTS),
                                  default=0) for s in c.otros},
                  "final": {s: c.muestras[-1][f"hints_{s}"] for s in c.otros},
                  "entregas": sum(g["entregas"] for g in gossip.values()),
                  "parciales": sum(g["parciales"] for g in gossip.values())},
        "docker": {s: {"antes": antes[s], "despues": despues.get(s)} for s in ids},
        "gossip": gossip, "eventos": resumen, "muestras": c.muestras,
    }
    filas = criterios(d)
    Path(f"{base}.md").write_text(reporte(d, filas))
    aprobada = all(pasa for _, pasa, _ in filas)
    c.log(f"listo: {base}.md; veredicto: {'aprobada' if aprobada else 'no aprobada'}")
    return 0 if aprobada else 1


if __name__ == "__main__":
    sys.exit(main())
