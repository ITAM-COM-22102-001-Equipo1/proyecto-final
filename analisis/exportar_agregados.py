"""Export de `publico/agregados.json` (Plan 3, Tarea 10a: KPIs, consultas 1 a 3 y mapa; spec §5.7).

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
- Las consultas 4 y 5 son de la Tarea 10b: hasta entonces salen como lista vacía y su nota lo dice.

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
from pathlib import Path

import yaml

from analisis.consultas import (PREGUNTAS, REVISION, UMBRAL_REVISION, Resultados, cargar_revision, leer,
                                resumen_campanas, revision_pendiente)
from analisis.contrato import (OTRAS, OTRAS_MARCAS, RAIZ, VERSION_CONTRATO, Prohibidos, _cadenas, fugas_en,
                               normalizar, validar, vocabulario_base)
from analisis.supresion import CELDA_MINIMA, SUPRIMIDA, Conteo, celda, despejadas, fila, grupo
from procesamiento.emisores import EMISORES, leer_mapa
from procesamiento.estaticos import DEPENDENCIAS, cargar_dependencias, cargar_poblacion

ANALISIS = Path(__file__).resolve().parent
PRIVADO = RAIZ / "datos" / "privado"
SALIDA = RAIZ / "publico" / "agregados.json"
RESULTADOS = RAIZ / "pruebas" / "resultados"
NOTAS_LLANAS = ANALISIS / "notas_llanas.yaml"
FUENTE_POBLACION = "INEGI, Censo de Población y Vivienda 2020"
CONTRATOS_CSV = "contratos_ti.csv"
DIAS_TENDENCIA = 21  # con menos días completos en un régimen, la consulta 2 no alcanza para hablar de tendencia
_COMMIT = re.compile(r"[0-9a-f]{40}")

BLOQUES_SERIE = ("marcas_por_dia", "consulta_2")
NOMBRE_OTRAS_MARCAS = "Otras marcas"
LAG = ("El último día sigue llenándose: entre el inicio de vigencia de un certificado y su registro en el log pasan "
       "horas (el 90 % llega en 4 a 17 horas y el 3.4 % tarda más de 24 horas), así que los últimos días cuentan "
       "de menos.")
DETECTADO_EN = "detectado_en es el inicio de vigencia del certificado, no la fecha en que se vio."
FRASE_Q3 = ("la tasa refleja el volumen de emisión automática de cada CA, no su conducta; una CA no revisa el "
            "contenido del sitio")
NO_PUBLICADA = "esta consulta todavía no se publica en esta versión del archivo."


@dataclass(frozen=True)
class Meta:
    generado: datetime
    fuente_commit: str
    sintetico: bool = False


def _z(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _entero(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _desglose(valores: Mapping[str, int]) -> tuple[dict[str, Conteo], Conteo]:
    """(partes, total) de un desglose cuyo total se publica. Si `grupo` no encuentra cómo ocultar sin que se despeje
    (lo junta en «otras»), se oculta todo: cada celda de 1 a 4 como «<5», cada una de 5 o más como «x» y el total
    como «x» (el esquema no tiene renglón «otras» y el tablero indexa por clave; es lo mismo que hace `fila`)."""
    partes = grupo(valores)
    total = celda(sum(valores.values()))
    if set(partes) != set(valores):
        partes = {k: celda(v) if v < CELDA_MINIMA else SUPRIMIDA for k, v in valores.items()}
        total = SUPRIMIDA
    return partes, total


def _ocultos(valores: Iterable[object]) -> tuple[int, int]:
    """(ocultas, celdas): una celda oculta es «<5», «x» o null."""
    lista = list(valores)
    return sum(v is None or isinstance(v, str) for v in lista), len(lista)


def _pct(ocultas: int, celdas: int) -> float:
    return round(100 * ocultas / celdas, 1) if celdas else 0.0


# --- series (D38) ------------------------------------------------------------------------------------------------

def _agrupar_marcas(tiempos: list[tuple[str, str, bool]], conteos: dict[str, list[int]],
                    nombres: dict[str, str]) -> list[dict]:
    """Series publicadas: una marca con menos de 5 dominios en más de la mitad de los puntos de algún régimen va a
    «Otras marcas» (su cifra queda solo dentro de esa serie)."""
    por_regimen: dict[str, list[int]] = {}
    for i, (_, rid, _) in enumerate(tiempos):
        por_regimen.setdefault(rid, []).append(i)
    chicas = {m for m, puntos in conteos.items()
              if any(sum(puntos[i] < CELDA_MINIMA for i in idx) * 2 > len(idx) for idx in por_regimen.values())}
    series = [{"id": m, "nombre": nombres.get(m, m), "puntos": [celda(n) for n in puntos]}
              for m, puntos in conteos.items() if m not in chicas]
    if chicas:
        series.append({"id": OTRAS_MARCAS, "nombre": NOMBRE_OTRAS_MARCAS,
                       "puntos": [celda(sum(conteos[m][i] for m in chicas)) for i in range(len(tiempos))]})
    return series


def _serie(crudo: dict, regimenes: list[str], nombres: dict[str, str]) -> tuple[dict, dict]:
    """(bloque, datos para la nota) de una serie por día: `crudo` es régimen → día → {completa, marcas}."""
    tiempos = [(dia, rid, bool(p["completa"])) for rid in regimenes for dia, p in sorted(crudo.get(rid, {}).items())]
    marcas = list(nombres)
    for rid in regimenes:
        for p in crudo.get(rid, {}).values():
            marcas += [m for m in p["marcas"] if m not in marcas]
    conteos = {m: [int(crudo[rid][dia]["marcas"].get(m, 0)) for dia, rid, _ in tiempos] for m in marcas}
    series = _agrupar_marcas(tiempos, conteos, nombres)
    completos = {rid: sum(c for _, r, c in tiempos if r == rid) for rid in regimenes}
    info = {"dias": len(tiempos), "completos": completos, "bajada": False}
    if _pct(*_ocultos(v for s in series for v in s["puntos"])) > 50:
        info["bajada"] = True
        nuevos = [(next(d for d, r, _ in tiempos if r == rid), rid, all(c for _, r, c in tiempos if r == rid))
                  for rid in regimenes if any(r == rid for _, r, _ in tiempos)]
        conteos = {m: [sum(conteos[m][i] for i, (_, r, _) in enumerate(tiempos) if r == rid) for _, rid, _ in nuevos]
                   for m in marcas}
        tiempos = nuevos
        series = _agrupar_marcas(tiempos, conteos, nombres)
    bloque = {"tiempos": [{"t": d, "regimen": r, "completa": c} for d, r, c in tiempos], "series": series}
    return bloque, info


# --- consultas 1 y 3 -------------------------------------------------------------------------------------------

def _consulta_1(r: Resultados, revision: list[dict]) -> tuple[dict, dict]:
    res = resumen_campanas(r.consulta_1, minimo=3, por="senales", revision=revision)
    partes, total = _desglose({x["rango"]: x["n"] for x in res["por_tamano"]})
    por_marca = []
    for x in res["por_marca"]:
        n = celda(x["n"])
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
        partes, totales[rid] = _desglose({ca: v[0] for ca, v in renglones.items()})
        for ca, (_, entradas, por_millon) in renglones.items():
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
            if not despejadas(total, [publicado(i) for i in range(len(reales))]):
                break
            if not visibles:
                total = SUPRIMIDA
                break
            ocultar(visibles[0][1])
    servicio, total_servicio = _desglose(m.por_servicio)
    estatal, total_estatal = _desglose(m.gobmx_estatal)
    bloque = {"fuente_poblacion": FUENTE_POBLACION, "filas": filas, "sin_estado": sin_estado["valor"],
              "por_servicio": [{"servicio": k, "n": v} for k, v in servicio.items()],
              "gobmx_estatal": [{"cve": k, "n": v} for k, v in estatal.items()]}
    return bloque, {"senales": total, "senales_con_servicio": total_servicio,
                    "subdominios_gobmx_estatal": total_estatal}


# --- notas -----------------------------------------------------------------------------------------------------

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
                       "denominador cuenta solo precertificados (por CA, las entradas precert del operador de log "
                       "donde tiene más, sumando los tramos de vencimiento de ese operador). La tasa sale null con "
                       "menos de 100 mil entradas o si su conteo está oculto. Las autoridades con menos de 5 "
                       "certificados con señal se juntan en Otras; sin_mapa son emisores que todavía no tienen nombre "
                       f"público. Ojo: {FRASE_Q3}."),
        "consulta_4": f"Subdominios de gob.mx con certificado nuevo por dependencia, frente a sus contratos de TI: "
                      f"{NO_PUBLICADA}",
        "consulta_5": f"Gasto en contratos con proveedores (personas morales) listados en la 69-B: {NO_PUBLICADA}",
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

def _nombres_marcas(cat) -> dict[str, str]:
    if cat is None:
        from deteccion.catalogo import cargar_catalogo

        cat = cargar_catalogo()
    return {m.id: m.nombre for m in cat.marcas}


def armar(r: Resultados, meta: Meta, poblacion: dict[str, int], preguntas: dict[str, str], *,
          revision: list[dict] | None = None, notas_llanas: Path = NOTAS_LLANAS, validacion: dict | None = None,
          cat=None) -> dict:
    """El documento del contrato, ya suprimido. `revision` = los veredictos de D32 (por omisión, los del archivo
    versionado). `validacion` (D41) queda en None mientras no haya muestra etiquetada."""
    revision = cargar_revision(REVISION) if revision is None else list(revision)
    nombres = _nombres_marcas(cat)
    rids = [x.id for x in r.regimenes]
    info: dict = {}
    marcas_por_dia, info["marcas_por_dia"] = _serie(r.marcas_por_dia, rids, nombres)
    consulta_2, info["consulta_2"] = _serie(r.consulta_2, rids, nombres)
    consulta_1, info["c1"] = _consulta_1(r, revision)
    consulta_3, totales_q3 = _consulta_3(r)
    estados, totales = _estados(r, poblacion)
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
    doc = {
        "version": VERSION_CONTRATO, "sintetico": meta.sintetico, "generado": _z(meta.generado),
        "fuente_commit": meta.fuente_commit, "regimenes": regimenes,
        "ventana_gob_mx": {"desde": r.ventana_gob_mx.get("desde"), "hasta": hasta_corrida, "zona": "UTC"},
        "fuentes": [],  # 69-B y contratos llegan con las consultas 4 y 5 (Tarea 10b)
        "notas": [], "preguntas": {k: preguntas[k] for k in ("1", "2", "3", "4", "5")}, "kpis": kpis,
        "validacion": validacion, "marcas_por_dia": marcas_por_dia, "consulta_1": consulta_1,
        "consulta_2": consulta_2, "consulta_3": consulta_3, "consulta_4": [], "consulta_5": [], "estados": estados,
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
    lineas = [f"# Consultas 1 a 3 y mapa por estado ({doc['generado'][:10]})", "",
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
    lineas += [notas["estados"], "", "## Consultas 4 y 5", "", notas["consulta_4"], "", notas["consulta_5"], "",
               "## Validación del detector", "", notas["validacion"], ""]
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
    excepciones = nombres & _instituciones(limpios, dependencias)
    if excepciones:
        _escribir_privado(privado / "excepciones_nombres.txt", sorted(excepciones), privado)
    dominios = set()
    for marca in marcas:
        for f in sesion.execute("SELECT dominio FROM ct.senales WHERE marca = %s", (marca,)):
            if f.dominio:
                dominios.add(str(f.dominio).strip().strip(".").lower())
    return Prohibidos(dominios=frozenset(dominios), rfc=frozenset(r.strip().upper() for r in rfc),
                      nombres=nombres - excepciones)


def vocabulario(emisores: Path, dependencias: Path, limpios: Path) -> dict[str, frozenset[str]]:
    """Vocabulario cerrado del real: el base, con las CA de `emisores` y las dependencias revisadas e instituciones
    compradoras (para las consultas 4 y 5)."""
    base = dict(vocabulario_base())
    base["ca"] = frozenset(nombre for _, nombre in leer_mapa(emisores).values())
    revisadas = cargar_dependencias(dependencias, solo_revisadas=True).values() if dependencias.exists() else []
    deps = {d.nombre for d in revisadas if d.nombre}
    siglas = {d.siglas for d in revisadas if d.siglas}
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
    args.add_argument("--sintetico", action="store_true", help="ensayo sin commit ni prohibidos; sintetico: true")
    args.add_argument("--revision", type=Path, default=REVISION)
    args.add_argument("--preguntas", type=Path, default=PREGUNTAS)
    args.add_argument("--emisores", type=Path, default=EMISORES)
    args.add_argument("--dependencias", type=Path, default=DEPENDENCIAS)
    args.add_argument("--notas-llanas", type=Path, default=NOTAS_LLANAS)
    opciones = args.parse_args(argv)
    commit = opciones.commit or ""
    if not opciones.sintetico and not _COMMIT.fullmatch(commit):
        print("ALTO: falta --commit (40 hexadecimales, el de VERSION_CODIGO); no se escribe nada", file=sys.stderr)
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
    excepciones = len(_instituciones(opciones.limpios, opciones.dependencias)
                      & frozenset(normalizar(n) for n in _proveedores(opciones.limpios)))
    preguntas = {str(k): v for k, v in (yaml.safe_load(opciones.preguntas.read_text(encoding="utf-8")) or {}).items()}
    meta = Meta(datetime.now(timezone.utc), commit if commit else "0" * 40, opciones.sintetico)
    doc = armar(r, meta, cargar_poblacion(), preguntas, revision=revision, notas_llanas=opciones.notas_llanas,
                cat=cat)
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
    _escribir_atomico(opciones.salida, texto)
    huella = hashlib.sha256(texto.encode("utf-8")).hexdigest()
    _escribir_atomico(Path(f"{opciones.salida}.sha256"), f"{huella}  {opciones.salida.name}\n")
    destino = opciones.reporte or RESULTADOS / f"{doc['generado'][:10]}-consultas.md"
    _escribir_atomico(destino, reporte(doc))
    print(f"agregados → {opciones.salida} (y su .sha256); reporte → {destino}; proveedores con nombre de institución "
          f"(excepción por aprobar): {celda(excepciones)}")
    return 0


def _proveedores(limpios: Path) -> frozenset[str]:
    from analisis.fugas import leer_limpios

    return leer_limpios(limpios)[1]


if __name__ == "__main__":
    sys.exit(main())
