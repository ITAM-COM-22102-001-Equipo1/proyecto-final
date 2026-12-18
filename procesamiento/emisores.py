"""Mapa de emisores: CN del emisor → organización → nombre público de la CA (Plan 3, Tarea 6).

    ~/.local/bin/uv run --env-file .env python -m procesamiento.emisores [--salida datos/estaticos/emisores.csv]

Arma `datos/estaticos/emisores.csv` (`issuer_cn,organizacion,nombre_publico`) con los pares (`issuer_cn`,
`issuer_dn`) de `gob_mx` y de los 2 buckets completos más recientes de cada log en `entradas` (las señales solo
guardan el CN). `nombre_publico` es la propuesta de Claude y la revisa André: sin forma de dominio, sin puntos ni
sufijos societarios («GoDaddy», no «GoDaddy.com, Inc.»), para que pase `analisis.contrato.validar` sin agregar
excepciones al patrón de dominios. Es el nombre del nodo `:CA` en Neo4j y el vocabulario cerrado de `ca`.

Volver a correrlo no borra la revisión: las filas que ya están en el archivo se quedan tal cual (también las de CN
que esta corrida no ve) y solo se agregan los CN nuevos, como propuesta. Si una fila existente no pasa la compuerta,
sale con 1 y no escribe nada.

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


def leer_mapa(ruta: Path = EMISORES) -> dict[str, tuple[str, str]]:
    """`issuer_cn` → (organización, nombre público), revisando cada fila: un CN repetido o un `nombre_publico` que
    no pasaría la compuerta (vacío, con forma de dominio, con sufijo societario, RFC o vocabulario prohibido) es un
    error que nombra el CN y el motivo, nunca el nombre ni la organización."""
    with ruta.open(newline="", encoding="utf-8") as f:
        lector = csv.DictReader(f)
        if tuple(lector.fieldnames or ()) != COLUMNAS:
            raise ValueError(f"{ruta.name}: las columnas deben ser {','.join(COLUMNAS)}")
        salida: dict[str, tuple[str, str]] = {}
        for fila in lector:
            cn = fila["issuer_cn"]
            if cn in salida:
                raise ValueError(f"{ruta.name}: el CN {cn!r} está repetido")
            if motivos := problemas(fila["nombre_publico"] or ""):
                raise ValueError(f"{ruta.name}: el nombre_publico del CN {cn!r} no pasa la compuerta "
                                 f"({', '.join(motivos)})")
            salida[cn] = (fila["organizacion"], fila["nombre_publico"])
    return salida


def cargar_emisores(ruta: Path = EMISORES) -> dict[str, str]:
    """`issuer_cn` → `nombre_publico` (el nombre del nodo `:CA`). Revisa cada fila (ver `leer_mapa`)."""
    return {cn: nombre for cn, (_, nombre) in leer_mapa(ruta).items()}


def combinar(existente: dict[str, tuple[str, str]], nuevo: dict[str, tuple[str, str]]) -> dict[str, tuple[str, str]]:
    """El mapa existente gana: cada fila conserva su organización y su `nombre_publico` (revisado por André) y se
    queda aunque su CN no se vea en esta corrida. Solo se agregan los CN nuevos, con la propuesta de Claude."""
    return {**{cn: v for cn, v in nuevo.items() if cn not in existente}, **existente}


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
    try:
        existente = leer_mapa(opciones.salida) if opciones.salida.exists() else {}
    except ValueError as error:
        print(f"ALTO: {error}; no se escribe nada", file=sys.stderr)
        return 1
    propuesta = {cn: v for cn, v in armar_mapa(_pares(sesion)).items() if cn not in existente}
    malos = sum(bool(problemas(n)) for _, n in propuesta.values())
    if malos:
        print(f"ALTO: {malos} nombres públicos no pasarían la compuerta; no se escribe nada", file=sys.stderr)
        return 1
    mapa = combinar(existente, propuesta)
    cns = set()
    for marca in cat.marcas:
        cns |= {f.issuer_cn for f in sesion.execute("SELECT issuer_cn FROM ct.senales WHERE marca = %s", (marca.id,))
                if f.issuer_cn}
    opciones.salida.parent.mkdir(parents=True, exist_ok=True)
    escribir_emisores(opciones.salida, mapa)
    print(f"{len(mapa)} CN con mapa ({len(propuesta)} CN nuevos, como propuesta; {len(existente)} se conservan); "
          f"{len(cns - set(mapa))} CN de senales sin mapa → {opciones.salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
