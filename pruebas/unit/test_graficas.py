"""Gráficas estáticas desde agregados.json (Plan 3, Tarea 14). Entra el ejemplo sintético, o el mismo ejemplo vestido
de real con nombres del vocabulario cerrado: ninguna cifra es real."""

import copy
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import to_rgba
from matplotlib.text import Text

from analisis import graficas as gr
from analisis.contrato import (DEL_EJEMPLO, RAIZ, SIN_DEPENDENCIA, SIN_REVISAR, Prohibidos, acusaciones, validar,
                               vocabulario_base)
from analisis.fugas import revisar_texto

EJEMPLO = RAIZ / "publico" / "agregados.ejemplo.json"
VACIOS = Prohibidos(frozenset(), frozenset(), frozenset())
BLOQUES = ("consulta_1", "consulta_2", "consulta_3", "consulta_4", "consulta_5", "estados")


def ejemplo() -> dict:
    return json.loads(EJEMPLO.read_text(encoding="utf-8"))


def como_real() -> dict:
    """El ejemplo con `sintetico: false`: cada nombre inventado pasa a uno del catálogo (los más largos, que son los
    que se podrían cortar) y se quita todo rastro del ejemplo."""
    vocabulario = vocabulario_base()
    cambios = {" (sintético)": ""}
    for clave in ("ca", "dependencia", "siglas"):
        largos = sorted(vocabulario[clave], key=lambda n: (-len(n), n))
        largos = [n for n in largos if n.isascii()]
        cambios |= dict(zip(sorted(DEL_EJEMPLO[clave]), largos))
    doc = ejemplo()

    def vestir(nodo):
        if isinstance(nodo, dict):
            return {k: vestir(v) for k, v in nodo.items()}
        if isinstance(nodo, list):
            return [vestir(v) for v in nodo]
        if isinstance(nodo, str):
            for antes, despues in cambios.items():
                nodo = nodo.replace(antes, despues) if antes.startswith(" ") else (despues if nodo == antes else nodo)
        return nodo

    doc = vestir(doc) | {"sintetico": False}
    doc["notas"] = [n for n in doc["notas"] if n["id"] != "aviso"]
    assert validar(doc) == []
    return doc


def textos(svg: str) -> list[str]:
    return ["".join(t.itertext()) for t in ET.fromstring(svg).iter("{http://www.w3.org/2000/svg}text")]


def textos_de(fig) -> list[str]:
    return [t.get_text() for t in fig.texts] + [t.get_text() for ax in fig.axes for t in ax.texts]


def panel(fig, nombre: str):
    return next(ax for ax in fig.axes if ax.get_gid() == nombre)


def renglones(fig) -> list[tuple[str, ...]]:
    """Una gráfica de barras como se lee, de arriba abajo: lo que está a la misma altura, de izquierda a derecha. Sale
    de la posición en el lienzo, no del orden en que se dibujó. El primero es el encabezado, si hay."""
    zona = fig.axes[0].get_window_extent()
    puestos = [(*fig.transFigure.transform(t.get_position()), t) for t in fig.texts if t.get_gid() != "marca-de-agua"]
    puestos += [(*ax.transData.transform(t.xy), t) for ax in fig.axes for t in ax.texts]
    filas: list[tuple[float, list[tuple[float, str]]]] = []
    for x, y, t in sorted(puestos, key=lambda p: -p[1]):
        if not zona.y0 < y < zona.y1 + 0.19 * fig.dpi:  # el encabezado va 0.18 pulgadas arriba; la bajada, 0.26
            continue
        if not filas or filas[-1][0] - y > 2:
            filas.append((y, []))
        filas[-1][1].append((x, t.get_text()))
    return [tuple(texto for _, texto in sorted(fila)) for _, fila in filas]


def test_celda_suprimida_no_se_dibuja_como_cero():
    """Barras: solo las celdas con número llevan barra y las demás dicen «suprimido»; un 0 publicado dice «0»."""
    doc = ejemplo()
    doc["consulta_1"]["por_tamano"] = [{"rango": "3-4", "n": 31}, {"rango": "5-9", "n": "x"},
                                       {"rango": "10-49", "n": "<5"}, {"rango": "50-199", "n": 0}]
    ax = gr.figura("consulta_1", doc).axes[0]
    assert [(b.get_width(), round(b.get_y() + b.get_height() / 2)) for b in ax.patches] == [(31, 0), (0, 3)]
    assert [t.get_text() for t in ax.texts] == ["31", "suprimido", "suprimido", "0"]

    for bloque, filas, campo in (("consulta_4", doc["consulta_4"][:6], "subdominios"),
                                 ("estados", doc["estados"]["filas"], "por_100k")):
        ax = gr.figura(bloque, doc).axes[0]
        visibles = [f[campo] for f in filas if isinstance(f[campo], (int, float))]
        assert sorted(b.get_width() for b in ax.patches) == sorted(visibles)
        assert [t.get_text() for t in ax.texts].count("suprimido") + sum(
            int(r[0].split()[0]) for r in renglones(gr.figura(bloque, doc)) if r[-1].startswith("suprimido en cada")
        ) == len(filas) - len(visibles) > 0  # 5 o más van juntos en un renglón que dice cuántos son


def test_serie_suprimida_no_se_dibuja_como_cero_ni_se_une():
    """Líneas: el punto oculto parte la línea y va a su propia franja, debajo del 0."""
    doc = ejemplo()
    doc["consulta_2"] = {
        "tiempos": [{"t": f"2026-12-{d}", "regimen": "r2", "completa": d < 16} for d in range(10, 17)],
        "series": [{"id": "sat", "nombre": "SAT (sintético)", "puntos": [6, 40, "<5", 12, "x", 0, 9]}]}
    ax = panel(gr.figura("consulta_2", doc), "sat")
    lineas = {g: [linea for linea in ax.lines if linea.get_gid() == g] for g in ("tramo", "suprimido", "incompleto")}
    assert [list(linea.get_ydata()) for linea in lineas["tramo"]] == [[6, 40], [12], [0]]
    (ocultos,) = lineas["suprimido"]
    assert len(ocultos.get_xdata()) == 2 and all(y < 0 for y in ocultos.get_ydata())
    assert ocultos.get_linestyle() == "None"
    (incompleto,) = lineas["incompleto"]  # el último día sigue llenándose: no se une con el anterior
    assert list(incompleto.get_ydata()) == [9]


def test_ninguna_linea_une_dos_regimenes_ni_salta_un_dia():
    tiempos = [{"t": t, "regimen": r, "completa": True} for t, r in
               (("2026-12-07", "r1"), ("2026-12-08", "r1"), ("2026-12-09", "r2"), ("2026-12-10", "r2"),
                ("2026-12-12", "r2"))]
    assert gr.tramos(tiempos, [5, 6, 7, 8, 9]) == [[0, 1], [2, 3], [4]]
    assert gr.tramos(tiempos, ["<5", 6, "x", 8, 0]) == [[1], [3], [4]]


def test_un_punto_por_regimen_va_en_barras():
    """Cuando el export baja la serie a un punto por régimen no hay línea que dibujar."""
    doc = ejemplo()
    doc["consulta_2"] = {
        "tiempos": [{"t": "2026-12-10", "regimen": "r2", "completa": False}],
        "series": [{"id": "sat", "nombre": "SAT (sintético)", "puntos": [80]},
                   {"id": "otras", "nombre": "Otras marcas", "puntos": ["<5"]}]}
    (ax,) = gr.figura("consulta_2", doc).axes
    assert [b.get_width() for b in ax.patches] == [80]
    assert [t.get_text() for t in ax.texts] == ["80", "suprimido"]


def test_cada_numero_va_en_su_renglon():
    """La etiqueta y su número a la misma altura, y en la columna de su régimen."""
    doc = ejemplo()
    assert renglones(gr.figura("consulta_1", doc)) == [
        ("3-4 dominios", "31"), ("5-9 dominios", "suprimido"), ("10-49 dominios", "suprimido"),
        ("50-199 dominios", "0"), ("200+ dominios", "0")]
    assert renglones(gr.figura("consulta_3", doc)) == [
        ("Régimen r1, desde el 23 nov", "Régimen r2, desde el 9 dic"),
        ("CA de ejemplo B", "47.96", "37.07"), ("CA de ejemplo A", "167.75", "36.75"),
        ("CA de ejemplo C", "suprimido", "15.20"), ("CA de ejemplo D", "0.69", "suprimido"),
        ("CA de ejemplo E", "0", "suprimido"), ("Otras (juntas)", "suprimido", "0.37")]
    assert renglones(gr.figura("consulta_4", doc)) == [
        (f"Dependencia de ejemplo {i} (EJ{i})", n)
        for i, n in ((1, "55"), (3, "30"), (4, "14"), (5, "0"), (2, "suprimido"), (6, "suprimido"))]
    estados = renglones(gr.figura("estados", doc))
    con_tasa = [f for f in doc["estados"]["filas"] if f["por_100k"] is not None]
    ocultos = len(doc["estados"]["filas"]) - len(con_tasa)
    assert ocultos >= gr.MIN_JUNTAR and len(estados) == len(con_tasa) + 1  # los ocultos van en un solo renglón
    assert dict(estados) == {f"{ocultos} estados": "suprimido en cada uno"} | {
        f["nombre"].removesuffix(" (sintético)"): f"{f['por_100k']:.2f}" if f["por_100k"] else "0" for f in con_tasa}


def test_consulta_5_cada_situacion_con_su_numero_y_su_color():
    """Presunto no es definitivo: con 12 valores distintos, un cambio de situación, momento o conjunto se nota."""
    doc = ejemplo()
    casos = [(c, s, m) for c in ("ti", "fuera_ti") for s in ("definitivo", "presunto")
             for m in ("antes", "despues", "sin_fecha")]
    doc["consulta_5"] = [{"dependencia": "Nacional", "conjunto": c, "situacion": s, "momento": m, "contratos": 11 + i,
                          "proveedores": 9, "monto_mxn": (30 + i) * 1e6, "proporcion_gasto_ti": None}
                         for i, (c, s, m) in enumerate(casos)][::-1]  # el orden del JSON no importa
    fig = gr.figura("consulta_5", doc)
    assert renglones(fig) == [
        ("Contratos", "Monto (millones de pesos)"),
        ("Contratos de TI",),
        ("Definitivo, antes del listado", "11", "30.00"),
        ("Definitivo, después del listado", "12", "31.00"),
        ("Definitivo, sin fecha", "13", "32.00"),
        ("Presunto, antes del listado", "14", "33.00"),
        ("Presunto, después del listado", "15", "34.00"),
        ("Presunto, sin fecha", "16", "35.00"),
        ("Contratos fuera de TI",),
        ("Definitivo, antes del listado", "17", "36.00"),
        ("Definitivo, después del listado", "18", "37.00"),
        ("Definitivo, sin fecha", "19", "38.00"),
        ("Presunto, antes del listado", "20", "39.00"),
        ("Presunto, después del listado", "21", "40.00"),
        ("Presunto, sin fecha", "22", "41.00")]
    color = {"definitivo": to_rgba(gr.AZUL), "presunto": to_rgba(gr.NARANJA)}
    for ax, primero in zip(fig.axes, (11, 30)):  # la barra mide lo que dice su número
        assert {b.get_width(): b.get_facecolor() for b in ax.patches} == {
            primero + i: color[s] for i, (_, s, _) in enumerate(casos)}


def test_consulta_5_no_suma_situaciones_ni_conjuntos():
    """12 renglones por columna, uno por conjunto, situación y momento: ni presunto con definitivo ni TI con fuera
    de TI. Con 0 contratos el monto no está suprimido: no hay."""
    doc = ejemplo()
    contratos, monto = gr.figura("consulta_5", doc).axes
    assert len(contratos.texts) == len(monto.texts) == 12
    visibles = [f["contratos"] for f in doc["consulta_5"] if isinstance(f["contratos"], int)]
    assert sorted(b.get_width() for b in contratos.patches) == sorted(visibles)
    assert len({b.get_facecolor() for b in contratos.patches}) == 2
    montos = [t.get_text() for t in monto.texts]
    ceros = sum(f["contratos"] == 0 for f in doc["consulta_5"])
    assert montos.count("sin contratos") == ceros
    assert montos.count("suprimido") == sum(f["monto_mxn"] is None for f in doc["consulta_5"]) - ceros
    etiquetas = [t for t in textos_de(gr.figura("consulta_5", doc)) if t.startswith(("Definitivo,", "Presunto,"))]
    assert len(etiquetas) == 12


def test_null_que_no_es_supresion_dice_lo_que_es():
    """Una tasa null con sus señales a la vista («Otras», o una autoridad con pocas entradas) no es una celda
    suprimida; los subdominios null del renglón sin revisar, tampoco."""
    doc = ejemplo()
    doc["consulta_3"] = [
        {"regimen": "r2", "ca": "CA de ejemplo A", "senales": 12, "entradas": 50_000, "por_millon": None},
        {"regimen": "r2", "ca": "CA de ejemplo B", "senales": "<5", "entradas": 900_000, "por_millon": None},
        {"regimen": "r2", "ca": "CA de ejemplo C", "senales": 0, "entradas": 900_000, "por_millon": 0.0}]
    ax = gr.figura("consulta_3", doc).axes[0]
    assert sorted(t.get_text() for t in ax.texts) == ["0", "sin tasa", "suprimido"]
    q4 = gr.figura("consulta_4", doc)
    assert any("no revisado" in t for t in textos_de(q4))
    assert not any(t.startswith(SIN_REVISAR) for t in textos_de(q4))


@pytest.mark.parametrize("valor, dicho", [(184, "184"), ("<5", "suprimido")])
def test_sin_dependencia_asignada_va_en_el_pie(valor, dicho):
    doc = ejemplo()
    next(f for f in doc["consulta_4"] if f["dependencia"] == SIN_DEPENDENCIA)["subdominios"] = valor
    assert (f"Aparte, subdominios sin dependencia asignada (sobre todo de organismos municipales y estatales): {dicho}."
            in textos_de(gr.figura("consulta_4", doc)))


def test_muchos_renglones_omiten_los_ceros_y_lo_dicen():
    doc = ejemplo()
    fila = doc["consulta_4"][0]
    n = gr.MAX_FILAS
    doc["consulta_4"] = [fila | {"dependencia": f"Dependencia de ejemplo {i}", "siglas": None, "subdominios": v}
                         for i, v in enumerate([7] * n + [0] * 3 + ["<5"] * 2)]
    fig = gr.figura("consulta_4", doc)
    assert len(fig.axes[0].patches) == n
    assert [t.get_text() for t in fig.axes[0].texts].count("suprimido") == 2
    assert "Renglones con 0 que no se dibujan: 3." in textos_de(fig)


def test_muchos_renglones_iguales_van_en_uno_solo():
    doc = ejemplo()
    base = next(f for f in doc["estados"]["filas"])
    doc["estados"]["filas"] = [{**base, "nombre": f"Entidad {n}", "total": t, "por_100k": v} for n, t, v in
                               [(1, 9, 0.4), (2, "<5", None), (3, "<5", None), *((n, 0, 0) for n in range(4, 12))]]
    assert renglones(gr.figura("estados", doc)) == [
        ("Entidad 1", "0.40"), ("8 estados", "0 en cada uno"), ("Entidad 2", "suprimido"), ("Entidad 3", "suprimido")]
    dep = doc["consulta_4"][0]
    doc["consulta_4"] = [{**dep, "dependencia": f"Dependencia {n}", "siglas": None, "subdominios": v} for n, v in
                         [(1, 12), *((n, "<5") for n in range(2, 9)), (9, 0)]]
    dibujados = renglones(gr.figura("consulta_4", doc))
    assert dibujados == [("Dependencia 1", "12"), ("Dependencia 9", "0"),
                         ("7 dependencias", "suprimido en cada una")]
    assert any("No es 0" in t for t in textos_de(gr.figura("consulta_4", doc)))  # la explicación no se pierde


def test_desglose_vacio_se_dice():
    doc = ejemplo()
    doc["consulta_1"] |= {"total": "x", "por_tamano": []}
    doc["consulta_3"] = doc["consulta_4"] = doc["consulta_5"] = []
    doc["consulta_2"] = {"tiempos": [], "series": []}
    assert "suprimido" in textos_de(gr.figura("consulta_1", doc))
    for bloque in ("consulta_2", "consulta_3", "consulta_4", "consulta_5"):
        assert "sin renglones en esta corrida" in textos_de(gr.figura(bloque, doc))


@pytest.mark.parametrize("armar", [ejemplo, como_real])
def test_svg_pasa_validar(armar):
    """Los textos de cada SVG, puestos como notas del documento, pasan `validar`; y el archivo completo pasa los
    patrones y el vocabulario de la compuerta de fuga."""
    doc = armar()
    svgs = gr.graficas(doc)
    assert tuple(svgs) == BLOQUES
    for bloque, svg in svgs.items():
        vistos = textos(svg)  # texto como texto, no como trazos
        assert len(vistos) > 5
        con_textos = copy.deepcopy(doc)
        con_textos["notas"] += [{"id": f"svg-{i}", "texto": t} for i, t in enumerate([*vistos, " ".join(vistos)])]
        assert validar(con_textos) == [], bloque
        assert revisar_texto(svg, VACIOS) == [] and acusaciones(svg) == [], bloque


def test_ejemplo_lleva_marca_ejemplo():
    assert all("EJEMPLO" in textos(svg) for svg in gr.graficas(ejemplo()).values())
    assert not any("ejemplo" in svg.lower() for svg in gr.graficas(como_real()).values())


def test_fondo_solido():
    """El README se ve en claro y en oscuro: el primer trazo es un rectángulo opaco del tamaño del lienzo."""
    for svg in gr.graficas(ejemplo()).values():
        fondo = next(ET.fromstring(svg).iter("{http://www.w3.org/2000/svg}path"))
        assert "fill: #ffffff" in fondo.get("style") and "opacity: 0" not in fondo.get("style")


def test_ninguna_marca_se_corta_con_el_borde_del_panel():
    """Sin celdas ocultas el 0 queda casi en el borde de abajo, y el primer y el último día en los lados."""
    doc = ejemplo()
    doc["consulta_2"] = {
        "tiempos": [{"t": f"2026-12-{d}", "regimen": "r2", "completa": d < 13} for d in range(10, 14)],
        "series": [{"id": "sat", "nombre": "SAT (sintético)", "puntos": [40, 30, 25, 0]},
                   {"id": "otras", "nombre": "Otras marcas", "puntos": [0, 12, 0, 0]}]}
    for origen in (doc, ejemplo()):
        lineas = [g for g in ET.fromstring(gr.graficas(origen)["consulta_2"]).iter("{http://www.w3.org/2000/svg}g")
                  if g.get("id") in ("tramo", "incompleto", "suprimido")]
        assert lineas and not any(n.get("clip-path") for g in lineas for n in g.iter())


@pytest.mark.parametrize("armar", [ejemplo, como_real])
@pytest.mark.parametrize("bloque", BLOQUES)
def test_ningun_texto_se_corta_ni_se_encima(armar, bloque):
    with gr.estilo():
        fig = gr.figura(bloque, armar())
        lienzo = FigureCanvasAgg(fig)
        lienzo.draw()
        marco = fig.bbox
        cajas = []
        for t in fig.findobj(Text):  # todos: también títulos de panel, ejes y leyenda
            if not t.get_text() or not t.get_visible() or t.get_gid() == "marca-de-agua":
                continue
            caja = t.get_window_extent(lienzo.get_renderer())
            assert caja.x0 >= 0 and caja.y0 >= 0 and caja.x1 <= marco.x1 and caja.y1 <= marco.y1, t.get_text()
            cajas.append((t.get_text(), caja))
        for i, (uno, a) in enumerate(cajas):
            for otro, b in cajas[i + 1:]:
                ancho = min(a.x1, b.x1) - max(a.x0, b.x0)
                alto = min(a.y1, b.y1) - max(a.y0, b.y0)
                assert ancho <= 1 or alto <= 2, f"«{uno}» encima de «{otro}»"


def _correr(entrada: Path, salida: Path) -> int:
    return gr.main(["--entrada", str(entrada), "--salida", str(salida)])


def test_dos_corridas_dan_los_mismos_bytes(tmp_path, capsys):
    assert _correr(EJEMPLO, tmp_path / "a") == 0
    # en otro proceso, con otra semilla de hash
    subprocess.run([sys.executable, "-m", "analisis.graficas", "--entrada", str(EJEMPLO), "--salida",
                    str(tmp_path / "b")], cwd=RAIZ, check=True, env={**os.environ, "PYTHONHASHSEED": "7"},
                   capture_output=True)
    nombres = sorted(p.name for p in (tmp_path / "a").iterdir())
    assert nombres == [f"{b}.svg" for b in BLOQUES]
    for nombre in nombres:
        assert (tmp_path / "a" / nombre).read_bytes() == (tmp_path / "b" / nombre).read_bytes()
    assert "6 gráficas" in capsys.readouterr().out


def test_documento_que_no_valida_no_se_dibuja(tmp_path, capsys):
    doc = ejemplo()
    doc["consulta_1"]["por_tamano"][1]["n"] = 3  # un conteo de 1 a 4 sin suprimir
    entrada = tmp_path / "malo.json"
    entrada.write_text(json.dumps(doc), encoding="utf-8")
    assert _correr(entrada, tmp_path / "salida") == 1
    assert not (tmp_path / "salida").exists()
    assert "problema en consulta_1: esquema" in capsys.readouterr().err


def test_una_clave_ajena_no_sale_por_pantalla(tmp_path, capsys):
    """La ruta de un problema trae la clave del JSON, que puede ser un dominio: solo se nombran bloques del contrato."""
    doc = ejemplo()
    doc["consulta_1"]["banco-inventado.test"] = 1
    doc["otro-inventado.test"] = {"tercero-inventado.test": 1}
    entrada = tmp_path / "malo.json"
    entrada.write_text(json.dumps(doc), encoding="utf-8")
    assert _correr(entrada, tmp_path / "salida") == 1
    visto = capsys.readouterr()
    assert "inventado" not in visto.out + visto.err
    assert "problema en consulta_1: dominio" in visto.err and "problema en documento: dominio" in visto.err


@pytest.mark.parametrize("contenido", ["[]", "3", "null", "{", '{"consulta_2": [3]}'])
def test_json_sin_la_forma_del_contrato_se_rechaza(tmp_path, capsys, contenido):
    entrada = tmp_path / "otro.json"
    entrada.write_text(contenido, encoding="utf-8")
    assert _correr(entrada, tmp_path / "salida") == 1
    assert capsys.readouterr().err.startswith("ALTO: ")
    assert not (tmp_path / "salida").exists()


def test_entrada_privada_o_ausente_se_rechaza(tmp_path, capsys):
    with pytest.raises(SystemExit):
        _correr(RAIZ / "datos" / "privado" / "consultas.json", tmp_path / "salida")
    assert _correr(tmp_path / "no-existe.json", tmp_path / "salida") == 1
    assert not (tmp_path / "salida").exists()
