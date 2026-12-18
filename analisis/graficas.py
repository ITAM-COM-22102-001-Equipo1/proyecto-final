"""Gráficas estáticas de `publico/agregados.json`: un SVG por consulta y uno del mapa (Plan 3, Tarea 14).

    uv run python -m analisis.graficas --entrada publico/agregados.json --salida publico/graficas

Lee solo el JSON ya suprimido, nunca Cassandra, Neo4j ni datos/privado/, y lo pasa por `analisis.contrato.validar`
antes de dibujar: con un problema no escribe nada.

- Una celda oculta («<5», «x» o `null`) se dibuja como «suprimido»: en las barras, el texto sin barra; en las líneas,
  una marca en su propia franja debajo del 0, y la línea se parte ahí. Nunca como 0. Un 0 publicado dice «0».
- Un `null` que el contrato explica de otra forma no dice «suprimido»: «sin contratos», «sin tasa» o «no revisado».
- Las barras van de mayor a menor y las ocultas al final, por nombre: el orden sale de lo publicado y no dice nada de
  ellas.
- Con `sintetico: true`, cada gráfica lleva la marca «EJEMPLO».

El SVG es igual byte por byte en cada corrida (sin fecha, con sal fija), con el texto como texto y fondo blanco
opaco, porque el README también se lee en modo oscuro.
"""

import argparse
import io
import json
import re
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path

from matplotlib import style
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath
from matplotlib.ticker import MaxNLocator

from analisis.contrato import (ESQUEMA, NACIONAL, OTRAS, RAIZ, SIN_DEPENDENCIA, SIN_MAPA, SIN_REVISAR, normalizar,
                               validar)

ENTRADA = RAIZ / "publico" / "agregados.json"
SALIDA = RAIZ / "publico" / "graficas"
PRIVADO = RAIZ / "datos" / "privado"

SUPRIMIDO = "suprimido"
SIN_RENGLONES = "sin renglones en esta corrida"
MIN_JUNTAR = 5  # renglones sin nada que dibujar y con el mismo texto: desde aquí van en uno solo
MAX_FILAS = 40  # con más renglones se omiten los que valen 0, y el pie dice cuántos
MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")

# Paleta de referencia de la skill dataviz, modo claro (azul y naranja pasan su validador, también con daltonismo).
FONDO, TINTA, TINTA_2, REJILLA, EJE, FRANJA = "#ffffff", "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#f4f4f4"
AZUL, NARANJA, AVISO = "#257de0", "#f47230", "#fbb315"

# Se mide con DejaVu Sans, que viene con matplotlib: el acomodo no depende de las fuentes de la máquina. Quien no la
# tenga ve Arial o Helvetica, más angostas, así que nada se corta.
FUENTE = "DejaVu Sans"
ESTILO = {"svg.fonttype": "none", "svg.hashsalt": "huella-digital", "font.family": "sans-serif",
          "font.sans-serif": [FUENTE, "Arial", "Helvetica", "sans-serif"], "text.parse_math": False,
          "text.color": TINTA}

# Medidas en pulgadas (72 pt): 9 de ancho son 864 px, lo que mide la columna del README.
ANCHO, MARGEN, RENGLON = 9.0, 0.25, 0.25
ANCHO_ETIQUETA = 4.2
TAM, TAM_PIE, TAM_TITULO = 9, 8, 13


def estilo():
    """El estilo de las gráficas sobre los valores de fábrica, sin el matplotlibrc de la máquina."""
    return style.context(ESTILO, after_reset=True)


@dataclass(frozen=True)
class Fila:
    """Un renglón de barras: por columna, (valor, texto); valor `None` = sin barra. Sin celdas es un encabezado."""
    etiqueta: str
    celdas: tuple[tuple[float | None, str], ...] = ()
    color: str = AZUL
    cero: bool = False  # todo lo que mide vale 0: se puede omitir si hay demasiados renglones


# --- valores y textos -------------------------------------------------------------------------------------------

def _numero(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _texto(v: float) -> str:
    if isinstance(v, int) or v == 0:
        return f"{v:,.0f}"
    return "<0.01" if v < 0.01 else f"{v:,.2f}"


def _celda(v: object, *, escala: float = 1, si_falta: str = SUPRIMIDO) -> tuple[float | None, str]:
    """(valor, texto) de una celda publicada. Sin número no hay valor: nunca un 0."""
    if not _numero(v):
        return None, si_falta
    valor = v if escala == 1 else v / escala
    return valor, _texto(valor)


def _conteo(v: object) -> str:
    return _celda(v)[1]


def _dia(t: str) -> str:
    return f"{int(t[8:10])} {MESES[int(t[5:7]) - 1]}"


def _nombre(texto: str) -> str:
    """Sin « (sintético)»: en el ejemplo ya lo dice la marca de la gráfica."""
    return texto.removesuffix(" (sintético)")


@cache
def _ancho(texto: str, tam: float) -> float:
    """Ancho del texto en pulgadas."""
    return TextPath((0, 0), texto, size=tam, prop=FontProperties(family=FUENTE)).get_extents().width / 72


def _partir(texto: str, tam: float, ancho: float) -> list[str]:
    lineas = [""]
    for palabra in texto.split():
        junta = f"{lineas[-1]} {palabra}".strip()
        if lineas[-1] and _ancho(junta, tam) > ancho:
            lineas.append(palabra)
        else:
            lineas[-1] = junta
    return lineas


def _recortar(texto: str, cola: str = "") -> str:
    """El texto con su cola (las siglas), recortado con «…» para caber en la columna de etiquetas."""
    if _ancho(texto + cola, TAM) <= ANCHO_ETIQUETA:
        return texto + cola
    while texto and _ancho(f"{texto}…{cola}", TAM) > ANCHO_ETIQUETA:
        texto = texto[:-1].rstrip(" ,.")
    return f"{texto}…{cola}"


# --- lienzo y barras --------------------------------------------------------------------------------------------

def _lienzo(doc: dict, titulo: str, bajada: str, alto: float, pie: Iterable[str]
            ) -> tuple[Figure, Callable[..., Axes], Callable[..., object]]:
    """(figura, ejes, texto). `ejes(x, y, ancho, alto)` y `texto(x, y, …)` van en pulgadas desde la esquina superior
    izquierda de la zona de datos, que mide `alto`."""
    util = ANCHO - 2 * MARGEN
    marca = doc.get("sintetico") is True
    lineas = _partir(bajada, TAM, util)
    lineas_pie = [linea for p in pie for linea in _partir(p, TAM_PIE, util)]
    pie_fijo = f"Fuente: agregados del proyecto, generados el {doc['generado'][:10]} (UTC)."
    arriba = 0.62 + 0.18 * len(lineas) + (0.3 if marca else 0)
    total = arriba + alto + 0.35 + 0.16 * (len(lineas_pie) + 1)
    fig = Figure(figsize=(ANCHO, total), facecolor=FONDO)

    def fijo(x: float, y: float, s: str, **kw):
        return fig.text(x / ANCHO, 1 - y / total, s, **({"fontsize": TAM, "va": "center"} | kw))

    y = 0.28
    if marca:
        fijo(MARGEN + 0.06, y, "EJEMPLO", fontweight="bold",
             bbox={"boxstyle": "round,pad=0.35", "facecolor": AVISO, "edgecolor": "none"})
        fijo(MARGEN + 0.95, y, "Datos sintéticos: ninguna cifra es real.")
        fijo(ANCHO / 2, total / 2, "EJEMPLO", fontsize=88, fontweight="bold", color="#f3f3f3", ha="center",
             rotation=24, zorder=-2).set_gid("marca-de-agua")
        y += 0.36
    fijo(MARGEN, y, titulo, fontsize=TAM_TITULO, fontweight="bold")
    for i, linea in enumerate(lineas):
        fijo(MARGEN, y + 0.26 + 0.18 * i, linea, color=TINTA_2)
    for i, linea in enumerate([*lineas_pie, pie_fijo]):
        fijo(MARGEN, arriba + alto + 0.22 + 0.16 * i, linea, fontsize=TAM_PIE, color=TINTA_2)

    def ejes(x: float, y: float, ancho: float, alto_ejes: float) -> Axes:
        ax = fig.add_axes((x / ANCHO, 1 - (arriba + y + alto_ejes) / total, ancho / ANCHO, alto_ejes / total),
                          facecolor="none")
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, labelsize=TAM_PIE, labelcolor=TINTA_2)
        return ax

    return fig, ejes, lambda x, y, s, **kw: fijo(x, arriba + y, s, **kw)


def _vacia(doc: dict, titulo: str, bajada: str, pie: list[str], aviso: str) -> Figure:
    """Un bloque sin renglones también tiene su gráfica: dice por qué no hay nada."""
    fig, _, texto = _lienzo(doc, titulo, bajada, 0.6, pie)
    texto(MARGEN, 0.3, aviso, fontstyle="italic", color=TINTA_2)
    return fig


def _barras(doc: dict, titulo: str, bajada: str, columnas: list[str], filas: list[Fila], pie: list[str], *,
            misma_escala: bool = False, aviso: str = SIN_RENGLONES) -> Figure:
    """Barras horizontales, una columna por medida. Cada barra lleva su número en la punta, así que no hay eje de
    valores. `misma_escala`: las columnas miden lo mismo y se comparan entre sí."""
    if not filas:
        return _vacia(doc, titulo, bajada, pie, aviso)
    if len(filas) > MAX_FILAS and (ceros := sum(f.cero for f in filas)):
        filas = [f for f in filas if not f.cero]
        pie = [*pie, f"Renglones con 0 que no se dibujan: {ceros}."]
    if any(" en cada " in texto for f in filas for _, texto in f.celdas):
        pie = [*pie, "Los renglones que dicen lo mismo van juntos; sus nombres están en el archivo de agregados."]
    if any(texto.startswith(SUPRIMIDO) for f in filas for _, texto in f.celdas):
        pie = [*pie, "«suprimido»: el número no se publica para que no se pueda identificar un caso. No es 0."]
    encabezado = 0.28 if any(columnas) else 0
    alto = RENGLON * len(filas)
    fig, ejes, texto = _lienzo(doc, titulo, bajada, encabezado + alto, pie)
    izquierda = MARGEN + max(_ancho(f.etiqueta, TAM) for f in filas) + 0.1
    ancho = (ANCHO - MARGEN - izquierda) / len(columnas)
    for i, f in enumerate(filas):
        y = encabezado + RENGLON * (i + 0.5)
        if f.celdas:
            texto(izquierda - 0.1, y, f.etiqueta, ha="right")
        else:
            texto(MARGEN, y, f.etiqueta, fontweight="bold")
    con_celdas = [f for f in filas if f.celdas]
    topes = [max((f.celdas[c][0] or 0 for f in con_celdas), default=0) or 1 for c in range(len(columnas))]
    if misma_escala:
        topes = [max(topes)] * len(topes)
    ancho_ejes = ancho - 0.15
    letreros = max(_ancho(letrero, TAM) for f in con_celdas for _, letrero in f.celdas) + 0.12  # van tras la barra
    for c, columna in enumerate(columnas):
        x = izquierda + ancho * c
        if columna:
            texto(x, 0.1, columna, color=TINTA_2)
        ax = ejes(x, encabezado, ancho_ejes, alto)
        ax.set(xlim=(0, topes[c] * ancho_ejes / (ancho_ejes - letreros)), ylim=(len(filas) - 0.5, -0.5), xticks=[],
               yticks=[])
        ax.spines["left"].set(visible=True, color=EJE, linewidth=0.75)
        for i, f in enumerate(filas):
            if not f.celdas:
                continue
            valor, letrero = f.celdas[c]
            if valor is not None:
                ax.barh(i, valor, height=0.56, color=f.color, linewidth=0)
            ax.annotate(letrero, (valor or 0, i), xytext=(4, 0), textcoords="offset points", va="center",
                        fontsize=TAM, **({} if valor is not None else {"fontstyle": "italic", "color": TINTA_2}))
    return fig


def _juntar(filas: list[Fila], nombre: str, cada: str) -> list[Fila]:
    """Los renglones de una columna que no dibujan nada y dicen lo mismo («0» o «suprimido») van en uno solo si son
    `MIN_JUNTAR` o más: «30 estados, 0 en cada uno». Nada se oculta: dice cuántos son, y el pie, dónde están."""
    salida = []
    for f in filas:
        valor, letrero = f.celdas[0]
        iguales = [g for g in filas if not g.celdas[0][0] and g.celdas == f.celdas]
        if valor or len(iguales) < MIN_JUNTAR:
            salida.append(f)
        elif f is iguales[0]:
            salida.append(Fila(f"{len(iguales)} {nombre}", ((valor, f"{letrero} en cada {cada}"),)))
    return salida


def _de_mayor_a_menor(filas: list[Fila], columna: int = -1) -> list[Fila]:
    """Por el valor de una columna; las que no tienen número, al final y por nombre."""
    return sorted(filas, key=lambda f: (f.celdas[columna][0] is None, -(f.celdas[columna][0] or 0),
                                        normalizar(f.etiqueta)))


def _regimenes(doc: dict, presentes: Iterable[str]) -> dict[str, str]:
    """id → letrero de los regímenes que trae un bloque, en el orden del documento."""
    presentes = set(presentes)
    return {r["id"]: f"Régimen {r['id']}, desde el {_dia(r['desde'])}" for r in doc["regimenes"]
            if r["id"] in presentes}


# --- una función por bloque -------------------------------------------------------------------------------------

def _consulta_1(doc: dict) -> Figure:
    q = doc["consulta_1"]
    return _barras(doc, "Consulta 1. Candidatos a campaña por tamaño",
                   "Grupos de 3 o más dominios con señal que comparten certificado o llave, según cuántos dominios con "
                   f"señal tienen. Total de candidatos a campaña: {_conteo(q['total'])}.",
                   [""], [Fila(f"{x['rango']} dominios", (_celda(x["n"]),)) for x in q["por_tamano"]],
                   ["Un grupo no prueba que haya una sola persona detrás."], aviso=SUPRIMIDO)


def tramos(tiempos: list[dict], puntos: list[object]) -> list[list[int]]:
    """Índices que una línea puede unir: días seguidos y completos del mismo régimen, todos con número."""
    salida: list[list[int]] = []
    for i, (t, v) in enumerate(zip(tiempos, puntos)):
        if not (_numero(v) and t["completa"]):
            continue
        previo = salida[-1][-1] if salida else None
        if previo is not None and previo == i - 1 and tiempos[previo]["regimen"] == t["regimen"] and (
                date.fromisoformat(t["t"]) - date.fromisoformat(tiempos[previo]["t"])).days == 1:
            salida[-1].append(i)
        else:
            salida.append([i])
    return salida


PIE_2 = ["Un dominio con dos marcas cuenta en las dos: las series no se suman."]


def _consulta_2(doc: dict) -> Figure:
    """Un panel por marca, todos con la misma escala. Con un solo punto por régimen no hay línea: barras."""
    q, titulo = doc["consulta_2"], "Consulta 2. Dominios con señal por marca"
    tiempos, series = q["tiempos"], q["series"]
    regimenes = _regimenes(doc, (t["regimen"] for t in tiempos))
    if not tiempos or not series or len(tiempos) == len(regimenes):
        filas = [Fila(_nombre(s["nombre"]), tuple(_celda(v) for v in s["puntos"]),
                      cero=all(v == 0 for v in s["puntos"])) for s in series if tiempos]
        return _barras(doc, titulo, "Suma de los conteos diarios (UTC) de cada régimen del detector.",
                       list(regimenes.values()), _de_mayor_a_menor(filas), PIE_2, misma_escala=True)

    columnas, ancho, alto, hueco_x, hueco_y = 4, 1.8, 0.95, 0.16, 0.5
    renglones = -(-len(series) // columnas)
    cortes = [i for i in range(1, len(tiempos)) if tiempos[i]["regimen"] != tiempos[i - 1]["regimen"]]
    pie = [*PIE_2, "El último día sigue llenándose: un certificado tarda horas en aparecer en los registros."]
    hay_ocultas = any(not _numero(v) for s in series for v in s["puntos"])
    if hay_ocultas:
        pie.append("«suprimido»: hubo casos ese día, pero el número no se publica. No es 0 y la línea se parte ahí.")
    if cortes:
        pie.append("Línea vertical: cambio de régimen del detector. Ninguna serie lo cruza.")
    fig, ejes, _ = _lienzo(doc, f"{titulo} y día",
                           "Conteo diario (UTC) según el inicio de vigencia del certificado. Todas las marcas usan la "
                           "misma escala; el número es el máximo publicado de cada una.",
                           0.3 + renglones * (alto + hueco_y), pie)
    x = [date.fromisoformat(t["t"]).toordinal() for t in tiempos]
    tope = max((v for s in series for v in s["puntos"] if _numero(v)), default=0) or 1
    marcas_y = [v for v in MaxNLocator(nbins=2, integer=True).tick_values(0, tope) if 0 <= v <= tope * 1.2]
    # sin recorte: un 0, o el primer y el último día, quedan a menos de un radio del borde del panel
    punto = {"marker": "o", "markersize": 5.5, "markeredgewidth": 1, "linestyle": "none", "clip_on": False}
    estilos = {
        "tramo": punto | {"linestyle": "-", "linewidth": 1.5, "color": AZUL, "markeredgecolor": FONDO},
        "incompleto": punto | {"markerfacecolor": FONDO, "markeredgecolor": AZUL, "markeredgewidth": 1.5},
        "suprimido": punto | {"marker": "x", "markersize": 4.5, "markeredgecolor": TINTA_2, "markeredgewidth": 1.2}}
    for n, s in enumerate(series):
        fila, columna = divmod(n, columnas)
        ax = ejes(ANCHO - MARGEN - (columnas - columna) * ancho - (columnas - columna - 1) * hueco_x + 0.05,
                  0.3 + fila * (alto + hueco_y) + 0.22, ancho - 0.05, alto)
        ax.set_gid(s["id"])
        ax.set(xlim=(x[0] - 0.6, x[-1] + 0.6), ylim=(-0.34 * tope if hay_ocultas else -0.06 * tope, 1.3 * tope))
        ax.set_title(_nombre(s["nombre"]), loc="left", fontsize=TAM_PIE, color=TINTA, pad=3)
        ax.set_xticks([x[0], x[-1]] if len(x) > 1 else x, [_dia(tiempos[i]["t"]) for i in ((0, -1) if len(x) > 1
                                                                                           else (0,))])
        ax.hlines(marcas_y, *ax.get_xlim(), colors=[EJE if v == 0 else REJILLA for v in marcas_y], linewidth=0.75,
                  zorder=1)
        letreros = [f"{v:,.0f}" for v in marcas_y]
        if hay_ocultas:
            ax.axhspan(-0.34 * tope, -0.1 * tope, facecolor=FRANJA, linewidth=0, zorder=0)
            marcas, letreros = [-0.22 * tope, *marcas_y], [SUPRIMIDO, *letreros]
        else:
            marcas = marcas_y
        ax.set_yticks(marcas, letreros if columna == 0 else [""] * len(marcas))
        for i in cortes:
            ax.axvline((x[i - 1] + x[i]) / 2, color=TINTA_2, linewidth=0.75, zorder=1)
        puntos = s["puntos"]
        for tramo in tramos(tiempos, puntos):
            ax.plot([x[i] for i in tramo], [puntos[i] for i in tramo], gid="tramo", **estilos["tramo"])
        abiertos = [i for i, v in enumerate(puntos) if _numero(v) and not tiempos[i]["completa"]]
        ocultos = [i for i, v in enumerate(puntos) if not _numero(v)]
        if abiertos:
            ax.plot([x[i] for i in abiertos], [puntos[i] for i in abiertos], gid="incompleto", **estilos["incompleto"])
        if ocultos:
            ax.plot([x[i] for i in ocultos], [-0.22 * tope] * len(ocultos), gid="suprimido", **estilos["suprimido"])
        mayor = max((i for i, v in enumerate(puntos) if _numero(v)), key=lambda i: puntos[i], default=None)
        if mayor is not None and puntos[mayor]:
            ax.annotate(_texto(puntos[mayor]), (x[mayor], puntos[mayor]), xytext=(0, 4.5), ha="center",
                        textcoords="offset points", fontsize=TAM_PIE)
    clave = [("tramo", "día completo"), ("incompleto", "día incompleto"), ("suprimido", SUPRIMIDO)]
    presentes = {linea.get_gid() for ax in fig.axes for linea in ax.lines}
    clave = [(g, nombre) for g, nombre in clave if g in presentes]
    primero = fig.axes[0].get_position()
    fig.legend([fig.axes[0].plot([], [], **estilos[g])[0] for g, _ in clave], [nombre for _, nombre in clave],
               loc="lower left", bbox_to_anchor=(primero.x0, primero.y1 + 0.24 / fig.get_figheight()),
               ncols=len(clave), frameon=False, fontsize=TAM_PIE, borderaxespad=0, borderpad=0, handlelength=1.8,
               columnspacing=1.6)
    return fig


def _consulta_3(doc: dict) -> Figure:
    """Una columna por régimen, con la misma escala. Un `null` con sus señales a la vista no está suprimido: la
    autoridad tiene pocas entradas, o es «Otras», que no es una autoridad."""
    q = doc["consulta_3"]
    regimenes = _regimenes(doc, (f["regimen"] for f in q))
    por_ca: dict[str, dict[str, dict]] = {}
    for f in q:
        por_ca.setdefault(f["ca"], {})[f["regimen"]] = f

    def celda(f: dict | None) -> tuple[float | None, str]:
        if f is None:
            return None, "sin renglón"
        return _celda(f["por_millon"], si_falta="sin tasa" if _numero(f["senales"]) else SUPRIMIDO)

    filas = {ca: Fila(_recortar({SIN_MAPA: "Emisor sin nombre público", OTRAS: "Otras (juntas)"}.get(ca, ca)),
                      tuple(celda(renglones.get(r)) for r in regimenes),
                      cero=all(f["senales"] == 0 for f in renglones.values())) for ca, renglones in por_ca.items()}
    al_final = [filas.pop(ca) for ca in (OTRAS, SIN_MAPA) if ca in filas]
    todas = [*_de_mayor_a_menor(list(filas.values())), *al_final]
    pie = ["La tasa refleja el volumen de emisión automática de cada autoridad, no su conducta."]
    if any(texto == "sin tasa" for f in todas for _, texto in f.celdas):
        pie.append("«sin tasa»: pocas entradas leídas para calcularla, o varias autoridades juntas.")
    return _barras(doc, "Consulta 3. Certificados con señal por autoridad certificadora",
                   "Certificados con señal por cada millón de entradas de esa autoridad en los registros leídos.",
                   list(regimenes.values()), todas, pie, misma_escala=True)


def _consulta_4(doc: dict) -> Figure:
    """Solo las dependencias. Los dos renglones que no son una van en el pie: «Sin dependencia asignada» junta sobre
    todo organismos municipales y aplastaría a las demás, y el de las no revisadas no tiene conteo (nadie buscó sus
    dominios)."""
    pie, filas = [], []
    for f in doc["consulta_4"]:
        if f["dependencia"] == SIN_DEPENDENCIA:
            pie.append("Aparte, subdominios sin dependencia asignada (sobre todo de organismos municipales y "
                       f"estatales): {_conteo(f['subdominios'])}.")
        elif f["dependencia"] == SIN_REVISAR:
            pie.append("Las dependencias sin dominio revisado no salen: su conteo es «no revisado», no 0.")
        else:
            siglas = f" ({f['siglas']})" if f["siglas"] else ""
            filas.append(Fila(_recortar(f["dependencia"], siglas), (_celda(f["subdominios"]),),
                              cero=f["subdominios"] == 0))
    ventana = doc["ventana_gob_mx"]
    return _barras(doc, "Consulta 4. Subdominios nuevos de gob.mx por dependencia",
                   "Subdominios con certificado nuevo, por dependencia de la APF con al menos un dominio revisado. "
                   f"Ventana: {_dia(ventana['desde'])} a {_dia(ventana['hasta'])} (UTC).",
                   [""], _juntar(_de_mayor_a_menor(filas), "dependencias", "una"), pie)


CONJUNTOS = {"ti": "Contratos de TI", "fuera_ti": "Contratos fuera de TI"}
SITUACIONES = {"definitivo": ("Definitivo", AZUL), "presunto": ("Presunto", NARANJA)}
MOMENTOS = {"antes": "antes del listado", "despues": "después del listado", "sin_fecha": "sin fecha"}


def _consulta_5(doc: dict) -> Figure:
    """Un renglón por conjunto, situación y momento, sin ningún total: presunto no se suma con definitivo, ni TI con
    fuera de TI."""
    q = {(f["conjunto"], f["situacion"], f["momento"]): f for f in doc["consulta_5"] if f["dependencia"] == NACIONAL}
    filas = []
    for conjunto, titulo in CONJUNTOS.items():
        renglones = [Fila(f"{nombre}, {cuando}",
                          (_celda(f["contratos"]), _celda(f["monto_mxn"], escala=1_000_000, si_falta=(
                              "sin contratos" if f["contratos"] == 0 else SUPRIMIDO))), color)
                     for situacion, (nombre, color) in SITUACIONES.items() for momento, cuando in MOMENTOS.items()
                     if (f := q.get((conjunto, situacion, momento)))]
        filas += [Fila(titulo), *renglones] if renglones else []
    return _barras(doc, "Consulta 5. Contratos de la APF con proveedores de la lista 69-B",
                   "Cifra nacional, solo personas morales, por situación en la lista y por la fecha del contrato "
                   "frente al listado.", ["Contratos", "Monto (millones de pesos)"], filas,
                   ["Presunto no es definitivo, y los contratos de TI y fuera de TI son conjuntos aparte: no se suman.",
                    "Antes y después solo describen fechas. El monto se publica con 5 o más proveedores."])


def _estados(doc: dict) -> Figure:
    q = doc["estados"]
    filas = [Fila(_nombre(f["nombre"]), (_celda(f["por_100k"]),), cero=f["total"] == 0) for f in q["filas"]]
    return _barras(doc, "Estados. Señales por cada 100 mil habitantes",
                   "Dominios con señal que imitan un dominio oficial estatal o nombran un estado junto con un servicio "
                   "estatal.", [""], _juntar(_de_mayor_a_menor(filas), "estados", "uno"),
                   ["Dice a qué estado apuntan las señales, no desde dónde operan ni dónde hay víctimas.",
                    f"Señales sin estado: {_conteo(q['sin_estado'])}. Población: {q['fuente_poblacion']}."])


FIGURAS = {"consulta_1": _consulta_1, "consulta_2": _consulta_2, "consulta_3": _consulta_3,
           "consulta_4": _consulta_4, "consulta_5": _consulta_5, "estados": _estados}


def figura(bloque: str, doc: dict) -> Figure:
    with estilo():
        return FIGURAS[bloque](doc)


def graficas(doc: dict) -> dict[str, str]:
    """bloque → SVG. Supone un documento que ya pasó `validar`."""
    salida = {}
    for bloque in FIGURAS:
        fig = figura(bloque, doc)
        archivo = io.StringIO()
        with estilo():  # sin metadatos: la fecha cambiaría los bytes y lo demás no aporta
            fig.savefig(archivo, format="svg", facecolor=FONDO,
                        metadata=dict.fromkeys(("Date", "Creator", "Format", "Type")))
        salida[bloque] = archivo.getvalue()
    return salida


def _donde(problema: str) -> str:
    """«bloque: tipo» de un problema de `validar`. Su ruta puede traer una clave ajena al contrato (un dominio), así
    que solo se nombran los bloques del esquema. El `_bloque` del export no sirve aquí: deja ver una clave ajena de
    primer nivel, y su módulo carga los drivers de Cassandra y Neo4j."""
    tipo, _, ruta = problema.partition(": ")
    if tipo not in ("esquema", "despeje"):
        ruta, _, tipo = problema.rpartition(": ")
    bloque = re.match(r"\w*", ruta.removeprefix("$."))[0]
    return f"{bloque if bloque in json.loads(ESQUEMA.read_text())['properties'] else 'documento'}: {tipo}"


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description="Dibuja un SVG por bloque de agregados.json.")
    args.add_argument("--entrada", type=Path, default=ENTRADA, help="el JSON público, ya suprimido")
    args.add_argument("--salida", type=Path, default=SALIDA, help="carpeta de los SVG")
    opciones = args.parse_args(argv)
    if opciones.entrada.resolve().is_relative_to(PRIVADO.resolve()):
        args.error("--entrada no puede estar en datos/privado/: las gráficas salen solo del JSON público")
    try:
        doc = json.loads(opciones.entrada.read_text(encoding="utf-8"))
        problemas = validar(doc)  # truena con un JSON que no tiene la forma del contrato (una lista, por ejemplo)
    except Exception as error:  # noqa: BLE001 — solo el tipo: el mensaje podría traer un valor
        print(f"ALTO: {type(error).__name__} al leer o validar {opciones.entrada}; no se dibuja nada", file=sys.stderr)
        return 1
    if problemas:
        for donde in sorted({_donde(p) for p in problemas}):
            print(f"problema en {donde}", file=sys.stderr)
        print(f"ALTO: {len(problemas)} problema(s); no se dibuja nada", file=sys.stderr)
        return 1
    svgs = graficas(doc)
    opciones.salida.mkdir(parents=True, exist_ok=True)
    for bloque, svg in svgs.items():
        (opciones.salida / f"{bloque}.svg").write_text(svg, encoding="utf-8")
    print(f"{len(svgs)} gráficas → {opciones.salida}{' (EJEMPLO)' if doc['sintetico'] else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
