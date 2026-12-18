"""Export de `publico/agregados.json` (Plan 3, Tarea 10: KPIs, las 5 consultas y el mapa; spec §5.7).

    ~/.local/bin/uv run --env-file .env python -m analisis.exportar_agregados --privado datos/privado/consultas.json \\
        --limpios datos/privado/limpios --commit "$(cat VERSION_CODIGO)" --salida publico/agregados.json

Lee los resultados crudos de `analisis.consultas` (enteros sin suprimir), los suprime (`analisis.supresion`), arma el
documento del contrato, lo valida (`analisis.contrato.validar`: esquema, despejes, dominios, RFC, nombres de
proveedores, vocabulario prohibido y vocabulario cerrado) y solo entonces escribe el JSON, su `.sha256` y el
reporte Markdown, que sale del JSON ya suprimido, nunca de los crudos.

- Todo desglose con total publicado pasa por `grupo`; si ni así se puede ocultar, el desglose entero y su total salen
  ocultos (`_desglose`). El mapa revisa además la relación nacional (entidades más `sin_estado` frente al KPI de
  señales), donde el total de una entidad puede venir ya oculto por su propia fila.
- Las series (`marcas_por_dia` y `consulta_2`, por día UTC, D38) juntan las marcas chicas en «Otras marcas»; si
  más de la mitad de sus celdas siguen ocultas, bajan a un punto por régimen.
- Consulta 4: solo las dependencias de la APF con dominio revisado, por nombre; las demás, juntas en «Dependencias
  sin dominio revisado» con sus contratos y sin subdominios (sus proveedores distintos salen de los limpios y deben
  cuadrar con el grafo). Consulta 5: solo la cifra nacional, en dos conjuntos (TI y fuera de TI) que no se traslapan
  y cuya unión nunca se publica (D40).
- `fuentes` sale del manifiesto de descargas, por nombre y sin dirección.

Por pantalla solo salen rutas, conteos por la celda y el tipo de cada problema con su bloque. El valor que disparó
una fuga va solo a `datos/privado/fuga.txt`. `main` nunca llama a git: el commit llega por `--commit`.
"""

import argparse
import csv
import hashlib
import json
import os
import re
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import yaml

from analisis.consultas import (CENTAVO, PREGUNTAS, REVISION, SIN_DEPENDENCIA_CLAVE, UMBRAL_REVISION, FilaQ4, GastoTI,
                                Resultados, cargar_revision, gasto_ti, leer, resumen_campanas, revision_pendiente)
from analisis.contrato import (OTRAS, OTRAS_MARCAS, RAIZ, SIN_DEPENDENCIA, SIN_MAPA, SIN_REVISAR, VERSION_CONTRATO,
                               Prohibidos, _cadenas, _palabras, despejes, fugas_en, normalizar, validar,
                               vocabulario_base)
from analisis.supresion import (CELDA_MINIMA, SUPRIMIDA, Conteo, acotar, celda, despejadas, fijas, fila, grupo,
                                monto, rango, segunda_etapa)
from procesamiento.descargas import MANIFIESTO
from procesamiento.emisores import EMISORES, leer_mapa
from procesamiento.estaticos import DEPENDENCIAS, cargar_dependencias, cargar_poblacion

ANALISIS = Path(__file__).resolve().parent
PRIVADO = RAIZ / "datos" / "privado"
SALIDA = RAIZ / "publico" / "agregados.json"
RESULTADOS = RAIZ / "pruebas" / "resultados"
NOTAS_LLANAS = ANALISIS / "notas_llanas.yaml"
FUENTE_POBLACION = "INEGI, Censo de Población y Vivienda 2020"
CONTRATOS_CSV, LISTA_CSV = "contratos_ti.csv", "lista69b.csv"
DIAS_TENDENCIA = 21  # con menos días completos en un régimen, la consulta 2 no alcanza para hablar de tendencia
_COMMIT = re.compile(r"[0-9a-f]{40}")
COMMIT_SINTETICO = "0" * 40

BLOQUES_SERIE = ("marcas_por_dia", "consulta_2")
NOMBRE_OTRAS_MARCAS = "Otras marcas"
LAG = ("El último día sigue llenándose: entre el inicio de vigencia de un certificado y su registro en el log pasan "
       "horas (el 90 % llega en 4 a 17 horas y el 3.4 % tarda más de 24 horas), así que los últimos días cuentan "
       "de menos.")
DETECTADO_EN = "detectado_en es el inicio de vigencia del certificado, no la fecha en que se vio."
FRASE_Q3 = ("la tasa refleja el volumen de emisión automática de cada CA, no su conducta; una CA no revisa el "
            "contenido del sitio")


@dataclass(frozen=True)
class Meta:
    generado: datetime
    fuente_commit: str
    sintetico: bool = False


def _z(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _entero(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


class PatronLegible(ValueError):
    """Publicar el bloque así dejaría leer al revés la supresión (qué celda se ocultó dice cuánto valía, o un total
    oculto despeja sus partes): `main` se detiene sin escribir nada y la regla la decide André."""

    def __init__(self, bloque: str):
        self.bloque = bloque
        super().__init__(f"patrón de supresión legible al revés en {bloque}; requiere decisión")


def _desglose(valores: Mapping[str, int], bloque: str) -> tuple[dict[str, Conteo], Conteo]:
    """(partes, total) de un desglose cuyo total se publica.

    Si `grupo` necesita una «x» de segunda etapa, o no encuentra cómo ocultar sin que se despeje (lo junta en
    «otras»), lanza `PatronLegible(bloque)`: esa «x» o el desglose oculto entero solo aparecen con un resto forzado y
    lo despejan (auditoría I1 ii). Antes se ocultaba todo; qué hacer en su lugar (más supresión o menos detalle) lo
    decide André.

    Si el total sale oculto y aun así acota sus partes hasta despejarlas (cuatro «<5» con un total «<5»: cada una
    vale 1, auditoría I4), las partes salen vacías ({}) y el bloque publica el desglose como lista vacía."""
    partes = grupo(valores)
    total = celda(sum(valores.values()))
    if segunda_etapa(partes):
        raise PatronLegible(bloque)
    if not _entero(total) and _total_oculto_despeja(total, list(partes.values())):
        return {}, total
    return partes, total


def _total_oculto_despeja(total: Conteo, partes: list[Conteo]) -> bool:
    """Un total oculto también es un rango: ¿deja alguna celda oculta (él o una parte) en un solo valor?"""
    claves = list(range(len(partes)))
    rangos = {"total": rango(total), **{i: rango(v) for i, v in enumerate(partes)}}
    cotas = acotar(rangos, [(claves, ["total"]), (["total"], claves)])
    ocultas = ["total", *(i for i, v in enumerate(partes) if not _entero(v))]
    return bool(fijas({k: cotas[k] for k in ocultas}))


def _ocultos(valores: Iterable[object]) -> tuple[int, int]:
    """(ocultas, celdas): una celda oculta es «<5», «x» o null."""
    lista = list(valores)
    return sum(v is None or isinstance(v, str) for v in lista), len(lista)


def _pct(ocultas: int, celdas: int) -> float:
    return round(100 * ocultas / celdas, 1) if celdas else 0.0


# --- series (D38) ------------------------------------------------------------------------------------------------

def _por_regimen(tiempos: list[tuple[str, str, bool]]) -> dict[str, list[int]]:
    salida: dict[str, list[int]] = {}
    for i, (_, rid, _) in enumerate(tiempos):
        salida.setdefault(rid, []).append(i)
    return salida


def _chicas(tiempos: list[tuple[str, str, bool]], conteos: dict[str, list[int]]) -> set[str]:
    """Marcas con menos de 5 dominios en más de la mitad de los puntos de algún régimen."""
    return {m for m, puntos in conteos.items()
            if any(sum(puntos[i] < CELDA_MINIMA for i in idx) * 2 > len(idx) for idx in _por_regimen(tiempos).values())}


def _agrupar_marcas(tiempos: list[tuple[str, str, bool]], conteos: dict[str, list[int]], nombres: dict[str, str],
                    chicas: set[str]) -> list[dict]:
    """Series publicadas: las marcas `chicas` van a «Otras marcas» (su cifra queda solo dentro de esa serie)."""
    series = [{"id": m, "nombre": nombres.get(m, m), "puntos": [celda(n) for n in puntos]}
              for m, puntos in conteos.items() if m not in chicas]
    if chicas:
        series.append({"id": OTRAS_MARCAS, "nombre": NOMBRE_OTRAS_MARCAS,
                       "puntos": [celda(sum(conteos[m][i] for m in chicas)) for i in range(len(tiempos))]})
    return series


def _crudo_serie(crudo: dict, regimenes: list[str], nombres: dict[str, str]
                 ) -> tuple[list[tuple[str, str, bool]], dict[str, list[int]]]:
    """(tiempos, marca → conteo por tiempo) de una serie por día: `crudo` es régimen → día → {completa, marcas}."""
    tiempos = [(dia, rid, bool(p["completa"])) for rid in regimenes for dia, p in sorted(crudo.get(rid, {}).items())]
    marcas = list(nombres)
    for rid in regimenes:
        for p in crudo.get(rid, {}).values():
            marcas += [m for m in p["marcas"] if m not in marcas]
    return tiempos, {m: [int(crudo[rid][dia]["marcas"].get(m, 0)) for dia, rid, _ in tiempos] for m in marcas}


def _bajar(tiempos: list[tuple[str, str, bool]], conteos: dict[str, list[int]], regimenes: list[str]
           ) -> tuple[list[tuple[str, str, bool]], dict[str, list[int]]]:
    """Un punto por régimen: `t` = su primer día; el punto, la suma de los conteos diarios."""
    nuevos = [(next(d for d, r, _ in tiempos if r == rid), rid, all(c for _, r, c in tiempos if r == rid))
              for rid in regimenes if any(r == rid for _, r, _ in tiempos)]
    return nuevos, {m: [sum(puntos[i] for i, (_, r, _) in enumerate(tiempos) if r == rid) for _, rid, _ in nuevos]
                    for m, puntos in conteos.items()}


def _series(crudos: dict[str, dict], regimenes: list[str], nombres: dict[str, str]) -> tuple[dict, dict]:
    """(bloques, datos para la nota) de las series por día (`marcas_por_dia` y `consulta_2`). Las marcas chicas y la
    bajada a régimen se deciden una vez para los dos bloques (auditoría I3 c): con dos lecturas distintas, una marca
    fuera de «Otras marcas» en un bloque y dentro en el otro se despejaba restando las dos «Otras»."""
    leidos = {b: _crudo_serie(c, regimenes, nombres) for b, c in crudos.items()}
    tiempos = next(iter(leidos.values()))[0]
    if any(t != tiempos for t, _ in leidos.values()):
        raise ValueError("marcas_por_dia y consulta_2 no traen los mismos días")
    marcas = list(dict.fromkeys(m for _, conteos in leidos.values() for m in conteos))
    leidos = {b: (t, {m: conteos.get(m, [0] * len(t)) for m in marcas}) for b, (t, conteos) in leidos.items()}

    def armadas(datos):
        chicas = set().union(*(_chicas(t, c) for t, c in datos.values()))
        return {b: _agrupar_marcas(t, c, nombres, chicas) for b, (t, c) in datos.items()}

    series = armadas(leidos)
    completos = {rid: sum(c for _, r, c in tiempos if r == rid) for rid in regimenes}
    info = {"dias": len(tiempos), "completos": completos, "bajada": False}
    if any(_pct(*_ocultos(v for s in ss for v in s["puntos"])) > 50 for ss in series.values()):
        info["bajada"] = True
        leidos = {b: _bajar(t, c, regimenes) for b, (t, c) in leidos.items()}
        series = armadas(leidos)
    bloques = {b: {"tiempos": [{"t": d, "regimen": r, "completa": c} for d, r, c in leidos[b][0]],
                   "series": series[b]} for b in crudos}
    return bloques, info


# --- consultas 1 y 3 -------------------------------------------------------------------------------------------

def _consulta_1(r: Resultados, revision: list[dict]) -> tuple[dict, dict]:
    res = resumen_campanas(r.consulta_1, minimo=3, por="senales", revision=revision)
    partes, total = _desglose({x["rango"]: x["n"] for x in res["por_tamano"]}, "consulta_1.por_tamano")
    por_marca = []
    for x in sorted(res["por_marca"], key=lambda x: x["marca"]):  # por id, no por conteo (auditoría I2)
        n = celda(x["n"])
        if not _entero(total) and _entero(n) and n >= CELDA_MINIMA:
            n = SUPRIMIDA  # cada candidato trae una marca: un n visible acota el total oculto (auditoría I3 b)
        publicable = _entero(n) and x["n"] >= CELDA_MINIMA
        por_marca.append({"marca": x["marca"], "n": n,
                          "mediana_dominios": x["mediana_dominios"] if publicable else None,
                          "mediana_duracion_dias": x["mediana_duracion_dias"] if publicable else None})
    grandes = [c for c in r.consulta_1 if c.dominios > UMBRAL_REVISION]
    revisados = {v["tamano_revisado"] for v in revision}
    revisado = bool(grandes) and all(c.dominios in revisados for c in grandes)
    bloque = {"total": total, "por_tamano": [{"rango": k, "n": v} for k, v in partes.items()],
              "por_marca": por_marca, "componente_mayor": celda(res["componente_mayor"]),
              "excluidos_por_revision": celda(res["excluidos_por_revision"]), "revisado_a_mano": revisado}
    return bloque, {"grandes": len(grandes)}


def _orden_ca(ca: str) -> tuple:
    return (ca in (OTRAS, SIN_MAPA), ca == SIN_MAPA, normalizar(ca), ca)


def _consulta_3(r: Resultados) -> tuple[list[dict], dict[str, Conteo]]:
    """Renglones de la consulta 3 y el total publicado de cada régimen. Las CA con 1 a 4 certificados con señal se
    juntan en «Otras» si son dos o más (su tasa no es la de ninguna CA: sale null)."""
    filas, totales = [], {}
    for rid in [x.id for x in r.regimenes]:
        propias = [f for f in r.consulta_3 if f.regimen == rid]
        chicas = [f for f in propias if 0 < f.senales < CELDA_MINIMA]
        juntar = len(chicas) >= 2
        renglones = {f.ca: (f.senales, f.entradas, f.por_millon) for f in propias if not (juntar and f in chicas)}
        if juntar:
            renglones[OTRAS] = (sum(f.senales for f in chicas), sum(f.entradas for f in chicas), None)
        if not renglones:
            continue
        partes, totales[rid] = _desglose({ca: v[0] for ca, v in renglones.items()}, "consulta_3")
        if not partes:  # el total oculto del régimen despejaría sus renglones: salen sin renglones
            continue
        # por nombre, con «Otras» y sin_mapa al final: el orden por conteo acotaba una celda oculta entre sus
        # vecinas (auditoría I2)
        for ca, (_, entradas, por_millon) in sorted(renglones.items(), key=lambda x: _orden_ca(x[0])):
            filas.append({"regimen": rid, "ca": ca, "senales": partes[ca], "entradas": entradas,
                          "por_millon": por_millon if _entero(partes[ca]) else None})
    return filas, totales


# --- mapa ------------------------------------------------------------------------------------------------------

def _ocultar_fila(f: dict) -> None:
    """Oculta el total de una entidad para la relación nacional; si sus dos niveles se ven, oculta también uno (el
    que no es 0, o el menor), para que la suma no devuelva el total."""
    f["total"], f["por_100k"] = SUPRIMIDA, None
    n1, n2 = f["nivel1"], f["nivel2"]
    if _entero(n1) and _entero(n2):
        clave = "nivel2" if n1 == 0 or (n2 != 0 and n2 <= n1) else "nivel1"
        f[clave] = SUPRIMIDA


def _mini_mapa(filas: list[dict], sin_estado: Conteo, senales: Conteo, servicio: dict[str, Conteo],
               con_servicio: Conteo) -> dict:
    """Lo que `despejes` necesita para revisar el mapa con sus dos KPI."""
    return {"kpis": [{"id": "senales", "valor": senales}, {"id": "senales_con_servicio", "valor": con_servicio}],
            "estados": {"filas": filas, "sin_estado": sin_estado,
                        "por_servicio": [{"servicio": k, "n": v} for k, v in servicio.items()]}}


def _estados(r: Resultados, poblacion: dict[str, int]) -> tuple[dict, Conteo]:
    m = r.estados
    filas, reales = [], []
    for f in m.filas:
        filas.append({"cve": f.cve, "nombre": f.nombre, **fila(f.nivel1, f.nivel2, poblacion[f.cve])})
        reales.append(f.nivel1 + f.nivel2)
    sin_estado = {"valor": celda(m.sin_estado)}
    reales.append(m.sin_estado)
    total = celda(sum(reales))

    def publicado(i: int) -> Conteo:
        return filas[i]["total"] if i < len(filas) else sin_estado["valor"]

    def ocultar(i: int) -> None:
        if i < len(filas):
            _ocultar_fila(filas[i])
        else:
            sin_estado["valor"] = SUPRIMIDA

    def limites() -> dict[int, tuple[float, float]]:
        """El total oculto de una fila vale lo que dejan sus dos niveles publicados (auditoría C1): dos «<5» dan
        de 2 a 8, no de 1 a 4; un «<5» y una «x», de 6 en adelante."""
        salida = {}
        for i, f in enumerate(filas):
            if not _entero(f["total"]):
                (a, b), (c, d) = rango(f["nivel1"]), rango(f["nivel2"])
                salida[i] = (a + c, b + d)
        return salida

    if _entero(total):
        while True:
            visibles = sorted((publicado(i), i) for i in range(len(reales))
                              if _entero(publicado(i)) and publicado(i) >= CELDA_MINIMA)
            # `despejadas` supone que cada «x» es la menor de las celdas grandes: una «x» que ya venía de su fila
            # y vale más que la menor visible obliga a ocultar esa visible también.
            mayor_x = max((reales[i] for i in range(len(reales)) if publicado(i) == SUPRIMIDA), default=0)
            if visibles and visibles[0][0] < mayor_x:
                ocultar(visibles[0][1])
                continue
            if not despejadas(total, [publicado(i) for i in range(len(reales))], limites()):
                break
            if not visibles:
                total = SUPRIMIDA
                break
            ocultar(visibles[0][1])
    if not _entero(total) and despejes({"kpis": [{"id": "senales", "valor": total}],
                                        "estados": {"filas": filas, "sin_estado": sin_estado["valor"]}}):
        # el KPI oculto acota las filas hasta despejarlas (cuatro señales o menos en todo el mapa); vaciar las filas
        # no basta, porque `sin_estado` siempre se publica y la relación lo despejaría
        raise PatronLegible("estados")
    servicio, total_servicio = _desglose(m.por_servicio, "estados.por_servicio")
    if despejes(_mini_mapa(filas, sin_estado["valor"], total, servicio, total_servicio)):
        # quien supone «todo nivel 2 trae servicio» acota los nivel 2 ocultos con el KPI (auditoría I3 d): el KPI sale
        # «x» y su desglose vacío; si el KPI ya era «<5», no hay cómo
        if not (_entero(total_servicio) and total_servicio >= CELDA_MINIMA):
            raise PatronLegible("estados.por_servicio")
        servicio, total_servicio = {}, SUPRIMIDA
        if despejes(_mini_mapa(filas, sin_estado["valor"], total, servicio, total_servicio)):
            raise PatronLegible("estados.por_servicio")
    estatal, total_estatal = _desglose(m.gobmx_estatal, "estados.gobmx_estatal")
    bloque = {"fuente_poblacion": FUENTE_POBLACION, "filas": filas, "sin_estado": sin_estado["valor"],
              "por_servicio": [{"servicio": k, "n": v} for k, v in servicio.items()],
              "gobmx_estatal": [{"cve": k, "n": v} for k, v in estatal.items()]}
    return bloque, {"senales": total, "senales_con_servicio": total_servicio,
                    "subdominios_gobmx_estatal": total_estatal}


# --- consulta 4 (André, 13-dic: solo las dependencias con dominio revisado) ------------------------------------

def gasto_sin_revisar(filas: Iterable[FilaQ4], contratos: Iterable[dict]) -> GastoTI | None:
    """El gasto de TI de las dependencias APF sin dominio revisado, juntas: contratos, proveedores DISTINTOS (un
    proveedor que gana en dos de ellas cuenta una vez: la suma de los de cada renglón contaría de más), proveedores
    con contratos en pesos y monto. Sale del oráculo `consultas.gasto_ti` sobre los contratos limpios (`clave`,
    `rfc`, `importe_mxn`) de esas claves. None si no hay dependencias fuera de la tabla.

    Lanza ValueError si los contratos o el monto no cuadran con los renglones del grafo (los limpios no son los que
    se cargaron): sin eso, el renglón mezclaría dos corridas."""
    claves = {f.clave: f for f in filas if f.dominios_revisados == 0 and f.clave != SIN_DEPENDENCIA_CLAVE}
    if not claves:
        return None
    propios = [{**c, "clave": "grupo", "siglas": "", "dependencia": SIN_REVISAR}
               for c in contratos if c["clave"] in claves]
    limpio = gasto_ti(propios).get("grupo") or GastoTI("", SIN_REVISAR, 0, 0, 0, Decimal(0))
    del_grafo = sum(f.contratos_ti for f in claves.values())
    importe = sum((f.monto_ti_mxn for f in claves.values()), Decimal(0))
    # el grafo guarda el importe como float: cada suma por dependencia puede traer menos de un centavo de error
    if limpio.contratos != del_grafo or abs(limpio.monto_mxn - importe) > CENTAVO * (len(claves) + 1):
        raise ValueError("los contratos limpios no cuadran con la consulta 4 (dependencias sin dominio revisado)")
    return GastoTI("", SIN_REVISAR, del_grafo, limpio.proveedores, limpio.proveedores_mxn, importe)


def _consulta_4(r: Resultados, sin_revisar: GastoTI | None) -> tuple[list[dict], dict[str, Conteo], dict]:
    """Renglones públicos de la consulta 4, sus dos totales (KPI) y datos para la nota.

    - Solo las dependencias APF con al menos un dominio revisado, por nombre (el orden no depende de los conteos, así
      no deja acotar una celda oculta entre sus vecinas). Siglas vacías → null.
    - Las que no tienen dominio revisado van juntas en «Dependencias sin dominio revisado»: sus contratos, sus
      proveedores distintos y su monto, con los subdominios en null (nadie buscó sus dominios: 0 diría «no creó
      subdominios»). Así los contratos siguen sumando el KPI sin publicar un 0 que no se midió.
    - «Sin dependencia asignada» al final, con sus subdominios y sin contratos.
    - Subdominios y contratos pasan por `grupo` contra su KPI; proveedores por `celda`; el monto sale con 5 o más
      proveedores con contratos en pesos (otra moneda no aporta al monto)."""
    filas = r.consulta_4
    revisadas = sorted((f for f in filas if f.dominios_revisados > 0 and f.clave != SIN_DEPENDENCIA_CLAVE),
                       key=lambda f: (normalizar(f.dependencia), f.clave))
    fuera = [f for f in filas if f.dominios_revisados == 0 and f.clave != SIN_DEPENDENCIA_CLAVE]
    sin_dep = next((f for f in filas if f.clave == SIN_DEPENDENCIA_CLAVE), None)
    if fuera and sin_revisar is None:
        raise ValueError("falta el gasto de las dependencias sin dominio revisado (proveedores distintos, de los "
                         "contratos limpios)")
    renglones: list[tuple[str, dict]] = []  # (clave interna, renglón crudo)
    for f in revisadas:
        renglones.append((f.clave, {"dependencia": f.dependencia, "siglas": f.siglas or None, "sub": f.subdominios,
                                    "contratos": f.contratos_ti, "prov": f.proveedores_ti,
                                    "monto": monto(f.monto_ti_mxn, f.proveedores_ti_mxn)}))
    if fuera:
        g = sin_revisar
        renglones.append(("__sin_revisar", {"dependencia": SIN_REVISAR, "siglas": None, "sub": None,
                                            "contratos": g.contratos, "prov": g.proveedores,
                                            "monto": monto(g.monto_mxn, g.proveedores_mxn)}))
    if sin_dep is not None:
        renglones.append((SIN_DEPENDENCIA_CLAVE, {"dependencia": SIN_DEPENDENCIA, "siglas": None,
                                                  "sub": sin_dep.subdominios, "contratos": sin_dep.contratos_ti,
                                                  "prov": sin_dep.proveedores_ti,
                                                  "monto": monto(sin_dep.monto_ti_mxn, sin_dep.proveedores_ti_mxn)}))
    sub, total_sub = _desglose({k: x["sub"] for k, x in renglones if x["sub"] is not None},
                               "consulta_4.subdominios")
    contratos, total_contratos = _desglose({k: x["contratos"] for k, x in renglones}, "consulta_4.contratos_ti")
    if renglones and (not contratos or (total_sub != 0 and not sub)):
        raise PatronLegible("consulta_4")  # no hay cómo vaciar una columna sin vaciar la tabla
    salida = []
    for k, x in renglones:
        prov = celda(x["prov"])
        if contratos[k] == SUPRIMIDA and _entero(prov) and prov >= CELDA_MINIMA:
            prov = SUPRIMIDA  # proveedores ≤ contratos: 6 proveedores visibles dejaban la «x» en 6 o más (I3 a)
        salida.append({"dependencia": x["dependencia"], "siglas": x["siglas"],
                       "subdominios": sub[k] if x["sub"] is not None else None, "contratos_ti": contratos[k],
                       "proveedores_ti": prov,
                       "monto_ti_mxn": x["monto"] if _entero(prov) and prov >= CELDA_MINIMA else None})
    info = {"revisadas": len(revisadas), "fuera": len(fuera)}
    return salida, {"subdominios_gobmx": total_sub, "contratos_ti": total_contratos}, info


def _celdas_q4(filas: list[dict]) -> list[object]:
    """Celdas que podrían publicarse: subdominios (menos el null del renglón sin revisar, que no se midió),
    contratos, proveedores y los montos de los renglones con contratos."""
    return [*(f["subdominios"] for f in filas if f["dependencia"] != SIN_REVISAR),
            *(f["contratos_ti"] for f in filas), *(f["proveedores_ti"] for f in filas),
            *(f["monto_ti_mxn"] for f in filas if f["contratos_ti"] != 0)]


# --- consulta 5 (D40 opción 1: solo nacional; dos conjuntos que no se traslapan) ---------------------------------

FRASE_MONTO = "menos de 5 proveedores; no se publica el monto"
NOMBRE_CONJUNTO = {"ti": "Contratos APF de TI", "fuera_ti": "Contratos APF fuera de TI"}


def _consulta_5(r: Resultados) -> list[dict]:
    """Los renglones crudos, cada uno con su conjunto. Ninguno es la unión de los dos conjuntos ni hay total de un
    conjunto: cada celda pasa sola por `celda`. El monto sale con 5 o más proveedores con contratos en pesos; la
    proporción del gasto en TI, solo en el conjunto de TI y solo si el monto sale."""
    if r.consulta_5 is None:
        return []
    salida = []
    for f in r.consulta_5.filas:
        contratos, prov = celda(f.contratos), celda(f.proveedores)
        importe = monto(f.monto_mxn, f.proveedores_mxn) if _entero(prov) and prov >= CELDA_MINIMA else None
        proporcion = None
        if f.conjunto == "ti" and importe is not None and f.gasto_ti_mxn:
            proporcion = round(float(f.monto_mxn / f.gasto_ti_mxn), 4)
        salida.append({"dependencia": f.dependencia, "conjunto": f.conjunto, "situacion": f.situacion,
                       "momento": f.momento, "contratos": contratos, "proveedores": prov, "monto_mxn": importe,
                       "proporcion_gasto_ti": proporcion})
    return salida


def _celdas_q5(filas: list[dict]) -> list[object]:
    """Contratos y proveedores siempre; monto solo con contratos; proporción solo en TI y con contratos."""
    return [*(f["contratos"] for f in filas), *(f["proveedores"] for f in filas),
            *(f["monto_mxn"] for f in filas if f["contratos"] != 0),
            *(f["proporcion_gasto_ti"] for f in filas if f["conjunto"] == "ti" and f["contratos"] != 0)]


# --- fuentes ---------------------------------------------------------------------------------------------------

NOMBRES_FUENTES = {
    "69b": ("lista69b", "Listado completo del artículo 69-B del Código Fiscal de la Federación, SAT, con las fechas "
                        "de publicación en el DOF"),
    **{f"contratos_{a}": (f"contratos_{a}", f"Contratos de la Administración Pública Federal {a}, "
                                            f"{'CompraNet' if a < 2025 else 'ComprasMX'}, datos abiertos")
       for a in (2023, 2024, 2025, 2026)},
}


def fuentes_de(manifiesto: Path, corte_69b: date) -> list[dict]:
    """`fuentes` del contrato: la 69-B y los contratos de 2023 a 2026, por nombre y nunca por dirección (la del
    manifiesto no sale). Cada una con su última descarga (`descargas.ultima`, la misma que usó la limpieza) y su
    sha256. El corte de la 69-B es el de su preámbulo; el de los contratos, el día de la descarga (son datos abiertos
    que se actualizan sin fecha de corte). Lanza KeyError si una falta en el manifiesto."""
    from procesamiento.descargas import ultima

    salida = []
    for nombre, (id_, texto) in NOMBRES_FUENTES.items():
        d = ultima(nombre, manifiesto)
        descargado = datetime.fromisoformat(d.fecha)
        salida.append({"id": id_, "nombre": texto,
                       "corte": (corte_69b if nombre == "69b" else descargado.astimezone(timezone.utc).date())
                       .isoformat(), "descargado": _z(descargado), "sha256": d.sha256})
    return salida


# --- notas -----------------------------------------------------------------------------------------------------

def _nota_q4(r: Resultados, info: dict, revisadas_catalogo: int) -> str:
    v = r.ventana_gob_mx
    if not r.consulta_4:
        return ("Subdominios de gob.mx con certificado nuevo por dependencia, frente a sus contratos de TI: sin "
                "renglones en esta corrida.")
    return (f"Subdominios de gob.mx con certificado nuevo en la ventana (del {str(v.get('desde', ''))[:10]} al "
            f"{str(v.get('hasta', ''))[:10]}), por dependencia de la APF, junto a sus contratos de TI de 2023 a 2026. "
            "Las dos cifras van juntas, nunca como cociente: la ventana es de semanas y el gasto, de cuatro años. "
            f"La tabla trae solo las {info['revisadas']} dependencias de la APF con al menos un dominio revisado: el "
            f"equipo revisó a mano {revisadas_catalogo} filas del catálogo de dominios de gob.mx (de la APF y de los "
            "gobiernos estatales). Sus subdominios son los de sus dominios revisados, sin el comodín y cada uno una "
            "vez. Las dependencias fuera de la tabla no tienen dominio revisado: sus contratos de TI van juntos en "
            f"{SIN_REVISAR} ({celda(info['fuera'])} dependencias), con los subdominios en blanco (no revisado), "
            "porque nadie buscó sus dominios y un 0 diría que no crearon ninguno. Sin dependencia asignada son los "
            "subdominios de dominios de gob.mx sin fila revisada: sobre todo organismos municipales y estatales, y "
            "dependencias federales sin revisar; no lleva contratos. Los subdominios de los gobiernos estatales "
            "van en la capa aparte del mapa. Proveedores: personas morales distintas (un contrato de persona física "
            "no tiene proveedor). El monto, en pesos, solo se publica con 5 o más proveedores con contratos en "
            "pesos; los contratos en otra moneda se cuentan pero no se suman. No tener subdominios propios no "
            "indica ninguna irregularidad.")


def _nota_q5(r: Resultados) -> str:
    c = r.consulta_5
    if c is None:
        return ("Gasto en contratos con proveedores (personas morales) listados en la 69-B: sin renglones en esta "
                "corrida.")
    nulo = all(f.contratos == 0 for f in c.filas if f.conjunto == "ti")
    texto = ("Gasto en contratos de la APF de 2023 a 2026 con proveedores (personas morales) que aparecen en el "
             "listado del artículo 69-B del Código Fiscal de la Federación, solo la cifra nacional, en dos conjuntos "
             f"que no se traslapan: {NOMBRE_CONJUNTO['ti']} y {NOMBRE_CONJUNTO['fuera_ti']}. ")
    if nulo:
        texto += ("En el conjunto de TI no hubo ningún contrato con un proveedor definitivo o presunto del "
                  "listado: es un resultado nulo, y se publica como tal. ")
    texto += ("Definitivo: el proveedor tiene una publicación como definitivo y ninguna como desvirtuado ni como "
              "sentencia favorable; los que tienen Desvirtuado o Sentencia Favorable no cuentan. Presunto va aparte: "
              "presunto no es definitivo. Antes y después comparan la fecha del contrato (la de firma o, si falta, "
              "la de inicio) con la del listado (para el definitivo, su publicación en el DOF o, si falta, en la "
              "página del SAT; para el presunto, la de la presunción): describen fechas, nada más, y el listado "
              "puede estar impugnado. Sin fecha: el proveedor no tiene fecha de listado. El cruce es solo por RFC "
              "exacto y cubre solo personas morales: "
              f"{celda(c.contratos_ti_sin_rfc)} contratos de TI no llevan RFC ni nombre (persona física o RFC no "
              "válido) y no se cruzan. Proveedores: personas morales distintas en cada renglón. El monto, en pesos, "
              f"sale solo con 5 o más proveedores con contratos en pesos; si no, {FRASE_MONTO}. La proporción del "
              "gasto en TI (el monto entre todo el gasto en TI de la APF en esos años) solo va en el conjunto de TI "
              "y sale en blanco si el monto no se publica.")
    return texto


def _rebajas(lim: dict) -> str:
    llave = int(lim.get("rebajadas_por_llave_compartida", 0))
    gob = int(lim.get("rebajadas_por_gobmx", 0))
    previas = int(lim.get("por_nivel", {}).get("senal", 0)) + llave + gob
    return (f"Recuento: de {celda(previas)} filas que el detector marcó con nivel señal, {celda(llave)} se contaron "
            "como mención porque llegaban al umbral solo por una llave usada por más de 10 dominios con señal "
            f"(llaves así: {celda(int(lim.get('llaves_compartidas', 0)))}; son infraestructura compartida, como un "
            "hosting), y "
            f"{celda(gob)} porque su certificado también trae un nombre real bajo gob.mx (probablemente oficial). "
            "Ninguna de ellas entra al grafo ni a los conteos de señales.")


def _periodo(r: Resultados) -> str:
    partes = [f"{x.id} del {x.desde.date().isoformat()} al {_z(x.hasta).replace('T', ' ').replace('Z', ' UTC')}"
              for x in r.regimenes if x.hasta is not None]
    return "; ".join(partes)


def _nota_serie(id_: str, info: dict, r: Resultados) -> str:
    completos = info["completos"]
    texto = (f"Dominios con señal por marca y por día UTC, dentro de cada régimen del detector ({_periodo(r)}): "
             f"{info['dias']} días, {sum(completos.values())} completos. Un dominio con dos marcas cuenta en las dos, "
             f"así que las series no suman el total y este bloque no publica total. {DETECTADO_EN} Ninguna serie une "
             "dos regímenes del detector. Las marcas con menos de 5 dominios en más de la mitad de los días van "
             f"juntas en {NOMBRE_OTRAS_MARCAS}. {LAG}")
    if id_ == "consulta_2":
        texto += " Sale de Cassandra y cuenta lo mismo que marcas_por_dia."
        if completos and min(completos.values()) < DIAS_TENDENCIA:
            texto += (f" Con {min(completos.values())} días completos en el régimen no alcanza para hablar de "
                      "tendencia.")
    if info["bajada"]:
        texto += (" Más de la mitad de las celdas diarias quedaban ocultas, así que la serie baja a un punto por "
                  "régimen: la suma de sus conteos diarios (un dominio con certificados en dos días cuenta dos "
                  "veces).")
    return texto


def _notas(r: Resultados, doc: dict, info: dict) -> dict[str, str]:
    lim = r.limpieza
    q1 = doc["consulta_1"]
    revision = ("Ningún grupo pasó de 200 dominios con señal, así que no hizo falta revisión a mano."
                if not info["c1"]["grandes"] else
                f"Los grupos de más de 200 dominios con señal se revisaron a mano; los que resultaron artefacto salen "
                f"de los conteos ({q1['excluidos_por_revision']}).")
    senales = next(k["valor"] for k in doc["kpis"] if k["id"] == "senales")
    v = r.ventana_gob_mx
    return {
        "kpis": (f"Señales: {senales} dominios distintos con nivel señal, cada uno una vez (es el total del mapa). Se "
                 f"leyeron {celda(int(lim.get('filas', 0)))} filas de señales ({_periodo(r)}). {_rebajas(lim)} Las "
                 "menciones van aparte y no suman a las señales. Entradas, faltantes y errores de lectura son "
                 "métricas de operación y no se suprimen. Qué fracción de las señales viene de la regla marca_token "
                 "con un solo indicio no se midió en esta corrida."),
        "validacion": ("Precisión no medida: todavía no hay una muestra de señales etiquetada a mano. Cuando la haya, "
                       "este bloque dará la precisión en K con su intervalo de Wilson al 95 %."),
        "marcas_por_dia": _nota_serie("marcas_por_dia", info["marcas_por_dia"], r),
        "consulta_1": ("Candidatos a campaña: grupos de 3 o más dominios con señal que comparten certificado o llave. "
                       "La unidad de tamaño es el dominio con señal: los demás nombres del mismo certificado unen "
                       "pero no cuentan. Una llave usada por más de 10 dominios con señal no une (es infraestructura "
                       "compartida, no un operador), y un certificado con más de 10 dominios distintos tampoco. "
                       f"{_rebajas(lim)} {revision} Las medianas solo se publican con 5 o más candidatos a campaña "
                       "en la marca. Un grupo de candidatos a campaña no prueba que haya una sola persona detrás."),
        "consulta_2": _nota_serie("consulta_2", info["consulta_2"], r),
        "consulta_3": ("Certificados con señal por autoridad certificadora y por millón de entradas de esa autoridad "
                       f"en los logs leídos, en cada régimen ({_periodo(r)}). La tasa es aproximada: el numerador "
                       "sale del grafo y el denominador de Cassandra, leídos en momentos un poco distintos, y el "
                       "denominador aproxima los certificados distintos de la autoridad (el conteo mayor entre los "
                       "dos operadores de log y entre precertificados y certificados finales, sumando los tramos de "
                       "vencimiento), así que el orden entre tasas parecidas no es firme. La tasa sale null con "
                       "menos de 100 mil entradas o si su conteo está oculto. Las autoridades con menos de 5 "
                       "certificados con señal se juntan en Otras; sin_mapa son emisores que todavía no tienen nombre "
                       f"público. Ojo: {FRASE_Q3}."),
        "consulta_4": _nota_q4(r, info["c4"], info["catalogo_revisado"]),
        "consulta_5": _nota_q5(r),
        "estados": ("El mapa dice a qué estado apuntan las señales, no desde dónde operan ni dónde hay víctimas. "
                    "Nivel 1: la señal imita un dominio oficial estatal. Nivel 2: el nombre trae un estado junto con "
                    f"un servicio estatal. Las demás ({doc['estados']['sin_estado']}) quedan sin estado. Cada dominio "
                    "cuenta una vez. Junto al mapa va el desglose por servicio estatal, que se lee aunque el nivel 1 "
                    "salga casi vacío. Los subdominios nuevos de gobiernos estatales en gob.mx van en una capa aparte "
                    f"(ventana del {v.get('desde', '')[:10]} al {v.get('hasta', '')[:10]}): no son señales y no se "
                    f"suman al mapa. Tasa por 100 mil habitantes; fuente de la población: {FUENTE_POBLACION}."),
    }


def _llanas(ruta: Path) -> dict[str, str]:
    """La capa de lenguaje llano que André eligió para cada nota (`notas_llanas.yaml`; `elegida: null` = ninguna)."""
    if not ruta.exists():
        return {}
    datos = yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}
    salida = {}
    for id_, entrada in datos.items():
        elegida = (entrada or {}).get("elegida")
        if elegida is not None:
            salida[id_] = str(entrada["opciones"][int(elegida) - 1]).strip()
    return salida


# --- armado ----------------------------------------------------------------------------------------------------

def _filas_revisadas(ruta: Path = DEPENDENCIAS) -> int:
    """Filas que André revisó a mano en el catálogo de dependencias (D31)."""
    if not ruta.exists():
        return 0
    with ruta.open(newline="", encoding="utf-8") as f:
        return sum(x.get("estado_revision") == "revisado" for x in csv.DictReader(f))


def _nombres_marcas(cat) -> dict[str, str]:
    if cat is None:
        from deteccion.catalogo import cargar_catalogo

        cat = cargar_catalogo()
    return {m.id: m.nombre for m in cat.marcas}


def armar(r: Resultados, meta: Meta, poblacion: dict[str, int], preguntas: dict[str, str], *,
          revision: list[dict] | None = None, notas_llanas: Path = NOTAS_LLANAS, validacion: dict | None = None,
          cat=None, sin_revisar: GastoTI | None = None, fuentes: list[dict] | None = None,
          catalogo_revisado: int | None = None) -> dict:
    """El documento del contrato, ya suprimido. `revision` = los veredictos de D32 (por omisión, los del archivo
    versionado). `validacion` (D41) queda en None mientras no haya muestra etiquetada. `sin_revisar` = el gasto de
    las dependencias sin dominio revisado (`gasto_sin_revisar`, desde los limpios); hace falta si la consulta 4 trae
    alguna. `fuentes` = el bloque `fuentes` (`fuentes_de`). `catalogo_revisado` = filas revisadas del catálogo de
    dependencias, para la nota de la consulta 4 (por omisión, las del archivo versionado)."""
    revision = cargar_revision(REVISION) if revision is None else list(revision)
    nombres = _nombres_marcas(cat)
    rids = [x.id for x in r.regimenes]
    info: dict = {}
    series, info_series = _series({"marcas_por_dia": r.marcas_por_dia, "consulta_2": r.consulta_2}, rids, nombres)
    marcas_por_dia, consulta_2 = series["marcas_por_dia"], series["consulta_2"]
    info["marcas_por_dia"] = info["consulta_2"] = info_series
    consulta_1, info["c1"] = _consulta_1(r, revision)
    consulta_3, totales_q3 = _consulta_3(r)
    estados, totales = _estados(r, poblacion)
    consulta_4, totales_q4, info["c4"] = _consulta_4(r, sin_revisar)
    consulta_5 = _consulta_5(r)
    info["catalogo_revisado"] = _filas_revisadas() if catalogo_revisado is None else catalogo_revisado
    hasta_corrida = r.ventana_gob_mx.get("hasta")
    niveles = sorted(n for n, c in (r.limpieza.get("por_nivel") or {}).items() if c) or ["senal"]
    regimenes = [{"id": x.id, "desde": _z(x.desde),
                  "hasta": None if x.hasta is None or _z(x.hasta) == hasta_corrida else _z(x.hasta),
                  "detector_version": x.detector_version, "logs": len(x.logs), "niveles": niveles,
                  "senales": totales_q3.get(x.id, 0)} for x in r.regimenes]
    cob = r.cobertura.values()
    kpis = [
        {"id": "senales", "nombre": "Dominios con señal", "valor": totales["senales"], "unidad": "dominios"},
        {"id": "menciones", "nombre": "Dominios con mención", "valor": celda(int(r.menciones.get("dominios", 0))),
         "unidad": "dominios"},
        {"id": "entradas", "nombre": "Entradas de CT leídas",
         "valor": sum(int(c["esperados"]) - int(c["faltantes"]) for c in cob), "unidad": "entradas"},
        {"id": "faltantes", "nombre": "Entradas faltantes", "valor": sum(int(c["faltantes"]) for c in cob),
         "unidad": "entradas"},
        {"id": "parse_errors", "nombre": "Errores de lectura", "valor": sum(int(c["parse_errors"]) for c in cob),
         "unidad": "errores"},
        {"id": "senales_con_servicio", "nombre": "Señales con servicio estatal",
         "valor": totales["senales_con_servicio"], "unidad": "dominios"},
        {"id": "subdominios_gobmx_estatal", "nombre": "Subdominios estatales de gob.mx nuevos",
         "valor": totales["subdominios_gobmx_estatal"], "unidad": "subdominios"},
    ]
    if consulta_4:  # sin renglones de la consulta 4, sus KPI no salen
        kpis += [{"id": "subdominios_gobmx", "nombre": "Subdominios de gob.mx con certificado nuevo",
                  "valor": totales_q4["subdominios_gobmx"], "unidad": "subdominios"},
                 {"id": "contratos_ti", "nombre": "Contratos de TI de la APF, 2023 a 2026",
                  "valor": totales_q4["contratos_ti"], "unidad": "contratos"}]
    doc = {
        "version": VERSION_CONTRATO, "sintetico": meta.sintetico, "generado": _z(meta.generado),
        "fuente_commit": meta.fuente_commit, "regimenes": regimenes,
        "ventana_gob_mx": {"desde": r.ventana_gob_mx.get("desde"), "hasta": hasta_corrida, "zona": "UTC"},
        "fuentes": list(fuentes or []),
        "notas": [], "preguntas": {k: preguntas[k] for k in ("1", "2", "3", "4", "5")}, "kpis": kpis,
        "validacion": validacion, "marcas_por_dia": marcas_por_dia, "consulta_1": consulta_1,
        "consulta_2": consulta_2, "consulta_3": consulta_3, "consulta_4": consulta_4, "consulta_5": consulta_5,
        "estados": estados,
    }
    celdas = {
        "marcas_por_dia": [v for s in marcas_por_dia["series"] for v in s["puntos"]],
        "consulta_1": [consulta_1["total"], consulta_1["componente_mayor"], consulta_1["excluidos_por_revision"],
                       *(x["n"] for x in consulta_1["por_tamano"]),
                       *(v for x in consulta_1["por_marca"]
                         for v in (x["n"], x["mediana_dominios"], x["mediana_duracion_dias"]))],
        "consulta_2": [v for s in consulta_2["series"] for v in s["puntos"]],
        "consulta_3": [v for x in consulta_3 for v in (x["senales"], x["por_millon"])],
        "estados": [*(f[c] for f in estados["filas"] for c in ("nivel1", "nivel2", "total", "por_100k")),
                    estados["sin_estado"], *(x["n"] for x in estados["por_servicio"]),
                    *(x["n"] for x in estados["gobmx_estatal"])],
    }
    if consulta_4:
        celdas["consulta_4"] = _celdas_q4(consulta_4)
    if consulta_5:
        celdas["consulta_5"] = _celdas_q5(consulta_5)
    kpis += [{"id": f"celdas_ocultas_pct.{b}", "nombre": f"Celdas ocultas en {b}", "valor": _pct(*_ocultos(v)),
              "unidad": "por_ciento"} for b, v in celdas.items()]
    llanas = _llanas(notas_llanas)
    doc["notas"] = [{"id": id_, "texto": f"{llanas[id_]} {texto}" if id_ in llanas else texto}
                    for id_, texto in _notas(r, doc, info).items()]
    return doc


# --- reporte ---------------------------------------------------------------------------------------------------

def _tabla(encabezado: list[str], filas: Iterable[Iterable[object]]) -> list[str]:
    def texto(v):
        return "—" if v is None else str(v)

    return ([f"| {' | '.join(encabezado)} |", f"|{'---|' * len(encabezado)}"]
            + [f"| {' | '.join(texto(v) for v in f)} |" for f in filas] + [""])


def reporte(doc: dict) -> str:
    """El reporte Markdown de las consultas, armado solo desde el documento ya suprimido y validado."""
    notas = {n["id"]: n["texto"] for n in doc["notas"]}
    lineas = [f"# Consultas 1 a 5 y mapa por estado ({doc['generado'][:10]})", "",
              f"Contrato {doc['version']}; código {doc['fuente_commit']}; generado {doc['generado']}. Sale del "
              "archivo de agregados ya suprimido: «<5» = de 1 a 4; «x» = 5 o más, oculto para que no se despeje "
              "otra celda; «—» = no se publica.", "", "## Indicadores", ""]
    lineas += _tabla(["indicador", "valor", "unidad"], ((k["nombre"], k["valor"], k["unidad"]) for k in doc["kpis"]))
    lineas += [notas["kpis"], "", "## Candidatos a campaña (pregunta 1)", "", doc["preguntas"]["1"], ""]
    q1 = doc["consulta_1"]
    lineas += _tabla(["total", "componente mayor", "excluidos por revisión", "revisado a mano"],
                     [(q1["total"], q1["componente_mayor"], q1["excluidos_por_revision"],
                       "sí" if q1["revisado_a_mano"] else "no")])
    lineas += _tabla(["tamaño (dominios con señal)", "candidatos"], ((x["rango"], x["n"]) for x in q1["por_tamano"]))
    lineas += _tabla(["marca", "candidatos", "mediana de dominios", "mediana de días"],
                     ((x["marca"], x["n"], x["mediana_dominios"], x["mediana_duracion_dias"]) for x in q1["por_marca"]))
    lineas += [notas["consulta_1"], ""]
    for bloque, titulo in (("consulta_2", "Dominios con señal por marca, día a día (pregunta 2)"),
                           ("marcas_por_dia", "Marcas por día")):
        b = doc[bloque]
        lineas += [f"## {titulo}", ""]
        if bloque == "consulta_2":
            lineas += [doc["preguntas"]["2"], ""]
        lineas += _tabla(["serie", *(f"{t['t']}{'' if t['completa'] else ' (parcial)'}" for t in b["tiempos"])],
                         ([s["nombre"], *s["puntos"]] for s in b["series"]))
        lineas += [notas[bloque], ""]
    lineas += ["## Autoridades certificadoras (pregunta 3)", "", doc["preguntas"]["3"], ""]
    lineas += _tabla(["régimen", "CA", "certificados con señal", "entradas", "por millón"],
                     ((x["regimen"], x["ca"], x["senales"], x["entradas"], x["por_millon"]) for x in doc["consulta_3"]))
    lineas += _tabla(["régimen", "certificados con señal"], ((x["id"], x["senales"]) for x in doc["regimenes"]))
    lineas += [notas["consulta_3"], "", "## Mapa por estado", ""]
    e = doc["estados"]
    lineas += _tabla(["entidad", "nivel 1", "nivel 2", "total", "por 100 mil"],
                     ((f["nombre"], f["nivel1"], f["nivel2"], f["total"], f["por_100k"]) for f in e["filas"]))
    lineas += _tabla(["sin estado"], [(e["sin_estado"],)])
    lineas += _tabla(["servicio estatal", "señales"], ((x["servicio"], x["n"]) for x in e["por_servicio"]))
    lineas += _tabla(["entidad (clave)", "subdominios estatales de gob.mx"],
                     ((x["cve"], x["n"]) for x in e["gobmx_estatal"]))
    lineas += [notas["estados"], "", "## Subdominios de gob.mx y contratos de TI (pregunta 4)", "",
               doc["preguntas"]["4"], ""]
    lineas += _tabla(["dependencia", "siglas", "subdominios", "contratos de TI", "proveedores", "monto (MXN)"],
                     ((f["dependencia"], f["siglas"], "no revisado" if f["dependencia"] == SIN_REVISAR else
                       f["subdominios"], f["contratos_ti"], f["proveedores_ti"], f["monto_ti_mxn"])
                      for f in doc["consulta_4"]))
    lineas += [notas["consulta_4"], "", "## Proveedores en la lista 69-B (pregunta 5)", "", doc["preguntas"]["5"], ""]
    lineas += _tabla(["conjunto", "situación", "momento", "contratos", "proveedores", "monto (MXN)",
                      "proporción del gasto en TI"],
                     ((NOMBRE_CONJUNTO.get(f["conjunto"], f["conjunto"]), f["situacion"], f["momento"],
                       f["contratos"], f["proveedores"], f["monto_mxn"], f["proporcion_gasto_ti"])
                      for f in doc["consulta_5"]))
    lineas += [notas["consulta_5"], "", "## Validación del detector", "", notas["validacion"], ""]
    return "\n".join(lineas)


# --- prohibidos y vocabulario ----------------------------------------------------------------------------------

def _csvs(limpios: Path) -> list[Path]:
    return sorted(limpios.glob("*.csv")) if limpios.is_dir() else []


def _instituciones(limpios: Path, dependencias: Path) -> frozenset[str]:
    """Nombres normalizados de las instituciones compradoras (`contratos_ti.csv`) y de `dependencias_gobmx.csv`."""
    nombres = set()
    if (limpios / CONTRATOS_CSV).exists():
        with (limpios / CONTRATOS_CSV).open(newline="", encoding="utf-8") as f:
            nombres |= {normalizar(x.get("institucion") or "") for x in csv.DictReader(f)}
    if dependencias.exists():
        with dependencias.open(newline="", encoding="utf-8") as f:
            nombres |= {normalizar(x.get("nombre") or "") for x in csv.DictReader(f)}
    return frozenset(nombres - {""})


def prohibidos_de(limpios: Path, sesion, marcas: Iterable[str], *, dependencias: Path = DEPENDENCIAS,
                  privado: Path = PRIVADO) -> Prohibidos:
    """Todos los dominios de `ct.senales` (señales y menciones), y los RFC y nombres de proveedores de los CSV
    limpios. Los nombres van normalizados y sin vacíos. Un proveedor que se llama igual que una institución
    compradora sale de `nombres` (su RFC sigue prohibido); esa lista va solo a `privado/excepciones_nombres.txt`
    para que André apruebe la excepción."""
    from analisis.fugas import leer_limpios

    rfc, crudos = leer_limpios(limpios)
    nombres = frozenset(normalizar(n) for n in crudos) - {""}
    instituciones = _instituciones(limpios, dependencias)
    excepciones = _homonimos(nombres, instituciones)
    if excepciones:
        _escribir_privado(privado / "excepciones_nombres.txt", sorted(excepciones), privado)
    dominios = set()
    for marca in marcas:
        for f in sesion.execute("SELECT dominio FROM ct.senales WHERE marca = %s", (marca,)):
            if f.dominio:
                dominios.add(str(f.dominio).strip().strip(".").lower())
    return Prohibidos(dominios=frozenset(dominios), rfc=frozenset(r.strip().upper() for r in rfc),
                      nombres=nombres - excepciones, permitidos=instituciones)


def _homonimos(nombres: Iterable[str], instituciones: Iterable[str]) -> frozenset[str]:
    """Los proveedores que se llaman como una institución, comparados como compara la detección (`_palabras`: sin
    puntuación y con las letras sueltas juntas), no con `normalizar` (auditoría M4)."""
    claves = {_palabras(i) for i in instituciones}
    return frozenset(n for n in nombres if _palabras(n) in claves)


def vocabulario(emisores: Path, dependencias: Path, limpios: Path) -> dict[str, frozenset[str]]:
    """Vocabulario cerrado del real: el base, con las CA de `emisores` y las dependencias revisadas e instituciones
    compradoras (para las consultas 4 y 5)."""
    base = dict(vocabulario_base())
    base["ca"] = frozenset(nombre for _, nombre in leer_mapa(emisores).values())
    revisadas = cargar_dependencias(dependencias, solo_revisadas=True).values() if dependencias.exists() else []
    deps = set(base["dependencia"]) | {d.nombre for d in revisadas if d.nombre}
    siglas = set(base["siglas"]) | {d.siglas for d in revisadas if d.siglas}
    if (limpios / CONTRATOS_CSV).exists():
        with (limpios / CONTRATOS_CSV).open(newline="", encoding="utf-8") as f:
            for x in csv.DictReader(f):
                deps.add(x.get("institucion") or "")
                siglas.add(x.get("siglas") or "")
    base["dependencia"] = frozenset(deps - {""})
    base["siglas"] = frozenset(siglas - {""})
    return base


# --- CLI -------------------------------------------------------------------------------------------------------

def _escribir_privado(ruta: Path, lineas: Iterable[str], privado: Path) -> None:
    if not ruta.resolve().is_relative_to(privado.resolve()):
        raise ValueError(f"esto solo se escribe dentro de datos/privado/, no en {ruta}")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text("".join(f"{x}\n" for x in lineas), encoding="utf-8")


def _bloque(problema: str) -> tuple[str, str]:
    """(bloque, tipo) de un problema de `validar`, sin el valor (que `validar` nunca pone)."""
    if problema.startswith(("esquema:", "despeje:")):
        tipo, _, resto = problema.partition(": ")
        ruta = resto.removeprefix("$.").split(" ")[0]
    else:
        ruta, _, tipo = problema.rpartition(": ")
    return re.split(r"[.\[]", ruta, maxsplit=1)[0] or "documento", tipo


def _escribir_atomico(ruta: Path, texto: str) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    parcial = ruta.with_name(ruta.name + ".part")
    parcial.write_text(texto, encoding="utf-8")
    parcial.replace(ruta)


def main(argv: list[str] | None = None, *, sesion=None, raiz_privada: Path = PRIVADO) -> int:
    args = argparse.ArgumentParser(description="Arma, valida y escribe agregados.json desde los resultados crudos.")
    args.add_argument("--privado", type=Path, required=True, help="datos/privado/consultas.json")
    args.add_argument("--limpios", type=Path, default=raiz_privada / "limpios")
    args.add_argument("--commit", help="SHA de 40 hexadecimales del código (en la VM: \"$(cat VERSION_CODIGO)\")")
    args.add_argument("--salida", type=Path, default=SALIDA)
    args.add_argument("--reporte", type=Path,
                      help="reporte Markdown (por omisión pruebas/resultados/<día>-consultas.md)")
    args.add_argument("--sintetico", action="store_true",
                      help="ensayo sin commit ni prohibidos; sintetico: true; --salida y --reporte en datos/privado/")
    args.add_argument("--revision", type=Path, default=REVISION)
    args.add_argument("--preguntas", type=Path, default=PREGUNTAS)
    args.add_argument("--emisores", type=Path, default=EMISORES)
    args.add_argument("--dependencias", type=Path, default=DEPENDENCIAS)
    args.add_argument("--notas-llanas", type=Path, default=NOTAS_LLANAS)
    args.add_argument("--manifiesto", type=Path, default=MANIFIESTO,
                      help="manifiesto de descargas (fuentes: nombre, corte, fecha y sha256; nunca la dirección)")
    opciones = args.parse_args(argv)
    commit = opciones.commit or ""
    if not opciones.sintetico and (not _COMMIT.fullmatch(commit) or commit == COMMIT_SINTETICO):
        # cuarenta ceros es el commit del ensayo sintético: en un export real no dice qué código lo armó (M6)
        print("ALTO: falta --commit (40 hexadecimales, el de VERSION_CODIGO, no ceros); no se escribe nada",
              file=sys.stderr)
        return 1
    ahora = datetime.now(timezone.utc)  # la misma hora para `generado` y para el nombre del reporte
    destino = opciones.reporte or RESULTADOS / f"{ahora.date().isoformat()}-consultas.md"
    if opciones.sintetico and not all(_dentro(r, raiz_privada) for r in (opciones.salida, destino)):
        # un ensayo sintético no pisa publico/agregados.json ni deja un reporte en pruebas/resultados/ (M6)
        print(f"ALTO: con --sintetico, --salida y --reporte van dentro de {raiz_privada}; no se escribe nada",
              file=sys.stderr)
        return 1
    try:
        r = leer(opciones.privado)
        revision = cargar_revision(opciones.revision)
    except (OSError, ValueError) as error:
        print(f"ALTO: {type(error).__name__} al leer los resultados o la revisión", file=sys.stderr)
        return 1
    if revision_pendiente(r.consulta_1, opciones.revision):
        print(f"ALTO: D32: hay componentes de más de {UMBRAL_REVISION} dominios con señal sin veredicto en "
              f"{opciones.revision.name}; no se escribe nada", file=sys.stderr)
        return 1
    from deteccion.catalogo import cargar_catalogo

    cat = cargar_catalogo()
    if sesion is None:
        from ingesta.conexion import conectar

        sesion = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
    prohibidos = prohibidos_de(opciones.limpios, sesion, [m.id for m in cat.marcas],
                               dependencias=opciones.dependencias, privado=raiz_privada)
    vacios = [n for n in ("dominios", "rfc", "nombres") if not getattr(prohibidos, n)]
    if vacios and not opciones.sintetico:
        print(f"ALTO: conjunto de prohibidos vacío ({', '.join(vacios)}): sin él la prueba de fuga no prueba nada; "
              "no se escribe nada", file=sys.stderr)
        return 1
    excepciones = len(_homonimos(frozenset(normalizar(n) for n in _proveedores(opciones.limpios)),
                                 _instituciones(opciones.limpios, opciones.dependencias)))
    preguntas = {str(k): v for k, v in (yaml.safe_load(opciones.preguntas.read_text(encoding="utf-8")) or {}).items()}
    try:
        sin_revisar = gasto_sin_revisar(r.consulta_4, contratos_limpios(opciones.limpios))
    except ValueError as error:
        print(f"ALTO: {error}; no se escribe nada", file=sys.stderr)
        return 1
    corte = corte_69b(opciones.limpios)
    if corte is None and not opciones.sintetico:
        print("ALTO: los limpios no traen la fecha de corte de la 69-B (lista69b.csv); no se escribe nada",
              file=sys.stderr)
        return 1
    try:
        fuentes = [] if corte is None else fuentes_de(opciones.manifiesto, corte)
    except (OSError, KeyError, ValueError) as error:
        print(f"ALTO: {type(error).__name__} al leer las fuentes del manifiesto; no se escribe nada", file=sys.stderr)
        return 1
    meta = Meta(ahora, commit if commit else COMMIT_SINTETICO, opciones.sintetico)
    try:
        doc = armar(r, meta, cargar_poblacion(), preguntas, revision=revision, notas_llanas=opciones.notas_llanas,
                    cat=cat, sin_revisar=sin_revisar, fuentes=fuentes, catalogo_revisado=_filas_revisadas(
                        opciones.dependencias))
    except PatronLegible as error:
        print(f"ALTO: {error}", file=sys.stderr)
        return 1
    problemas = validar(doc, prohibidos, vocabulario(opciones.emisores, opciones.dependencias, opciones.limpios))
    if problemas:
        for bloque, tipo in sorted({_bloque(p) for p in problemas}):
            print(f"problema en {bloque}: {tipo}", file=sys.stderr)
        fugas = [f"{ruta}: {', '.join(tipos)}: {texto}" for ruta, texto in _cadenas(doc)
                 if (tipos := fugas_en(texto, prohibidos, dominios_por_patron=True))]
        if fugas:
            _escribir_privado(raiz_privada / "fuga.txt", fugas, raiz_privada)
            print(f"el detalle de las fugas está en {raiz_privada / 'fuga.txt'}", file=sys.stderr)
        print(f"ALTO: {len(problemas)} problema(s); no se escribe nada", file=sys.stderr)
        return 1
    texto = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    try:  # el reporte se arma antes de escribir: si falla, no queda un JSON sin su reporte (M6)
        informe = reporte(doc)
    except Exception as error:  # noqa: BLE001 — solo el tipo: el mensaje podría traer un valor
        print(f"ALTO: {type(error).__name__} al armar el reporte; no se escribe nada", file=sys.stderr)
        return 1
    _escribir_atomico(opciones.salida, texto)
    huella = hashlib.sha256(texto.encode("utf-8")).hexdigest()
    _escribir_atomico(Path(f"{opciones.salida}.sha256"), f"{huella}  {opciones.salida.name}\n")
    _escribir_atomico(destino, informe)
    print(f"agregados → {opciones.salida} (y su .sha256); reporte → {destino}; proveedores con nombre de institución "
          f"(excepción por aprobar): {celda(excepciones)}")
    return 0


def _dentro(ruta: Path, raiz: Path) -> bool:
    return ruta.resolve().is_relative_to(raiz.resolve())


def contratos_limpios(limpios: Path) -> list[dict]:
    """Los contratos de TI limpios con lo que necesita `gasto_sin_revisar`: clave de institución, RFC (None si es
    persona física o no válido) e importe en pesos (None en otra moneda, D30 ii). Lista vacía si no están."""
    ruta = limpios / CONTRATOS_CSV
    if not ruta.exists():
        return []
    with ruta.open(newline="", encoding="utf-8") as f:
        return [{"clave": x.get("clave_institucion") or "", "rfc": x.get("rfc") or None,
                 "importe_mxn": Decimal(x["importe"]) if x.get("moneda") == "MXN" and x.get("importe") else None}
                for x in csv.DictReader(f)]


def corte_69b(limpios: Path) -> date | None:
    """La fecha de corte de la 69-B (la de su preámbulo, que la limpieza copia en cada fila de lista69b.csv)."""
    ruta = limpios / LISTA_CSV
    if not ruta.exists():
        return None
    with ruta.open(newline="", encoding="utf-8") as f:
        primera = next(csv.DictReader(f), None)
    return date.fromisoformat(primera["corte"]) if primera and primera.get("corte") else None


def _proveedores(limpios: Path) -> frozenset[str]:
    from analisis.fugas import leer_limpios

    return leer_limpios(limpios)[1]


if __name__ == "__main__":
    sys.exit(main())
