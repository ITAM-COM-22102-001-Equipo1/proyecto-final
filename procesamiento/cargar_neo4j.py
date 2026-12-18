"""Modelo del grafo y carga a Neo4j (Plan 3, Tarea 6; spec §5.4).

    ~/.local/bin/uv run --env-file .env python -m procesamiento.cargar_neo4j --limpios datos/privado/limpios \\
        [--reemplazar] [--desde AAAA-MM-DDTHH:MMZ] [--hasta AAAA-MM-DDTHH:MMZ] \\
        --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-carga-neo4j.md

Modelo (spec §5.4 más `:Llave`, `:Lista69B` y `:Carga`):
- `(:Dominio {nombre, senal, gob_mx})-[:EN_CERT {fqdns}]->(:Certificado {tbs_sha256, not_before, not_after,
  validation_type, plataforma, con_senal, fqdns, log_id, idx})-[:EMITIDO_POR]->(:CA {nombre})`. `EN_CERT.fqdns`
  solo existe en las relaciones que vienen de `gob_mx`: los FQDN (sin `*.`) de ese dominio registrado en ese
  certificado. El ápice `gob.mx` no es `:Dominio`.
- `(:Certificado)-[:USA_LLAVE]->(:Llave {spki_sha256, compartida})`: `compartida` = el tope de D32/D37 la corta
  (`procesamiento.campanas.llaves_compartidas`, contado sobre lo leído antes del recuento); no une en la consulta 1.
- `(:Dominio)-[:IMITA {score, detectado_en, estado, nivel_atribucion, detector_version}]->(:Marca {nombre})`
- `(:Dependencia {clave, siglas, nombre, orden, cve_ent})-[:OPERA]->(:Dominio)`: una OPERA por dominio revisado;
  varios dominios pueden compartir clave.
- `(:Proveedor {rfc, situacion_69b, fecha_lista})-[:GANO]->(:Contrato {...})-[:DE]->(:Dependencia)`
- `(:Proveedor)-[:EN_69B {situacion, fecha_presuncion, ...}]->(:Lista69B {corte})`
- `(:Carga {id: "actual", sha256_exclusiones_wcc, sha256_emisores, sha256_dependencias, sha256_limpios,
  max_dominios_por_cert, max_dominios_por_llave, regla_recuento, umbral, regla_d28, fuente_d29, version_codigo, desde,
  hasta, cargado_en})`:
  con qué se calcularon los valores que dependen de una decisión. `diferencias_carga` lo compara con la
  configuración actual (lo usan `analisis.consultas` y `test_grafo_cargado_con_la_configuracion_actual`).

Solo entran filas «senal»: las menciones nunca llegan al grafo. Antes de armar el grafo se aplica el recuento por
llave compartida (D32/D37, `procesamiento.campanas.aplicar_recuento`): una fila que llega al umbral solo por
`llave_repetida` en una llave compartida es una mención más, y también una señal cuyo certificado trae un SAN bajo
`.gob.mx` («probablemente oficial», decidido por André el 13-dic). `--desde` corta solo las señales (como
`analisis.consultas`, que lee desde el primer régimen); `gob_mx` conserva su ventana para la consulta 4. Un
certificado se marca `plataforma` con la misma regla que deja fuera sus aristas en `procesamiento.campanas`
(plataforma, exclusión o multiinquilino). Solo personas morales: un contrato sin RFC no tiene `GANO`, y
`:Proveedor` no lleva nombre.

El CLI revisa que la base esté en escritura y que no haya nodos del modelo (o que se pida `--reemplazar`) antes de
escribir. Por pantalla y en el reporte salen solo conteos de lo creado (y la carga falla si no es lo mandado); los
de `:Proveedor` y `EN_69B` pasan por `celda` y no entran a los totales por pantalla. Con un error del driver se
reporta la etiqueta y el número de lote, nunca filas.
"""

import argparse
import hashlib
import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from neo4j.exceptions import DriverError, Neo4jError

from analisis.contrato import SIN_MAPA  # la CA de un CN que no está en emisores.csv (o de un certificado sin CN)
from analisis.supresion import celda
from deteccion.catalogo import Catalogo, cargar_catalogo
from deteccion.validacion import clave_del_dominio
from ingesta.dominios import dominio_registrado, normalizar_san
from procesamiento.campanas import (EXCLUSIONES, MAX_DOMINIOS_POR_CERT, MAX_DOMINIOS_POR_LLAVE, REGLA_RECUENTO,
                                    aplicar_recuento, cargar_exclusiones, motivo_de_exclusion)
from procesamiento.emisores import EMISORES, cargar_emisores
from procesamiento.estaticos import DEPENDENCIAS, RAIZ, Dependencia, cargar_dependencias
from procesamiento.limpieza import (CONTRATOS_CSV, FUERA_TI_CSV, LISTA_CSV, Contrato, Fila69B, FuenteListado,
                                    ReglaD28, cargar_limpios, fecha_lista, situacion_para_consulta)
from procesamiento.senales import CertGobMx, SenalCompleta, leer_gob_mx, leer_senales_completas, limpiar, separar

BASE = "neo4j"
URI = os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687")
LOTE = 1000

# D39 (a), decidida por André el 13-dic: el RFC va en claro en `:Proveedor {rfc}` (restricción `proveedor_rfc`). La opción (b)
# cambia solo esto (CLAVE_PROVEEDOR = "rfc_hmac" y clave_proveedor = HMAC-SHA256 con una llave del .env), la
# restricción de infra/neo4j/esquema.cypher y RESTRICCIONES en pruebas/integracion_neo4j/test_neo4j_acceso.py.
CLAVE_PROVEEDOR = "rfc"


def clave_proveedor(rfc: str) -> str:
    """D39 (a), decidida por André el 13-dic: el RFC tal cual (después de la minimización solo hay personas morales)."""
    return rfc


# D28 y D29 (pendientes de André): las opciones con que se calculan `situacion_69b` y `fecha_lista` de
# `:Proveedor`. Viven aquí para pasarlas explícitas a `procesamiento.limpieza` y dejarlas en `:Carga`.
REGLA_D28: ReglaD28 = "sin_reversa"
FUENTE_D29: FuenteListado = "dof_definitivo"
RFC_MORAL = re.compile(r"[A-ZÑ&]{3}\d{6}[A-Z0-9]{3}")  # el patrón completo de persona moral (12)
VERSION_CODIGO = RAIZ / "VERSION_CODIGO"  # SHA del código sincronizado a la VM (en .gitignore)
CARGA = "actual"  # `:Carga {id}`: un solo nodo con la configuración de la última carga

# Etiqueta → propiedad clave (una restricción de unicidad por cada una en infra/neo4j/esquema.cypher).
CLAVES = {"Dominio": "nombre", "Certificado": "tbs_sha256", "CA": "nombre", "Marca": "nombre",
          "Llave": "spki_sha256", "Dependencia": "clave", "Proveedor": CLAVE_PROVEEDOR, "Contrato": "id",
          "Lista69B": "corte", "Carga": "id"}
ETIQUETAS = tuple(CLAVES)
# Relación → (etiqueta de origen, etiqueta de destino).
RELACIONES = {"EN_CERT": ("Dominio", "Certificado"), "EMITIDO_POR": ("Certificado", "CA"),
              "USA_LLAVE": ("Certificado", "Llave"), "IMITA": ("Dominio", "Marca"),
              "OPERA": ("Dependencia", "Dominio"), "GANO": ("Proveedor", "Contrato"),
              "DE": ("Contrato", "Dependencia"), "EN_69B": ("Proveedor", "Lista69B")}
# Una relación por fila de la 69-B (D28): dos filas del mismo RFC son dos relaciones, y sus fechas pueden ser
# nulas, así que no se pueden usar en un MERGE. Se crean con CREATE: el CLI solo carga sobre un modelo vacío.
UNA_POR_FILA = frozenset({"EN_69B"})
CON_CELDA = frozenset({"Proveedor", "EN_69B"})  # pasan por la regla de celdas en el reporte y por pantalla


@dataclass
class Grafo:
    """Filas por etiqueta (un diccionario de propiedades por nodo) y por relación (`{"a", "b", "props"}`, con las
    claves de los nodos de origen y destino). `medidas` son conteos para el reporte (lo que se dejó fuera y por
    qué); `claves_apf_sin_contratos`, las claves APF del mapa revisado que no compran en ningún contrato (una clave
    mal tecleada, como 6101 por 06101, quedaría como un nodo huérfano)."""
    nodos: dict[str, list[dict]] = field(default_factory=dict)
    relaciones: dict[str, list[dict]] = field(default_factory=dict)
    medidas: dict[str, int] = field(default_factory=dict)
    claves_apf_sin_contratos: list[str] = field(default_factory=list)


NO_REGISTRABLES = "filas de gob_mx con dominio no registrable (ápice gob.mx)"
APF_SIN_CONTRATOS = "claves APF revisadas que no están en los contratos"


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
                plataformas: frozenset[str], exclusiones: frozenset[str], corte_69b: date,
                llaves_compartidas: frozenset[bytes] = frozenset()) -> Grafo:
    """El grafo completo, sin tocar Neo4j.

    - Certificados y aristas salen de `limpiar` (un renglón por `tbs_sha256`); dominios con señal e IMITA salen de
      lo leído (`separar`), porque dos marcas pueden compartir certificado y cada una lleva su IMITA.
    - IMITA es una por dominio y marca: `detectado_en` es la primera detección y `score` el mayor; `estado`,
      `nivel_atribucion` y `detector_version` son los de la primera detección.
    - Una fila de `gob_mx` cuyo `dominio_registrado` no es registrable (el ápice `gob.mx`, que la ingesta guarda
      así) no crea `:Dominio` ni EN_CERT: se cuenta en `medidas`. Cada EN_CERT de `gob_mx` lleva `fqdns`, los FQDN
      (sin `*.`) de ESE dominio registrado en ese certificado.
    - Una clave que compra en los contratos es APF: un renglón revisado del mapa que le dé otro orden es un error.
      Varios dominios pueden compartir clave: un nodo `:Dependencia` y una OPERA por dominio.
    - Todo RFC de proveedor debe tener el patrón completo de persona moral; si no, error (sin el RFC).
    - `:Llave.compartida` sale de `llaves_compartidas`, calculado por quien llama ANTES del recuento (las filas que
      llegan aquí ya están recontadas): contarlo aquí daría menos dominios por llave.
    """
    mal_rfc = sum(1 for c in contratos if c.rfc is not None and not RFC_MORAL.fullmatch(c.rfc))
    if mal_rfc:
        raise ValueError(f"{mal_rfc} contrato(s) con un RFC de proveedor que no tiene la forma de persona moral "
                         "(12 caracteres): revisa la limpieza; no se arma el grafo")
    con_senal, _menciones = separar(senales)
    limpias, _ = limpiar(con_senal)
    compartidas = {_hexa(k) for k in llaves_compartidas}

    dominios: dict[str, dict] = {}

    def dominio(nombre: str, senal: bool = False, gob: bool = False) -> None:
        d = dominios.setdefault(nombre, {"nombre": nombre, "senal": False, "gob_mx": False})
        d["senal"] = d["senal"] or senal
        d["gob_mx"] = d["gob_mx"] or gob

    def ca(cn: str | None) -> str:
        return emisores.get(cn, SIN_MAPA) if cn else SIN_MAPA

    certificados: dict[str, dict] = {}
    en_cert: dict[tuple[str, str], dict] = {}  # (dominio, tbs) → propiedades de la relación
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
            en_cert.setdefault((clave, tbs), {})
        if c.spki_sha256:  # una llave vacía cuenta como ninguna (como en procesamiento.campanas)
            usa_llave[(tbs, _hexa(c.spki_sha256))] = None

    imita: dict[tuple[str, str], dict] = {}
    for s in con_senal:
        centro = clave_del_dominio(s.dominio, plataformas) or s.dominio
        dominio(centro, senal=True)
        if s.tbs_sha256 is not None and _hexa(s.tbs_sha256) in certificados:
            en_cert.setdefault((centro, _hexa(s.tbs_sha256)), {})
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

    no_registrables = 0
    for g in gob_mx:
        if dominio_registrado(g.dominio_registrado) != g.dominio_registrado:  # el ápice gob.mx: es un sufijo
            no_registrables += 1
            continue
        tbs = _hexa(g.tbs_sha256)
        dominio(g.dominio_registrado, gob=True)
        fqdns = en_cert.setdefault((g.dominio_registrado, tbs), {}).setdefault("fqdns", [])
        if (f := normalizar_san(g.fqdn)) is not None and f not in fqdns:
            fqdns.append(f)
        if tbs not in certificados:  # si también tiene señal, ya quedó con con_senal = true
            certificado(tbs, _fqdns(g.sans), g, senal=False)

    deps: dict[str, dict] = {}
    for c in contratos:
        if c.clave_institucion:
            deps.setdefault(c.clave_institucion, {"clave": c.clave_institucion, "siglas": c.siglas,
                                                  "nombre": c.institucion, "orden": "APF", "cve_ent": None})
    compradoras = set(deps)
    opera, sin_contratos = [], {}
    for nombre, d in dependencias.items():  # el mapa revisado (D31) gana sobre los contratos en siglas y nombre
        if d.clave in compradoras and d.orden != "APF":
            raise ValueError(f"la clave {d.clave} compra en los contratos (es APF) y el mapa revisado le da orden "
                             f"{d.orden!r}: corrige dependencias_gobmx.csv")
        if d.orden == "APF" and d.clave not in compradoras:
            sin_contratos[d.clave] = None
        deps[d.clave] = {"clave": d.clave, "siglas": d.siglas, "nombre": d.nombre, "orden": d.orden,
                         "cve_ent": d.cve_ent}
        dominio(nombre, gob=True)
        opera.append(_rel(d.clave, nombre))

    situaciones = situacion_para_consulta(lista69b, REGLA_D28, FUENTE_D29)  # D28 vive en procesamiento.limpieza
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
                              "fecha_lista": fecha_lista(fila, FUENTE_D29) if fila else None}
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
            "Llave": [{"spki_sha256": k, "compartida": k in compartidas}
                      for k in dict.fromkeys(k for _, k in usa_llave)],
            "Dependencia": list(deps.values()),
            "Proveedor": list(proveedores.values()),
            "Contrato": list(nodos_contrato.values()),
            "Lista69B": [{"corte": corte}],
        },
        relaciones={
            "EN_CERT": [_rel(a, b, **props) for (a, b), props in en_cert.items()],
            "EMITIDO_POR": [_rel(t, n) for t, n in emitido.items()],
            "USA_LLAVE": [_rel(t, k) for t, k in usa_llave],
            "IMITA": [{"a": d, "b": m, "props": p} for (d, m), p in imita.items()],
            "OPERA": opera,
            "GANO": gano,
            "DE": de,
            "EN_69B": en_69b,
        },
        medidas={NO_REGISTRABLES: no_registrables, APF_SIN_CONTRATOS: len(sin_contratos)},
        claves_apf_sin_contratos=sorted(sin_contratos))


# --- escritura ------------------------------------------------------------------------------------------------

def _cypher_nodo(etiqueta: str) -> str:
    k = CLAVES[etiqueta]
    return f"UNWIND $filas AS f MERGE (n:{etiqueta} {{{k}: f.{k}}}) SET n += f"


def _cypher_relacion(tipo: str) -> str:
    a, b = RELACIONES[tipo]
    verbo = "CREATE" if tipo in UNA_POR_FILA else "MERGE"
    return (f"UNWIND $filas AS f MATCH (a:{a} {{{CLAVES[a]}: f.a}}) MATCH (b:{b} {{{CLAVES[b]}: f.b}}) "
            f"{verbo} (a)-[r:{tipo}]->(b) SET r += f.props")


def _visible(nombre: str, n: int) -> object:
    """El conteo como puede salir por pantalla o al reporte: Proveedor y EN_69B pasan por la celda."""
    return celda(n) if nombre in CON_CELDA else n


def cargar(driver, grafo: Grafo, lote: int = LOTE) -> dict[str, int]:
    """`UNWIND $filas … MERGE` por lotes: primero todos los nodos, luego las relaciones. Devuelve lo CREADO por
    etiqueta y por relación (los contadores del servidor), y lanza RuntimeError si no es lo mandado: el CLI carga
    sobre un modelo vacío y sin filas repetidas, así que una diferencia es un MATCH que no encontró su nodo (la
    relación no se crea y Neo4j no da error) o un MERGE que unió dos filas. Con un error del driver lanza
    RuntimeError con la etiqueta y el número de lote, sin el mensaje del servidor (puede traer el valor de una
    propiedad)."""
    desconocidas = (set(grafo.nodos) - set(CLAVES)) | (set(grafo.relaciones) - set(RELACIONES))
    if desconocidas:
        raise ValueError(f"etiquetas o relaciones fuera del modelo: {sorted(desconocidas)}")
    trabajos = [(e, grafo.nodos[e], _cypher_nodo(e), "nodes_created") for e in ETIQUETAS if e in grafo.nodos]
    trabajos += [(t, grafo.relaciones[t], _cypher_relacion(t), "relationships_created")
                 for t in RELACIONES if t in grafo.relaciones]
    conteos = {}
    for nombre, filas, cypher, contador in trabajos:
        total = -(-len(filas) // lote)
        creados = 0
        for n, inicio in enumerate(range(0, len(filas), lote), 1):
            try:
                resultado = driver.execute_query(cypher, {"filas": filas[inicio:inicio + lote]}, database_=BASE)
            except (Neo4jError, DriverError) as error:
                codigo = getattr(error, "code", None) or type(error).__name__
                raise RuntimeError(f"falló la carga de {nombre}, lote {n} de {total} ({codigo})") from None
            creados += getattr(resultado.summary.counters, contador)
        if creados != len(filas):
            raise RuntimeError(f"{nombre}: {_visible(nombre, len(filas))} mandadas, {_visible(nombre, creados)} "
                               "creadas; la base quedó a medias (vuelve a cargar con --reemplazar tras corregir)")
        conteos[nombre] = creados
    return conteos


def borrar_modelo(driver, por_etiqueta: dict[str, int] | None = None) -> int:
    """Borra los nodos del modelo, etiqueta por etiqueta, en lotes de 10,000. Nunca toca `:PruebaAcceso`. Devuelve
    el total y, si se le pasa `por_etiqueta`, lo llena con lo borrado de cada etiqueta.

    `IN TRANSACTIONS` solo corre en una transacción implícita (`session.run`): dentro de `execute_query` o de
    `execute_write` falla."""
    borrados = 0
    with driver.session(database=BASE) as sesion:
        for etiqueta in ETIQUETAS:
            resumen = sesion.run(f"MATCH (n:{etiqueta}) CALL (n) {{ DETACH DELETE n }} "
                                 "IN TRANSACTIONS OF 10000 ROWS").consume()
            borrados += resumen.counters.nodes_deleted
            if por_etiqueta is not None:
                por_etiqueta[etiqueta] = resumen.counters.nodes_deleted
    return borrados


# --- CLI ------------------------------------------------------------------------------------------------------

def _tabla(encabezado: tuple[str, str], filas: list[tuple[str, object]]) -> list[str]:
    return [f"| {encabezado[0]} | {encabezado[1]} |", "|---|---|"] + [f"| {k} | {v} |" for k, v in filas] + [""]


def armar_reporte(ahora: datetime, entradas: list[tuple[str, object]], conteos: dict[str, int]) -> str:
    """Markdown con solo conteos. Las tablas «Nodos» y «Relaciones» traen lo creado en la base (lo que compara
    `test_conteos_de_la_base_coinciden_con_el_reporte`) y se leen de vuelta con `leer_conteos_reporte`."""
    lineas = [f"# Carga del grafo a Neo4j ({ahora:%Y-%m-%d %H:%MZ})", "",
              "Plan 3, Tarea 6. Solo conteos: ningún dominio, RFC ni nombre. Generado con "
              "`python -m procesamiento.cargar_neo4j`. Los conteos de `:Proveedor` y `EN_69B` pasan por la regla de "
              "celdas (de 1 a 4 sale «<5»). El RFC va en claro en `:Proveedor` (D39 (a), decidida por André el 13-dic). Los "
              "nodos y relaciones son los creados en la base (contadores del servidor), no solo los mandados.", "",
              "## Entradas", ""]
    lineas += _tabla(("medida", "valor"), entradas)
    lineas += ["## Nodos", ""] + _tabla(("etiqueta", "nodos"), [(e, _visible(e, conteos.get(e, 0)))
                                                               for e in ETIQUETAS])
    lineas += ["## Relaciones", ""] + _tabla(("relación", "relaciones"), [(t, _visible(t, conteos.get(t, 0)))
                                                                         for t in RELACIONES])
    return "\n".join(lineas)


def leer_conteos_reporte(texto: str) -> dict[str, int | str]:
    """Etiqueta o relación → conteo (entero, o «<5» si pasó por la celda), de las tablas «Nodos» y «Relaciones»."""
    salida: dict[str, int | str] = {}
    seccion = None
    for linea in texto.splitlines():
        if linea.startswith("## "):
            seccion = linea[3:].strip()
        elif seccion in ("Nodos", "Relaciones") and (m := re.fullmatch(r"\| (\w+) \| (\d+|<5) \|", linea)):
            if m.group(1) in CLAVES or m.group(1) in RELACIONES:
                salida[m.group(1)] = m.group(2) if m.group(2) == "<5" else int(m.group(2))
    return salida


def version_codigo(ruta: Path = VERSION_CODIGO) -> str | None:
    """El SHA del código sincronizado (lo escribe la Mac antes del rsync); None si no está."""
    if not ruta.exists():
        return None
    return ruta.read_text().strip() or None


def _sha256(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


LIMPIOS = RAIZ / "datos" / "privado" / "limpios"
ARCHIVOS_LIMPIOS = (CONTRATOS_CSV, LISTA_CSV, FUERA_TI_CSV)  # los tres de procesamiento.limpieza (`huella_limpios`)


def huella_limpios(directorio: Path) -> str | None:
    """Huella de los tres CSV limpios (sha256 de «nombre:sha256» de cada uno, en orden); None si falta alguno. La
    consulta 5 junta el grafo (contratos de TI y situación de la 69-B de cada proveedor, de contratos_ti.csv y
    lista69b.csv) con contratos_69b_fuera_ti.csv: los tres deben ser de la misma corrida de la limpieza."""
    if not all((directorio / a).is_file() for a in ARCHIVOS_LIMPIOS):
        return None
    texto = "\n".join(f"{a}:{_sha256(directorio / a)}" for a in ARCHIVOS_LIMPIOS)
    return hashlib.sha256(texto.encode()).hexdigest()


def configuracion_carga(emisores: Path, dependencias: Path, exclusiones: Path, umbral: int,
                        limpios: Path = LIMPIOS) -> dict:
    """Con qué archivos y opciones se calculan los valores que dependen de una decisión (plataforma: exclusiones y
    MAX_DOMINIOS_POR_CERT; `:Llave.compartida` y las filas que entran: MAX_DOMINIOS_POR_LLAVE, la regla del recuento
    y el umbral del catálogo; situacion_69b y fecha_lista: D28 y D29; nombres de CA: emisores.csv; dependencias: el
    mapa revisado; contratos y 69-B: los limpios, `huella_limpios`) y qué código carga. Es lo que guarda `:Carga` y lo
    que `diferencias_carga` compara."""
    return {"sha256_exclusiones_wcc": _sha256(exclusiones), "sha256_emisores": _sha256(emisores),
            "sha256_dependencias": _sha256(dependencias), "sha256_limpios": huella_limpios(limpios),
            "max_dominios_por_cert": MAX_DOMINIOS_POR_CERT,
            "max_dominios_por_llave": MAX_DOMINIOS_POR_LLAVE, "regla_recuento": REGLA_RECUENTO, "umbral": umbral,
            "regla_d28": REGLA_D28, "fuente_d29": FUENTE_D29, "version_codigo": version_codigo()}


def metadatos_carga(emisores: Path, dependencias: Path, exclusiones: Path, desde: datetime | None, hasta: datetime,
                    ahora: datetime, umbral: int, limpios: Path = LIMPIOS) -> dict:
    """El nodo `:Carga {id: "actual"}`: `configuracion_carga` más la ventana de las señales (`desde`, None = sin
    límite; `hasta`) y la hora de la carga."""
    return {"id": CARGA, **configuracion_carga(emisores, dependencias, exclusiones, umbral, limpios), "desde": desde,
            "hasta": hasta, "cargado_en": ahora}


def _nativo(valor):
    """Un `neo4j.time.DateTime` como `datetime` de Python; lo demás, tal cual."""
    return valor.to_native() if hasattr(valor, "to_native") else valor


def diferencias_carga(carga: dict, esperada: dict) -> list[str]:
    """Las claves de `esperada` cuyo valor no es el de `:Carga` (una que falta cuenta como distinta), en orden. Con
    alguna, el grafo se cargó con otra configuración y hay que recargar con --reemplazar antes de consultar."""
    return sorted(k for k, v in esperada.items() if _nativo(carga.get(k)) != v)


def hasta_utc(texto: str) -> datetime:
    """`--desde` y `--hasta`: fecha y hora ISO con zona UTC (`2026-12-16T15:00Z` o `+00:00`). Sin zona o con otra,
    error."""
    try:
        valor = datetime.fromisoformat(texto)
    except ValueError:
        raise argparse.ArgumentTypeError(f"no es una fecha y hora ISO: {texto!r}") from None
    if valor.utcoffset() != timedelta(0):
        raise argparse.ArgumentTypeError(f"la fecha va en UTC con zona (por ejemplo 2026-12-16T15:00Z): {texto!r}")
    return valor.astimezone(timezone.utc)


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
    args.add_argument("--hasta", type=hasta_utc, default=None,
                      help="fecha y hora UTC con zona (2026-12-16T15:00Z): solo señales con detectado_en anterior y "
                           "certificados de gob_mx con not_before anterior; por omisión, la hora de la carga")
    args.add_argument("--desde", type=hasta_utc, default=None,
                      help="fecha y hora UTC con zona (2026-12-10T00:00Z): solo señales con detectado_en igual o "
                           "posterior; no corta gob_mx. Debe ser el desde del primer régimen "
                           "(analisis/regimenes.yaml): analisis.consultas se detiene si no coincide. Por omisión, "
                           "sin límite")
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
        if huella_limpios(opciones.limpios) is None:
            print(f"Faltan CSV limpios en {opciones.limpios} (se necesitan {', '.join(ARCHIVOS_LIMPIOS)}): corre "
                  "antes `python -m procesamiento.limpieza`", file=sys.stderr)
            return 1

        cat = cat or cargar_catalogo()
        if sesion is None:
            from ingesta.conexion import conectar

            sesion = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
        ahora = datetime.now(timezone.utc)
        hasta = opciones.hasta or ahora
        contratos, lectura = cargar_limpios(opciones.limpios)
        if opciones.desde is not None and opciones.desde >= hasta:
            print("ALTO: --desde debe ser anterior a --hasta", file=sys.stderr)
            return 1
        leidas = leer_senales_completas(sesion, [m.id for m in cat.marcas], desde=opciones.desde, hasta=hasta)
        gob_mx = leer_gob_mx(sesion, hasta=hasta)
        try:  # mensajes con CN, claves o conteos; nunca un RFC, un dominio con señal ni un proveedor
            emisores = cargar_emisores(opciones.emisores)
            dependencias = cargar_dependencias(opciones.dependencias, solo_revisadas=True)
            exclusiones = cargar_exclusiones(opciones.exclusiones)
            # D32/D37: las llaves compartidas se cuentan sobre lo leído, antes del recuento; las rebajadas (por llave
            # compartida o por SAN de gob.mx) no entran.
            filas, compartidas, rebajadas, por_gobmx = aplicar_recuento(leidas, cat.plataformas, exclusiones,
                                                                        cat.reglas.umbral)
            grafo = armar_grafo(filas, gob_mx, contratos, lectura.filas, dependencias, emisores, cat.plataformas,
                                exclusiones, lectura.corte, compartidas)
        except ValueError as error:
            print(f"ALTO: {error}", file=sys.stderr)
            return 1
        grafo.nodos["Carga"] = [metadatos_carga(opciones.emisores, opciones.dependencias, opciones.exclusiones,
                                                opciones.desde, hasta, ahora, cat.reglas.umbral, opciones.limpios)]

        por_etiqueta: dict[str, int] = {}
        if opciones.reemplazar:
            borrar_modelo(driver, por_etiqueta)
        # Sin Proveedor: lo borrado es la carga anterior, y su total menos su reporte despejaría la celda.
        borrados = sum(n for e, n in por_etiqueta.items() if e not in CON_CELDA)
        try:
            conteos = cargar(driver, grafo)
        except RuntimeError as error:
            print(f"ALTO: {error}", file=sys.stderr)
            return 1

        senales, menciones = separar(filas)
        certs = grafo.nodos["Certificado"]
        entradas = [("desde (UTC; solo señales, por detectado_en)",
                     f"{opciones.desde:%Y-%m-%d %H:%MZ}" if opciones.desde else "sin límite"),
                    ("hasta (UTC; señales por detectado_en, gob_mx por not_before)", f"{hasta:%Y-%m-%d %H:%MZ}"),
                    ("filas de senales leídas", len(filas)), ("filas «senal» (después del recuento)", len(senales)),
                    ("filas «mencion» (con las rebajadas; no entran al grafo)", len(menciones)),
                    (f"llaves con más de {MAX_DOMINIOS_POR_LLAVE} dominios con señal (no unen; D32/D37)",
                     len(compartidas)),
                    ("filas «senal» que llegan al umbral solo por una llave compartida (cuentan como mención)",
                     rebajadas),
                    ("filas «senal» en un certificado con un SAN de gob.mx (cuentan como mención, probablemente "
                     "oficial)", por_gobmx),
                    ("filas de gob_mx leídas", len(gob_mx)),
                    (NO_REGISTRABLES, grafo.medidas[NO_REGISTRABLES]),
                    ("certificados con señal", sum(c["con_senal"] for c in certs)),
                    ("certificados con señal marcados plataforma (no unen dominios)",
                     sum(c["con_senal"] and c["plataforma"] for c in certs)),
                    ("CN del emisor en emisores.csv", len(emisores)),
                    ("dependencias revisadas del mapa (D31)", len(dependencias)),
                    (APF_SIN_CONTRATOS, grafo.medidas[APF_SIN_CONTRATOS]),
                    ("contratos de TI (limpios)", len(contratos)),
                    ("corte de la 69-B", lectura.corte.isoformat()),
                    ("nodos del modelo borrados antes de cargar (sin Proveedor)", borrados)]
        opciones.reporte.parent.mkdir(parents=True, exist_ok=True)
        opciones.reporte.write_text(armar_reporte(ahora, entradas, conteos))
        # Sin Proveedor ni EN_69B: el total por pantalla menos lo visible del reporte despejaría su celda.
        nodos = sum(conteos.get(e, 0) for e in ETIQUETAS if e not in CON_CELDA)
        relaciones = sum(conteos.get(t, 0) for t in RELACIONES if t not in CON_CELDA)
        print(f"{nodos} nodos y {relaciones} relaciones cargados, sin contar {' ni '.join(sorted(CON_CELDA))} "
              f"(en el reporte, por la celda); {borrados} nodos borrados antes → {opciones.reporte}")
        return 0
    finally:
        if propio:
            driver.close()


if __name__ == "__main__":
    sys.exit(main())
