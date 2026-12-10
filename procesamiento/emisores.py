"""Mapa de emisores: CN del emisor → organización → nombre público de la CA (Plan 3, Tarea 6).

    ~/.local/bin/uv run --env-file .env python -m procesamiento.emisores [--salida datos/estaticos/emisores.csv]

Arma `datos/estaticos/emisores.csv` (`issuer_cn,organizacion,nombre_publico`) con los pares (`issuer_cn`,
`issuer_dn`) de `gob_mx` y de los 2 buckets completos más recientes de cada log en `entradas` (las señales solo
guardan el CN). `nombre_publico` es la propuesta de Claude y la revisa André: sin forma de dominio, sin puntos ni
sufijos societarios («GoDaddy», no «GoDaddy.com, Inc.»), para que pase `analisis.contrato.validar` sin agregar
excepciones al patrón de dominios. Es el nombre del nodo `:CA` en Neo4j y el vocabulario cerrado de `ca`.

Solo lee, como `analista`. Por pantalla salen conteos y la ruta; los nombres de CA son públicos, pero no hace falta.
"""

import argparse
import csv
import os
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path

from cassandra.query import SimpleStatement
from cryptography import x509
from cryptography.x509.oid import NameOID

from analisis.contrato import DOMINIO, Prohibidos, acusaciones, fugas_en
from deteccion.catalogo import Catalogo, cargar_catalogo
from ingesta.verificador import organizacion
from procesamiento.estaticos import ESTATICOS

EMISORES = ESTATICOS / "emisores.csv"
COLUMNAS = ("issuer_cn", "organizacion", "nombre_publico")
DESCONOCIDO = "desconocido"  # lo que devuelve ingesta.verificador.organizacion sin O=
BUCKETS_POR_LOG = 2
# Sin puntos ni comas y en minúsculas: «S.p.A.» → «spa», «Inc.» → «inc».
SUFIJOS_SOCIETARIOS = frozenset({
    "inc", "llc", "ltd", "limited", "corp", "corporation", "co", "gmbh", "ag", "sa", "spa", "sas", "srl", "bv", "nv",
    "nv-sa", "sa-nv", "plc", "as", "ab", "oy", "kk", "pte", "pty", "sl", "cv", "sapi", "sab", "de",
})
_VACIO = Prohibidos(frozenset(), frozenset(), frozenset())


def cn_y_o(issuer_dn: str | None) -> tuple[str | None, str]:
    """(CN, O) del DN del emisor. Sin CN, None; sin O (o con un DN ilegible), «desconocido»."""
    if not issuer_dn:
        return None, DESCONOCIDO
    try:
        cns = x509.Name.from_rfc4514_string(issuer_dn).get_attributes_for_oid(NameOID.COMMON_NAME)
    except ValueError:
        return None, DESCONOCIDO
    return (str(cns[0].value) if cns else None), organizacion(issuer_dn)


def _token(t: str) -> str:
    return t.replace(".", "").replace(",", "").casefold()


def _limpiar(texto: str) -> str:
    tokens = []
    for t in texto.split():
        nucleo = t.rstrip(",.")
        if "." in nucleo and DOMINIO.fullmatch(nucleo):
            t = nucleo.split(".")[0] + t[len(nucleo):]  # «GoDaddy.com,» → «GoDaddy,»
        tokens.append(t)
    while tokens and _token(tokens[-1]) in SUFIJOS_SOCIETARIOS:
        tokens.pop()
    return " ".join(" ".join(tokens).replace(".", "").split()).strip(" ,")


def nombre_publico(organizacion: str, cn: str | None = None) -> str:
    """Propuesta: la organización sin forma de dominio ni sufijo societario; sin organización, el CN."""
    nombre = _limpiar(organizacion) if organizacion != DESCONOCIDO else ""
    return nombre or (_limpiar(cn) if cn else "") or DESCONOCIDO


def problemas(nombre: str) -> list[str]:
    """Por qué un nombre público no pasaría la compuerta (vacío = sirve). Las mismas reglas que `validar`."""
    salida = []
    if not nombre.strip():
        return ["vacío"]
    if "." in nombre:
        salida.append("punto")
    if _token(nombre.split()[-1]) in SUFIJOS_SOCIETARIOS:
        salida.append("sufijo societario")
    salida += fugas_en(nombre, _VACIO, dominios_por_patron=True) + acusaciones(nombre)
    return salida


def armar_mapa(pares: Iterable[tuple[str | None, str | None]]) -> dict[str, tuple[str, str]]:
    """CN → (organización, nombre público). La clave es la columna `issuer_cn` (la que guardan las señales) y, si
    falta, el CN del DN. Si un CN llega con varias organizaciones, gana la más común (sin contar «desconocido»)."""
    orgs: dict[str, Counter] = defaultdict(Counter)
    for issuer_cn, issuer_dn in pares:
        cn, o = cn_y_o(issuer_dn)
        clave = issuer_cn or cn
        if clave:
            orgs[clave][o] += 1
    salida = {}
    for clave, conteo in orgs.items():
        reales = {o: n for o, n in conteo.items() if o != DESCONOCIDO} or dict(conteo)
        o = min(reales, key=lambda x: (-reales[x], x))
        salida[clave] = (o, nombre_publico(o, clave))
    return salida


def cargar_emisores(ruta: Path = EMISORES) -> dict[str, str]:
    """`issuer_cn` → `nombre_publico` (el nombre del nodo `:CA`)."""
    with ruta.open(newline="", encoding="utf-8") as f:
        lector = csv.DictReader(f)
        if tuple(lector.fieldnames or ()) != COLUMNAS:
            raise ValueError(f"{ruta.name}: las columnas deben ser {','.join(COLUMNAS)}")
        return {fila["issuer_cn"]: fila["nombre_publico"] for fila in lector}


def escribir_emisores(ruta: Path, mapa: dict[str, tuple[str, str]]) -> None:
    parcial = ruta.with_name(ruta.name + ".part")
    with parcial.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLUMNAS)
        w.writerows((cn, o, n) for cn, (o, n) in sorted(mapa.items()))
    parcial.replace(ruta)


# --- CLI ------------------------------------------------------------------------------------------------------

def _pares(sesion) -> list[tuple[str | None, str | None]]:
    pares = [(f.issuer_cn, f.issuer_dn) for f in
             sesion.execute(SimpleStatement("SELECT issuer_cn, issuer_dn FROM ct.gob_mx", fetch_size=1000))]
    for log in sorted(f.log_id for f in sesion.execute("SELECT log_id FROM ct.checkpoints")):
        completos = sorted(f.bucket for f in
                           sesion.execute("SELECT bucket FROM ct.conteos_bucket WHERE log_id = %s", (log,)))
        for bucket in completos[-BUCKETS_POR_LOG:]:
            filas = sesion.execute(SimpleStatement("SELECT issuer_cn, issuer_dn FROM ct.entradas "
                                                   "WHERE log_id = %s AND bucket = %s", fetch_size=5000),
                                   (log, bucket))
            pares += [(f.issuer_cn, f.issuer_dn) for f in filas]
    return pares


def main(argv: list[str] | None = None, *, sesion=None, cat: Catalogo | None = None) -> int:
    args = argparse.ArgumentParser(description="Mapa de emisores (CN → organización → nombre público).")
    args.add_argument("--salida", type=Path, default=EMISORES, help="por omisión datos/estaticos/emisores.csv")
    opciones = args.parse_args(argv)
    cat = cat or cargar_catalogo()
    if sesion is None:
        from ingesta.conexion import conectar

        sesion = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
    mapa = armar_mapa(_pares(sesion))
    malos = sum(bool(problemas(n)) for _, n in mapa.values())
    if malos:
        print(f"ALTO: {malos} nombres públicos no pasarían la compuerta; no se escribe nada", file=sys.stderr)
        return 1
    cns = set()
    for marca in cat.marcas:
        cns |= {f.issuer_cn for f in sesion.execute("SELECT issuer_cn FROM ct.senales WHERE marca = %s", (marca.id,))
                if f.issuer_cn}
    opciones.salida.parent.mkdir(parents=True, exist_ok=True)
    escribir_emisores(opciones.salida, mapa)
    print(f"{len(mapa)} CN con mapa; {len(cns - set(mapa))} CN de senales sin mapa → {opciones.salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
