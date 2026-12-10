"""Modelo del grafo y carga a Neo4j (Plan 3, Tarea 6; spec §5.4).

    ~/.local/bin/uv run --env-file .env python -m procesamiento.cargar_neo4j --limpios datos/privado/limpios \\
        [--reemplazar] --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-carga-neo4j.md

Modelo (spec §5.4 más `:Llave` y `:Lista69B`):
- `(:Dominio {nombre, senal, gob_mx})-[:EN_CERT]->(:Certificado {tbs_sha256, not_before, not_after,
  validation_type, plataforma, con_senal, fqdns, log_id, idx})-[:EMITIDO_POR]->(:CA {nombre})`
- `(:Certificado)-[:USA_LLAVE]->(:Llave {spki_sha256})`
- `(:Dominio)-[:IMITA {score, detectado_en, estado, nivel_atribucion, detector_version}]->(:Marca {nombre})`
- `(:Dependencia {clave, siglas, nombre, orden})-[:OPERA]->(:Dominio)`
- `(:Proveedor {rfc, situacion_69b, fecha_lista})-[:GANO]->(:Contrato {...})-[:DE]->(:Dependencia)`
- `(:Proveedor)-[:EN_69B {situacion, fecha_presuncion, ...}]->(:Lista69B {corte})`

Solo entran filas «senal»: las menciones nunca llegan al grafo. Un certificado se marca `plataforma` con la misma
regla que deja fuera sus aristas en `procesamiento.campanas` (plataforma, exclusión o multiinquilino). Solo
personas morales: un contrato sin RFC no tiene `GANO`, y `:Proveedor` no lleva nombre.

El CLI revisa que la base esté en escritura y que no haya nodos del modelo (o que se pida `--reemplazar`) antes de
escribir. Por pantalla y en el reporte salen solo conteos; los de `:Proveedor` y `EN_69B` pasan por `celda`. Con un
error del driver se reporta la etiqueta y el número de lote, nunca filas.
"""

import argparse
import os
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

from neo4j.exceptions import DriverError, Neo4jError

from analisis.supresion import celda
from deteccion.catalogo import Catalogo, cargar_catalogo
from deteccion.validacion import clave_del_dominio
from ingesta.dominios import normalizar_san
from procesamiento.campanas import EXCLUSIONES, MAX_DOMINIOS_POR_CERT, cargar_exclusiones, motivo_de_exclusion
from procesamiento.emisores import EMISORES, cargar_emisores
from procesamiento.estaticos import DEPENDENCIAS, Dependencia, cargar_dependencias
from procesamiento.limpieza import Contrato, Fila69B, cargar_limpios, fecha_lista, situacion_para_consulta
from procesamiento.senales import CertGobMx, SenalCompleta, leer_gob_mx, leer_senales_completas, limpiar, separar

BASE = "neo4j"
URI = os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687")
SIN_MAPA = "sin_mapa"  # la CA de un CN que no está en emisores.csv (o de un certificado sin CN)
LOTE = 1000

# D39 (a), pendiente de André: el RFC va en claro en `:Proveedor {rfc}` (restricción `proveedor_rfc`). La opción (b)
# cambia solo esto (CLAVE_PROVEEDOR = "rfc_hmac" y clave_proveedor = HMAC-SHA256 con una llave del .env), la
# restricción de infra/neo4j/esquema.cypher y RESTRICCIONES en pruebas/integracion_neo4j/test_neo4j_acceso.py.
CLAVE_PROVEEDOR = "rfc"


def clave_proveedor(rfc: str) -> str:
    """D39 (a), pendiente de André: el RFC tal cual (después de la minimización solo hay personas morales)."""
    return rfc


# Etiqueta → propiedad clave (una restricción de unicidad por cada una en infra/neo4j/esquema.cypher).
CLAVES = {"Dominio": "nombre", "Certificado": "tbs_sha256", "CA": "nombre", "Marca": "nombre",
          "Llave": "spki_sha256", "Dependencia": "clave", "Proveedor": CLAVE_PROVEEDOR, "Contrato": "id",
          "Lista69B": "corte"}
ETIQUETAS = tuple(CLAVES)
# Relación → (etiqueta de origen, etiqueta de destino).
RELACIONES = {"EN_CERT": ("Dominio", "Certificado"), "EMITIDO_POR": ("Certificado", "CA"),
              "USA_LLAVE": ("Certificado", "Llave"), "IMITA": ("Dominio", "Marca"),
              "OPERA": ("Dependencia", "Dominio"), "GANO": ("Proveedor", "Contrato"),
              "DE": ("Contrato", "Dependencia"), "EN_69B": ("Proveedor", "Lista69B")}
# Una relación por fila de la 69-B (D28): dos filas del mismo RFC son dos relaciones, y sus fechas pueden ser
# nulas, así que no se pueden usar en un MERGE. Se crean con CREATE: el CLI solo carga sobre un modelo vacío.
UNA_POR_FILA = frozenset({"EN_69B"})


@dataclass
class Grafo:
    """Filas por etiqueta (un diccionario de propiedades por nodo) y por relación (`{"a", "b", "props"}`, con las
    claves de los nodos de origen y destino)."""
    nodos: dict[str, list[dict]] = field(default_factory=dict)
    relaciones: dict[str, list[dict]] = field(default_factory=dict)


def _hexa(valor: bytes) -> str:
    return valor.hex()


def _fqdns(sans: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(f for s in sans if (f := normalizar_san(s)) is not None))


def _claves(sans: Iterable[str], plataformas: frozenset[str]) -> list[str]:
    """Las claves distintas de los SAN, la misma que el detector escribe en `senales.dominio`."""
    return list(dict.fromkeys(c for s in sans if (c := clave_del_dominio(s, plataformas)) is not None))


def _rel(a: str, b: str, **props) -> dict:
    return {"a": a, "b": b, "props": props}


def armar_grafo(senales: list[SenalCompleta], gob_mx: list[CertGobMx], contratos: list[Contrato],
                lista69b: list[Fila69B], dependencias: dict[str, Dependencia], emisores: dict[str, str],
                plataformas: frozenset[str], exclusiones: frozenset[str], corte_69b: date) -> Grafo:
    """El grafo completo, sin tocar Neo4j.

    - Certificados y aristas salen de `limpiar` (un renglón por `tbs_sha256`); dominios con señal e IMITA salen de
      lo leído (`separar`), porque dos marcas pueden compartir certificado y cada una lleva su IMITA.
    - IMITA es una por dominio y marca: `detectado_en` es la primera detección y `score` el mayor; `estado`,
      `nivel_atribucion` y `detector_version` son los de la primera detección.
    """
    con_senal, _menciones = separar(senales)
    limpias, _ = limpiar(con_senal)

    dominios: dict[str, dict] = {}

    def dominio(nombre: str, senal: bool = False, gob: bool = False) -> None:
        d = dominios.setdefault(nombre, {"nombre": nombre, "senal": False, "gob_mx": False})
        d["senal"] = d["senal"] or senal
        d["gob_mx"] = d["gob_mx"] or gob

    def ca(cn: str | None) -> str:
        return emisores.get(cn, SIN_MAPA) if cn else SIN_MAPA

    certificados: dict[str, dict] = {}
    en_cert: dict[tuple[str, str], None] = {}
    emitido: dict[str, str] = {}
    usa_llave: dict[tuple[str, str], None] = {}

    def certificado(tbs: str, sans: list[str], c, senal: bool) -> None:
        certificados[tbs] = {
            "tbs_sha256": tbs, "not_before": c.not_before, "not_after": c.not_after,
            "validation_type": c.validation_type,
            "plataforma": motivo_de_exclusion(sans, plataformas, exclusiones, MAX_DOMINIOS_POR_CERT) is not None,
            "con_senal": senal, "fqdns": sans, "log_id": c.log_id, "idx": c.idx}
        emitido[tbs] = ca(c.issuer_cn)

    for c in limpias:
        if c.tbs_sha256 is None:
            continue
        tbs = _hexa(c.tbs_sha256)
        certificado(tbs, _fqdns(c.sans), c, senal=True)
        for clave in _claves(c.sans, plataformas):
            dominio(clave)
            en_cert[(clave, tbs)] = None
        if c.spki_sha256 is not None:
            usa_llave[(tbs, _hexa(c.spki_sha256))] = None

    imita: dict[tuple[str, str], dict] = {}
    for s in con_senal:
        centro = clave_del_dominio(s.dominio, plataformas) or s.dominio
        dominio(centro, senal=True)
        if s.tbs_sha256 is not None and _hexa(s.tbs_sha256) in certificados:
            en_cert[(centro, _hexa(s.tbs_sha256))] = None
        nuevo = {"score": s.score, "detectado_en": s.detectado_en, "estado": s.estado,
                 "nivel_atribucion": s.nivel_atribucion, "detector_version": s.detector_version}
        previo = imita.get((centro, s.marca))
        if previo is None:
            imita[(centro, s.marca)] = nuevo
            continue
        score = max(previo["score"], s.score)
        if s.detectado_en < previo["detectado_en"]:
            previo.update(nuevo)
        previo["score"] = score

    for g in gob_mx:
        tbs = _hexa(g.tbs_sha256)
        dominio(g.dominio_registrado, gob=True)
        en_cert[(g.dominio_registrado, tbs)] = None
        if tbs not in certificados:  # si también tiene señal, ya quedó con con_senal = true
            certificado(tbs, _fqdns(g.sans), g, senal=False)

    deps: dict[str, dict] = {}
    for c in contratos:
        if c.clave_institucion:
            deps.setdefault(c.clave_institucion, {"clave": c.clave_institucion, "siglas": c.siglas,
                                                  "nombre": c.institucion, "orden": "APF"})
    opera = []
    for nombre, d in dependencias.items():  # el mapa revisado (D31) gana sobre lo que dicen los contratos
        deps[d.clave] = {"clave": d.clave, "siglas": d.siglas, "nombre": d.nombre, "orden": d.orden}
        dominio(nombre, gob=True)
        opera.append(_rel(d.clave, nombre))

    situaciones = situacion_para_consulta(lista69b)  # D28 vive solo en procesamiento.limpieza
    proveedores: dict[str, dict] = {}
    nodos_contrato: dict[str, dict] = {}
    gano, de = [], []
    for c in contratos:
        nodos_contrato[c.id] = {
            "id": c.id, "importe_mxn": float(c.importe_mxn) if c.importe_mxn is not None else None,
            "moneda": c.moneda, "fecha": c.fecha, "fuente_fecha": c.fuente_fecha, "partidas": list(c.partidas),
            "tipo_procedimiento": c.tipo_procedimiento, "anio": c.anio_archivo}
        if c.clave_institucion:
            de.append(_rel(c.id, c.clave_institucion))
        if c.rfc is None:  # persona física o RFC no válido: el contrato cuenta para el gasto, sin proveedor
            continue
        k = clave_proveedor(c.rfc)
        if k not in proveedores:
            fila = situaciones.get(c.rfc)
            proveedores[k] = {CLAVE_PROVEEDOR: k, "situacion_69b": fila.situacion if fila else None,
                              "fecha_lista": fecha_lista(fila) if fila else None}
        gano.append(_rel(k, c.id))

    corte = corte_69b.isoformat()
    en_69b = [_rel(clave_proveedor(f.rfc), corte, situacion=f.situacion, fecha_presuncion=f.fecha_presuncion,
                   fecha_definitivo=f.fecha_definitivo, fecha_desvirtuado=f.fecha_desvirtuado,
                   fecha_sentencia=f.fecha_sentencia)
              for f in lista69b if clave_proveedor(f.rfc) in proveedores]

    return Grafo(
        nodos={
            "Dominio": list(dominios.values()),
            "Certificado": list(certificados.values()),
            "CA": [{"nombre": n} for n in dict.fromkeys(emitido.values())],
            "Marca": [{"nombre": m} for m in dict.fromkeys(m for _, m in imita)],
            "Llave": [{"spki_sha256": k} for k in dict.fromkeys(k for _, k in usa_llave)],
            "Dependencia": list(deps.values()),
            "Proveedor": list(proveedores.values()),
            "Contrato": list(nodos_contrato.values()),
            "Lista69B": [{"corte": corte}],
        },
        relaciones={
            "EN_CERT": [_rel(a, b) for a, b in en_cert],
            "EMITIDO_POR": [_rel(t, n) for t, n in emitido.items()],
            "USA_LLAVE": [_rel(t, k) for t, k in usa_llave],
            "IMITA": [{"a": d, "b": m, "props": p} for (d, m), p in imita.items()],
            "OPERA": opera,
            "GANO": gano,
            "DE": de,
            "EN_69B": en_69b,
        })


# --- escritura ------------------------------------------------------------------------------------------------

def _cypher_nodo(etiqueta: str) -> str:
    k = CLAVES[etiqueta]
    return f"UNWIND $filas AS f MERGE (n:{etiqueta} {{{k}: f.{k}}}) SET n += f"


def _cypher_relacion(tipo: str) -> str:
    a, b = RELACIONES[tipo]
    verbo = "CREATE" if tipo in UNA_POR_FILA else "MERGE"
    return (f"UNWIND $filas AS f MATCH (a:{a} {{{CLAVES[a]}: f.a}}) MATCH (b:{b} {{{CLAVES[b]}: f.b}}) "
            f"{verbo} (a)-[r:{tipo}]->(b) SET r += f.props")


def cargar(driver, grafo: Grafo, lote: int = LOTE) -> dict[str, int]:
    """`UNWIND $filas … MERGE` por lotes: primero todos los nodos, luego las relaciones. Devuelve filas mandadas por
    etiqueta y por relación. Con un error del driver lanza RuntimeError con la etiqueta y el número de lote, sin
    el mensaje del servidor (puede traer el valor de una propiedad)."""
    desconocidas = (set(grafo.nodos) - set(CLAVES)) | (set(grafo.relaciones) - set(RELACIONES))
    if desconocidas:
        raise ValueError(f"etiquetas o relaciones fuera del modelo: {sorted(desconocidas)}")
    trabajos = [(e, grafo.nodos[e], _cypher_nodo(e)) for e in ETIQUETAS if e in grafo.nodos]
    trabajos += [(t, grafo.relaciones[t], _cypher_relacion(t)) for t in RELACIONES if t in grafo.relaciones]
    conteos = {}
    for nombre, filas, cypher in trabajos:
        total = -(-len(filas) // lote)
        for n, inicio in enumerate(range(0, len(filas), lote), 1):
            try:
                driver.execute_query(cypher, {"filas": filas[inicio:inicio + lote]}, database_=BASE)
            except (Neo4jError, DriverError) as error:
                codigo = getattr(error, "code", None) or type(error).__name__
                raise RuntimeError(f"falló la carga de {nombre}, lote {n} de {total} ({codigo})") from None
        conteos[nombre] = len(filas)
    return conteos


def borrar_modelo(driver) -> int:
    """Borra los nodos del modelo, etiqueta por etiqueta, en lotes de 10,000. Nunca toca `:PruebaAcceso`.

    `IN TRANSACTIONS` solo corre en una transacción implícita (`session.run`): dentro de `execute_query` o de
    `execute_write` falla."""
    borrados = 0
    with driver.session(database=BASE) as sesion:
        for etiqueta in ETIQUETAS:
            resumen = sesion.run(f"MATCH (n:{etiqueta}) CALL (n) {{ DETACH DELETE n }} "
                                 "IN TRANSACTIONS OF 10000 ROWS").consume()
            borrados += resumen.counters.nodes_deleted
    return borrados


# --- CLI ------------------------------------------------------------------------------------------------------

CON_CELDA = frozenset({"Proveedor", "EN_69B"})  # pasan por la regla de celdas en el reporte


def _tabla(encabezado: tuple[str, str], filas: list[tuple[str, object]]) -> list[str]:
    return [f"| {encabezado[0]} | {encabezado[1]} |", "|---|---|"] + [f"| {k} | {v} |" for k, v in filas] + [""]


def armar_reporte(ahora: datetime, entradas: list[tuple[str, object]], conteos: dict[str, int]) -> str:
    def valor(nombre: str) -> object:
        n = conteos.get(nombre, 0)
        return celda(n) if nombre in CON_CELDA else n

    lineas = [f"# Carga del grafo a Neo4j ({ahora:%Y-%m-%d %H:%MZ})", "",
              "Plan 3, Tarea 6. Solo conteos: ningún dominio, RFC ni nombre. Generado con "
              "`python -m procesamiento.cargar_neo4j`. Los conteos de `:Proveedor` y `EN_69B` pasan por la regla de "
              "celdas (de 1 a 4 sale «<5»). El RFC va en claro en `:Proveedor` (D39 (a), pendiente de André).", "",
              "## Entradas", ""]
    lineas += _tabla(("medida", "valor"), entradas)
    lineas += ["## Nodos", ""] + _tabla(("etiqueta", "nodos"), [(e, valor(e)) for e in ETIQUETAS])
    lineas += ["## Relaciones", ""] + _tabla(("relación", "relaciones"), [(t, valor(t)) for t in RELACIONES])
    return "\n".join(lineas)


def _acceso(driver) -> str:
    return driver.execute_query("SHOW DATABASE neo4j YIELD access RETURN access",
                                database_="system").records[0]["access"]


def _nodos_del_modelo(driver) -> int:
    return driver.execute_query("MATCH (n) WHERE any(l IN labels(n) WHERE l IN $etiquetas) RETURN count(n) AS n",
                                {"etiquetas": list(ETIQUETAS)}, database_=BASE).records[0]["n"]


def main(argv: list[str] | None = None, *, driver=None, sesion=None, cat: Catalogo | None = None) -> int:
    args = argparse.ArgumentParser(description="Carga el grafo a Neo4j (la base debe estar en escritura).")
    args.add_argument("--limpios", type=Path, required=True, help="datos/privado/limpios")
    args.add_argument("--reemplazar", action="store_true", help="borra los nodos del modelo antes de cargar")
    args.add_argument("--reporte", type=Path, required=True,
                      help="Markdown con solo conteos (pruebas/resultados/AAAA-MM-DD-HHMMZ-carga-neo4j.md)")
    args.add_argument("--emisores", type=Path, default=EMISORES)
    args.add_argument("--dependencias", type=Path, default=DEPENDENCIAS)
    args.add_argument("--exclusiones", type=Path, default=EXCLUSIONES)
    opciones = args.parse_args(argv)

    propio = driver is None
    if propio:
        from neo4j import GraphDatabase

        driver = GraphDatabase.driver(URI, auth=("neo4j", os.environ["NEO4J_PASS"]))
    try:
        acceso = _acceso(driver)
        if acceso != "read-write":
            print(f"La base neo4j está en {acceso!r}: préndela en escritura con "
                  "`NEO4J_SOLO_LECTURA= docker compose --profile analisis up -d --wait neo4j`", file=sys.stderr)
            return 3
        existentes = _nodos_del_modelo(driver)
        if existentes and not opciones.reemplazar:
            print(f"Ya hay {existentes} nodos del modelo; no se escribe nada. Para recargar, usa --reemplazar.",
                  file=sys.stderr)
            return 2
        if not opciones.emisores.exists():
            print(f"Falta {opciones.emisores}: corre antes `python -m procesamiento.emisores`", file=sys.stderr)
            return 1

        cat = cat or cargar_catalogo()
        if sesion is None:
            from ingesta.conexion import conectar

            sesion = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
        ahora = datetime.now(timezone.utc)
        emisores = cargar_emisores(opciones.emisores)
        dependencias = cargar_dependencias(opciones.dependencias, solo_revisadas=True)
        exclusiones = cargar_exclusiones(opciones.exclusiones)
        contratos, lectura = cargar_limpios(opciones.limpios)
        filas = leer_senales_completas(sesion, [m.id for m in cat.marcas])
        gob_mx = leer_gob_mx(sesion)
        grafo = armar_grafo(filas, gob_mx, contratos, lectura.filas, dependencias, emisores, cat.plataformas,
                            exclusiones, lectura.corte)

        borrados = borrar_modelo(driver) if opciones.reemplazar else 0
        try:
            conteos = cargar(driver, grafo)
        except RuntimeError as error:
            print(f"ALTO: {error}", file=sys.stderr)
            return 1

        senales, menciones = separar(filas)
        certs = grafo.nodos["Certificado"]
        entradas = [("filas de senales leídas", len(filas)), ("filas «senal»", len(senales)),
                    ("filas «mencion» (no entran al grafo)", len(menciones)),
                    ("filas de gob_mx leídas", len(gob_mx)),
                    ("certificados con señal", sum(c["con_senal"] for c in certs)),
                    ("certificados con señal marcados plataforma (no unen dominios)",
                     sum(c["con_senal"] and c["plataforma"] for c in certs)),
                    ("CN del emisor en emisores.csv", len(emisores)),
                    ("dependencias revisadas del mapa (D31)", len(dependencias)),
                    ("contratos de TI (limpios)", len(contratos)),
                    ("corte de la 69-B", lectura.corte.isoformat()),
                    ("nodos del modelo borrados antes de cargar", borrados)]
        opciones.reporte.parent.mkdir(parents=True, exist_ok=True)
        opciones.reporte.write_text(armar_reporte(ahora, entradas, conteos))
        nodos = sum(conteos.get(e, 0) for e in ETIQUETAS)
        relaciones = sum(conteos.get(t, 0) for t in RELACIONES)
        print(f"{nodos} nodos y {relaciones} relaciones cargados ({borrados} nodos borrados antes) "
              f"→ {opciones.reporte}")
        return 0
    finally:
        if propio:
            driver.close()


if __name__ == "__main__":
    sys.exit(main())
