"""Propuesta de datos/estaticos/dependencias_gobmx.csv: dominio registrado de gob.mx → dependencia (Tarea 5, D31).

    uv run --env-file .env python -m procesamiento.semilla_dependencias \\
        --limpios datos/privado/limpios --salida datos/estaticos/dependencias_gobmx.csv

Cruza tres fuentes: los `dominio_registrado` de `gob_mx` (leídos como `analista`) con su número de certificados;
`clave_institucion`, `siglas` e `institucion` de `contratos_ti.csv` (nada más: ni RFC ni proveedor); y los nombres
del directorio de gob.mx (la descarga `directorio_gobmx`, verificada contra el manifiesto antes de leerla).
Los estatales se emparejan con `estados.yaml`. Todo sale `estado_revision = propuesta`: André revisa (D31).
Imprime solo conteos. Nunca resuelve ni visita un dominio.
"""

import argparse
import csv
import os
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import astuple, dataclass
from pathlib import Path

from deteccion.catalogo import Estado, cargar_catalogo
from deteccion.extraer_oficiales import enlaces_con_nombre
from ingesta.dominios import dominio_registrado
from procesamiento.descargas import MANIFIESTO, ArchivoCambiado, ultima, verificar
from procesamiento.estaticos import COLUMNAS_DEPENDENCIAS, sin_acentos
from procesamiento.limpieza import PRIVADO, Contrato, cargar_limpios
from procesamiento.senales import CertGobMx, leer_gob_mx

DIRECTORIO = "directorio_gobmx"


@dataclass(frozen=True)
class FilaSemilla:
    """Una fila del CSV, en el orden de COLUMNAS_DEPENDENCIAS."""
    dominio: str
    clave: str
    siglas: str
    nombre: str
    orden: str
    cve_ent: str
    certificados: int
    fuente: str  # de dónde salió la propuesta: siglas, directorio, siglas+directorio, estados.yaml, token o vacío
    estado_revision: str


@dataclass(frozen=True)
class Institucion:
    """Lo único que la semilla toma de un contrato."""
    clave: str
    siglas: str
    nombre: str
    contratos: int


def certificados_por_dominio(certs: Iterable[CertGobMx]) -> Counter:
    """Dominio registrado → certificados distintos. El ápice `gob.mx` no es un dominio registrado y no cuenta."""
    vistos: dict[str, set[bytes]] = defaultdict(set)
    for c in certs:
        if dominio_registrado(c.dominio_registrado) == c.dominio_registrado:
            vistos[c.dominio_registrado].add(c.tbs_sha256)
    return Counter({d: len(t) for d, t in vistos.items()})


def instituciones(contratos: Iterable[Contrato]) -> dict[str, Institucion]:
    """clave_institucion → siglas y nombre más frecuentes, y cuántos contratos. Nunca lee rfc ni proveedor."""
    siglas: dict[str, Counter] = defaultdict(Counter)
    nombres: dict[str, Counter] = defaultdict(Counter)
    for c in contratos:
        siglas[c.clave_institucion][c.siglas] += 1
        nombres[c.clave_institucion][c.institucion] += 1
    return {k: Institucion(k, siglas[k].most_common(1)[0][0], nombres[k].most_common(1)[0][0], siglas[k].total())
            for k in siglas}


def nombres_del_directorio(js: str) -> dict[str, str]:
    """Dominio registrado bajo gob.mx → nombre, solo si el directorio da un único nombre para ese dominio
    (las dependencias que viven en www.gob.mx/<ruta> comparten dominio y no dan nombre)."""
    por_dominio: dict[str, set[str]] = defaultdict(set)
    for nombre, dominio in enlaces_con_nombre(js):
        if dominio.endswith(".gob.mx"):
            por_dominio[dominio].add(nombre)
    return {d: next(iter(n)) for d, n in por_dominio.items() if len(n) == 1}


def _compacto(texto: str) -> str:
    """Solo letras y números, sin acentos: «S.E.P.» → «sep», «zq-1» → «zq1»."""
    return re.sub(r"[^a-z0-9]", "", sin_acentos(texto))


def _nombre_normal(texto: str) -> str:
    """Sin acentos ni puntuación y con espacios simples, para comparar nombres de institución."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sin_acentos(texto)).split())


def _indice(insts: Iterable[Institucion], llave) -> dict[str, set[str]]:
    salida: dict[str, set[str]] = defaultdict(set)
    for i in insts:
        if k := llave(i):
            salida[k].add(i.clave)
    return salida


TOKEN = "token"  # fuente de una propuesta estatal que solo adivina `<token>.gob.mx`
OFICIAL = "estados.yaml"  # fuente de una propuesta estatal que es un portal oficial de estados.yaml


def _estados_por_dominio(estados: Iterable[Estado]) -> dict[str, tuple[Estado, str]]:
    """Dominio → (estado, fuente): los portales oficiales de cada estado («estados.yaml») y `<token>.gob.mx` de cada
    token («token», una adivinanza que André confirma); el oficial gana."""
    salida: dict[str, tuple[Estado, str]] = {}
    estados = list(estados)
    for e in estados:
        for t in e.tokens:
            salida.setdefault(f"{t}.gob.mx", (e, TOKEN))
    for e in estados:
        for o in e.oficiales:
            salida[o] = (e, OFICIAL)
    return salida


def _candidatas(dominio: str, nombre_dir: str, por_siglas, por_nombre) -> dict[str, list[str]]:
    """clave → fuentes que la proponen. Una fuente ambigua (más de una clave) no propone nada."""
    salida: dict[str, list[str]] = defaultdict(list)
    for fuente, claves in (("siglas", por_siglas.get(_compacto(dominio.split(".")[0]), set())),
                           ("directorio", por_nombre.get(_nombre_normal(nombre_dir), set()) if nombre_dir else set())):
        if len(claves) == 1:
            salida[next(iter(claves))].append(fuente)
    return salida


def proponer(certificados: Mapping[str, int], instituciones_: Mapping[str, Institucion], nombres: Mapping[str, str],
             estados: Iterable[Estado]) -> list[FilaSemilla]:
    """Una fila por dominio, de más a menos certificados. Primero estatal (portal oficial de estados.yaml o
    `<token>.gob.mx`, con su fuente); luego APF si las siglas y el nombre del directorio apuntan a una sola clave
    (dos dominios pueden caer en la misma: cada uno la lleva, porque una institución puede tener varios dominios);
    si no, `otro` con clave OTR-<dominio>. Todo sale `propuesta`."""
    por_estado = _estados_por_dominio(estados)
    por_siglas = _indice(instituciones_.values(), lambda i: _compacto(i.siglas))
    por_nombre = _indice(instituciones_.values(), lambda i: _nombre_normal(i.nombre))
    filas = []
    for d in sorted(certificados, key=lambda x: (-certificados[x], x)):
        n = certificados[d]
        if estado := por_estado.get(d):
            e, fuente = estado
            etiqueta = d.split(".")[0].upper()
            filas.append(FilaSemilla(d, f"EST-{e.clave}-{etiqueta}", etiqueta, e.nombre, "estatal", e.clave, n,
                                     fuente, "propuesta"))
            continue
        nombre_dir = nombres.get(d, "")
        candidatas = _candidatas(d, nombre_dir, por_siglas, por_nombre)
        if len(candidatas) == 1:
            clave = next(iter(candidatas))
            i = instituciones_[clave]
            filas.append(FilaSemilla(d, clave, i.siglas, i.nombre, "APF", "", n, "+".join(candidatas[clave]),
                                     "propuesta"))
        else:
            filas.append(FilaSemilla(d, f"OTR-{d}", "", nombre_dir, "otro", "", n,
                                     "directorio" if nombre_dir else "", "propuesta"))
    return filas


def escribir(ruta: Path, filas: Iterable[FilaSemilla]) -> None:
    parcial = ruta.with_name(ruta.name + ".part")
    with parcial.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNAS_DEPENDENCIAS)
        w.writerows(astuple(x) for x in filas)
    parcial.replace(ruta)


def main(argv: list[str] | None = None, *, sesion=None, descargas: Path = PRIVADO / "descargas",
         manifiesto: Path = MANIFIESTO) -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--limpios", type=Path, required=True, help="carpeta con contratos_ti.csv (datos/privado/limpios)")
    args.add_argument("--salida", type=Path, required=True, help="datos/estaticos/dependencias_gobmx.csv")
    opciones = args.parse_args(argv)
    try:
        ruta = descargas / DIRECTORIO / ultima(DIRECTORIO, manifiesto).archivo
        verificar(ruta, DIRECTORIO, manifiesto)
        js = ruta.read_text(encoding="utf-8")
        contratos, _ = cargar_limpios(opciones.limpios)
    except (ArchivoCambiado, KeyError, ValueError, OSError) as e:
        print(f"falla: {type(e).__name__}: {e}"[:300], file=sys.stderr)
        return 1
    if sesion is None:
        from ingesta.conexion import conectar

        sesion = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
    filas = proponer(certificados_por_dominio(leer_gob_mx(sesion)), instituciones(contratos),
                     nombres_del_directorio(js), cargar_catalogo().estados)
    escribir(opciones.salida, filas)
    por_orden = Counter(f.orden for f in filas)
    por_clave_apf = Counter(f.clave for f in filas if f.orden == "APF")
    print(f"dominios registrados: {len(filas)}")
    print(f"con propuesta APF: {por_orden['APF']}")
    print(f"claves APF propuestas en más de un dominio: {sum(n > 1 for n in por_clave_apf.values())}")
    print(f"con propuesta estatal: {por_orden['estatal']}")
    print(f"estatales solo por token (adivinanza): {sum(f.fuente == TOKEN for f in filas)}")
    print(f"sin propuesta: {len(filas) - por_orden['APF'] - por_orden['estatal']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
