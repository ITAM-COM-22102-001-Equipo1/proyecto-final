"""Export de agregados.json (Plan 3, Tarea 10a: KPIs, consultas 1 a 3 y mapa). Resultados sintéticos, nombres
inventados (pruebas/ficticios.py), sesión falsa: nada real."""

import copy
import json
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from decimal import Decimal

from analisis import exportar_agregados as ex
from analisis.consultas import (SIN_DEPENDENCIA_CLAVE, Campana, Consulta5, FilaCA, FilaQ4, FilaQ5, GastoTI, Regimen,
                                Resultados, guardar)
from analisis.contrato import (NACIONAL, SIN_DEPENDENCIA, SIN_REVISAR, Prohibidos, acusaciones, despejes, fugas_en,
                               validar, vocabulario_base)
from analisis.estados import FilaEstado, MapaEstados, catalogo_estados
from analisis.fugas import revisar_texto
from pruebas.ficticios import DOMINIO_DOS, DOMINIO_UNO, DOMINIOS, PROVEEDOR_DOS, PROVEEDOR_UNO, RFC_DOS, RFC_UNO

UTC = timezone.utc
DESDE = datetime(2026, 12, 10, tzinfo=UTC)
HASTA = datetime(2026, 12, 13, 15, tzinfo=UTC)
META = ex.Meta(generado=datetime(2026, 12, 13, 16, tzinfo=UTC), fuente_commit="a" * 40)
CAS = ("CA Uno", "CA Dos", "CA Tres", "CA Cuatro")
POB = {cve: 1_000_000 for cve in catalogo_estados()[0]}
PREG = {str(i): f"Pregunta {i} de prueba" for i in range(1, 6)}
INSTITUCION = "INSTITUTO FICTICIO DE PRUEBAS"
# Dependencias inventadas con la forma de las reales: tres con dominio revisado y dos sin él.
DEP_UNO, DEP_DOS = "SECRETARIA FICTICIA UNO", "AGENCIA FICTICIA DOS"
OCULTA_UNO, OCULTA_DOS = "ORGANISMO FICTICIO SIN DOMINIO UNO", "ORGANISMO FICTICIO SIN DOMINIO DOS"
SIGLAS = {DEP_UNO: "SF1", DEP_DOS: "AF2", INSTITUCION: "", OCULTA_UNO: "OF1", OCULTA_DOS: "OF2"}
_BASE = vocabulario_base()
VOCAB = {**_BASE, "ca": frozenset(CAS), "dependencia": _BASE["dependencia"] | set(SIGLAS),
         "siglas": _BASE["siglas"] | (set(SIGLAS.values()) - {""})}


def camp(dominios, acompanantes=0, marcas=("bbva",), dias=1.0):
    return Campana(dominios, acompanantes, 1, frozenset(marcas), DESDE, DESDE + timedelta(days=dias))


def dias(*filas: dict[str, int], completos: int | None = None) -> dict:
    """Serie de un régimen r1 desde el 10-dic: un diccionario marca → conteo por día; el último día es parcial."""
    completos = len(filas) - 1 if completos is None else completos
    return {"r1": {(DESDE + timedelta(days=i)).date().isoformat(): {"completa": i < completos, "marcas": dict(f)}
                   for i, f in enumerate(filas)}}


SERIE = dias({"bbva": 40, "hsbc": 20, "banorte": 2}, {"bbva": 30, "hsbc": 12, "banorte": 0},
             {"bbva": 25, "hsbc": 9, "banorte": 1}, {"bbva": 6, "hsbc": 0, "banorte": 0})


def mapa_estados(niveles: dict[str, tuple[int, int]] | None = None, sin_estado: int = 200,
                 por_servicio: dict[str, int] | None = None, gobmx: dict[str, int] | None = None) -> MapaEstados:
    entidades, servicios = catalogo_estados()
    niveles = niveles if niveles is not None else {"09": (30, 12), "15": (3, 20), "14": (0, 7), "01": (2, 1)}
    filas = [FilaEstado(cve, nombre, *niveles.get(cve, (0, 0))) for cve, nombre in entidades.items()]
    servicio = dict.fromkeys(servicios, 0) | (por_servicio if por_servicio is not None else
                                               {"predial": 20, "placas": 9, "agua": 2})
    estatal = dict.fromkeys(entidades, 0) | (gobmx if gobmx is not None else {"09": 30, "14": 12, "07": 3})
    return MapaEstados(filas, sin_estado, 120, servicio, estatal)


def resultados(**cambios) -> Resultados:
    base = dict(
        regimenes=[Regimen("r1", DESDE, HASTA, "0.2.0+abcd1234", ("log-a", "log-b"))],
        ventana_gob_mx={"desde": "2026-11-21T00:00:00Z", "hasta": "2026-12-13T15:00:00Z"},
        cobertura={"r1": {"logs": 2, "buckets": 10, "esperados": 655_360, "faltantes": 0, "parse_errors": 0}},
        limpieza={"filas": 900, "por_nivel": {"senal": 400, "mencion": 500}, "duplicados_tbs": 20,
                  "rebajadas_por_llave_compartida": 2358, "rebajadas_por_gobmx": 4, "llaves_compartidas": 1},
        menciones={"filas": 500, "dominios": 120},
        marcas_por_dia=SERIE,
        consulta_1=[camp(4), camp(4, marcas=("hsbc",)), camp(2), camp(1)],
        consulta_1_revisada=True,
        consulta_2=SERIE,
        consulta_3=[FilaCA("r1", "CA Uno", 120, 2_000_000, 60.0), FilaCA("r1", "CA Dos", 30, 900_000, 33.33),
                    FilaCA("r1", "CA Tres", 2, 50_000, None), FilaCA("r1", "sin_mapa", 1, 0, None)],
        estados=mapa_estados(),
        configuracion={"motor": "gds"})
    return Resultados(**{**base, **cambios})


def armar(r=None, **kw):
    return ex.armar(r or resultados(), META, POB, PREG, revision=[], **kw)


def nota(doc, id_):
    return next(n["texto"] for n in doc["notas"] if n["id"] == id_)


def kpi(doc, id_):
    return next(k["valor"] for k in doc["kpis"] if k["id"] == id_)


# --- consultas 4 y 5: renglones crudos con la forma de los reales ------------------------------------------------

def q4(clave, dep, sub, contratos, prov, monto, prov_mxn, revisados):
    return FilaQ4(clave, SIGLAS.get(dep, ""), dep, sub, sub, contratos, prov, Decimal(monto), prov_mxn, revisados)


# En el orden de `consultas.consulta_4` (más subdominios primero): el export no debe heredar ese orden.
Q4 = [q4("A01", DEP_UNO, 40, 30, 12, "5000000.00", 11, 2),
      q4("A02", DEP_DOS, 3, 8, 3, "100000.00", 3, 1),
      q4("B01", OCULTA_UNO, 0, 20, 9, "7000000.00", 9, 0),
      q4("A03", INSTITUCION, 0, 6, 6, "1000000.00", 6, 1),
      q4("B02", OCULTA_DOS, 0, 2, 2, "50000.00", 2, 0),
      q4(SIN_DEPENDENCIA_CLAVE, SIN_DEPENDENCIA, 500, 0, 0, "0.00", 0, 0)]
# Proveedores distintos del grupo sin dominio revisado (de los limpios): uno gana en las dos, así que son 10, no 11.
GRUPO = GastoTI("", SIN_REVISAR, 22, 10, 10, Decimal("7050000.00"))


def q5(conjunto, situacion, momento, contratos=0, prov=0, monto="0.00", prov_mxn=0, gasto="900000000.00"):
    return FilaQ5("00", NACIONAL, situacion, momento, contratos, prov, Decimal(monto),
                  Decimal(gasto) if conjunto == "ti" else None, prov_mxn, conjunto)


def rejilla(conjunto, celdas=None):
    celdas = celdas or {}
    return [q5(conjunto, s, m, *celdas.get((s, m), ())) for s in ("definitivo", "presunto")
            for m in ("despues", "antes", "sin_fecha")]


# Los valores medidos el 13-dic: TI en 0 (resultado nulo); fuera de TI, definitivo antes 13/9, presunto antes 24/9
# y presunto después 22 contratos con 3 proveedores (monto no publicable). Los montos son inventados.
FUERA = {("definitivo", "antes"): (13, 9, "2500000.00", 9), ("presunto", "despues"): (22, 3, "800000.00", 3),
         ("presunto", "antes"): (24, 9, "3000000.00", 8)}
Q5 = Consulta5(rejilla("ti") + rejilla("fuera_ti", FUERA), 408, "sin_reversa", "dof_definitivo")


def armar4(r=None, **kw):
    r = r or resultados(consulta_4=Q4, consulta_5=Q5)
    return armar(r, sin_revisar=kw.pop("sin_revisar", GRUPO), **kw)


def fila4(doc, dep):
    return next(f for f in doc["consulta_4"] if f["dependencia"] == dep)


def fila5(doc, conjunto, situacion, momento):
    return next(f for f in doc["consulta_5"]
                if (f["conjunto"], f["situacion"], f["momento"]) == (conjunto, situacion, momento))


# --- CLI: entorno -----------------------------------------------------------------------------------------------

class SesionFalsa:
    """`ct.senales` en memoria: los mismos dominios en cada marca; solo lee."""

    def __init__(self, dominios=DOMINIOS):
        self.dominios, self.consultas = tuple(dominios), []

    def execute(self, consulta, parametros=()):
        self.consultas.append(consulta)
        assert consulta.lstrip().upper().startswith("SELECT") and "ct.senales" in consulta
        return [SimpleNamespace(dominio=d) for d in self.dominios]


def limpios(tmp_path: Path, proveedores=(PROVEEDOR_UNO, PROVEEDOR_DOS), rfcs=(RFC_UNO, RFC_DOS)) -> Path:
    d = tmp_path / "limpios"
    d.mkdir(parents=True, exist_ok=True)
    filas = "".join(f"C-{i},{INSTITUCION},IFP,{rfc},{prov}\n" for i, (rfc, prov) in enumerate(zip(rfcs, proveedores)))
    (d / "contratos_ti.csv").write_text("id,institucion,siglas,rfc,proveedor\n" + filas, encoding="utf-8")
    (d / "lista69b.csv").write_text("corte,rfc,situacion\n" + "".join(f"2026-10-31,{r},Definitivo\n" for r in rfcs),
                                    encoding="utf-8")
    return d


def _rfc(i: int) -> str:
    """RFC inventado de persona moral (fecha 00-00-00, que no existe), armado aquí para que no viva en el código."""
    letra = chr(65 + i)
    return f"Q{letra}Q" + "000000" + f"Q{letra}0"


def limpios_q4(tmp_path: Path) -> Path:
    """Limpios con la forma de los reales: las instituciones compradoras de la consulta 4 y, para el grupo sin dominio
    revisado, 20 contratos de B01 con 9 proveedores y 2 de B02 con 2 (uno repetido): 10 distintos, todos en pesos."""
    d = tmp_path / "limpios"
    d.mkdir(parents=True, exist_ok=True)
    filas = [("A01", DEP_UNO, 0, "100.00"), ("A02", DEP_DOS, 1, "100.00"), ("A03", INSTITUCION, 2, "100.00")]
    filas += [("B01", OCULTA_UNO, i % 9, "350000.00") for i in range(20)]
    filas += [("B02", OCULTA_DOS, 8, "25000.00"), ("B02", OCULTA_DOS, 9, "25000.00")]
    texto = "id,anio_archivo,clave_institucion,siglas,institucion,rfc,proveedor,importe,moneda\n" + "".join(
        f"C-{n},2024,{clave},{SIGLAS[dep]},{dep},{_rfc(i)},{(PROVEEDOR_UNO, PROVEEDOR_DOS)[i % 2]},{importe},MXN\n"
        for n, (clave, dep, i, importe) in enumerate(filas))
    (d / "contratos_ti.csv").write_text(texto, encoding="utf-8")
    (d / "lista69b.csv").write_text("corte,rfc,situacion\n2026-10-31," + _rfc(0) + ",Definitivo\n", encoding="utf-8")
    return d


def manifiesto(tmp_path: Path) -> Path:
    entradas = [{"nombre": "69b", "url": "https://example.invalid/69b.csv", "archivo": "69b.csv", "bytes": 1,
                 "sha256": "1" * 64, "fecha": "2026-12-10T05:26:16+00:00"}]
    entradas += [{"nombre": f"contratos_{a}", "url": f"https://example.invalid/{a}.csv", "archivo": f"{a}.csv",
                  "bytes": 1, "sha256": str(a - 2021) * 64, "fecha": "2026-12-10T05:26:19+00:00"}
                 for a in (2023, 2024, 2025, 2026)]
    ruta = tmp_path / "descargas.json"
    ruta.write_text(json.dumps(entradas), encoding="utf-8")
    return ruta


def entorno(tmp_path: Path, r: Resultados | None = None, limpios_de=limpios) -> tuple[Path, list[str]]:
    privado = tmp_path / "privado"
    ruta = privado / "consultas.json"
    guardar(r or resultados(), ruta, privado=privado)
    emisores = tmp_path / "emisores.csv"
    emisores.write_text("issuer_cn,organizacion,nombre_publico\n"
                        + "".join(f"CN {i},Org {i},{ca}\n" for i, ca in enumerate(CAS)), encoding="utf-8")
    args = ["--privado", str(ruta), "--limpios", str(limpios_de(tmp_path)), "--emisores", str(emisores),
            "--revision", str(tmp_path / "no_existe.yaml"), "--reporte", str(tmp_path / "reporte.md"),
            "--manifiesto", str(manifiesto(tmp_path))]
    return privado, args


def correr(tmp_path, r=None, extra=(), sesion=None, commit=True, limpios_de=limpios):
    privado, args = entorno(tmp_path, r, limpios_de)
    salida = tmp_path / "a.json"
    argv = [*args, "--salida", str(salida), *(["--commit", "a" * 40] if commit else []), *extra]
    return ex.main(argv, sesion=sesion or SesionFalsa(), raiz_privada=privado), salida, privado


# --- fugas y vocabulario ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("fuga", (DOMINIO_UNO, RFC_UNO, PROVEEDOR_UNO))
def test_export_falla_si_se_cuela_dominio_rfc_o_nombre(tmp_path, capsys, fuga):
    r = resultados(consulta_3=[FilaCA("r1", fuga, 120, 2_000_000, 60.0)])
    codigo, salida, privado = correr(tmp_path, r)
    assert codigo == 1
    assert not salida.exists() and not (tmp_path / "reporte.md").exists()
    texto = capsys.readouterr()
    assert fuga not in texto.out + texto.err
    assert fuga in (privado / "fuga.txt").read_text(encoding="utf-8")


def test_conteo_de_1_a_4_sin_suprimir_falla():
    doc = armar()
    doc["consulta_3"][0]["senales"] = 3
    assert any("consulta_3" in p for p in validar(doc, vocabulario=VOCAB))


def test_export_valida_contra_el_esquema():
    doc = armar()
    assert validar(doc, vocabulario=VOCAB) == []
    assert doc["version"] == ex.VERSION_CONTRATO and doc["fuente_commit"] == "a" * 40
    assert doc["generado"] == "2026-12-13T16:00:00Z"


def test_export_real_no_es_sintetico():
    doc = armar()
    assert doc["sintetico"] is False
    assert not any("sintetic" in t.casefold() for t in json.dumps({**doc, "sintetico": None},
                                                                   ensure_ascii=False).split('"') if t != "sintetico")


def test_menciones_solo_en_su_kpi():
    con, sin = armar(), armar(resultados(menciones={"filas": 9000, "dominios": 7777}))
    assert kpi(con, "menciones") == 120 and kpi(sin, "menciones") == 7777
    for doc in (con, sin):
        assert kpi(doc, "senales") == 30 + 12 + 3 + 20 + 7 + 2 + 1 + 200  # el mapa: entidades más sin_estado
    sin["kpis"] = [k for k in sin["kpis"] if k["id"] != "menciones"]
    con["kpis"] = [k for k in con["kpis"] if k["id"] != "menciones"]
    assert sin == con  # las menciones no tocan nada más


def test_cada_bloque_tiene_nota():
    doc = armar()
    ids = [n["id"] for n in doc["notas"]]
    bloques = {"kpis", "validacion", "marcas_por_dia", "consulta_1", "consulta_2", "consulta_3", "consulta_4",
               "consulta_5", "estados"}
    assert bloques <= set(ids) and len(ids) == len(set(ids))
    assert all(n["texto"].strip() for n in doc["notas"])


# --- celdas y despejes ------------------------------------------------------------------------------------------

def test_ninguna_celda_se_despeja():
    # (1) una sola oculta con el total visible: un estado con nivel 1 de 3 y nivel 2 de 20; y en el nacional, un
    #     estado «<5» frente al KPI de señales
    uno = armar(resultados(estados=mapa_estados({"09": (3, 20), "14": (2, 0)}, sin_estado=50)))
    assert uno["estados"]["filas"][8]["nivel1"] == "<5" and uno["estados"]["filas"][8]["nivel2"] == "x"
    # (2) resto forzado: dos servicios con 1 junto a uno grande pedían una «x» de segunda etapa; esa «x» dice que el
    #     resto era forzado, así que el export se detiene (test_segunda_etapa_detiene_el_export). Un servicio con 1
    #     y dos grandes lleva la «x» de primera etapa
    dos = armar(resultados(estados=mapa_estados(por_servicio={"predial": 20, "placas": 9, "agua": 1})))
    assert list(x["n"] for x in dos["estados"]["por_servicio"]).count("x") == 1
    # (3) una tasa con su conteo oculto: la del estado «<5» y la de la CA «<5» salen null
    assert uno["estados"]["filas"][13]["por_100k"] is None
    assert all(f["por_millon"] is None for f in armar()["consulta_3"] if not isinstance(f["senales"], int))
    # anidado: un estado cuyo total la fila ya ocultó («x», 6) es mayor que el menor visible (5) del nacional
    anidado = armar(resultados(estados=mapa_estados({"09": (1, 5), "14": (0, 5), "15": (0, 40)}, sin_estado=60)))
    assert anidado["estados"]["filas"][8]["total"] == "x"
    for doc in (uno, dos, anidado, armar()):
        assert despejes(doc) == []
        assert validar(doc, vocabulario=VOCAB) == []


def test_desglose_que_no_se_puede_ocultar_detiene_el_export():
    """Un «<5» y un 5 con total 6: el desglose se despeja aunque se oculte el 5. Antes se ocultaba todo (también el
    total), pero ese patrón solo sale de un resto forzado: ahora el armado se detiene (auditoría I1 ii)."""
    with pytest.raises(ex.PatronLegible, match="consulta_1"):
        armar(resultados(consulta_1=[camp(3), camp(5), camp(6), camp(7), camp(8), camp(9)]))


def test_componente_mayor_y_excluidos_pasan_por_la_celda():
    doc = armar()
    assert doc["consulta_1"]["componente_mayor"] == "<5" and doc["consulta_1"]["excluidos_por_revision"] == 0
    rev = [{"tamano_revisado": 250, "veredicto": "artefacto", "nota": ""}]
    otro = ex.armar(resultados(consulta_1=[camp(250), camp(3)]), META, POB, PREG, revision=rev)
    assert otro["consulta_1"]["componente_mayor"] == 250 and otro["consulta_1"]["excluidos_por_revision"] == "<5"
    assert otro["consulta_1"]["total"] == "<5" and otro["consulta_1"]["revisado_a_mano"] is True


def test_revisado_a_mano_solo_si_hubo_que_revisar():
    """Sin componentes de más de 200 nadie revisó nada: `revisado_a_mano` es falso aunque no haya pendientes."""
    doc = armar()
    assert doc["consulta_1"]["revisado_a_mano"] is False
    assert "no hizo falta revisión a mano" in nota(doc, "consulta_1")


def test_consulta_3_junta_las_ca_chicas_y_su_total_es_el_del_regimen():
    doc = armar()
    filas = {f["ca"]: f for f in doc["consulta_3"]}
    assert set(filas) == {"CA Uno", "CA Dos", "Otras"}
    assert filas["Otras"]["senales"] == "<5" and filas["Otras"]["por_millon"] is None
    assert filas["Otras"]["entradas"] == 50_000
    assert filas["CA Uno"]["por_millon"] == 60.0 and filas["CA Dos"]["senales"] == "x"
    assert doc["regimenes"][0]["senales"] == 153


def test_celdas_ocultas_por_bloque():
    doc = armar()
    pct = {k["id"]: k["valor"] for k in doc["kpis"] if k["id"].startswith("celdas_ocultas_pct.")}
    assert set(pct) == {f"celdas_ocultas_pct.{b}" for b in ("marcas_por_dia", "consulta_1", "consulta_2",
                                                            "consulta_3", "estados")}
    # consulta_3: CA Uno, CA Dos («x» para que «<5» no se despeje) y Otras: 4 de 6 celdas (senales y por_millon)
    assert pct["celdas_ocultas_pct.consulta_3"] == 66.7


# --- series (D38: día a día) ------------------------------------------------------------------------------------

def test_marcas_chicas_van_a_otras():
    doc = armar()
    series = {s["id"]: s["puntos"] for s in doc["marcas_por_dia"]["series"]}
    assert list(series) == ["bbva", "hsbc", "otras"]
    assert series["otras"] == ["<5", 0, "<5", 0]  # banorte y las marcas en 0
    assert series["hsbc"] == [20, 12, 9, 0]
    assert doc["consulta_2"]["series"] == doc["marcas_por_dia"]["series"]


def test_consulta_2_va_por_dia_y_avisa_que_no_alcanza_para_tendencia():
    doc = armar()
    tiempos = doc["consulta_2"]["tiempos"]
    assert [t["t"] for t in tiempos] == ["2026-12-10", "2026-12-11", "2026-12-12", "2026-12-13"]
    assert [t["completa"] for t in tiempos] == [True, True, True, False]
    texto = nota(doc, "consulta_2")
    assert "no alcanza para hablar de tendencia" in texto
    assert "detectado_en es el inicio de vigencia del certificado, no la fecha en que se vio" in texto
    assert "sigue llenándose" in texto and "3.4 %" in texto
    largo = dias(*[{"bbva": 30}] * 22)
    assert "no alcanza para hablar de tendencia" not in nota(armar(resultados(consulta_2=largo, marcas_por_dia=largo)),
                                                             "consulta_2")


def test_serie_con_mas_de_la_mitad_oculta_baja_a_regimen():
    chica = dias({"bbva": 3, "hsbc": 1}, {"bbva": 1, "hsbc": 0}, {"bbva": 2, "hsbc": 1})
    doc = armar(resultados(consulta_2=chica, marcas_por_dia=chica))  # los dos bloques ven los mismos días
    assert doc["consulta_2"]["tiempos"] == [{"t": "2026-12-10", "regimen": "r1", "completa": False}]
    assert {s["id"]: s["puntos"] for s in doc["consulta_2"]["series"]} == {"bbva": [6], "otras": ["<5"]}
    assert "un punto por régimen" in nota(doc, "consulta_2")
    assert despejes(doc) == [] and validar(doc, vocabulario=VOCAB) == []


# --- notas ------------------------------------------------------------------------------------------------------

def test_notas_de_kpis_y_consulta_1_dicen_las_dos_rebajas_por_la_celda():
    doc = armar()
    for id_ in ("kpis", "consulta_1"):
        texto = nota(doc, id_)
        assert "2358" in texto and "<5" in texto and "probablemente oficial" in texto
        assert re.search(r"\b4\b", texto) is None  # las 4 rebajadas por gob.mx salen «<5»
    assert "dominio con señal" in nota(doc, "consulta_1")  # la unidad de tamaño (D37 b)


def test_nota_de_la_consulta_3_dice_la_frase_y_que_es_aproximada():
    texto = nota(armar(), "consulta_3")
    assert ("la tasa refleja el volumen de emisión automática de cada CA, no su conducta; una CA no revisa el "
            "contenido del sitio") in texto
    assert "aproximada" in texto and "precertificados" in texto


def test_validacion_nula_dice_precision_no_medida():
    doc = armar()
    assert doc["validacion"] is None and "precisión no medida" in nota(doc, "validacion").casefold()


def test_notas_4_y_5_ya_no_dicen_que_no_se_publican():
    doc = armar4()
    for id_ in ("consulta_4", "consulta_5"):
        assert "todavía no se publica" not in nota(doc, id_)
    q4 = nota(doc, "consulta_4")
    assert "103 filas" in q4 and "revisó a mano" in q4  # qué quiere decir «revisado» (D31)
    assert "no indica ninguna irregularidad" in q4 and "nunca como cociente" in q4
    assert "municipales y estatales" in q4 and "no revisado" in q4
    q5 = nota(doc, "consulta_5")
    assert "presunto no es definitivo" in q5.casefold()
    assert "Desvirtuado" in q5 and "Sentencia Favorable" in q5
    assert "describen fechas" in q5
    for texto in (q4, q5):
        assert "falta de la dependencia" not in texto and acusaciones(texto) == []


# --- consulta 4 (André, 13-dic: solo las dependencias con dominio revisado) ------------------------------------

def test_consulta_4_solo_dependencias_con_dominio_revisado():
    """Las dependencias de la APF sin dominio revisado no salen con «0 subdominios» (nadie buscó sus dominios): sus
    contratos van juntos en «Dependencias sin dominio revisado», con los subdominios en null. Siglas vacías → null.
    Los renglones van por nombre, no por conteo: el orden no deja acotar una celda oculta entre sus vecinas."""
    doc = armar4()
    assert [f["dependencia"] for f in doc["consulta_4"]] == [DEP_DOS, INSTITUCION, DEP_UNO, SIN_REVISAR,
                                                            SIN_DEPENDENCIA]
    assert fila4(doc, DEP_DOS) == {"dependencia": DEP_DOS, "siglas": "AF2", "subdominios": "<5", "contratos_ti": 8,
                                   "proveedores_ti": "<5", "monto_ti_mxn": None}
    assert fila4(doc, INSTITUCION) == {"dependencia": INSTITUCION, "siglas": None, "subdominios": 0,
                                       "contratos_ti": 6, "proveedores_ti": 6, "monto_ti_mxn": 1000000.0}
    assert fila4(doc, DEP_UNO) == {"dependencia": DEP_UNO, "siglas": "SF1", "subdominios": "x", "contratos_ti": 30,
                                   "proveedores_ti": 12, "monto_ti_mxn": 5000000.0}
    # proveedores distintos del grupo (10), no la suma de los de cada dependencia (11)
    assert fila4(doc, SIN_REVISAR) == {"dependencia": SIN_REVISAR, "siglas": None, "subdominios": None,
                                       "contratos_ti": 22, "proveedores_ti": 10, "monto_ti_mxn": 7050000.0}
    assert fila4(doc, SIN_DEPENDENCIA) == {"dependencia": SIN_DEPENDENCIA, "siglas": None, "subdominios": 500,
                                           "contratos_ti": 0, "proveedores_ti": 0, "monto_ti_mxn": None}
    texto = json.dumps(doc, ensure_ascii=False)
    assert OCULTA_UNO not in texto and OCULTA_DOS not in texto and "OF1" not in texto


def test_consulta_4_kpis_suman_y_ninguna_celda_se_despeja():
    doc = armar4()
    assert kpi(doc, "subdominios_gobmx") == 40 + 3 + 0 + 500  # el grupo sin revisar no aporta subdominios
    assert kpi(doc, "contratos_ti") == 30 + 8 + 6 + 22 + 0  # pero sí todos sus contratos
    assert [k["unidad"] for k in doc["kpis"] if k["id"] in ("subdominios_gobmx", "contratos_ti")] == [
        "subdominios", "contratos"]
    # celdas que podrían publicarse: subdominios (sin el null del grupo), contratos, proveedores y los montos de los
    # renglones con contratos: 4 + 5 + 5 + 4 = 18, ocultas 4 («<5», «x», «<5» y un null)
    assert kpi(doc, "celdas_ocultas_pct.consulta_4") == 22.2
    assert despejes(doc) == [] and validar(doc, vocabulario=VOCAB) == []
    # una sola dependencia con 1 a 4 subdominios y el total visible: grupo oculta otra para que no se despeje
    solo = [q4("A01", DEP_UNO, 40, 30, 12, "5000000.00", 11, 1), q4("A02", DEP_DOS, 2, 8, 3, "1.00", 3, 1),
            q4(SIN_DEPENDENCIA_CLAVE, SIN_DEPENDENCIA, 7, 0, 0, "0.00", 0, 0)]
    otro = armar4(resultados(consulta_4=solo, consulta_5=Q5))
    # sin dependencias fuera de la tabla no hay renglón del grupo; «Sin dependencia asignada» (7) va como «x»
    assert [(f["dependencia"], f["subdominios"]) for f in otro["consulta_4"]] == [
        (DEP_DOS, "<5"), (DEP_UNO, 40), (SIN_DEPENDENCIA, "x")]
    assert kpi(otro, "subdominios_gobmx") == 49
    assert despejes(otro) == [] and validar(otro, vocabulario=VOCAB) == []


def test_consulta_4_sin_el_gasto_del_grupo_no_se_arma():
    """Sin los proveedores distintos del grupo (de los limpios) no hay cómo publicar su renglón honesto: alto."""
    with pytest.raises(ValueError, match="sin dominio revisado"):
        armar(resultados(consulta_4=Q4, consulta_5=Q5))
    # sin dependencias fuera de la tabla no hace falta
    solo = [f for f in Q4 if f.dominios_revisados or f.clave == SIN_DEPENDENCIA_CLAVE]
    assert SIN_REVISAR not in [f["dependencia"] for f in armar(resultados(consulta_4=solo))["consulta_4"]]


# --- consulta 5 (D40 opción 1: solo nacional, dos conjuntos que no se traslapan) ---------------------------------

def test_consulta_5_monto_nulo_con_menos_de_5_proveedores():
    doc = armar4()
    assert fila5(doc, "fuera_ti", "presunto", "despues") == {
        "dependencia": NACIONAL, "conjunto": "fuera_ti", "situacion": "presunto", "momento": "despues",
        "contratos": 22, "proveedores": "<5", "monto_mxn": None, "proporcion_gasto_ti": None}
    assert fila5(doc, "fuera_ti", "definitivo", "antes")["monto_mxn"] == 2500000.0
    # 9 proveedores, pero solo 8 con contratos en pesos: el monto sí sale (8 ≥ 5)
    assert fila5(doc, "fuera_ti", "presunto", "antes")["monto_mxn"] == 3000000.0
    assert fila5(doc, "fuera_ti", "definitivo", "despues") == {
        "dependencia": NACIONAL, "conjunto": "fuera_ti", "situacion": "definitivo", "momento": "despues",
        "contratos": 0, "proveedores": 0, "monto_mxn": None, "proporcion_gasto_ti": None}
    # TI: 6 proveedores, solo 4 con contratos en pesos → sin monto ni proporción; con 5 en pesos, los dos salen
    ti = {("definitivo", "antes"): (7, 6, "900000.00", 5), ("presunto", "antes"): (6, 6, "400000.00", 4)}
    otro = armar4(resultados(consulta_4=Q4, consulta_5=Consulta5(rejilla("ti", ti) + rejilla("fuera_ti", FUERA),
                                                                  408, "sin_reversa", "dof_definitivo")))
    assert fila5(otro, "ti", "presunto", "antes")["monto_mxn"] is None
    assert fila5(otro, "ti", "presunto", "antes")["proporcion_gasto_ti"] is None
    assert fila5(otro, "ti", "definitivo", "antes")["monto_mxn"] == 900000.0
    assert fila5(otro, "ti", "definitivo", "antes")["proporcion_gasto_ti"] == 0.001
    assert all(f["proporcion_gasto_ti"] is None for f in otro["consulta_5"] if f["conjunto"] == "fuera_ti")
    assert "menos de 5 proveedores; no se publica el monto" in nota(doc, "consulta_5")
    for d in (doc, otro):
        assert despejes(d) == [] and validar(d, vocabulario=VOCAB) == []


def test_consulta_5_conjuntos_no_se_despejan():
    """Antes: «el monto nacional no despeja una dependencia». Con D40 (1) no hay dependencias; lo que hay que cuidar
    es que los dos conjuntos vayan aparte y que su unión no salga en ningún lado: con una celda oculta en un conjunto,
    la unión menos el otro conjunto la despejaría (T4-1)."""
    doc = armar4()
    filas = doc["consulta_5"]
    assert {f["dependencia"] for f in filas} == {NACIONAL}
    claves = [(f["conjunto"], f["situacion"], f["momento"]) for f in filas]
    assert sorted(claves) == sorted((c, s, m) for c in ("ti", "fuera_ti") for s in ("definitivo", "presunto")
                                    for m in ("despues", "antes", "sin_fecha"))
    # ningún KPI es total de la consulta 5 (ni de un conjunto ni de su unión): solo su porcentaje de celdas ocultas
    assert [k for k in doc["kpis"] if "consulta_5" in k["id"]] == [
        {"id": "celdas_ocultas_pct.consulta_5", "nombre": "Celdas ocultas en consulta_5", "valor": 7.4,
         "unidad": "por_ciento"}]
    # con TI distinto de 0 y una celda oculta en cada lado, ningún número publicado es la suma de los dos
    ti = {("presunto", "despues"): (3, 2, "10.00", 2)}
    otro = armar4(resultados(consulta_4=Q4, consulta_5=Consulta5(rejilla("ti", ti) + rejilla("fuera_ti", FUERA),
                                                                  408, "sin_reversa", "dof_definitivo")))
    assert fila5(otro, "ti", "presunto", "despues")["contratos"] == "<5"
    publicados = [v for f in otro["consulta_5"] for v in f.values() if isinstance(v, int)]
    publicados += [k["valor"] for k in otro["kpis"]]
    assert 22 + 3 not in publicados  # la unión de los contratos de presunto después
    for d in (doc, otro):
        assert despejes(d) == [] and validar(d, vocabulario=VOCAB) == []


def test_consulta_5_nota_dice_el_resultado_nulo_y_las_personas_fisicas():
    texto = nota(armar4(), "consulta_5")
    assert "resultado nulo" in texto and "408" in texto and "persona física o RFC no válido" in texto
    assert "Contratos APF de TI" in texto and "Contratos APF fuera de TI" in texto
    pocos = Consulta5(Q5.filas, 3, "sin_reversa", "dof_definitivo")
    texto = nota(armar4(resultados(consulta_4=Q4, consulta_5=pocos)), "consulta_5")
    assert "<5" in texto and re.search(r"\b3\b", texto) is None
    ti = {("definitivo", "antes"): (7, 6, "900000.00", 5)}
    con = Consulta5(rejilla("ti", ti) + rejilla("fuera_ti", FUERA), 408, "sin_reversa", "dof_definitivo")
    assert "resultado nulo" not in nota(armar4(resultados(consulta_4=Q4, consulta_5=con)), "consulta_5")


def test_fuentes_por_nombre_y_sin_direccion(tmp_path):
    codigo, salida, _ = correr(tmp_path, resultados(consulta_4=Q4, consulta_5=Q5), limpios_de=limpios_q4)
    assert codigo == 0
    fuentes = json.loads(salida.read_text(encoding="utf-8"))["fuentes"]
    assert [f["id"] for f in fuentes] == ["lista69b", "contratos_2023", "contratos_2024", "contratos_2025",
                                          "contratos_2026"]
    assert fuentes[0]["corte"] == "2026-10-31" and "69-B" in fuentes[0]["nombre"] and "DOF" in fuentes[0]["nombre"]
    assert fuentes[0]["sha256"] == "1" * 64 and fuentes[0]["descargado"] == "2026-12-10T05:26:16Z"
    assert all("Contratos de la Administración Pública Federal" in f["nombre"] for f in fuentes[1:])
    assert not any("http" in json.dumps(f) or "url" in f for f in fuentes)


# --- export real con las consultas 4 y 5 (vocabulario de dependencias y grupo desde los limpios) ----------------

def test_export_con_consultas_4_y_5_pasa_el_vocabulario_de_dependencias(tmp_path, capsys):
    """Con el vocabulario base vacío en `dependencia`, todo renglón real salía «fuera del vocabulario cerrado»: el
    export le pasa las dependencias revisadas y las instituciones compradoras de los limpios."""
    codigo, salida, _ = correr(tmp_path, resultados(consulta_4=Q4, consulta_5=Q5), limpios_de=limpios_q4)
    assert codigo == 0, capsys.readouterr().err
    doc = json.loads(salida.read_text(encoding="utf-8"))
    assert fila4(doc, SIN_REVISAR)["proveedores_ti"] == 10 and kpi(doc, "contratos_ti") == 66
    # una dependencia que no está ni en el catálogo ni en los limpios no pasa
    raro = [q4("A09", "DEPENDENCIA QUE NADIE CONOCE", 9, 0, 0, "0.00", 0, 1), *Q4]
    codigo, salida, _ = correr(tmp_path / "raro", resultados(consulta_4=raro, consulta_5=Q5), limpios_de=limpios_q4)
    assert codigo == 1 and not salida.exists()
    assert "consulta_4: fuera del vocabulario cerrado" in capsys.readouterr().err


def test_export_falla_si_los_limpios_no_cuadran_con_la_consulta_4(tmp_path, capsys):
    """El grupo sin dominio revisado sale de los limpios; si sus contratos no son los del grafo (otra limpieza),
    alto sin escribir."""
    otros = [*Q4[:2], q4("B01", OCULTA_UNO, 0, 21, 9, "7000000.00", 9, 0), *Q4[3:]]
    codigo, salida, _ = correr(tmp_path, resultados(consulta_4=otros, consulta_5=Q5), limpios_de=limpios_q4)
    assert codigo == 1 and not salida.exists()
    assert "no cuadran" in capsys.readouterr().err


def test_mapa_lleva_capa_estatal_y_servicios_aparte():
    doc = armar()
    estatal = {x["cve"]: x["n"] for x in doc["estados"]["gobmx_estatal"]}
    assert estatal["09"] == 30 and estatal["07"] == "<5" and len(estatal) == 32
    assert {x["servicio"]: x["n"] for x in doc["estados"]["por_servicio"]}["predial"] == 20
    assert doc["estados"]["fuente_poblacion"] == "INEGI, Censo de Población y Vivienda 2020"
    assert "capa aparte" in nota(doc, "estados")


def test_notas_pasan_el_vocabulario_y_las_opciones_llanas_tambien():
    vacio = Prohibidos(frozenset(), frozenset(), frozenset())
    for n in armar()["notas"]:
        assert acusaciones(n["texto"]) == [] and fugas_en(n["texto"], vacio, dominios_por_patron=True) == []
    llanas = yaml.safe_load(ex.NOTAS_LLANAS.read_text(encoding="utf-8"))
    assert {"kpis", "consulta_1", "consulta_2", "consulta_3", "consulta_4", "consulta_5", "estados"} <= set(llanas)
    # André eligió el 13-dic (opción 1 en las nueve notas). La elegida abre la nota publicada.
    publicadas = {n["id"]: n["texto"] for n in armar()["notas"]}
    for id_, entrada in llanas.items():
        if entrada["elegida"] and id_ in publicadas:
            assert publicadas[id_].startswith(entrada["opciones"][entrada["elegida"] - 1]), id_
    for n in armar4()["notas"]:
        assert acusaciones(n["texto"]) == [] and fugas_en(n["texto"], vacio, dominios_por_patron=True) == []
    for id_, entrada in llanas.items():
        assert len(entrada["opciones"]) == 2 and entrada["elegida"] in (None, 1, 2), id_
        for texto in entrada["opciones"]:
            assert acusaciones(texto) == [] and fugas_en(texto, vacio, dominios_por_patron=True) == [], id_


def test_opcion_llana_elegida_va_antes_de_la_tecnica(tmp_path):
    llanas = tmp_path / "llanas.yaml"
    llanas.write_text("consulta_3:\n  elegida: 2\n  opciones: [Primera opción., Segunda opción.]\n")
    texto = nota(armar(notas_llanas=llanas), "consulta_3")
    assert texto.startswith("Segunda opción. ") and "no su conducta" in texto


# --- reporte ----------------------------------------------------------------------------------------------------

def test_reporte_no_muestra_lo_que_el_json_oculta():
    """Dos corridas que solo difieren en celdas ocultas dan el mismo reporte."""
    a = resultados(estados=mapa_estados({"09": (30, 12), "01": (1, 0), "02": (3, 0)}))
    b = resultados(estados=mapa_estados({"09": (30, 12), "01": (3, 0), "02": (1, 0)}))
    da, db = armar(a), armar(b)
    assert ex.reporte(da) == ex.reporte(db)
    assert "<5" in ex.reporte(da) and "| Aguascalientes | <5 |" in ex.reporte(da)


def test_reporte_lleva_las_consultas_4_y_5_desde_el_json():
    doc = armar4()
    texto = ex.reporte(doc)
    assert f"| {SIN_REVISAR} | — | no revisado | 22 | 10 | 7050000.0 |" in texto
    assert "| Contratos APF fuera de TI | presunto | despues | 22 | <5 | — | — |" in texto
    assert OCULTA_UNO not in texto and "pregunta 4" in texto and "pregunta 5" in texto


# --- prohibidos -------------------------------------------------------------------------------------------------

def test_institucion_que_tambien_es_proveedora_no_es_fuga_pero_su_rfc_si(tmp_path):
    d = limpios(tmp_path, proveedores=(PROVEEDOR_UNO, INSTITUCION.lower()))
    p = ex.prohibidos_de(d, SesionFalsa(), ["bbva", "hsbc"], privado=tmp_path / "privado")
    assert RFC_DOS in p.rfc and RFC_UNO in p.rfc
    assert "proveedor ficticio uno" in p.nombres
    assert not any("instituto" in n for n in p.nombres)
    assert p.dominios == frozenset(DOMINIOS)
    excepciones = (tmp_path / "privado" / "excepciones_nombres.txt").read_text(encoding="utf-8")
    assert "instituto ficticio de pruebas" in excepciones


def test_nombre_vacio_o_corto_no_tumba_el_export(tmp_path):
    privado, args = entorno(tmp_path)
    d = limpios(tmp_path / "otro", proveedores=("", "SA"), rfcs=(RFC_UNO, RFC_DOS))
    args[args.index("--limpios") + 1] = str(d)
    salida = tmp_path / "a.json"
    assert ex.main([*args, "--salida", str(salida), "--commit", "a" * 40], sesion=SesionFalsa(),
                   raiz_privada=privado) == 0
    assert salida.exists()


@pytest.mark.parametrize("vacio", ("dominios", "limpios"))
def test_export_falla_con_prohibidos_vacios(tmp_path, capsys, vacio):
    if vacio == "dominios":
        codigo, salida, _ = correr(tmp_path, sesion=SesionFalsa(()))
    else:
        codigo, salida, _ = correr(tmp_path, extra=("--limpios", str(tmp_path / "no_existe")))
    assert codigo == 1 and not salida.exists()
    assert "vacío" in capsys.readouterr().err


# --- CLI ----------------------------------------------------------------------------------------------------------

def test_export_escribe_json_sha256_y_reporte(tmp_path):
    codigo, salida, _ = correr(tmp_path)
    assert codigo == 0
    doc = json.loads(salida.read_text(encoding="utf-8"))
    assert doc["sintetico"] is False and doc["fuente_commit"] == "a" * 40
    import hashlib
    assert Path(f"{salida}.sha256").read_text().split()[0] == hashlib.sha256(salida.read_bytes()).hexdigest()
    assert "Candidatos a campaña" in (tmp_path / "reporte.md").read_text(encoding="utf-8")


def test_export_sin_commit_falla(tmp_path, capsys):
    codigo, salida, _ = correr(tmp_path, commit=False)
    assert codigo == 1 and not salida.exists() and "commit" in capsys.readouterr().err
    codigo, salida, _ = correr(tmp_path / "b", extra=("--commit", "abc"), commit=False)
    assert codigo == 1 and not salida.exists()


def test_export_no_llama_a_git(tmp_path, monkeypatch):
    def prohibido(*a, **k):
        raise AssertionError("main no llama a git")

    monkeypatch.setattr(subprocess, "run", prohibido)
    monkeypatch.setattr(subprocess, "Popen", prohibido)
    monkeypatch.setattr(subprocess, "check_output", prohibido)
    codigo, salida, _ = correr(tmp_path)
    assert codigo == 0 and salida.exists()


def test_revision_pendiente_bloquea_el_export(tmp_path, capsys):
    codigo, salida, _ = correr(tmp_path, resultados(consulta_1=[camp(250), camp(3)]))
    assert codigo == 1 and not salida.exists()
    assert "D32" in capsys.readouterr().err


def test_cli_no_imprime_valores_privados(tmp_path, capsys):
    prohibidos = Prohibidos(frozenset(DOMINIOS), frozenset({RFC_UNO, RFC_DOS}),
                            frozenset({PROVEEDOR_UNO, PROVEEDOR_DOS}))
    assert correr(tmp_path)[0] == 0
    for i, fuga in enumerate((DOMINIO_DOS, RFC_DOS, PROVEEDOR_DOS)):
        assert correr(tmp_path / f"caso{i}",
                      resultados(consulta_3=[FilaCA("r1", fuga, 120, 2_000_000, 60.0)]))[0] == 1
    salida = capsys.readouterr()
    for texto in (salida.out, salida.err):
        assert revisar_texto(texto, prohibidos) == []
        assert "zq" not in texto and "FICTICIO" not in texto.upper()


def test_ejemplo_y_esquema_llevan_la_consulta_2_por_dia():
    ejemplo = json.loads((ex.RAIZ / "publico" / "agregados.ejemplo.json").read_text(encoding="utf-8"))
    assert ejemplo["version"] == ex.VERSION_CONTRATO and "tiempos" in ejemplo["consulta_2"]
    fechas = [t["t"] for t in ejemplo["consulta_2"]["tiempos"]]
    assert len(fechas) >= 3 and all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", f) for f in fechas)
    assert validar(ejemplo) == []
    assert "semanas" not in (ex.RAIZ / "publico" / "agregados.schema.json").read_text(encoding="utf-8")


# --- auditoría de la supresión (13-dic): cotas conjuntas, patrones legibles y relaciones implícitas -------------

_GRANDE = 10**9


def _dominio(v):
    """Lo que sabe quien lee el JSON de una celda: un número, «<5» = 1 a 4, «x» = 5 o más."""
    if isinstance(v, int):
        return [v, v]
    return [1, 4] if v == "<5" else [5, _GRANDE]


def ataque_mapa(bloque: dict, kpi_senales) -> dict:
    """Resta conjunta sobre las dos relaciones del mapa (nivel1 + nivel2 = total en cada fila; filas más sin_estado
    = KPI de señales), con propagación de intervalos hasta que nada cambia. Devuelve las celdas ocultas que quedan
    en un solo valor. Independiente de `despejes`: es el ataque de la auditoría (a6.py)."""
    filas = [f for f in bloque["filas"] if (f["nivel1"], f["nivel2"], f["total"]) != (0, 0, 0)]
    v = {(f["cve"], c): _dominio(f[c]) for f in filas for c in ("nivel1", "nivel2", "total")}
    v["sin"], v["kpi"] = _dominio(bloque["sin_estado"]), _dominio(kpi_senales)
    ecuaciones = [([(f["cve"], "nivel1"), (f["cve"], "nivel2")], (f["cve"], "total")) for f in filas]
    ecuaciones.append(([(f["cve"], "total") for f in filas] + ["sin"], "kpi"))
    cambio = True
    while cambio:
        cambio = False
        for partes, total in ecuaciones:
            lo, hi = sum(v[p][0] for p in partes), sum(v[p][1] for p in partes)
            nuevo = [max(v[total][0], lo), min(v[total][1], hi)]
            if nuevo != v[total]:
                v[total], cambio = nuevo, True
            for p in partes:
                nuevo = [max(v[p][0], v[total][0] - (hi - v[p][1])), min(v[p][1], v[total][1] - (lo - v[p][0]))]
                if nuevo != v[p]:
                    v[p], cambio = nuevo, True
    fijas = {(f["cve"], c): v[(f["cve"], c)][0] for f in filas for c in ("nivel1", "nivel2", "total")
             if isinstance(f[c], str) and v[(f["cve"], c)][0] == v[(f["cve"], c)][1]}
    if isinstance(bloque["sin_estado"], str) and v["sin"][0] == v["sin"][1]:
        fijas["sin"] = v["sin"][0]
    return fijas


_ENTIDADES, _SERVICIOS = catalogo_estados()
_CVES = list(_ENTIDADES)


def bloque_mapa(niveles: list[tuple[int, int]], sin_estado: int) -> tuple[dict, dict]:
    """El bloque `estados` que arma el export para estas entidades (en orden de clave) y este sin_estado."""
    por_cve = {_CVES[i]: c for i, c in enumerate(niveles)}
    filas = [FilaEstado(cve, nombre, *por_cve.get(cve, (0, 0))) for cve, nombre in _ENTIDADES.items()]
    m = MapaEstados(filas, sin_estado, 0, dict.fromkeys(_SERVICIOS, 0), dict.fromkeys(_ENTIDADES, 0))
    return ex._estados(SimpleNamespace(estados=m), POB)


def test_mapa_no_se_despeja_juntando_fila_y_relacion_nacional():
    """Auditoría C1: el total oculto de una fila no vale «1 a 4» ni «5 o más», vale lo que dejan sus dos niveles.
    Con la relación nacional, eso despejaba celdas que `despejes` revisaba relación por relación."""
    # (despejes) el documento que salía para A: la fila 02 tiene dos niveles «<5», así que su total es ≥ 2; con
    # sin_estado visible, 947 − 944 = 3 deja la fila 01 en 1 y la 02 en 2
    viejo = {"kpis": [{"id": "senales", "valor": 947}], "estados": {
        "filas": [{"cve": "01", "nivel1": 0, "nivel2": "<5", "total": "<5", "por_100k": None},
                  {"cve": "02", "nivel1": "<5", "nivel2": "<5", "total": "<5", "por_100k": None}],
        "sin_estado": 944, "por_servicio": [], "gobmx_estatal": []}}
    assert any("estados.filas[0]" in p for p in despejes(viejo))
    # (export) A, B y C: lo que sale ya no deja despejar nada, ni a `despejes` ni a la resta conjunta
    for niveles, sin in (([(0, 1), (1, 1)], 944), ([(1, 5), (0, 5)], 944), ([(0, 1), (5, 5)], 944),
                         ([(0, 1), (5, 5)], 0)):
        bloque, totales = bloque_mapa(niveles, sin)
        doc = {"kpis": [{"id": "senales", "valor": totales["senales"]}], "estados": bloque}
        assert despejes(doc) == [], (niveles, sin)
        assert ataque_mapa(bloque, totales["senales"]) == {}, (niveles, sin)


@pytest.mark.parametrize("sin_estado", (0, 3, 944))
def test_mapa_universo_de_la_auditoria_sin_despejes(sin_estado):
    """El universo de a6.py, recortado para que corra en segundos: hasta 2 entidades con niveles de 0 a 6 y 3
    entidades con niveles de 0 a 3. Nada de lo que arma el export se despeja por resta conjunta."""
    import itertools

    pares = [(a, b) for a in range(7) for b in range(7) if (a, b) != (0, 0)]
    chicos = [(a, b) for a in range(4) for b in range(4) if (a, b) != (0, 0)]
    combos = [c for k in (1, 2) for c in itertools.combinations_with_replacement(pares, k)]
    combos += list(itertools.combinations_with_replacement(chicos, 3))
    malos = []
    for combo in combos:
        try:
            bloque, totales = bloque_mapa(list(combo), sin_estado)
        except ex.PatronLegible:  # el export se detiene: tampoco se publica nada que se despeje
            continue
        doc = {"kpis": [{"id": "senales", "valor": totales["senales"]}], "estados": bloque}
        if despejes(doc) or ataque_mapa(bloque, totales["senales"]):
            malos.append(combo)
    assert malos == []


def test_total_menor_que_5_con_cuatro_partes():
    """Auditoría I4: un total oculto también acota sus partes. Cuatro servicios en 1 con el KPI en «<5»: el total
    es al menos 4 (cuatro partes de al menos 1) y a lo más 4, así que cada parte vale 1."""
    doc = armar()
    doc["estados"]["por_servicio"] = [{"servicio": s, "n": "<5"} for s in ("predial", "placas", "agua", "tenencia")]
    for k in doc["kpis"]:
        if k["id"] == "senales_con_servicio":
            k["valor"] = "<5"
    assert any("por_servicio" in p or "senales_con_servicio" in p for p in despejes(doc))
    # el export publica ese desglose vacío (el esquema admite []); el KPI sigue en «<5»
    r = resultados(estados=mapa_estados(por_servicio={"predial": 1, "placas": 1, "agua": 1, "tenencia": 1}))
    salida = armar(r)
    assert salida["estados"]["por_servicio"] == [] and kpi(salida, "senales_con_servicio") == "<5"
    assert despejes(salida) == [] and validar(salida, vocabulario=VOCAB) == []
    # con tres partes el total acota a 1 o 2 cada una: no se despeja y el desglose sale
    r = resultados(estados=mapa_estados(por_servicio={"predial": 1, "placas": 1, "agua": 1}))
    assert len(armar(r)["estados"]["por_servicio"]) == len(_SERVICIOS)


def test_partes_visibles_que_no_suman_el_total_fallan():
    """Auditoría I5: con todas las partes visibles, un total que no es su suma no pasa (antes no se revisaba)."""
    doc = armar()
    assert validar(doc, vocabulario=VOCAB) == []
    otro = copy.deepcopy(doc)
    fila = next(f for f in otro["estados"]["filas"] if f["cve"] == "09")
    fila.update(nivel1=7, nivel2=0, total=8, por_100k=0.8)
    assert any("estados.filas[8].total" in p for p in validar(otro, vocabulario=VOCAB))
    otro = copy.deepcopy(doc)
    otro["consulta_3"] = [x for x in otro["consulta_3"] if x["ca"] == "CA Uno"]  # 120 frente a 153
    assert any("regimenes[0].senales" in p for p in validar(otro, vocabulario=VOCAB))


def test_segunda_etapa_detiene_el_export(tmp_path, capsys):
    """Auditoría I1 (ii): en `grupo`, la «x» de primera etapa (la que acompaña a un solo «<5») sale de la forma del
    desglose; una «x» de más, o el desglose oculto entero, solo aparece si el resto era forzado, y eso lo despeja.
    Hasta que André decida la regla, el export se detiene sin escribir nada."""
    # consulta 4: contratos 40, 9 y tres dependencias con 1 → 52 − 40 = 12 = 1 + 1 + 1 + 9: segunda «x»
    q4_forzado = [q4("A01", DEP_UNO, 40, 40, 12, "5000000.00", 11, 2), q4("A02", DEP_DOS, 30, 1, 1, "100.00", 1, 1),
                  q4("A03", INSTITUCION, 20, 1, 1, "1000.00", 1, 1), q4("B01", OCULTA_UNO, 6, 1, 1, "1000.00", 1, 0),
                  q4("B03", OCULTA_DOS, 9, 9, 3, "1000.00", 3, 0),
                  q4(SIN_DEPENDENCIA_CLAVE, SIN_DEPENDENCIA, 500, 0, 0, "0.00", 0, 0)]
    grupo_sin = GastoTI("", SIN_REVISAR, 10, 4, 4, Decimal("2000.00"))
    with pytest.raises(ex.PatronLegible, match="consulta_4"):
        armar4(resultados(consulta_4=q4_forzado, consulta_5=Q5), sin_revisar=grupo_sin)
    # mapa: dos servicios con 1 junto a uno grande (resto 2 = 1 + 1)
    with pytest.raises(ex.PatronLegible, match="estados.por_servicio"):
        armar(resultados(estados=mapa_estados(por_servicio={"predial": 20, "placas": 1, "agua": 1})))
    # consulta 3: una sola CA chica y su «x» (primera etapa): se publica
    con_q3 = [FilaCA("r1", "CA Uno", 120, 2_000_000, 60.0), FilaCA("r1", "CA Dos", 4, 900_000, 4.44),
              FilaCA("r1", "CA Tres", 30, 50_000, None)]
    doc = armar(resultados(consulta_3=con_q3))
    assert validar(doc, vocabulario=VOCAB) == []
    # la CLI: sale con 1, dice dónde, y no escribe nada
    r = resultados(estados=mapa_estados(por_servicio={"predial": 20, "placas": 1, "agua": 1}))
    codigo, salida, _ = correr(tmp_path, r)
    assert codigo == 1 and not salida.exists() and not Path(f"{salida}.sha256").exists()
    assert not (tmp_path / "reporte.md").exists()
    assert ("ALTO: patrón de supresión legible al revés en estados.por_servicio; requiere decisión"
            in capsys.readouterr().err)


def test_consulta_3_y_por_marca_van_por_nombre_no_por_conteo():
    """Auditoría I2: el orden por conteo acotaba las celdas ocultas entre sus vecinas (una «x» antes de un 7 vale 7
    o más; cuatro «<5» en orden estricto valen 4, 3, 2 y 1). Mismos nombres con otros conteos → mismo orden."""
    def q3(conteos):
        filas = [FilaCA("r1", ca, n, 1_000_000, 1.0) for ca, n in conteos.items()]
        return sorted(filas, key=lambda f: (-f.senales, f.ca))  # el orden de consultas.combinar_q3

    def campanas(conteos):
        return [camp(3, marcas=(m,)) for m, n in conteos.items() for _ in range(n)]

    a = armar(resultados(consulta_3=q3({"CA Uno": 120, "CA Dos": 7, "CA Tres": 30, "sin_mapa": 3}),
                         consulta_1=campanas({"telmex": 4, "hsbc": 3, "bbva": 2, "banorte": 1})))
    b = armar(resultados(consulta_3=q3({"CA Uno": 6, "CA Dos": 70, "CA Tres": 9, "sin_mapa": 2}),
                         consulta_1=campanas({"telmex": 1, "hsbc": 2, "bbva": 3, "banorte": 4})))
    for doc in (a, b):
        assert [x["ca"] for x in doc["consulta_3"]] == ["CA Dos", "CA Tres", "CA Uno", "sin_mapa"]
        assert [x["marca"] for x in doc["consulta_1"]["por_marca"]] == ["banorte", "bbva", "hsbc", "telmex"]
    # «Otras» y sin_mapa van al final de su régimen
    c = armar()
    assert [x["ca"] for x in c["consulta_3"]] == ["CA Dos", "CA Uno", "Otras"]


def test_proveedores_no_acotan_contratos_ocultos():
    """Auditoría I3 (a): cada proveedor tiene al menos un contrato en su renglón. Contratos 40 / 6 (6 proveedores)
    / 1 con KPI 47: x + «<5» = 7 y x ≥ 6 dejaba x = 6 y «<5» = 1. Con los contratos en «x», los proveedores de 5
    o más también salen «x» (y el monto null)."""
    q4_e = [q4("A01", DEP_UNO, 40, 40, 12, "5000000.00", 11, 2), q4("A02", DEP_DOS, 30, 6, 6, "100000.00", 6, 1),
            q4("A03", INSTITUCION, 20, 1, 1, "1000.00", 1, 1),
            q4(SIN_DEPENDENCIA_CLAVE, SIN_DEPENDENCIA, 500, 0, 0, "0.00", 0, 0)]
    doc = armar4(resultados(consulta_4=q4_e, consulta_5=Q5))
    assert fila4(doc, DEP_DOS)["contratos_ti"] == "x"
    assert fila4(doc, DEP_DOS)["proveedores_ti"] == "x" and fila4(doc, DEP_DOS)["monto_ti_mxn"] is None
    assert despejes(doc) == [] and validar(doc, vocabulario=VOCAB) == []
    viejo = copy.deepcopy(doc)  # lo que salía antes
    fila4(viejo, DEP_DOS).update(proveedores_ti=6, monto_ti_mxn=100000.0)
    assert any("consulta_4" in p and "contratos_ti" in p for p in despejes(viejo))
    # los proveedores de 1 a 4 junto a contratos «x» no dicen nada nuevo: se quedan en «<5»
    q4_f = [*q4_e[:1], q4("A02", DEP_DOS, 30, 6, 3, "100000.00", 3, 1), *q4_e[2:]]
    assert fila4(armar4(resultados(consulta_4=q4_f, consulta_5=Q5)), DEP_DOS)["proveedores_ti"] == "<5"


def test_por_marca_no_devuelve_el_total_oculto(monkeypatch):
    """Auditoría I3 (b): cada candidato a campaña trae al menos una marca, así que cada `por_marca.n` acota el
    total por abajo (y su suma, por arriba). Con el total oculto, ningún `n` de 5 o más se publica."""
    doc = armar(resultados(consulta_1=[camp(6) for _ in range(6)]))
    doc["consulta_1"].update(total="x", por_tamano=[{"rango": "3-4", "n": "<5"}, {"rango": "5-9", "n": "x"}])
    assert doc["consulta_1"]["por_marca"][0]["n"] == 6
    assert any("consulta_1.por_marca[0].n" in p for p in despejes(doc))
    # en el export: si el total de la consulta 1 sale oculto, un n de 5 o más sale «x» y sus medianas null
    monkeypatch.setattr(ex, "_desglose", lambda valores, bloque: ({k: "x" if v else 0 for k, v in valores.items()},
                                                                   "x"))
    q1 = ex._consulta_1(resultados(consulta_1=[camp(6) for _ in range(6)] + [camp(3, marcas=("hsbc",))]), [])[0]
    assert q1["por_marca"] == [{"marca": "bbva", "n": "x", "mediana_dominios": None, "mediana_duracion_dias": None},
                               {"marca": "hsbc", "n": "<5", "mediana_dominios": None,
                                "mediana_duracion_dias": None}]



def test_las_dos_series_usan_las_mismas_marcas_chicas():
    """Auditoría I3 (c): marcas_por_dia y la consulta 2 salen de dos lecturas; una fila que llegó entre las dos
    sacaba a una marca de «Otras marcas» en una y no en la otra, y la resta de las dos «Otras» la despejaba día a
    día. Las marcas chicas y la bajada a régimen se deciden una vez para los dos bloques; `validar` exige los
    mismos tiempos y las mismas series."""
    a = dias({"banorte": 6, "telmex": 4, "hsbc": 4, "bbva": 40}, {"banorte": 2, "telmex": 4, "hsbc": 4, "bbva": 40},
             {"banorte": 7, "telmex": 4, "hsbc": 4, "bbva": 40}, {"banorte": 3, "telmex": 6, "hsbc": 6, "bbva": 40},
             {"banorte": 4, "telmex": 6, "hsbc": 6, "bbva": 40})
    b = copy.deepcopy(a)
    b["r1"][sorted(b["r1"])[-1]]["marcas"]["banorte"] = 5  # una fila más en la segunda lectura
    doc = armar(resultados(marcas_por_dia=a, consulta_2=b))
    ids = {bloque: [s["id"] for s in doc[bloque]["series"]] for bloque in ("marcas_por_dia", "consulta_2")}
    assert ids["marcas_por_dia"] == ids["consulta_2"] and "banorte" not in ids["consulta_2"]
    assert doc["marcas_por_dia"]["tiempos"] == doc["consulta_2"]["tiempos"]
    assert validar(doc, vocabulario=VOCAB) == []
    # la bajada a régimen también va junta: si un bloque la necesita, los dos bajan
    chica = dias({"bbva": 3, "hsbc": 1}, {"bbva": 1, "hsbc": 0}, {"bbva": 2, "hsbc": 1})
    junta = armar(resultados(consulta_2=chica, marcas_por_dia=dias({"bbva": 30, "hsbc": 9}, {"bbva": 10, "hsbc": 8},
                                                                    {"bbva": 20, "hsbc": 7})))
    assert len(junta["marcas_por_dia"]["tiempos"]) == len(junta["consulta_2"]["tiempos"]) == 1
    # validar: series o tiempos distintos entre los dos bloques no pasan
    otro = copy.deepcopy(doc)
    otro["consulta_2"]["series"] = otro["consulta_2"]["series"][:-1]
    assert any("consulta_2" in p and "series" in p for p in validar(otro, vocabulario=VOCAB))
    otro = copy.deepcopy(doc)
    otro["consulta_2"]["tiempos"][0]["completa"] = not otro["consulta_2"]["tiempos"][0]["completa"]
    assert any("consulta_2" in p and "tiempos" in p for p in validar(otro, vocabulario=VOCAB))


def test_nivel2_no_pasa_de_las_senales_con_servicio():
    """Auditoría I3 (d): un nivel 2 trae un estado y un servicio estatal en el nombre, así que la suma de los nivel
    2 casi siempre es a lo más `senales_con_servicio`. No es seguro (el servicio va en la evidencia de la marca
    estatal, que puede no llegar a señal), así que `despejes` lo usa como supuesto de quien ataca: para buscar
    celdas despejadas, nunca para decir que el documento no cuadra."""
    viejo = {"kpis": [{"id": "senales_con_servicio", "valor": 5}], "estados": {
        "filas": [{"cve": "09", "nivel1": "<5", "nivel2": "x", "total": 8, "por_100k": 0.8}],
        "sin_estado": 944, "por_servicio": [{"servicio": "predial", "n": 5}], "gobmx_estatal": []}}
    assert any("estados.filas[0].nivel2" in p for p in despejes(viejo))  # nivel2 ≤ 5 y ≥ 5
    contradice = copy.deepcopy(viejo)
    contradice["estados"]["filas"][0].update(nivel1="<5", nivel2=40, total="x")
    contradice["estados"]["por_servicio"][0]["n"] = 5
    assert not any("no cuadra" in p for p in despejes(contradice))  # 40 > 5: el supuesto no aplica
    # el export: (3, 5) con 5 señales con servicio; nivel2 = «x» quedaría en 5. Oculta el KPI y vacía el desglose
    r = resultados(estados=mapa_estados({"09": (3, 5)}, sin_estado=944, por_servicio={"predial": 5}, gobmx={}))
    doc = armar(r)
    assert kpi(doc, "senales_con_servicio") == "x" and doc["estados"]["por_servicio"] == []
    assert despejes(doc) == [] and validar(doc, vocabulario=VOCAB) == []


def test_homonimo_de_institucion_se_compara_como_la_deteccion(tmp_path):
    """M4: la excepción de los proveedores que se llaman como una institución comparaba con `normalizar` y la
    detección con `_palabras` (sin puntuación): «Instituto Ficticio de Pruebas.» no salía de la lista y tumbaba el
    export por el renglón de la institución."""
    d = limpios(tmp_path, proveedores=(PROVEEDOR_UNO, INSTITUCION.title() + "."))
    p = ex.prohibidos_de(d, SesionFalsa(), ["bbva"], privado=tmp_path / "privado")
    assert not any("instituto" in n for n in p.nombres)
    assert fugas_en(INSTITUCION, p) == []


# --- auditoría M6 y M8: la CLI y la consulta 4 -------------------------------------------------------------------

def test_sintetico_solo_escribe_dentro_de_privado(tmp_path, capsys):
    """M6: un ensayo con --sintetico no puede escribir en publico/ ni en pruebas/resultados/: solo en datos/privado/
    (aquí, la raíz privada de la prueba)."""
    sin_nada = ("--sintetico", "--limpios", str(tmp_path / "no_existe"))
    codigo, salida, _ = correr(tmp_path, extra=sin_nada, sesion=SesionFalsa(()), commit=False)
    assert codigo == 1 and not salida.exists() and "privado" in capsys.readouterr().err
    privado = tmp_path / "privado"
    adentro = privado / "ensayo.json"
    codigo, _, _ = correr(tmp_path / "b", extra=(*sin_nada, "--salida", str(tmp_path / "b" / "privado" / "e.json"),
                                                 "--reporte", str(tmp_path / "b" / "privado" / "e.md")),
                          sesion=SesionFalsa(()), commit=False)
    assert codigo == 0 and (tmp_path / "b" / "privado" / "e.json").exists()
    assert not adentro.exists()


def test_falla_del_reporte_no_escribe_nada(tmp_path, monkeypatch):
    """M6: el reporte se arma antes de escribir: si falla, no quedan el JSON ni su .sha256."""
    def roto(doc):
        raise KeyError("nota")

    monkeypatch.setattr(ex, "reporte", roto)
    codigo, salida, _ = correr(tmp_path)
    assert codigo == 1 and not salida.exists() and not Path(f"{salida}.sha256").exists()


def test_commit_de_ceros_no_vale_en_el_real(tmp_path, capsys):
    """M6: «0» × 40 es el commit que usa el ensayo sintético; en un export real no vale."""
    codigo, salida, _ = correr(tmp_path, extra=("--commit", "0" * 40), commit=False)
    assert codigo == 1 and not salida.exists() and "commit" in capsys.readouterr().err


def test_consulta_4_monto_nulo_con_menos_de_5_proveedores_en_pesos():
    """M8: 6 proveedores, pero solo 4 con contratos en pesos: el monto no sale (los proveedores sí)."""
    q4_m = [q4("A01", DEP_UNO, 40, 30, 6, "5000000.00", 4, 2), *Q4[1:]]
    doc = armar4(resultados(consulta_4=q4_m, consulta_5=Q5))
    assert fila4(doc, DEP_UNO)["proveedores_ti"] == 6 and fila4(doc, DEP_UNO)["monto_ti_mxn"] is None
    assert despejes(doc) == [] and validar(doc, vocabulario=VOCAB) == []
