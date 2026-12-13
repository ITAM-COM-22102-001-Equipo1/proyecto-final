"""Aristas entre dominios con señal y sus componentes conexos (Plan 3, Tarea 3; spec §5.4).

    uv run --env-file .env python -m procesamiento.campanas --resumen \\
        --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-limpieza-stream.md

Dos dominios se unen si aparecen en el mismo certificado (por SAN) o si sus certificados usan la misma llave
(`spki_sha256`). Las aristas van en estrella, no en clique: un certificado con n claves da n - 1 aristas.
Un certificado de plataforma (algún SAN en una plataforma según `partes`, o que ES la plataforma, como
`*.github.io`), de CDN (algún SAN bajo un sufijo de `exclusiones_wcc.txt`) o multiinquilino (más de
`MAX_DOMINIOS_POR_CERT` claves distintas) no une nada, ni por SAN ni por llave: sin esto se forma un componente
gigante de dominios sin relación (Nowak et al., 2026). Dos topes por llave (`max_por_llave` y
`excluir_llaves_de_excluidos`): André decidió D32/D37 el 13-dic, el primero en 10 y el segundo apagado.

Recuento por llave compartida (D32/D37): una llave es compartida si el tope la corta, contado UNA vez sobre lo leído
(`llaves_compartidas`) y antes de `recontar`, que pasa a «mencion» toda fila «senal» que llega al umbral solo por
`llave_repetida` en una llave compartida. `aristas`, la carga a Neo4j (`:Llave.compartida`) y `analisis.consultas`
usan ese mismo conjunto: si se volviera a contar sobre lo recontado, una llave de 12 dominios con 5 rebajados
quedaría con 7 y uniría. Es una regla del análisis: lo que escribió el detector en `senales` no cambia.

Señal con SAN de gob.mx (decidido por André el 13-dic): una fila «senal» cuyo certificado también trae un nombre bajo
`.gob.mx` (y cuyo dominio propio no lo está) cuenta como «mencion», «probablemente oficial»: la CA valida el control
de cada SAN. Se aplica en `aplicar_recuento`, después del recuento por llave y con el mismo conjunto de llaves.

El CLI se conecta como `analista` (solo SELECT) y escribe un reporte con solo conteos, pasados por
`analisis.supresion`: ningún dominio y ningún conteo de 1 a 4.
"""

import argparse
import os
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, NamedTuple

from analisis.supresion import CELDA_MINIMA, OTRAS, SUPRIMIDA, Conteo, celda, grupo
from deteccion.catalogo import ESTATICOS, Catalogo, cargar_catalogo
from deteccion.tokens import partes
from deteccion.validacion import clave_del_dominio
from ingesta.dominios import dominio_registrado, normalizar_san
from procesamiento.senales import SenalCompleta, cobertura, leer_senales_completas, limpiar, separar

EXCLUSIONES = ESTATICOS / "exclusiones_wcc.txt"
MAX_DOMINIOS_POR_CERT = 10  # propuesta (D37): más claves distintas que esto = CDN, WAF o panel
MAX_DOMINIOS_POR_LLAVE = 10  # D32/D37, decidido por André el 13-dic: una llave con más dominios con señal no une
EXCLUIR_LLAVES_DE_EXCLUIDOS = False  # D32/D37, decidido por André el 13-dic (apagado) (lo usan aristas y analisis.consultas)
# La regla del recuento, tal como se guarda en `:Carga` y en `consultas.json` (si cambia, cambia esta cadena).
REGLA_RECUENTO = ("senal con score - llave_repetida* < umbral en llave con mas de max_dominios_por_llave -> mencion; "
                  "senal (dominio propio fuera de .gob.mx) en certificado con un SAN bajo .gob.mx -> mencion "
                  "(probablemente oficial)")
LLAVE_REPETIDA = "llave_repetida"  # prefijo de las claves de `evidencia` que suma la regla del detector
UMBRAL_REVISION = 200  # el de la Tarea 7 (D32): solo se anota en el reporte
_ETIQUETA_DE_PRUEBA = "zz"  # cualquier etiqueta válida sirve: solo se usa para ver dónde cae un nombre de abajo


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


def _es_de_plataforma(fqdn: str, plataformas: frozenset[str]) -> bool:
    """El nombre está en una plataforma o ES la plataforma.

    `*.github.io` o `*.plataforma-prueba.com` se normalizan al ápice, y `partes` da None para un ápice (el nombre
    entero es sufijo). Para no repetir sus reglas (lista, `nombre.*`, sufijo privado de la PSL) se le pregunta por
    un nombre inventado justo debajo: si ese cae en una plataforma igual al nombre, el nombre es la plataforma.
    """
    p = partes(fqdn, plataformas)
    if p is not None:
        return p.plataforma is not None
    hijo = partes(f"{_ETIQUETA_DE_PRUEBA}.{fqdn}", plataformas)
    return hijo is not None and hijo.plataforma == fqdn


def motivo_de_exclusion(sans: Iterable[str], plataformas: frozenset[str], exclusiones: frozenset[str],
                        max_por_cert: int | None = MAX_DOMINIOS_POR_CERT) -> str | None:
    """`plataforma`, `exclusion` o `multiinquilino` si el certificado no debe unir dominios; None si sí une."""
    fqdns = [f for s in sans if (f := normalizar_san(s)) is not None]
    if any(_es_de_plataforma(fqdn, plataformas) for fqdn in fqdns):
        return "plataforma"
    for fqdn in fqdns:
        etiquetas = fqdn.split(".")
        if any(".".join(etiquetas[i:]) in exclusiones for i in range(len(etiquetas))):
            return "exclusion"
    if max_por_cert is not None and len(_claves(fqdns, plataformas)) > max_por_cert:
        return "multiinquilino"
    return None


@dataclass
class _Recorrido:
    por_cert: dict[Arista, None]  # aristas por certificado, sin repetir y en orden
    por_llave: dict[bytes, set[str]]  # llave → dominios de los certificados que sí unen
    llaves_excluidas: set[bytes]  # llaves vistas en algún certificado excluido
    excluidos: Counter[str]  # certificados excluidos por motivo


def _recorrer(senales: Iterable[SenalCompleta], plataformas: frozenset[str], exclusiones: frozenset[str],
              max_por_cert: int | None) -> _Recorrido:
    """Un paso por certificado (deduplicado por `tbs_sha256`, sin menciones). Una llave vacía cuenta como ninguna."""
    r = _Recorrido({}, defaultdict(set), set(), Counter())
    vistos: set[bytes] = set()
    for s in senales:
        if s.nivel == "mencion" or s.tbs_sha256 in vistos:
            continue
        if s.tbs_sha256 is not None:
            vistos.add(s.tbs_sha256)
        llave = s.spki_sha256 or None
        motivo = motivo_de_exclusion(s.sans, plataformas, exclusiones, max_por_cert)
        if motivo is not None:
            r.excluidos[motivo] += 1
            if llave is not None:
                r.llaves_excluidas.add(llave)
            continue
        centro = clave_del_dominio(s.dominio, plataformas) or s.dominio
        for clave in _claves(s.sans, plataformas):
            if clave != centro:
                r.por_cert[Arista(centro, clave, "cert")] = None
        if llave is not None:
            r.por_llave[llave].add(centro)
    return r


def dominios_por_llave(senales: Iterable[SenalCompleta], plataformas: frozenset[str], exclusiones: frozenset[str],
                       max_por_cert: int | None = MAX_DOMINIOS_POR_CERT) -> dict[bytes, frozenset[str]]:
    """Los dominios que cada llave uniría, antes de los topes por llave (para medir D32/D37)."""
    return {k: frozenset(v) for k, v in _recorrer(senales, plataformas, exclusiones, max_por_cert).por_llave.items()}


def aristas(senales: Iterable[SenalCompleta], plataformas: frozenset[str], exclusiones: frozenset[str],
            max_por_cert: int | None = MAX_DOMINIOS_POR_CERT, max_por_llave: int | None = MAX_DOMINIOS_POR_LLAVE,
            excluir_llaves_de_excluidos: bool = EXCLUIR_LLAVES_DE_EXCLUIDOS,
            llaves_compartidas: frozenset[bytes] | None = None) -> tuple[list[Arista], Counter[str]]:
    """Aristas sin repetir y certificados excluidos por motivo. Las menciones no entran.

    Se deduplica por `tbs_sha256` antes de armar aristas (el mismo certificado en dos marcas o con dos dominios
    da la misma estrella). Por certificado: del dominio de la señal a cada otra clave. Por llave: del primer
    dominio (en orden alfabético) a cada otro dominio con esa llave.

    Dos topes por llave (D32/D37, decididos por André el 13-dic: `max_por_llave` = 10, el otro apagado). Cada llave que habría unido dos
    dominios o más y no une se cuenta una vez en el mismo `Counter`:
    - `excluir_llaves_de_excluidos`: una llave vista en algún certificado excluido no une (`llave_de_excluido`).
    - `max_por_llave`: una llave con más dominios que eso no une (`llave_compartida`).
    Con `llaves_compartidas` (el conjunto de `llaves_compartidas`, calculado antes de `recontar`), una llave no une si
    está en él y `max_por_llave` no se usa: contar otra vez sobre lo recontado daría menos dominios.
    """
    r = _recorrer(senales, plataformas, exclusiones, max_por_cert)
    salida, excluidos = r.por_cert, r.excluidos
    for llave, dominios in r.por_llave.items():
        if len(dominios) < 2:
            continue
        if excluir_llaves_de_excluidos and llave in r.llaves_excluidas:
            excluidos["llave_de_excluido"] += 1
            continue
        if (llave in llaves_compartidas if llaves_compartidas is not None
                else max_por_llave is not None and len(dominios) > max_por_llave):
            excluidos["llave_compartida"] += 1
            continue
        primero, *resto = sorted(dominios)
        for d in resto:
            salida[Arista(primero, d, "llave")] = None
    return list(salida), excluidos


def llaves_compartidas(senales: Iterable[SenalCompleta], plataformas: frozenset[str], exclusiones: frozenset[str],
                       max_por_cert: int | None = MAX_DOMINIOS_POR_CERT,
                       max_por_llave: int | None = MAX_DOMINIOS_POR_LLAVE) -> frozenset[bytes]:
    """Las llaves que el tope corta: más de `max_por_llave` dominios con señal, contados como en `aristas` (sin
    menciones ni certificados excluidos, un dominio por certificado). Se calcula una vez, sobre lo leído y antes de
    `recontar`; con `max_por_llave=None`, ninguna."""
    if max_por_llave is None:
        return frozenset()
    return frozenset(k for k, ds in dominios_por_llave(senales, plataformas, exclusiones, max_por_cert).items()
                     if len(ds) > max_por_llave)


def se_rebaja(nivel: str | None, spki_sha256: bytes | None, score: int, evidencia: dict[str, int] | None,
              compartidas: frozenset[bytes], umbral: int) -> bool:
    """Una fila «senal» (o de nivel nulo) con llave compartida que sin `llave_repetida` queda bajo el umbral."""
    if nivel == "mencion" or not spki_sha256 or spki_sha256 not in compartidas:
        return False
    return score - sum(v for k, v in (evidencia or {}).items() if k.startswith(LLAVE_REPETIDA)) < umbral


def recontar(senales: Iterable[SenalCompleta], compartidas: frozenset[bytes],
             umbral: int) -> tuple[list[SenalCompleta], int]:
    """Las filas con nivel «mencion» donde `se_rebaja`, y cuántas cambiaron. Las demás salen tal cual."""
    salida, rebajadas = [], 0
    for s in senales:
        if se_rebaja(s.nivel, s.spki_sha256, s.score, s.evidencia, compartidas, umbral):
            s = replace(s, nivel="mencion")
            rebajadas += 1
        salida.append(s)
    return salida, rebajadas


def _bajo_gobmx(nombre: str) -> bool:
    """El dominio registrado del nombre (normalizado, como los SAN de `SenalCompleta`) termina en `.gob.mx`; el ápice
    `gob.mx` no es registrable y no cuenta."""
    registrado = dominio_registrado(normalizar_san(nombre) or nombre)
    return registrado is not None and registrado.endswith(".gob.mx")


def se_rebaja_por_gobmx(nivel: str | None, dominio: str, sans: Iterable[str]) -> bool:
    """Una fila «senal» (o de nivel nulo) cuyo dominio no está bajo gob.mx y cuyo certificado trae un SAN que sí
    (decidido por André el 13-dic): la CA valida el control de cada SAN, así que quien obtuvo el certificado
    controla ese nombre de gob.mx y la fila es probablemente oficial."""
    if nivel == "mencion" or _bajo_gobmx(dominio):
        return False
    return any(_bajo_gobmx(s) for s in sans)


def rebajar_por_gobmx(senales: Iterable[SenalCompleta]) -> tuple[list[SenalCompleta], int]:
    """Las filas con nivel «mencion» donde `se_rebaja_por_gobmx`, y cuántas cambiaron. Las demás salen tal cual."""
    salida, rebajadas = [], 0
    for s in senales:
        if se_rebaja_por_gobmx(s.nivel, s.dominio, s.sans):
            s = replace(s, nivel="mencion")
            rebajadas += 1
        salida.append(s)
    return salida, rebajadas


class Recuento(NamedTuple):
    filas: list[SenalCompleta]
    compartidas: frozenset[bytes]
    rebajadas_por_llave: int
    rebajadas_por_gobmx: int


def aplicar_recuento(filas: Iterable[SenalCompleta], plataformas: frozenset[str], exclusiones: frozenset[str],
                     umbral: int) -> Recuento:
    """(filas recontadas, llaves compartidas, rebajadas por llave compartida, rebajadas por SAN de gob.mx), en el
    orden que exige la regla: las llaves se cuentan UNA vez sobre lo leído (después de `limpiar`, como las aristas),
    antes de cualquier rebaja; luego se rebaja por llave compartida y, de lo que sigue siendo señal, por SAN de
    gob.mx. Una fila que cumple las dos reglas cuenta por la llave. Lo usan los tres CLI."""
    filas = list(filas)
    compartidas = llaves_compartidas(limpiar(filas)[0], plataformas, exclusiones)
    recontadas, por_llave = recontar(filas, compartidas, umbral)
    recontadas, por_gobmx = rebajar_por_gobmx(recontadas)
    return Recuento(recontadas, compartidas, por_llave, por_gobmx)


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


# --- medidas para D32/D37 -------------------------------------------------------------------------------------

def solo_por_llave(comps: Iterable[frozenset[str]], aristas: Iterable[Arista]) -> int:
    """Componentes de dos nodos o más sin ninguna arista por certificado: los une solo una llave compartida."""
    comps = list(comps)
    indice = {n: i for i, c in enumerate(comps) for n in c}
    con_cert = {indice.get(e.a) for e in aristas if e.motivo == "cert"}
    return sum(len(c) > 1 and i not in con_cert for i, c in enumerate(comps))


def bajan_sin_llave_repetida(senales: Iterable[SenalCompleta], componente: frozenset[str],
                             plataformas: frozenset[str], umbral: int) -> int:
    """Dominios con señal del componente que quedarían bajo el umbral sin el bono `llave_repetida` del detector.

    Un dominio con varias señales (otro certificado u otra marca) se queda si alguna pasa sola.
    """
    mejor: dict[str, int] = {}
    for s in senales:
        if s.nivel == "mencion":
            continue
        clave = clave_del_dominio(s.dominio, plataformas) or s.dominio
        if clave in componente:
            sin_bono = s.score - s.evidencia.get("llave_repetida", 0)
            mejor[clave] = max(mejor.get(clave, sin_bono), sin_bono)
    return sum(v < umbral for v in mejor.values())


# --- CLI ------------------------------------------------------------------------------------------------------
# Todo conteo del reporte pasa por `analisis.supresion` (spec §5.7): `celda` para uno suelto y `grupo` para un
# desglose cuyo total también sale, para que ninguna resta despeje un conteo de 1 a 4.

def _tabla(filas: list[tuple[str, object]]) -> list[str]:
    return ["| medida | valor |", "|---|---|"] + [f"| {k} | {v} |" for k, v in filas] + [""]


def _desglose(valores: dict[str, int], otras: str) -> list[tuple[str, Conteo]]:
    """Las celdas de `grupo`; si el desglose entero se junta, sale un renglón con la etiqueta `otras`."""
    return [(otras if k == OTRAS else k, v) for k, v in grupo(valores).items()]


def _componentes_publicables(tamanos: list[int]) -> tuple[Conteo, Conteo, str]:
    """(dominios con señal, componentes, tamaños mayores) para publicar.

    Solo salen tamaños de 5 o más (hasta 5). Si la lista los trae todos, los menores se resumen en cuántos
    componentes de menos de 5 hay, y las dos restas que la lista permite (componentes menos listados, dominios
    menos su suma) no deben despejar un conteo de 1 a 4: si lo harían, el total sale «x».
    """
    grandes = [t for t in tamanos if t >= CELDA_MINIMA]
    chicos = [t for t in tamanos if t < CELDA_MINIMA]
    listados = grandes[:5]
    texto = ", ".join(map(str, listados))
    completos = len(listados) == len(grandes)
    if completos and chicos:
        texto += f"{'; ' if texto else ''}{celda(len(chicos))} de menos de 5"
    n_dominios, n_componentes = celda(sum(tamanos)), celda(len(tamanos))
    if completos and isinstance(n_componentes, int) and 0 < len(chicos) < CELDA_MINIMA:
        n_componentes = SUPRIMIDA
    if completos and isinstance(n_dominios, int) and 0 < sum(chicos) < CELDA_MINIMA:
        n_dominios = SUPRIMIDA
    return n_dominios, n_componentes, texto or "—"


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

    leidas = leer_senales_completas(sesion, [m.id for m in cat.marcas])
    exclusiones = cargar_exclusiones()
    # D32/D37: las llaves compartidas se cuentan sobre lo leído; de aquí en adelante todo usa las filas recontadas.
    filas, compartidas, rebajadas, por_gobmx = aplicar_recuento(leidas, cat.plataformas, exclusiones,
                                                                cat.reglas.umbral)
    limpias, l = limpiar(filas)
    a, excl = aristas(limpias, cat.plataformas, exclusiones, llaves_compartidas=compartidas)
    l.certs_plataforma, l.certs_multiinquilino = excl["plataforma"] + excl["exclusion"], excl["multiinquilino"]
    senales, _ = separar(filas)
    con_senal = {clave_del_dominio(s.dominio, cat.plataformas) or s.dominio for s in senales}
    comps = componentes(con_senal, a)
    tamanos = sorted((len(c & con_senal) for c in comps), reverse=True)
    mayor = min(comps, key=lambda c: (-len(c & con_senal), min(c)), default=frozenset())
    por_llave = dominios_por_llave(limpiar(leidas)[0], cat.plataformas, exclusiones)  # antes del recuento
    logs = sorted(f.log_id for f in sesion.execute("SELECT log_id FROM ct.checkpoints"))
    cob = cobertura(sesion, logs, datetime.min.replace(tzinfo=timezone.utc), ahora)

    colapso = dict(_desglose({"certificados después de colapsar": len(limpias),
                              "duplicados colapsados por certificado": l.duplicados_tbs,
                              "filas con fechas inválidas": l.fechas_invalidas},
                             "certificados, duplicados y fechas inválidas"))
    n_dominios, n_componentes, mayores = _componentes_publicables(tamanos)
    lineas = [f"# Limpieza del stream de señales y componentes ({ahora:%Y-%m-%d %H:%MZ})", "",
              "Plan 3, Tarea 3. Solo conteos: ningún dominio ni certificado. Generado con "
              "`python -m procesamiento.campanas --resumen`. Un conteo de 1 a 4 sale «<5» y uno que una resta "
              "despejaría sale «x» (`analisis.supresion`).", "", "## Filas de `senales`", ""]
    lineas += _tabla([("filas leídas", celda(l.filas))]
                     + _desglose({f"filas con nivel «{k}»": v for k, v in sorted(l.por_nivel.items())},
                                 "filas por nivel")
                     + _desglose({f"filas con `detector_version` {k}": v for k, v in sorted(l.por_version.items())},
                                 "filas por `detector_version`")
                     + list(colapso.items()) + [("SAN descartados", celda(l.san_descartados))])
    lineas += ["## Certificados excluidos de las aristas", "",
               f"Sufijos en `exclusiones_wcc.txt`: {len(exclusiones)}. Máximo de claves por certificado: "
               f"{MAX_DOMINIOS_POR_CERT} (propuesta D37).", ""]
    lineas += _tabla([(f"motivo {m}", celda(excl[m])) for m in ("plataforma", "exclusion", "multiinquilino")])
    lineas += ["## Cobertura (`conteos_bucket`, todos los buckets completos)", ""]
    lineas += _tabla([("logs", celda(len(logs))), ("buckets", celda(cob.buckets)),
                      ("esperados", celda(cob.esperados)), ("faltantes", celda(cob.faltantes)),
                      ("parse_errors", celda(cob.parse_errors))])
    lineas += ["## Componentes", "", "Tamaño = dominios con señal; los SAN sin señal unen pero no cuentan.", ""]
    lineas += _tabla([("dominios con señal", n_dominios), ("componentes", n_componentes),
                      ("aristas por certificado", celda(sum(x.motivo == "cert" for x in a))),
                      ("aristas por llave", celda(sum(x.motivo == "llave" for x in a))),
                      ("tamaños mayores (solo de 5 o más)", mayores),
                      (f"componentes con más de {UMBRAL_REVISION} (D32)",
                       celda(sum(t > UMBRAL_REVISION for t in tamanos)))])
    lineas += ["## Llaves compartidas (para D32/D37)", "",
               "Tope de dominios por llave: "
               f"{'ninguno, cualquier llave une a todos sus dominios' if MAX_DOMINIOS_POR_LLAVE is None else MAX_DOMINIOS_POR_LLAVE}"
               f" (D32/D37, decidido por André el 13-dic). Umbral de las reglas del catálogo: {cat.reglas.umbral}. "
               "Una fila «senal» que llega al umbral solo por `llave_repetida` en una llave que pasa del tope cuenta "
               "como mención en todo el reporte (las llaves se cuentan sobre lo leído, antes del recuento).", ""]
    lineas += _tabla([(f"llaves con más de {MAX_DOMINIOS_POR_LLAVE} dominios con señal (no unen)",
                       celda(len(compartidas))),
                      ("filas «senal» que llegan al umbral solo por una llave compartida (cuentan como mención)",
                       celda(rebajadas)),
                      ("filas «senal» en un certificado con un SAN de gob.mx (cuentan como mención, probablemente "
                       "oficial)", celda(por_gobmx)),
                      ("dominios con señal en el mayor grupo de una sola llave (antes del recuento)",
                       celda(max(map(len, por_llave.values()), default=0))),
                      ("componentes unidos solo por aristas por llave", celda(solo_por_llave(comps, a))),
                      ("dominios del componente mayor que bajan del umbral sin `llave_repetida`",
                       celda(bajan_sin_llave_repetida(senales, mayor, cat.plataformas, cat.reglas.umbral)))])
    opciones.reporte.parent.mkdir(parents=True, exist_ok=True)
    opciones.reporte.write_text("\n".join(lineas), encoding="utf-8")

    certificados = colapso.get("certificados después de colapsar", SUPRIMIDA)
    print(f"{celda(l.filas)} filas, {certificados} certificados, {n_componentes} componentes; "
          f"faltantes: {celda(cob.faltantes)} → {opciones.reporte}")
    if cob.faltantes:
        print(f"ALTO: {celda(cob.faltantes)} entradas faltantes en conteos_bucket; revisar antes de seguir",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

