import copy
import json
from pathlib import Path

import pytest

from analisis.contrato import Prohibidos, despejes, validar, vocabulario_base
from pruebas.ficticios import DOMINIO_UNO, PROVEEDOR_UNO, RFC_UNO

EJEMPLO = Path(__file__).resolve().parents[2] / "publico" / "agregados.ejemplo.json"
PROHIBIDOS = Prohibidos(dominios=frozenset({DOMINIO_UNO}), rfc=frozenset({RFC_UNO}),
                        nombres=frozenset({PROVEEDOR_UNO}))


@pytest.fixture
def doc():
    return json.loads(EJEMPLO.read_text())


def _con_nota(doc: dict, texto: str) -> dict:
    otro = copy.deepcopy(doc)
    otro["notas"].append({"id": "prueba", "texto": texto})
    return otro


def _textos(nodo):
    """Todos los pares (clave, valor) de cadenas del documento."""
    if isinstance(nodo, dict):
        for k, v in nodo.items():
            if isinstance(v, str):
                yield k, v
            yield from _textos(v)
    elif isinstance(nodo, list):
        for v in nodo:
            yield from _textos(v)


def test_ejemplo_sintetico_es_valido(doc):
    assert validar(doc) == []
    assert doc["sintetico"] is True


def test_esquema_rechaza_conteo_3(doc):
    doc["consulta_1"]["total"] = 3
    problemas = validar(doc)
    assert problemas and any("consulta_1" in p for p in problemas)


def test_validar_detecta_dominio_rfc_y_prohibidos(doc):
    con_fugas = _con_nota(_con_nota(doc, f"visto en {DOMINIO_UNO}"), f"proveedor {RFC_UNO}")
    con_fugas["consulta_4"][0]["dependencia"] = PROVEEDOR_UNO
    vocabulario = {**vocabulario_base(), "dependencia": vocabulario_base()["dependencia"] | {PROVEEDOR_UNO}}
    assert len(validar(con_fugas, PROHIBIDOS, vocabulario)) == 3
    assert validar(_con_nota(doc, "subdominios *.gob.mx"), PROHIBIDOS) == []
    assert len(validar(_con_nota(doc, "subdominios de sat.gob.mx"), PROHIBIDOS)) == 1


def test_nota_con_nombre_de_archivo_falla(doc):
    assert len(validar(_con_nota(doc, "sale de agregados.json"))) == 1


def test_validar_rechaza_fraude_y_campana_sin_candidato(doc):
    assert len(validar(_con_nota(doc, "campaña de fraude"))) == 2
    assert validar(_con_nota(doc, "candidatos a campaña")) == []
    assert validar(_con_nota(doc, "una señal no es fraude confirmado")) == []


def test_ca_fuera_del_vocabulario_falla(doc):
    doc["consulta_3"][0]["ca"] = "CA Inventada"
    problemas = validar(doc)
    assert len(problemas) == 1 and "consulta_3" in problemas[0]


def test_sin_mapa_es_vocabulario_de_ca(doc):
    """La CA de un CN sin fila en emisores.csv se llama como el nodo `:CA` que arma la carga; el export no puede
    fallar por ella, sea sintético o real."""
    from procesamiento.cargar_neo4j import SIN_MAPA

    doc["consulta_3"][0]["ca"] = SIN_MAPA
    assert validar(doc) == []
    doc["sintetico"] = False
    assert not any(p.startswith("consulta_3[0].ca") for p in validar(doc))


def test_ejemplo_no_nombra_ca_ni_dependencias_reales(doc):
    assert doc["notas"][0]["texto"].startswith("DATOS SINTÉTICOS: ninguna cifra de este archivo es real")
    for clave, valor in _textos(doc):
        if clave == "nombre":
            assert valor.endswith(" (sintético)"), valor
        if clave == "ca":
            assert valor.startswith("CA de ejemplo ") or valor == "Otras", valor
        if clave == "dependencia":
            assert valor.startswith("Dependencia de ejemplo ") or valor in ("Nacional", "Otras",
                                                                            "Sin dependencia asignada",
                                                                            "Dependencias sin dominio revisado"), valor
        if clave == "siglas":
            assert valor.startswith("EJ"), valor


def test_real_no_trae_rastros_del_ejemplo(doc):
    doc["sintetico"] = False
    problemas = validar(doc)
    assert any("sintético" in p for p in problemas)
    # Las CA y dependencias de ejemplo solo valen con `sintetico: true`.
    assert all("sintético" in p or "vocabulario cerrado" in p for p in problemas)


def test_ninguna_celda_se_despeja_en_el_ejemplo(doc):
    assert despejes(doc) == []


def test_despejes_encuentra_cada_inciso(doc):
    fila = doc["estados"]["filas"][0]
    # (1) una sola parte oculta con el total visible
    uno = copy.deepcopy(doc)
    uno["estados"]["filas"][0].update(nivel1="<5", nivel2=20, total=23, por_100k=None)
    assert any("estados.filas[0]" in p for p in despejes(uno))
    # (2) resto forzado: dos «<5» que suman 2
    dos = copy.deepcopy(doc)
    dos["consulta_1"]["por_tamano"] = [{"rango": "3", "n": "<5"}, {"rango": "4-5", "n": "<5"},
                                       {"rango": "6+", "n": 20}]
    dos["consulta_1"]["total"] = 22
    assert any("consulta_1.total" in p for p in despejes(dos))
    # (3) una tasa visible con su conteo oculto
    tres = copy.deepcopy(doc)
    tres["estados"]["filas"][0].update(nivel1="<5", nivel2="<5", total="<5", por_100k=0.1)
    assert any("por_100k" in p for p in despejes(tres))
    assert fila == doc["estados"]["filas"][0]


# --- Tarea 10b: KPI coherentes, vocabulario de dependencias y consultas 4 y 5 (contrato 3.0.0) ------------------

def test_kpi_unidad_coherente_con_id(doc):
    """Auditoría I5 del tablero: la unidad decide el tipo del valor, así que un KPI de casos con unidad de operación
    publicaría un 3 sin suprimir. `entradas`/`errores` solo valen para las métricas de operación y `por_ciento` solo
    para `celdas_ocultas_pct.*`."""
    assert validar(doc) == []
    for id_, unidad, valor in (("senales", "entradas", 3), ("menciones", "errores", 2),
                               ("subdominios_gobmx", "por_ciento", 3.0),
                               ("celdas_ocultas_pct.consulta_1", "dominios", 5), ("entradas", "dominios", 5)):
        otro = copy.deepcopy(doc)
        otro["kpis"] = [{"id": id_, "nombre": "KPI de prueba (sintético)", "valor": valor, "unidad": unidad}]
        assert any(p.startswith("kpis[0]") for p in validar(otro)), (id_, unidad)


def test_vocabulario_base_trae_las_dependencias_revisadas_del_catalogo():
    """Sin el vocabulario de dependencias, todo renglón real de las consultas 4 y 5 salía «fuera del vocabulario
    cerrado» (auditoría del tablero)."""
    import csv

    from analisis.contrato import ESTATICOS

    with (ESTATICOS / "dependencias_gobmx.csv").open(newline="", encoding="utf-8") as f:
        revisadas = [r for r in csv.DictReader(f) if r["estado_revision"] == "revisado"]
    base = vocabulario_base()
    assert revisadas and {r["nombre"] for r in revisadas if r["nombre"]} <= base["dependencia"]
    assert {r["siglas"] for r in revisadas if r["siglas"]} <= base["siglas"]


def test_consulta_5_lleva_conjunto_y_no_repite_renglones(doc):
    """Contrato 3.0.0: cada renglón de la consulta 5 dice su conjunto (TI o fuera de TI). Los dos no se traslapan y
    su unión nunca se publica: un renglón sin conjunto, con otro conjunto o repetido no pasa."""
    conjuntos = {(f["conjunto"], f["situacion"], f["momento"]) for f in doc["consulta_5"]}
    assert {c for c, _, _ in conjuntos} == {"ti", "fuera_ti"} and len(conjuntos) == len(doc["consulta_5"]) == 12
    sin = copy.deepcopy(doc)
    del sin["consulta_5"][0]["conjunto"]
    assert any("consulta_5" in p for p in validar(sin))
    union = copy.deepcopy(doc)
    union["consulta_5"][0]["conjunto"] = "todos"
    assert any("consulta_5" in p for p in validar(union))
    repetido = copy.deepcopy(doc)
    repetido["consulta_5"].append(copy.deepcopy(repetido["consulta_5"][0]))
    assert any("consulta_5" in p and "repetido" in p for p in validar(repetido))
    proporcion = copy.deepcopy(doc)
    fuera = next(f for f in proporcion["consulta_5"] if f["conjunto"] == "fuera_ti")
    fuera["proporcion_gasto_ti"] = 0.5
    assert any("consulta_5" in p for p in validar(proporcion))


def test_consulta_4_sin_dominio_revisado_no_publica_subdominios(doc):
    """El renglón «Dependencias sin dominio revisado» lleva sus contratos pero no subdominios (nadie los buscó:
    `null`, no 0); ningún otro renglón puede dejar los subdominios en `null`. Ese `null` no entra a la relación con
    el KPI, que sigue revisando los demás renglones."""
    from analisis.contrato import SIN_REVISAR

    fila = next(f for f in doc["consulta_4"] if f["dependencia"] == SIN_REVISAR)
    assert fila["subdominios"] is None and fila["siglas"] is None
    cero = copy.deepcopy(doc)
    next(f for f in cero["consulta_4"] if f["dependencia"] == SIN_REVISAR)["subdominios"] = 0
    assert any("consulta_4" in p for p in validar(cero))
    nulo = copy.deepcopy(doc)
    nulo["consulta_4"][0]["subdominios"] = None
    assert any("consulta_4" in p for p in validar(nulo))
    # la relación con el KPI sigue viva: una sola celda oculta con el total visible se despeja
    uno = copy.deepcopy(doc)
    for f in uno["consulta_4"]:
        if isinstance(f["subdominios"], str):
            f["subdominios"] = 0
    total = sum(f["subdominios"] for f in uno["consulta_4"] if isinstance(f["subdominios"], int))
    grande = next(f for f in uno["consulta_4"] if isinstance(f["subdominios"], int) and f["subdominios"] >= 5)
    grande["subdominios"] = "x"
    for k in uno["kpis"]:
        if k["id"] == "subdominios_gobmx":
            k["valor"] = total
    assert any("subdominios" in p for p in despejes(uno))


def test_monto_visible_exige_5_proveedores_publicados(doc):
    fila = next(f for f in doc["consulta_4"] if f["monto_ti_mxn"] is not None)
    fila["proveedores_ti"] = 0
    assert any("monto_ti_mxn" in p for p in despejes(doc))


# --- patrones del tablero (auditoría I2, I3, I4): Python atrapa todo lo que atrapa lib/huella/fuga.ts ----------

VACIOS = Prohibidos(frozenset(), frozenset(), frozenset())


def _tipos(texto):
    from analisis.contrato import fugas_en

    return fugas_en(texto, VACIOS, dominios_por_patron=True)


def test_acusaciones_amplias_como_el_tablero():
    from analisis.contrato import acusaciones

    for texto in ("hay fraudes", "defraudaron", "actividad delictiva", "dos delitos", "una estafa", "estafadores",
                  "campañas confirmadas", "señales confirmadas", "phishings confirmados", "Phishing confirmados",
                  "FRAUDE", "unos sitios maliciosos", "ciberfraude", "fra​ude", "fra­ude"):
        assert acusaciones(texto), texto
    for raiz in ("malicioso", "defraudar", "delincuentes", "delictivo", "criminal", "ilícito", "ilegal",
                 "corrupción", "empresa fantasma", "facturero", "evasión fiscal", "lavado de dinero"):
        assert acusaciones("texto con " + raiz), raiz
    # el corpus real usa «suplanta» y «víctima»; las excepciones y «candidatos a campaña» siguen valiendo
    for texto in ("suplanta a una marca; la víctima ve un dominio", "no es fraude confirmado",
                  "no son fraude confirmado", "candidatos a campaña", "Secretaría Anticorrupción y Buen Gobierno",
                  "discriminar entre señales"):
        assert acusaciones(texto) == [], texto


def test_dominios_disfrazados_como_el_tablero():
    nombre, tld = DOMINIO_UNO.rsplit(".", 1)
    for texto in (f"{nombre}[.]{tld}", f"{nombre}(.){tld}", f"{nombre}{{.}}{tld}", f"{nombre}[dot]{tld}",
                  f"{nombre}[punto]{tld}", f"{nombre}​.{tld}", f"{nombre}.​{tld}", f"{nombre}.{tld}_r2",
                  f"{nombre}.{tld}2", f"{nombre}。{tld}", f"{nombre}｡{tld}", f"{nombre}．{tld}",
                  f"xn--{nombre}-9xa.{tld}", f"{nombre}.xn--p1ai", nombre.replace("o", "ó") + "." + tld,
                  "méxicó.gob.mx", "gоb.mx", f"sat.gob.mx.{nombre}.{tld}"):
        assert _tipos(texto) == ["dominio"], texto
    for texto in ("ver *.gob.mx y gob.mx, GOB.MX", "0.79 por 100 mil; 1.5x; 3.14",
                  "Señales de dominios. Precisión no medida.", "S.A. de C.V. y S.N.C."):
        assert _tipos(texto) == [], texto


def test_rfc_con_separadores_como_el_tablero():
    rfc = "QQQ" + "000101" + "QQ0"  # inventado; se arma por partes para que la compuerta no lo vea
    letras, fecha, resto = rfc[:3] + "Q", rfc[3:9], rfc[9:12]  # de 13 caracteres, como una persona física
    trece = letras + fecha + resto
    ancho = "".join(chr(ord(c) + 0xFEE0) for c in trece)  # anchos completos
    for texto in (f"{letras}-{fecha}-{resto}", f"{letras} {fecha} {resto}", f"{letras}{fecha}-{resto}",
                  "Ñ" + rfc[1:], f"rfc_{trece}", f"RFC:{trece}.", trece[:2] + "​" + trece[2:], ancho,
                  trece.lower()):
        assert _tipos(texto) == ["rfc"], texto
    for texto in ("2026-12-09 y 3084 señales; versión 3.0.0", "QQQQQ" + fecha + resto, trece + "1"):
        assert _tipos(texto) == [], texto


# --- auditoría de la supresión (13-dic): M2 a M5 --------------------------------------------------------------

def test_nombre_de_proveedor_con_puntos_y_sin_razon_social():
    """M2: «S.A. de C.V.» se normalizaba a «s a de c v» y no coincidía con «SA DE CV»; y el nombre sin su razón
    social («Acme Soluciones») no se buscaba. Las letras sueltas seguidas se juntan, y el nombre también se busca sin
    la razón social (si le quedan dos palabras o más y no es el de una institución)."""
    from analisis.contrato import fugas_en

    p = Prohibidos(frozenset(), frozenset(), frozenset({"ACME SOLUCIONES SA DE CV", "ZQSOFT SA DE CV"}))
    for texto in ("ACME SOLUCIONES SA DE CV", "Acme Soluciones, S.A. de C.V.", "Acme Soluciones",
                  "contrato con Acme Soluciones en 2024", "ACME SOLUCIONES S.A. DE C.V."):
        assert fugas_en(texto, p) == ["nombre"], texto
    assert fugas_en("Zqsoft, S.A. de C.V.", p) == ["nombre"]
    assert fugas_en("zqsoft", p) == []  # sin razón social le queda una sola palabra: no se busca suelta
    assert fugas_en("S.A. de C.V.", p) == [] and fugas_en("Soluciones de TI", p) == []
    # sin razón social, el nombre de una institución compradora no se vuelve prohibido
    homonimo = Prohibidos(frozenset(), frozenset(), frozenset({"INSTITUTO ZQ DE PRUEBAS SA DE CV"}),
                          permitidos=frozenset({"Instituto ZQ de Pruebas"}))
    assert fugas_en("Instituto ZQ de Pruebas", homonimo) == []
    assert fugas_en("Instituto ZQ de Pruebas, S.A. de C.V.", homonimo) == ["nombre"]


VOCABULARIO_69B = ("EFOS", "operaciones simuladas", "empresas simuladoras", "una simuladora", "evasores fiscales",
                   "evadir impuestos", "lavado", "crimen organizado", "sitios apócrifos", "un sitio falso",
                   "sitios falsos", "empresa fachada", "la lista negra", "proveedores sancionados",
                   "empresas inhabilitadas", "confirmamos la señal")


def test_vocabulario_de_la_69b_y_homoglifos():
    """M3: las palabras de acusación del contexto de la 69-B, también con letras cirílicas o griegas que se ven
    como latinas (una «а» cirílica en «frаude»). Ninguna aparece en los textos reales."""
    import yaml

    from analisis import exportar_agregados as ex
    from analisis.contrato import acusaciones

    for texto in VOCABULARIO_69B:
        assert acusaciones(texto), texto
    cirilica, griega = "fr\u0430ude", "fr\u03b1ude"  # а cirílica y α griega
    for texto in (cirilica, griega, "\u0421\u041eRRUPCI\u00d3N", "l\u0430v\u0430do",
                  "m\u0430licioso", "\u0435st\u0430f\u0430"):
        assert acusaciones(texto), texto
    # los textos reales: preguntas, opciones llanas, constantes y notas del export, y el ejemplo
    textos = [str(v) for v in yaml.safe_load(ex.PREGUNTAS.read_text(encoding="utf-8")).values()]
    llanas = yaml.safe_load(ex.NOTAS_LLANAS.read_text(encoding="utf-8"))
    textos += [str(o) for e in llanas.values() for o in (e or {}).get("opciones", [])]
    textos += [ex.FRASE_MONTO, *ex.NOMBRE_CONJUNTO.values(), ex.FUENTE_POBLACION, ex.LAG, ex.DETECTADO_EN,
               ex.FRASE_Q3, *(t for _, t in ex.NOMBRES_FUENTES.values())]
    textos += [t for _, t in _textos(json.loads(EJEMPLO.read_text()))]
    assert [t for t in textos if acusaciones(t)] == []


def test_rfc_estricto_pide_fecha_plausible():
    """M4: el patrón del tablero aceptaba cualquier seis dígitos («con 100000 mil» parecía un RFC). Ahora pide mes
    de 01 a 12 y día de 01 a 31."""
    assert _tipos("con 100000 mil") == [] and _tipos("son 123456 xyz") == [] and _tipos("abc 991399 def") == []
    letras, fecha, resto = "QQQ", "000131", "QQ0"  # inventado, por partes
    for texto in (letras + fecha + resto, f"{letras} {fecha} {resto}", f"{letras}-{fecha}-{resto}"):
        assert _tipos(texto) == ["rfc"], texto


def test_rfc_y_dominios_con_otros_separadores():
    """M5: el RFC con guion largo, guion tipográfico o diagonal entre sus partes, y los dominios con « punto com»,
    « dot com», «·» o « . »."""
    letras, fecha, resto = "QQQ", "000101", "QQ0"  # inventado, por partes
    for sep in ("\u2013", "\u2010", "/"):
        assert _tipos(f"{letras}{sep}{fecha}{sep}{resto}") == ["rfc"], sep
    nombre, tld = DOMINIO_UNO.rsplit(".", 1)
    for texto in (f"{nombre} punto {tld}", f"{nombre} dot {tld}", f"{nombre}\u00b7{tld}", f"{nombre} . {tld}"):
        assert _tipos(texto) == ["dominio"], texto
    for texto in ("un punto de partida", "fin. Otra frase", "3 . 5"):
        assert _tipos(texto) == [], texto


# --- auditoría M7: lo que `validar` no revisaba ------------------------------------------------------------------

def test_validar_revisa_series_q5_repetidos_kpi_senales_y_validacion(doc):
    """M7: series fuera del catálogo de marcas, una consulta 5 que no trae sus 12 renglones, claves de entidad o ids
    de KPI repetidos, el KPI de señales ausente y una validación incoherente con su k no pasaban."""
    assert validar(doc) == []
    otro = copy.deepcopy(doc)
    for bloque in ("marcas_por_dia", "consulta_2"):  # los dos, para no tropezar con «series distintas»
        otro[bloque]["series"][0]["id"] = "persona-inventada"
    assert any("series" in p and "catálogo" in p for p in validar(otro))
    otro = copy.deepcopy(doc)
    otro["consulta_5"] = [f for f in otro["consulta_5"] if f["contratos"] != 0]
    assert any("consulta_5" in p and "12" in p for p in validar(otro))
    vacio = copy.deepcopy(doc)
    vacio["consulta_5"] = []  # sin consulta 5 en la corrida: no se exige
    assert not any("consulta_5" in p for p in validar(vacio))
    otro = copy.deepcopy(doc)
    otro["estados"]["filas"][1]["cve"] = otro["estados"]["filas"][0]["cve"]
    assert any("estados.filas" in p and "repetid" in p for p in validar(otro))
    otro = copy.deepcopy(doc)
    otro["estados"]["gobmx_estatal"][1]["cve"] = otro["estados"]["gobmx_estatal"][0]["cve"]
    assert any("gobmx_estatal" in p and "repetid" in p for p in validar(otro))
    otro = copy.deepcopy(doc)
    otro["kpis"].append(dict(otro["kpis"][0], valor="x"))
    assert any("kpis" in p and "repetid" in p for p in validar(otro))
    otro = copy.deepcopy(doc)
    otro["kpis"] = [k for k in otro["kpis"] if k["id"] != "senales"]
    assert any("senales" in p for p in validar(otro))
    buena = {"precision_en_k": 0.9, "ic95_bajo": 0.7, "ic95_alto": 0.97, "k": 20, "etiquetadas": 20,
             "fecha": "2026-12-14", "detector_version": "0.2.0"}
    otro = copy.deepcopy(doc)
    otro["validacion"] = buena
    assert validar(otro) == []
    for cambio in ({"k": 7}, {"precision_en_k": 0.93}, {"etiquetadas": 10}):
        otro["validacion"] = {**buena, **cambio}
        assert any(p.startswith("validacion") for p in validar(otro)), cambio


def test_renglones_de_la_consulta_5_son_los_de_consultas():
    """`validar` exige los 12 renglones de la consulta 5 con las mismas listas que usa `consultas` para armarlos."""
    from analisis import consultas
    from analisis.contrato import MOMENTOS_Q5, SITUACIONES_Q5

    assert (SITUACIONES_Q5, MOMENTOS_Q5) == (consultas.SITUACIONES_Q5, consultas.MOMENTOS_Q5)
