"""Aristas entre dominios con señal y sus componentes conexos (Plan 3, Tarea 3; spec §5.4).

    uv run --env-file .env python -m procesamiento.campanas --resumen \\
        --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-limpieza-stream.md

Dos dominios se unen si aparecen en el mismo certificado (por SAN) o si sus certificados usan la misma llave
(`spki_sha256`). Las aristas van en estrella, no en clique: un certificado con n claves da n - 1 aristas.
Un certificado de plataforma (algún SAN con plataforma según `partes`), de CDN (algún SAN bajo un sufijo de
`exclusiones_wcc.txt`) o multiinquilino (más de `MAX_DOMINIOS_POR_CERT` claves distintas) no une nada, ni por
SAN ni por llave: sin esto se forma un componente gigante de dominios sin relación (Nowak et al., 2026).

El CLI se conecta como `analista` (solo SELECT) y escribe un reporte con solo conteos: ningún dominio.
"""

import argparse
import os
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from deteccion.catalogo import ESTATICOS, Catalogo, cargar_catalogo
from deteccion.tokens import partes
from deteccion.validacion import clave_del_dominio
from ingesta.dominios import normalizar_san
from procesamiento.senales import SenalCompleta, cobertura, leer_senales_completas, limpiar, separar

EXCLUSIONES = ESTATICOS / "exclusiones_wcc.txt"
MAX_DOMINIOS_POR_CERT = 10  # propuesta (D37): más claves distintas que esto = CDN, WAF o panel
UMBRAL_REVISION = 200  # el de la Tarea 7 (D32): solo se anota en el reporte


@dataclass(frozen=True)
class Arista:
    a: str
    b: str
    motivo: Literal["cert", "llave"]


def cargar_exclusiones(ruta: Path = EXCLUSIONES) -> frozenset[str]:
    """Un sufijo por línea; lo que sigue a `#` es comentario (la fuente). Lo lee solo este módulo."""
    salida = set()
    for n, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), 1):
        valor = linea.split("#", 1)[0].strip()
        if not valor:
            continue
        sufijo = normalizar_san(valor)
        if sufijo is None:
            raise ValueError(f"{ruta.name}, línea {n}: no es un sufijo válido")
        salida.add(sufijo)
    return frozenset(salida)


def _claves(sans: Iterable[str], plataformas: frozenset[str]) -> list[str]:
    """Las claves distintas de los SAN, en orden: la misma que el detector escribe en `senales.dominio`."""
    return list(dict.fromkeys(c for s in sans if (c := clave_del_dominio(s, plataformas)) is not None))


def motivo_de_exclusion(sans: Iterable[str], plataformas: frozenset[str], exclusiones: frozenset[str],
                        max_por_cert: int | None = MAX_DOMINIOS_POR_CERT) -> str | None:
    """`plataforma`, `exclusion` o `multiinquilino` si el certificado no debe unir dominios; None si sí une."""
    fqdns = [f for s in sans if (f := normalizar_san(s)) is not None]
    for fqdn in fqdns:
        p = partes(fqdn, plataformas)
        if p is not None and p.plataforma is not None:
            return "plataforma"
    for fqdn in fqdns:
        etiquetas = fqdn.split(".")
        if any(".".join(etiquetas[i:]) in exclusiones for i in range(len(etiquetas))):
            return "exclusion"
    if max_por_cert is not None and len(_claves(fqdns, plataformas)) > max_por_cert:
        return "multiinquilino"
    return None


def aristas(senales: Iterable[SenalCompleta], plataformas: frozenset[str], exclusiones: frozenset[str],
            max_por_cert: int | None = MAX_DOMINIOS_POR_CERT) -> tuple[list[Arista], Counter[str]]:
    """Aristas sin repetir y certificados excluidos por motivo. Las menciones no entran.

    Se deduplica por `tbs_sha256` antes de armar aristas (el mismo certificado en dos marcas o con dos dominios
    da la misma estrella). Por certificado: del dominio de la señal a cada otra clave. Por llave: del primer
    dominio (en orden alfabético) a cada otro dominio con esa llave.
    """
    salida: dict[Arista, None] = {}
    excluidos: Counter[str] = Counter()
    vistos: set[bytes] = set()
    por_llave: dict[bytes, set[str]] = defaultdict(set)
    for s in senales:
        if s.nivel == "mencion" or s.tbs_sha256 in vistos:
            continue
        if s.tbs_sha256 is not None:
            vistos.add(s.tbs_sha256)
        motivo = motivo_de_exclusion(s.sans, plataformas, exclusiones, max_por_cert)
        if motivo is not None:
            excluidos[motivo] += 1
            continue
        centro = clave_del_dominio(s.dominio, plataformas) or s.dominio
        for clave in _claves(s.sans, plataformas):
            if clave != centro:
                salida[Arista(centro, clave, "cert")] = None
        if s.spki_sha256 is not None:
            por_llave[s.spki_sha256].add(centro)
    for dominios in por_llave.values():
        primero, *resto = sorted(dominios)
        for d in resto:
            salida[Arista(primero, d, "llave")] = None
    return list(salida), excluidos


def componentes(nodos: Iterable[str], aristas: Iterable[Arista]) -> list[frozenset[str]]:
    """Componentes conexos (union-find), del más grande al más chico y, si empatan, por el menor nombre."""
    padre: dict[str, str] = {}

    def raiz(x: str) -> str:
        padre.setdefault(x, x)
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    for n in nodos:
        raiz(n)
    for e in aristas:
        ra, rb = raiz(e.a), raiz(e.b)
        if ra != rb:
            padre[ra] = rb
    grupos: dict[str, set[str]] = defaultdict(set)
    for n in list(padre):
        grupos[raiz(n)].add(n)
    return sorted((frozenset(g) for g in grupos.values()), key=lambda g: (-len(g), min(g)))


# --- CLI ------------------------------------------------------------------------------------------------------

def _tabla(filas: list[tuple[str, object]]) -> list[str]:
    return ["| medida | valor |", "|---|---|"] + [f"| {k} | {v} |" for k, v in filas] + [""]


def main(argv: list[str] | None = None, *, sesion=None, cat: Catalogo | None = None) -> int:
    args = argparse.ArgumentParser(description="Limpieza del stream de senales, cobertura y componentes "
                                               "(solo conteos).")
    args.add_argument("--resumen", action="store_true", help="lee senales y conteos_bucket y resume")
    args.add_argument("--reporte", type=Path, required=True,
                      help="Markdown con solo conteos (pruebas/resultados/AAAA-MM-DD-HHMMZ-limpieza-stream.md)")
    opciones = args.parse_args(argv)
    if not opciones.resumen:
        args.error("falta la acción: --resumen")
    cat = cat or cargar_catalogo()
    if sesion is None:
        from ingesta.conexion import conectar

        sesion = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
    ahora = datetime.now(timezone.utc)

    filas = leer_senales_completas(sesion, [m.id for m in cat.marcas])
    limpias, l = limpiar(filas)
    exclusiones = cargar_exclusiones()
    a, excl = aristas(limpias, cat.plataformas, exclusiones)
    l.certs_plataforma, l.certs_multiinquilino = excl["plataforma"] + excl["exclusion"], excl["multiinquilino"]
    senales, menciones = separar(filas)
    con_senal = {clave_del_dominio(s.dominio, cat.plataformas) or s.dominio for s in senales}
    comps = componentes(con_senal, a)
    tamanos = sorted((len(c & con_senal) for c in comps), reverse=True)
    logs = sorted(f.log_id for f in sesion.execute("SELECT log_id FROM ct.checkpoints"))
    cob = cobertura(sesion, logs, datetime.min.replace(tzinfo=timezone.utc), ahora)

    lineas = [f"# Limpieza del stream de señales y componentes ({ahora:%Y-%m-%d %H:%MZ})", "",
              "Plan 3, Tarea 3. Solo conteos: ningún dominio ni certificado. Generado con "
              "`python -m procesamiento.campanas --resumen`.", "", "## Filas de `senales`", ""]
    lineas += _tabla([("filas leídas", l.filas)]
                     + [(f"filas con nivel «{k}»", v) for k, v in sorted(l.por_nivel.items())]
                     + [(f"filas con `detector_version` {k}", v) for k, v in sorted(l.por_version.items())]
                     + [("duplicados colapsados por certificado", l.duplicados_tbs),
                        ("certificados después de colapsar", len(limpias)),
                        ("SAN descartados", l.san_descartados), ("filas con fechas inválidas", l.fechas_invalidas)])
    lineas += ["## Certificados excluidos de las aristas", "",
               f"Sufijos en `exclusiones_wcc.txt`: {len(exclusiones)}. Máximo de claves por certificado: "
               f"{MAX_DOMINIOS_POR_CERT} (propuesta D37).", ""]
    lineas += _tabla([(f"motivo {m}", excl[m]) for m in ("plataforma", "exclusion", "multiinquilino")])
    lineas += ["## Cobertura (`conteos_bucket`, todos los buckets completos)", ""]
    lineas += _tabla([("logs", len(logs)), ("buckets", cob.buckets), ("esperados", cob.esperados),
                      ("faltantes", cob.faltantes), ("parse_errors", cob.parse_errors)])
    lineas += ["## Componentes", "", "Tamaño = dominios con señal; los SAN sin señal unen pero no cuentan.", ""]
    lineas += _tabla([("dominios con señal", len(con_senal)), ("componentes", len(comps)),
                      ("aristas por certificado", sum(x.motivo == "cert" for x in a)),
                      ("aristas por llave", sum(x.motivo == "llave" for x in a)),
                      ("5 tamaños mayores", ", ".join(map(str, tamanos[:5])) or "—"),
                      (f"componentes con más de {UMBRAL_REVISION} (D32)", sum(t > UMBRAL_REVISION for t in tamanos))])
    opciones.reporte.parent.mkdir(parents=True, exist_ok=True)
    opciones.reporte.write_text("\n".join(lineas))

    print(f"{l.filas} filas ({len(senales)} señales, {len(menciones)} menciones), {len(limpias)} certificados, "
          f"{len(comps)} componentes; faltantes: {cob.faltantes} → {opciones.reporte}")
    if cob.faltantes:
        print(f"ALTO: {cob.faltantes} entradas faltantes en conteos_bucket; revisar antes de seguir", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
