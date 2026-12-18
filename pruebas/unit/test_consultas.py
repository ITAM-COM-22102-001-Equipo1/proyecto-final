"""Consultas 1 a 3 (Plan 3, Tarea 7). Sesión y driver falsos, nombres inventados (pruebas/ficticios.py)."""

from collections import Counter, namedtuple
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
import yaml

from analisis.consultas import (CQL, CYPHER, PREGUNTAS, RANGOS, REGIMENES, REVISION, SIN_DEPENDENCIA_CLAVE,
                                UMBRAL_REVISION, Campana, Consulta5, FilaCA, FilaQ4, FilaQ5, GastoTI, Regimen,
                                Resultados, cargar_bloques, cargar_regimenes, cerrar_regimenes, cargar_revision,
                                clasificar_momento, combinar_q3, combinar_q4, combinar_q5, componentes_proyeccion,
                                consulta_1, consulta_2, consulta_3, consulta_4, consulta_5, filas_q5_fuera_ti,
                                gasto_ti, guardar, leer, marcas_por_dia, nombres_por_organizacion, operador_y_tramo,
                                resumen_campanas, revision_pendiente)
from analisis.contrato import NACIONAL, SIN_DEPENDENCIA, Prohibidos, acusaciones, fugas_en
from analisis.estados import FilaEstado, MapaEstados
from procesamiento.campanas import EXCLUIR_LLAVES_DE_EXCLUIDOS, EXCLUSIONES, MAX_DOMINIOS_POR_LLAVE, REGLA_RECUENTO
from procesamiento.cargar_neo4j import FUENTE_D29, REGLA_D28, configuracion_carga
from procesamiento.estaticos import DEPENDENCIAS, Dependencia
from procesamiento.limpieza import Contrato, Fila69B, situacion_para_consulta
from procesamiento.senales import Cobertura, SenalCompleta
from pruebas.ficticios import PROVEEDOR_UNO, RFC_DOS, RFC_UNO

UTC = timezone.utc
D1, D2, D3, D4 = "zq1banco.com", "zq2banco.com", "zq3pago.com", "zq4pago.com"
INICIO = datetime(2026, 12, 1, tzinfo=UTC)


def camp(dominios, acompanantes=0, marcas=("bbva",), dias=1.0, senales=1):
    return Campana(dominios, acompanantes, senales, frozenset(marcas), INICIO, INICIO + timedelta(days=dias))


def regimen(id_, desde, hasta, version="0.2.0+abcd1234", logs=("log-a", "log-b")):
    return Regimen(id_, desde, hasta, version, tuple(logs))


# --- bloques ----------------------------------------------------------------------------------------------------

def test_cargar_bloques_separa_por_nombre(tmp_path):
    (tmp_path / "q.cypher").write_text("// encabezado del archivo\n\n// uno:\nMATCH (n)\n// comentario dentro\n"
                                       "RETURN n\n\n// dos:\nRETURN 1\n")
    (tmp_path / "q.cql").write_text("-- tres:\nSELECT 1\n")
    assert cargar_bloques(tmp_path / "q.cypher") == {"uno": "MATCH (n)\n// comentario dentro\nRETURN n",
                                                     "dos": "RETURN 1"}
    assert cargar_bloques(tmp_path / "q.cql") == {"tres": "SELECT 1"}


def test_bloque_repetido_falla(tmp_path):
    (tmp_path / "q.cypher").write_text("// uno:\nRETURN 1\n// uno:\nRETURN 2\n")
    with pytest.raises(ValueError, match="uno"):
        cargar_bloques(tmp_path / "q.cypher")


def test_bloques_del_repo_existen():
    assert {"proyeccion_campanas", "componentes_gds", "borrar_proyeccion", "dominios_senal", "certs_proyeccion",
            "llaves_proyeccion", "atributos_campanas", "senales_por_ca", "consulta_4", "consulta_5"} <= set(
        cargar_bloques(CYPHER))
    assert "consulta_2" in cargar_bloques(CQL)


# --- regímenes --------------------------------------------------------------------------------------------------

def test_regimenes_del_repo_cargan():
    rs = cargar_regimenes(REGIMENES)
    assert [r.id for r in rs] == ["r1"]
    assert rs[0].desde == datetime(2026, 12, 10, tzinfo=UTC) and rs[0].hasta is None
    assert len(rs[0].logs) == 4 and rs[0].detector_version
    texto = REGIMENES.read_text(encoding="utf-8")
    assert "decidida por André el 13-dic" in texto.splitlines()[0] and "propuesta" not in texto  # D38


def test_regimenes_que_se_traslapan_fallan(tmp_path):
    (tmp_path / "r.yaml").write_text(
        "regimenes:\n"
        "  - {id: r1, desde: '2026-12-01T00:00Z', hasta: '2026-12-10T00:00Z', detector_version: v1, logs: [a]}\n"
        "  - {id: r2, desde: '2026-12-09T00:00Z', hasta: null, detector_version: v2, logs: [a, b]}\n")
    with pytest.raises(ValueError, match="r2"):
        cargar_regimenes(tmp_path / "r.yaml")


def test_regimen_sin_zona_falla(tmp_path):
    (tmp_path / "r.yaml").write_text(
        "regimenes:\n  - {id: r1, desde: '2026-12-01T00:00', hasta: null, detector_version: v1, logs: [a]}\n")
    with pytest.raises(ValueError, match="UTC"):
        cargar_regimenes(tmp_path / "r.yaml")


def test_inicios_del_repo_son_de_logs_del_regimen_y_anteriores_a_su_desde():
    # D48: un inicio revisado solo sirve para sacar un bucket que empezó antes de la ventana
    from analisis.consultas import cargar_inicios

    inicios, r1 = cargar_inicios(), cargar_regimenes()[0]
    assert set(inicios) == {("elephant2027h2", 0), ("parcelyard2027h2", 0)}
    assert all(log in r1.logs and inicio < r1.desde for (log, _), inicio in inicios.items())


@pytest.mark.parametrize("renglones, motivo", [
    (["{log: log-a, bucket: 0, inicio: '2026-12-09T00:00:00'}"], "UTC"),
    (["{log: log-a, bucket: 0}"], "fecha"),
    (["{log: log-a, bucket: '0', inicio: '2026-12-09T00:00:00Z'}"], "bucket"),
    (["{bucket: 0, inicio: '2026-12-09T00:00:00Z'}"], "log"),
    (["{log: log-a, bucket: 0, inicio: '2026-12-09T00:00:00Z'}"] * 2, "repetido"),
])
def test_inicios_mal_escritos_fallan(tmp_path, renglones, motivo):
    from analisis.consultas import cargar_inicios

    ruta = tmp_path / "inicios.yaml"
    ruta.write_text("inicios:\n" + "".join(f"  - {r}\n" for r in renglones))
    with pytest.raises(ValueError, match=motivo):
        cargar_inicios(ruta)


def test_cerrar_regimenes_con_el_hasta_de_la_corrida():
    hasta = datetime(2026, 12, 12, 15, tzinfo=UTC)
    rs = [regimen("r1", datetime(2026, 12, 1, tzinfo=UTC), datetime(2026, 12, 9, tzinfo=UTC)),
          regimen("r2", datetime(2026, 12, 9, tzinfo=UTC), None),
          regimen("r3", datetime(2026, 12, 13, tzinfo=UTC), None)]
    cerrados = cerrar_regimenes(rs, hasta)
    assert [(r.id, r.hasta) for r in cerrados] == [("r1", datetime(2026, 12, 9, tzinfo=UTC)), ("r2", hasta)]


# --- consulta 1: resumen y revisión ------------------------------------------------------------------------------

def test_resumen_campanas_rangos_y_minimo_3():
    r = resumen_campanas([camp(2), camp(3), camp(4), camp(7), camp(250)])
    assert r["total"] == 4 and r["componente_mayor"] == 250
    assert dict((x["rango"], x["n"]) for x in r["por_tamano"]) == {"3-4": 2, "5-9": 1, "10-49": 0, "50-199": 0,
                                                                   "200+": 1}
    assert tuple(x["rango"] for x in r["por_tamano"]) == RANGOS


def test_un_dominio_con_senal_y_dos_san_sin_senal_no_es_campana():
    assert resumen_campanas([camp(1, acompanantes=2)])["total"] == 0
    assert resumen_campanas([camp(1, acompanantes=2)], por="dominios")["total"] == 1  # D37 (a)


def test_componente_mayor_de_200_sin_revision_bloquea(tmp_path):
    assert revision_pendiente([camp(250)], tmp_path / "no_existe.yaml")
    (tmp_path / "r.yaml").write_text("- {tamano_revisado: 250, veredicto: candidata, nota: ''}\n")
    assert not revision_pendiente([camp(250)], tmp_path / "r.yaml")
    assert revision_pendiente([camp(251)], tmp_path / "r.yaml")


def test_segundo_componente_mayor_de_200_tambien_bloquea(tmp_path):
    (tmp_path / "r.yaml").write_text("- {tamano_revisado: 400, veredicto: candidata, nota: ''}\n")
    assert revision_pendiente([camp(400), camp(300)], tmp_path / "r.yaml")
    assert not revision_pendiente([camp(400), camp(200)], tmp_path / "r.yaml")  # 200 no pasa de 200


def test_revision_del_repo_es_una_lista_vacia():
    assert yaml.safe_load(REVISION.read_text()) == []
    assert revision_pendiente([camp(UMBRAL_REVISION + 1)], REVISION)


def test_veredicto_desconocido_falla(tmp_path):
    (tmp_path / "r.yaml").write_text("- {tamano_revisado: 250, veredicto: tal_vez, nota: ''}\n")
    with pytest.raises(ValueError, match="veredicto"):
        revision_pendiente([camp(250)], tmp_path / "r.yaml")


def test_revision_con_tamano_de_200_o_menos_falla(tmp_path):
    """Un veredicto solo vale para un componente de más de 200 dominios con señal (D32): uno de 200 o menos es un
    error de tecleo y no se acepta, ni al cargar la revisión ni al preguntar si está pendiente."""
    ruta = tmp_path / "r.yaml"
    for tamano in (UMBRAL_REVISION, 3):
        ruta.write_text(f"- {{tamano_revisado: {tamano}, veredicto: artefacto, nota: ''}}\n")
        with pytest.raises(ValueError, match="200"):
            cargar_revision(ruta)
        with pytest.raises(ValueError, match="200"):
            revision_pendiente([camp(250)], ruta)
    ruta.write_text(f"- {{tamano_revisado: {UMBRAL_REVISION + 1}, veredicto: artefacto, nota: ''}}\n")
    assert cargar_revision(ruta)[0]["tamano_revisado"] == UMBRAL_REVISION + 1


def test_veredicto_artefacto_excluye_el_componente():
    campanas = [camp(3), camp(5), camp(250)]
    antes = resumen_campanas(campanas)
    despues = resumen_campanas(campanas, revision=[{"tamano_revisado": 250, "veredicto": "artefacto", "nota": ""}])
    assert despues["excluidos_por_revision"] == 1 and antes["excluidos_por_revision"] == 0
    assert despues["total"] == antes["total"] - 1
    assert dict((x["rango"], x["n"]) for x in despues["por_tamano"])["200+"] == 0
    assert despues["por_marca"][0]["n"] == 2


def test_mediana_por_marca_nula_con_menos_de_5():
    r = resumen_campanas([camp(3, marcas=("bbva",))] * 4 + [camp(3, marcas=("hsbc",))] * 5)
    por = {x["marca"]: x for x in r["por_marca"]}
    assert por["bbva"]["n"] == 4 and por["bbva"]["mediana_dominios"] is None
    assert por["bbva"]["mediana_duracion_dias"] is None
    assert por["hsbc"]["n"] == 5 and por["hsbc"]["mediana_dominios"] == 3.0


def test_campana_multimarca_cuenta_en_cada_marca_y_una_vez_en_total():
    r = resumen_campanas([camp(4, marcas=("bbva", "hsbc")), camp(3, marcas=("bbva",))])
    assert r["total"] == 2
    assert {x["marca"]: x["n"] for x in r["por_marca"]} == {"bbva": 2, "hsbc": 1}


def test_duracion_en_dias_de_la_campana():
    assert camp(3, dias=2.5).duracion_dias == 2.5
    assert Campana(3, 0, 1, frozenset({"bbva"}), None, None).duracion_dias is None
    r = resumen_campanas([camp(3, dias=d) for d in (1, 2, 3, 4, 10)])
    assert r["por_marca"][0]["mediana_duracion_dias"] == 3.0


def test_resumen_nombra_su_unidad_y_su_minimo():
    r = resumen_campanas([camp(2, acompanantes=1)], minimo=2, por="dominios")
    assert r["unidad"] == "dominios" and r["minimo"] == 2
    assert dict((x["rango"], x["n"]) for x in r["por_tamano"])["2"] == 0
    assert dict((x["rango"], x["n"]) for x in r["por_tamano"])["3-4"] == 1


# --- consulta 1: motores -----------------------------------------------------------------------------------------

def test_componentes_proyeccion_une_por_cert_y_por_llave():
    senal = {D1, D2, D3}
    certs = {"c1": {D1, "zq9otro.com"}, "c2": {D2}, "c3": {D3}}
    llaves = {"k1": ({"c2", "c3"}, False)}
    grupos = componentes_proyeccion(senal, certs, llaves)
    assert sorted((len(s), a) for s, a in grupos) == [(1, 1), (2, 0)]


def test_dominio_con_senal_sin_cert_en_la_proyeccion_queda_solo():
    grupos = componentes_proyeccion({D1, D2}, {"c1": {D1}}, {})
    assert sorted((sorted(s), a) for s, a in grupos) == [([D1], 0), ([D2], 0)]


def test_tope_por_llave_en_el_motor_python():
    senal = {D1, D2, D3}
    certs = {"c1": {D1}, "c2": {D2}, "c3": {D3}}
    llaves = {"k1": ({"c1", "c2", "c3"}, False)}
    assert [len(s) for s, _ in componentes_proyeccion(senal, certs, llaves, max_por_llave=None)] == [3]
    assert [len(s) for s, _ in componentes_proyeccion(senal, certs, llaves, max_por_llave=3)] == [3]
    assert sorted(len(s) for s, _ in componentes_proyeccion(senal, certs, llaves, max_por_llave=2)) == [1, 1, 1]


def test_tope_por_llave_cuenta_dominios_con_senal_no_acompanantes():
    certs = {"c1": {D1, "zq7otro.com", "zq8otro.com"}, "c2": {D2}}
    grupos = componentes_proyeccion({D1, D2}, certs, {"k1": ({"c1", "c2"}, False)}, max_por_llave=2)
    assert [(len(s), a) for s, a in grupos] == [(2, 2)]


def test_llave_vista_en_cert_excluido_no_une_si_se_pide():
    certs = {"c1": {D1}, "c2": {D2}}
    llaves = {"k1": ({"c1", "c2"}, True)}
    assert [len(s) for s, _ in componentes_proyeccion({D1, D2}, certs, llaves)] == [2]
    assert sorted(len(s) for s, _ in componentes_proyeccion({D1, D2}, certs, llaves,
                                                             excluir_llaves_de_excluidos=True)) == [1, 1]


class DriverFalso:
    """Responde a los bloques de analisis/consultas.cypher con un grafo chico en memoria."""

    def __init__(self, falla_en=None, por_ca=None):
        self.bloques = cargar_bloques(CYPHER)
        self.llamadas = []
        self.falla_en = falla_en
        self.por_ca = por_ca or {}
        self.q4: list[dict] = []
        self.q5: list[dict] = []
        nb = datetime(2026, 12, 10, 1, tzinfo=UTC)
        self.senal = [D1, D2, D3, D4]
        self.certs = {"c1": [D1, "zq9otro.com"], "c2": [D2], "c3": [D3]}  # c4 (de D4) es de plataforma
        self.llaves = {"k1": (["c2", "c3"], False)}
        self.atributos = {
            D1: (["bbva"], [{"cert": "c1", "not_before": nb, "plataforma": False}]),
            D2: (["bbva"], [{"cert": "c2", "not_before": nb + timedelta(days=1), "plataforma": False}]),
            D3: (["hsbc"], [{"cert": "c3", "not_before": nb + timedelta(days=3), "plataforma": False}]),
            D4: (["hsbc"], [{"cert": "c4", "not_before": nb, "plataforma": True}]),
        }

    def execute_query(self, cypher, parametros=None, database_=None, **_):
        parametros = parametros or {}
        nombre = next(k for k, v in self.bloques.items() if v == cypher)
        self.llamadas.append((nombre, parametros))
        if nombre == self.falla_en:
            raise RuntimeError("falla de prueba")
        registros = []
        if nombre == "dominios_senal":
            registros = [{"dominio": d} for d in self.senal]
        elif nombre == "certs_proyeccion":
            registros = [{"cert": c, "dominios": ds} for c, ds in self.certs.items()]
        elif nombre == "llaves_proyeccion":
            registros = [{"llave": k, "certs": v[0], "de_excluido": v[1], "compartida": v[2] if len(v) > 2 else False}
                         for k, v in self.llaves.items()]
        elif nombre == "atributos_campanas":
            registros = [{"dominio": d, "marcas": self.atributos[d][0], "certs": self.atributos[d][1]}
                         for d in parametros["dominios"]]
        elif nombre == "senales_por_ca":
            registros = [{"ca": ca, "senales": n} for ca, n in self.por_ca.get(parametros["desde"], {}).items()]
        elif nombre == "consulta_4":
            registros = self.q4
        elif nombre == "consulta_5":
            registros = self.q5
        return SimpleNamespace(records=registros)


def test_consulta_1_python_arma_campanas_con_atributos():
    campanas = consulta_1(DriverFalso(), motor="python")
    assert sorted((c.dominios, c.acompanantes) for c in campanas) == [(1, 0), (1, 1), (2, 0)]
    par = next(c for c in campanas if c.dominios == 2)
    assert par.marcas == frozenset({"bbva", "hsbc"}) and par.senales == 2
    assert par.duracion_dias == 2.0  # del not_before del primer certificado al del último
    sola = next(c for c in campanas if c.marcas == frozenset({"hsbc"}) and c.dominios == 1)
    assert sola.senales == 0  # su único certificado es de plataforma: no une, pero da fechas
    assert sola.desde is not None


def test_consulta_1_python_respeta_el_tope_por_llave():
    campanas = consulta_1(DriverFalso(), motor="python", max_por_llave=1)
    assert sorted((c.dominios, c.acompanantes) for c in campanas) == [(1, 0), (1, 0), (1, 0), (1, 1)]


def test_consulta_1_por_omision_usa_los_topes_de_campanas():
    # D32/D37, decidido por André el 13-dic: tope de 10 por llave, aplicado al cargar (`:Llave.compartida`, contado
    # sobre lo leído antes del recuento). En el grafo no se vuelve a contar: `max_por_llave` va en None.
    assert MAX_DOMINIOS_POR_LLAVE == 10 and EXCLUIR_LLAVES_DE_EXCLUIDOS is False
    d = DriverFalso()
    d.llaves = {"k1": (["c2", "c3"], True)}  # la llave también aparece en un certificado de plataforma
    assert sorted((c.dominios, c.acompanantes) for c in consulta_1(d, motor="python")) == [(1, 0), (1, 1), (2, 0)]
    d = DriverFalso(falla_en="componentes_gds")
    with pytest.raises(RuntimeError):
        consulta_1(d, motor="gds")
    assert d.llamadas[0][1]["max_por_llave"] is None and d.llamadas[0][1]["excluir_llaves_de_excluidos"] is False


def test_llave_compartida_no_une_en_el_motor_python():
    d = DriverFalso()
    d.llaves = {"k1": (["c2", "c3"], False, True)}  # `:Llave {compartida: true}`: la cortó el tope al cargar
    solos = [(1, 0), (1, 0), (1, 0), (1, 1)]  # D2 y D3 ya no se unen; D4 solo tiene un certificado de plataforma
    assert sorted((c.dominios, c.acompanantes) for c in consulta_1(d, motor="python")) == solos
    assert sorted((c.dominios, c.acompanantes) for c in consulta_1(d, motor="python", max_por_llave=None)) == solos


def test_llave_compartida_no_entra_a_la_proyeccion_gds():
    """La proyección de GDS deja fuera las :Llave con `compartida = true` antes de contar nada; el bloque del motor
    python trae la bandera para filtrar igual."""
    bloques = cargar_bloques(CYPHER)
    assert "NOT coalesce(l.compartida, false)" in bloques["proyeccion_campanas"]
    assert "coalesce(l.compartida, false) AS compartida" in bloques["llaves_proyeccion"]


def test_llaves_de_excluidos_solo_miran_certificados_con_senal():
    """`excluir_llaves_de_excluidos` corta una llave vista en un certificado de plataforma CON señal, como
    `procesamiento.campanas.aristas`: un certificado que solo viene de gob_mx (con_senal: false) no cuenta."""
    import re

    bloques = cargar_bloques(CYPHER)
    for nombre in ("proyeccion_campanas", "llaves_proyeccion"):
        patrones = [m for m in re.findall(r"EXISTS \{[^}]*\}", bloques[nombre]) if "plataforma: true" in m]
        assert patrones and all("con_senal: true" in m for m in patrones), nombre


def test_proyeccion_gds_se_borra_aunque_falle():
    d = DriverFalso(falla_en="componentes_gds")
    with pytest.raises(RuntimeError):
        consulta_1(d, motor="gds", max_por_llave=10, excluir_llaves_de_excluidos=True)
    nombres = [n for n, _ in d.llamadas]
    assert nombres[0] == "proyeccion_campanas" and nombres[-1] == "borrar_proyeccion"
    proyeccion, borrado = d.llamadas[0][1], d.llamadas[-1][1]
    assert proyeccion["max_por_llave"] == 10 and proyeccion["excluir_llaves_de_excluidos"] is True
    assert proyeccion["nombre"] == borrado["nombre"] and proyeccion["nombre"].startswith("campanas_")


def test_bloques_de_consulta_1_no_escriben():
    bloques = cargar_bloques(CYPHER)
    for nombre, texto in bloques.items():
        t = texto.upper()
        assert not any(p in t for p in ("CREATE ", "MERGE ", " SET ", "DELETE ", ".WRITE", ".MUTATE")), nombre


# --- consulta 2 y marcas por día ----------------------------------------------------------------------------------

FilaQ2 = namedtuple("FilaQ2", "dominio detectado_en nivel spki_sha256 score evidencia sans",
                    defaults=(None, 6, None, ()))


class SesionFalsa:
    def __init__(self, filas_por_marca):
        self.filas, self.consultas = filas_por_marca, []

    def execute(self, consulta, parametros=()):
        self.consultas.append((consulta, parametros))
        assert "ct.senales" in consulta and "ALLOW FILTERING" not in consulta.upper()
        marca, desde, hasta = parametros
        desde_n, hasta_n = desde.replace(tzinfo=None), hasta.replace(tzinfo=None)
        return [f for f in self.filas.get(marca, []) if desde_n <= f.detectado_en < hasta_n]


def test_consulta_2_dia_utc_y_sin_menciones():
    """D38, decidida por André el 13-dic: la consulta 2 va día a día (UTC), no por semana ISO."""
    r1 = regimen("r1", datetime(2026, 12, 8, tzinfo=UTC), datetime(2026, 12, 11, tzinfo=UTC))
    filas = {"bbva": [FilaQ2(D1, datetime(2026, 12, 9, 3), "senal"), FilaQ2(D1, datetime(2026, 12, 9, 23), "senal"),
                      FilaQ2(D2, datetime(2026, 12, 9, 4), None), FilaQ2(D3, datetime(2026, 12, 9, 5), "mencion"),
                      FilaQ2(D3, datetime(2026, 12, 10, 5), "senal")]}
    r = consulta_2(SesionFalsa(filas), ["bbva", "hsbc"], [r1])
    assert list(r["r1"]) == ["2026-12-08", "2026-12-09", "2026-12-10"]
    assert r["r1"]["2026-12-08"]["marcas"] == {"bbva": 0, "hsbc": 0}
    assert r["r1"]["2026-12-09"]["marcas"] == {"bbva": 2, "hsbc": 0}  # D1 una vez; D2 (nivel nulo) cuenta
    assert r["r1"]["2026-12-10"]["marcas"] == {"bbva": 1, "hsbc": 0}


def test_consulta_2_aplica_el_recuento():
    """Lo que llega al umbral solo por una llave compartida cuenta como mención también en la consulta 2."""
    r1 = regimen("r1", datetime(2026, 12, 7, tzinfo=UTC), datetime(2026, 12, 14, tzinfo=UTC))
    llave, otra = b"\x0c" * 32, b"\x0d" * 32
    solo = {"marca_token": 3, "llave_repetida": 2}
    filas = {"bbva": [FilaQ2(D1, datetime(2026, 12, 8, 3), "senal", llave, 5, solo),  # se rebaja
                      FilaQ2(D2, datetime(2026, 12, 8, 3), None, llave, 6, {"marca_token": 4, "llave_repetida": 2}),
                      FilaQ2(D3, datetime(2026, 12, 8, 3), "senal", otra, 5, solo)]}
    r = consulta_2(SesionFalsa(filas), ["bbva"], [r1], frozenset({llave}), umbral=4)
    assert r["r1"]["2026-12-08"]["marcas"] == {"bbva": 2}  # D2 (sin la llave) y D3 (llave no compartida)
    assert consulta_2(SesionFalsa(filas), ["bbva"], [r1])["r1"]["2026-12-08"]["marcas"] == {"bbva": 3}


def test_consulta_2_cuenta_como_mencion_la_senal_con_san_de_gobmx():
    """Decidido por André el 13-dic: una señal cuyo certificado trae un SAN de gob.mx es «probablemente oficial»."""
    r1 = regimen("r1", datetime(2026, 12, 8, tzinfo=UTC), datetime(2026, 12, 9, tzinfo=UTC))
    t = datetime(2026, 12, 8, 3)
    filas = {"bbva": [FilaQ2(D1, t, "senal", sans=[D1, "www.zq9.gob.mx"]),  # cuenta como mención
                      FilaQ2(D2, t, None, sans=[D2, "*.zq9.gob.mx"]),  # nivel nulo: también
                      FilaQ2("zq8.gob.mx", t, "senal", sans=["zq8.gob.mx", "www.zq9.gob.mx"]),  # dominio propio
                      FilaQ2(D3, t, "senal", sans=[D3, "gob.mx"])]}  # el ápice no es un dominio registrable
    assert consulta_2(SesionFalsa(filas), ["bbva"], [r1])["r1"]["2026-12-08"]["marcas"] == {"bbva": 2}
    assert "sans" in cargar_bloques(CQL)["consulta_2"]


def test_dia_parcial_marcado():
    """Un día es completo si [00:00Z, 24:00Z) cae entero dentro del régimen, que la corrida cierra en su --hasta."""
    r1 = regimen("r1", datetime(2026, 12, 10, 6, tzinfo=UTC), datetime(2026, 12, 12, 15, tzinfo=UTC))
    r = consulta_2(SesionFalsa({}), ["bbva"], [r1])
    assert {s: v["completa"] for s, v in r["r1"].items()} == {"2026-12-10": False, "2026-12-11": True,
                                                              "2026-12-12": False}
    r1 = regimen("r1", datetime(2026, 12, 10, tzinfo=UTC), datetime(2026, 12, 12, tzinfo=UTC))
    assert {s: v["completa"] for s, v in consulta_2(SesionFalsa({}), ["bbva"], [r1])["r1"].items()} == {
        "2026-12-10": True, "2026-12-11": True}


def test_consulta_2_coincide_con_marcas_por_dia():
    """La consulta 2 (Cassandra) y `marcas_por_dia` (en memoria) cuentan lo mismo sobre las mismas filas: días UTC,
    `completa`, marcas en cero, menciones fuera, un dominio una vez por marca y día."""
    r1 = regimen("r1", datetime(2026, 12, 10, 12, tzinfo=UTC), datetime(2026, 12, 12, 6, tzinfo=UTC))
    filas = [(D1, datetime(2026, 12, 10, 13), "bbva", "senal"), (D1, datetime(2026, 12, 10, 20), "bbva", "senal"),
             (D2, datetime(2026, 12, 11, 1), "bbva", None), (D3, datetime(2026, 12, 11, 2), "hsbc", "mencion"),
             (D3, datetime(2026, 12, 12, 5), "hsbc", "senal"), (D4, datetime(2026, 12, 10, 3), "hsbc", "senal")]
    q2 = consulta_2(SesionFalsa({m: [FilaQ2(d, t, n) for d, t, mm, n in filas if mm == m] for m in ("bbva", "hsbc")}),
                    ["bbva", "hsbc", "banorte"], [r1])
    en_memoria = [senal(d, t.replace(tzinfo=UTC), marca=m, nivel=n or "senal") for d, t, m, n in filas]
    assert q2 == marcas_por_dia(en_memoria, [r1], ["bbva", "hsbc", "banorte"])


def senal(dominio, cuando, marca="bbva", nivel="senal", estado=None, nivel_atribucion=3, evidencia=None):
    return SenalCompleta(marca, cuando, dominio, b"\x01" * 32, b"\x02" * 32, 5, evidencia or {}, "0.2.0+abcd1234",
                         (dominio,), "CA Prueba", "DV", cuando, cuando + timedelta(days=90), "log-a", 1, estado,
                         nivel_atribucion, nivel)


def test_serie_no_mezcla_regimenes():
    corte = datetime(2026, 12, 9, tzinfo=UTC)
    rs = [regimen("r1", datetime(2026, 12, 1, tzinfo=UTC), corte),
          regimen("r2", corte, datetime(2026, 12, 12, tzinfo=UTC))]
    filas = [senal(D1, datetime(2026, 12, 8, 10, tzinfo=UTC)), senal(D2, datetime(2026, 12, 10, 10, tzinfo=UTC))]
    r = marcas_por_dia(filas, rs, ["bbva"])
    assert set(r) == {"r1", "r2"}
    assert r["r1"]["2026-12-08"]["marcas"] == {"bbva": 1} and "2026-12-10" not in r["r1"]
    assert r["r2"]["2026-12-10"]["marcas"] == {"bbva": 1} and "2026-12-08" not in r["r2"]
    assert sum(d["marcas"]["bbva"] for d in r["r1"].values()) == 1
    assert sum(d["marcas"]["bbva"] for d in r["r2"].values()) == 1


def test_marcas_por_dia_cuenta_dominio_una_vez_por_marca_y_marca_dias_parciales():
    r1 = regimen("r1", datetime(2026, 12, 10, 12, tzinfo=UTC), datetime(2026, 12, 12, tzinfo=UTC))
    cuando = datetime(2026, 12, 11, 3, tzinfo=UTC)
    filas = [senal(D1, cuando), senal(D1, cuando + timedelta(hours=2)), senal(D1, cuando, marca="hsbc"),
             senal(D2, cuando, nivel="mencion")]
    r = marcas_por_dia(filas, [r1])
    assert r["r1"]["2026-12-11"]["marcas"] == {"bbva": 1, "hsbc": 1}
    assert r["r1"]["2026-12-10"]["completa"] is False and r["r1"]["2026-12-11"]["completa"] is True


def test_ventana_de_senales_no_empieza_antes_del_primer_regimen():
    r1 = regimen("r1", datetime(2026, 12, 10, tzinfo=UTC), datetime(2026, 12, 12, tzinfo=UTC))
    previa = senal(D1, datetime(2026, 12, 9, 20, tzinfo=UTC))
    r = marcas_por_dia([previa], [r1], ["bbva"])
    assert "2026-12-09" not in r["r1"] and all(d["marcas"]["bbva"] == 0 for d in r["r1"].values())
    sesion = SesionFalsa({"bbva": [FilaQ2(D1, datetime(2026, 12, 9, 20), "senal")]})
    q2 = consulta_2(sesion, ["bbva"], [r1])
    assert all(p[1] >= r1.desde for _, p in sesion.consultas)
    assert sum(s["marcas"]["bbva"] for s in q2["r1"].values()) == 0


def test_regimen_abierto_no_se_consulta():
    with pytest.raises(ValueError, match="hasta"):
        marcas_por_dia([], [regimen("r1", datetime(2026, 12, 10, tzinfo=UTC), None)])


# --- consulta 3 -------------------------------------------------------------------------------------------------

def test_combinar_q3_toma_el_conteo_mayor_sin_sumar_operadores_ni_tipos():
    """El mismo certificado puede estar en los dos operadores, como precertificado y como final: nada de eso se suma."""
    cob = Cobertura(2, 131072, 0, 0, Counter({("L1", "CA Uno", "precert"): 1_000_000,
                                              ("L2", "CA Uno", "precert"): 400_000,
                                              ("L1", "CA Uno", "x509"): 600_000}))
    assert combinar_q3({"CA Uno": 7, "sin_mapa": 6}, cob, "r2") == [
        FilaCA("r2", "CA Uno", 7, 1_000_000, 7.0), FilaCA("r2", "sin_mapa", 6, 0, None)]


@pytest.mark.parametrize(("log", "esperado"), [("parcelyard2027h1", ("parcelyard", "2027h1")),
                                               ("elephant2027h2", ("elephant", "2027h2")),
                                               ("otro2026", ("otro", "2026")), ("L1", ("L1", ""))])
def test_operador_y_tramo_del_log(log, esperado):
    """El operador y el tramo de vencimiento salen del id del log; un log sin tramo es su propio operador."""
    assert operador_y_tramo(log) == esperado


def test_combinar_q3_suma_tramos_por_operador_y_toma_el_mayor():
    """Los tramos h1 y h2 de un operador guardan certificados distintos (cada certificado va al tramo de su
    vencimiento): el denominador suma los tramos de cada operador y toma el operador con más. Con el máximo por log,
    CA A (300k/280k en h1, 250k/260k en h2) quedaba en 300k y su tasa casi al doble de la de CA B (560k en un log)."""
    cob = Cobertura(4, 0, 0, 0, Counter({("elephant2027h1", "CA A", "precert"): 300_000,
                                         ("parcelyard2027h1", "CA A", "precert"): 280_000,
                                         ("elephant2027h2", "CA A", "precert"): 250_000,
                                         ("parcelyard2027h2", "CA A", "precert"): 260_000,
                                         ("elephant2027h1", "CA B", "precert"): 560_000,
                                         ("elephant2027h2", "CA B", "x509"): 90_000}))
    filas = {f.ca: f for f in combinar_q3({"CA A": 56, "CA B": 56}, cob, "r1")}
    assert filas["CA A"].entradas == 550_000 and filas["CA B"].entradas == 560_000
    assert filas["CA A"].por_millon == round(56 / 550_000 * 1_000_000, 2) and filas["CA B"].por_millon == 100.0
    assert filas["CA A"].por_millon / filas["CA B"].por_millon == pytest.approx(560 / 550, rel=1e-3)


def test_combinar_q3_cuenta_los_finales_si_son_mas():
    """Let's Encrypt manda casi todo como certificado final: con solo sus precertificados la tasa salía unas cinco
    veces más alta (medido el 15-dic, traslape-operadores). Los finales también suman sus tramos."""
    cob = Cobertura(4, 0, 0, 0, Counter({("elephant2027h1", "CA A", "precert"): 900_000,
                                         ("elephant2027h1", "CA A", "x509"): 4_100_000,
                                         ("parcelyard2027h1", "CA A", "x509"): 4_000_000,
                                         ("parcelyard2027h2", "CA A", "x509"): 1_000_000}))
    assert combinar_q3({"CA A": 100}, cob, "r1") == [FilaCA("r1", "CA A", 100, 5_000_000, 20.0)]


def test_combinar_q3_suma_organizaciones_con_el_mismo_nombre():
    cob = Cobertura(2, 0, 0, 0, Counter({("L1", "CA Uno Irlanda", "precert"): 300_000,
                                         ("L1", "CA Uno", "precert"): 500_000,
                                         ("L2", "CA Uno", "precert"): 700_000}))
    nombres = {"CA Uno Irlanda": "CA Uno", "CA Uno": "CA Uno"}
    assert combinar_q3({"CA Uno": 8}, cob, "r1", nombres) == [FilaCA("r1", "CA Uno", 8, 800_000, 10.0)]


def test_por_millon_nulo_con_denominador_chico():
    cob = Cobertura(1, 0, 0, 0, Counter({("L1", "CA Uno", "precert"): 99_999, ("L1", "CA Dos", "precert"): 100_000}))
    filas = {f.ca: f for f in combinar_q3({"CA Uno": 5, "CA Dos": 5}, cob, "r1")}
    assert filas["CA Uno"].por_millon is None and filas["CA Uno"].entradas == 99_999
    assert filas["CA Dos"].por_millon == 50.0


def test_nombres_por_organizacion_junta_y_rechaza_ambiguas(tmp_path):
    ruta = tmp_path / "emisores.csv"
    ruta.write_text("issuer_cn,organizacion,nombre_publico\nCN Uno A,CA Uno Irlanda,CA Uno\nCN Uno B,CA Uno,CA Uno\n"
                    "CN Dos,CA Dos,CA Dos\n")
    assert nombres_por_organizacion(ruta) == {"CA Uno Irlanda": "CA Uno", "CA Uno": "CA Uno", "CA Dos": "CA Dos"}
    ruta.write_text("issuer_cn,organizacion,nombre_publico\nCN Uno A,CA Uno,CA Uno\nCN Uno B,CA Uno,CA Otra\n")
    with pytest.raises(ValueError, match="organizaci"):
        nombres_por_organizacion(ruta)


def test_consulta_3_no_mezcla_regimenes():
    c1, c2, fin = (datetime(2026, 12, d, tzinfo=UTC) for d in (1, 9, 12))
    rs = [regimen("r1", c1, c2), regimen("r2", c2, fin)]
    d = DriverFalso(por_ca={c1: {"CA Uno": 5}, c2: {"CA Uno": 9}})
    cobs = {"r1": Cobertura(1, 0, 0, 0, Counter({("L1", "CA Uno", "precert"): 1_000_000})),
            "r2": Cobertura(1, 0, 0, 0, Counter({("L1", "CA Uno", "precert"): 3_000_000}))}
    filas = consulta_3(d, rs, cobs)
    assert filas == [FilaCA("r1", "CA Uno", 5, 1_000_000, 5.0), FilaCA("r2", "CA Uno", 9, 3_000_000, 3.0)]
    assert [(p["desde"], p["hasta"]) for n, p in d.llamadas if n == "senales_por_ca"] == [(c1, c2), (c2, fin)]


# --- consulta 4 -------------------------------------------------------------------------------------------------

ZQA = Dependencia("zqa.gob.mx", "00001", "ZQA", "Dependencia Ficticia A", "APF", "revisado")
ZQB = Dependencia("zqb.gob.mx", "00001", "ZQA", "Dependencia Ficticia A", "APF", "revisado")  # misma clave
ZQE = Dependencia("zqe.gob.mx", "EST-01-ZQE", "ZQE", "Estado Ficticio", "estatal", "revisado", "01")
CERO = Decimal(0)


def q4(clave, siglas, dependencia, subdominios=0, certificados=0, contratos=0, proveedores=0, monto=CERO,
       proveedores_mxn=0, revisados=0):
    return FilaQ4(clave=clave, siglas=siglas, dependencia=dependencia, subdominios=subdominios,
                  certificados=certificados, contratos_ti=contratos, proveedores_ti=proveedores, monto_ti_mxn=monto,
                  proveedores_ti_mxn=proveedores_mxn, dominios_revisados=revisados)


def sin_dep(subdominios=0, certificados=0):
    return q4(SIN_DEPENDENCIA_CLAVE, "", SIN_DEPENDENCIA, subdominios, certificados)


def test_consulta_4_dominio_sin_mapa_va_a_sin_dependencia():
    """zqx y zqy no tienen fila revisada (D31): sus 3 FQDN y sus 2 certificados (c3 está en los dos) van a «Sin
    dependencia asignada», que solo lleva subdominios."""
    subdominios = {"zqa.gob.mx": {"www.zqa.gob.mx"}, "zqx.gob.mx": {"a.zqx.gob.mx", "b.zqx.gob.mx"},
                   "zqy.gob.mx": {"zqy.gob.mx"}}
    certificados = {"zqa.gob.mx": {"c1"}, "zqx.gob.mx": {"c2", "c3"}, "zqy.gob.mx": {"c3"}}
    assert combinar_q4(subdominios, certificados, {"zqa.gob.mx": ZQA}, {}) == [
        q4("00001", "ZQA", "Dependencia Ficticia A", subdominios=1, certificados=1, revisados=1),
        sin_dep(subdominios=3, certificados=2)]


def test_dependencia_estatal_no_entra_al_cruce_apf():
    """Un dominio estatal revisado no tiene fila en la consulta 4 ni cae en «Sin dependencia asignada»: va a la
    capa gobmx_estatal del mapa (D33)."""
    assert combinar_q4({"zqe.gob.mx": {"predial.zqe.gob.mx"}}, {"zqe.gob.mx": {"c1"}}, {"zqe.gob.mx": ZQE},
                       {}) == [sin_dep()]


def test_comodin_y_fqdn_repetido_cuentan_una_vez():
    """`*.zqa.gob.mx` es `zqa.gob.mx`; `*.www.zqb.gob.mx` repite `www.zqb.gob.mx`; c2 está en los dos dominios de la
    misma dependencia: 3 FQDN y 2 certificados."""
    subdominios = {"zqa.gob.mx": {"*.zqa.gob.mx", "zqa.gob.mx", "www.zqa.gob.mx"},
                   "zqb.gob.mx": {"www.zqb.gob.mx", "*.www.zqb.gob.mx"}}
    certificados = {"zqa.gob.mx": {"c1", "c2"}, "zqb.gob.mx": {"c2"}}
    assert combinar_q4(subdominios, certificados, {"zqa.gob.mx": ZQA, "zqb.gob.mx": ZQB}, {}) == [
        q4("00001", "ZQA", "Dependencia Ficticia A", subdominios=3, certificados=2, revisados=2), sin_dep()]


def test_dependencia_con_gasto_y_sin_subdominios_aparece_con_cero():
    """00002 compra TI y no tiene dominio revisado: sale con 0 subdominios (y 0 dominios revisados, para que el
    export distinga «sin revisar» de «sin subdominios»). El nombre del mapa revisado gana al de los contratos."""
    gasto = {"00002": GastoTI("ZQC", "Dependencia Ficticia C", 3, 2, 1, Decimal("1500.50")),
             "00001": GastoTI("ZQA-V", "Nombre de los contratos", 1, 1, 1, Decimal("10"))}
    assert combinar_q4({"zqa.gob.mx": {"www.zqa.gob.mx"}}, {"zqa.gob.mx": {"c1"}}, {"zqa.gob.mx": ZQA},
                       gasto) == [
        q4("00001", "ZQA", "Dependencia Ficticia A", 1, 1, 1, 1, Decimal("10"), 1, 1),
        q4("00002", "ZQC", "Dependencia Ficticia C", 0, 0, 3, 2, Decimal("1500.50"), 1, 0),
        sin_dep()]


def test_gasto_ti_cuenta_proveedores_distintos_y_solo_suma_mxn():
    """4 contratos de 00001: 2 del mismo proveedor, uno en otra moneda (sin `importe_mxn`, D30 ii: no se suma, y
    su proveedor no cuenta para la regla de 5 proveedores del monto) y uno de persona física (sin RFC)."""
    base = {"clave": "00001", "siglas": "ZQA", "dependencia": "Dependencia Ficticia A"}
    contratos = [{**base, "rfc": RFC_UNO, "importe_mxn": Decimal("100.25")},
                 {**base, "rfc": RFC_UNO, "importe_mxn": Decimal("50")},
                 {**base, "rfc": RFC_DOS, "importe_mxn": None},
                 {**base, "rfc": None, "importe_mxn": Decimal("10")}]
    assert gasto_ti(contratos) == {"00001": GastoTI("ZQA", "Dependencia Ficticia A", 4, 2, 1, Decimal("160.25"))}


def test_consulta_4_pasa_la_ventana_con_desfase_utc_y_arma_filas():
    from zoneinfo import ZoneInfo

    d = DriverFalso()
    d.q4 = [{"clave": SIN_DEPENDENCIA_CLAVE, "siglas": "", "dependencia": SIN_DEPENDENCIA, "subdominios": 4,
             "certificados": 2, "contratos_ti": 0, "proveedores_ti": 0, "proveedores_ti_mxn": 0, "monto_ti_mxn": 0,
             "dominios_revisados": 0},
            {"clave": "00002", "siglas": "ZQC", "dependencia": "Dependencia Ficticia C", "subdominios": 0,
             "certificados": 0, "contratos_ti": 3, "proveedores_ti": 2, "proveedores_ti_mxn": 1,
             "monto_ti_mxn": 1500.5, "dominios_revisados": 0},
            {"clave": "00001", "siglas": "ZQA", "dependencia": "Dependencia Ficticia A", "subdominios": 1,
             "certificados": 1, "contratos_ti": 1, "proveedores_ti": 1, "proveedores_ti_mxn": 1, "monto_ti_mxn": 10.0,
             "dominios_revisados": 1}]
    desde = datetime(2026, 11, 21, tzinfo=ZoneInfo("UTC"))
    filas = consulta_4(d, desde, datetime(2026, 12, 13, tzinfo=ZoneInfo("America/Mexico_City")))
    assert filas == [q4("00001", "ZQA", "Dependencia Ficticia A", 1, 1, 1, 1, Decimal("10.00"), 1, 1),
                     q4("00002", "ZQC", "Dependencia Ficticia C", 0, 0, 3, 2, Decimal("1500.50"), 1, 0),
                     sin_dep(4, 2)]
    [(nombre, parametros)] = d.llamadas
    assert nombre == "consulta_4"
    assert parametros["desde"].tzinfo is timezone.utc and parametros["desde"] == desde
    assert parametros["hasta"] == datetime(2026, 12, 13, 6, tzinfo=timezone.utc)
    assert parametros["hasta"].tzinfo is timezone.utc
    assert (parametros["sin_clave"], parametros["sin_nombre"]) == (SIN_DEPENDENCIA_CLAVE, SIN_DEPENDENCIA)


# --- consulta 5 -------------------------------------------------------------------------------------------------
# D28 (sin_reversa), D29 (definitivo en el DOF; presunto contra su presunción) y D40 (solo la fila nacional, dos
# conjuntos que no se traslapan: «ti» del grafo y «fuera_ti» de contratos_69b_fuera_ti.csv), decididas el 13-dic.

def definitivo(rfc, presuncion=date(2018, 6, 15), dof=date(2019, 2, 15), pagina=None):
    return Fila69B(rfc, "Definitivo", presuncion, dof, None, None, pagina)


def k5(rfc, fecha, importe="100", clave="00001"):
    return {"rfc": rfc, "fecha": fecha, "importe_mxn": None if importe is None else Decimal(importe), "clave": clave}


def q5(situacion, momento, contratos=0, proveedores=0, monto=CERO, proveedores_mxn=0, gasto=None, conjunto="ti"):
    return FilaQ5(clave="00", dependencia=NACIONAL, situacion=situacion, momento=momento, contratos=contratos,
                  proveedores=proveedores, monto_mxn=monto, gasto_ti_mxn=gasto, proveedores_mxn=proveedores_mxn,
                  conjunto=conjunto)


def por_celda(filas):
    return {(f.situacion, f.momento): f for f in filas}


def test_momento_antes_despues_y_sin_fecha():
    assert clasificar_momento(date(2024, 5, 1), date(2024, 5, 1)) == "despues"
    assert clasificar_momento(date(2024, 4, 30), date(2024, 5, 1)) == "antes"
    assert clasificar_momento(date(2024, 4, 30), None) == "sin_fecha"


def test_solo_rfc_exacto_no_nombre():
    """Solo cuenta el contrato cuyo RFC es exactamente el de la lista: ni el mismo RFC en minúsculas o con espacio,
    ni un contrato sin RFC con el nombre de un proveedor (la 69-B limpia no lleva nombres)."""
    contratos = [k5(RFC_UNO, date(2024, 1, 1), "100"), k5(RFC_UNO.lower(), date(2024, 1, 1), "200"),
                 k5(f" {RFC_UNO}", date(2024, 1, 1), "300"),
                 {**k5(None, date(2024, 1, 1), "400"), "proveedor": PROVEEDOR_UNO}]
    filas = combinar_q5(contratos, {RFC_UNO: definitivo(RFC_UNO)}, {"00": Decimal("1000")})
    assert por_celda(filas)[("definitivo", "despues")] == q5("definitivo", "despues", 1, 1, Decimal("100"), 1,
                                                             Decimal("1000"))
    assert sum(f.contratos for f in filas) == 1


def test_sentencia_favorable_y_desvirtuado_no_cuentan():
    """RFC_UNO tiene fila Definitivo y fila Sentencia Favorable; RFC_DOS, Desvirtuado: con D28 (sin_reversa) ninguno
    cuenta, ni como definitivo ni como presunto."""
    lista = [definitivo(RFC_UNO),
             Fila69B(RFC_UNO, "Sentencia Favorable", date(2018, 6, 15), date(2019, 2, 15), None, date(2020, 6, 15),
                     date(2019, 2, 1)),
             Fila69B(RFC_DOS, "Desvirtuado", date(2017, 1, 1), None, date(2017, 1, 20), None, None)]
    filas = combinar_q5([k5(RFC_UNO, date(2024, 1, 1)), k5(RFC_DOS, date(2024, 1, 1))],
                        situacion_para_consulta(lista, REGLA_D28, FUENTE_D29), {"00": Decimal("200")})
    assert [(f.situacion, f.momento, f.contratos) for f in filas] == [
        ("definitivo", "despues", 0), ("definitivo", "antes", 0), ("definitivo", "sin_fecha", 0),
        ("presunto", "despues", 0), ("presunto", "antes", 0), ("presunto", "sin_fecha", 0)]


def test_presunto_va_aparte_de_definitivo():
    """El definitivo se compara contra su publicación en el DOF (D29): un contrato del 10-ene-2019 es «antes»
    aunque sea posterior a la presunción (2018). El presunto se compara contra su presunción (1-mar-2024): el
    contrato del mismo día es «después» y el de febrero «antes». Cada situación lleva sus 3 momentos."""
    situaciones = {RFC_UNO: definitivo(RFC_UNO),
                   RFC_DOS: Fila69B(RFC_DOS, "Presunto", date(2024, 3, 1), None, None, None, None)}
    contratos = [k5(RFC_UNO, date(2019, 1, 10), "100"), k5(RFC_DOS, date(2024, 2, 1), "40"),
                 k5(RFC_DOS, date(2024, 3, 1), "60")]
    gasto = Decimal("1000")
    assert combinar_q5(contratos, situaciones, {"00": gasto}) == [
        q5("definitivo", "despues", gasto=gasto),
        q5("definitivo", "antes", 1, 1, Decimal("100"), 1, gasto),
        q5("definitivo", "sin_fecha", gasto=gasto),
        q5("presunto", "despues", 1, 1, Decimal("60"), 1, gasto),
        q5("presunto", "antes", 1, 1, Decimal("40"), 1, gasto),
        q5("presunto", "sin_fecha", gasto=gasto)]


def test_fila_nacional_suma_las_dependencias():
    """D40: solo la fila nacional ("00", «Nacional»). Junta los contratos de todas las dependencias: 3 contratos de
    dos dependencias, 2 proveedores distintos (RFC_UNO compra en las dos y cuenta una vez), 1 con importe en MXN
    (el de RFC_DOS es en otra moneda: no se suma, D30 ii) y 150 de monto."""
    situaciones = {RFC_UNO: definitivo(RFC_UNO), RFC_DOS: definitivo(RFC_DOS)}
    contratos = [k5(RFC_UNO, date(2024, 1, 1), "100", "00001"), k5(RFC_UNO, date(2024, 2, 1), "50", "00002"),
                 k5(RFC_DOS, date(2024, 3, 1), None, "00002")]
    filas = combinar_q5(contratos, situaciones, {"00": Decimal("5000")})
    assert por_celda(filas)[("definitivo", "despues")] == q5("definitivo", "despues", 3, 2, Decimal("150"), 1,
                                                             Decimal("5000"))
    assert {(f.clave, f.dependencia) for f in filas} == {("00", NACIONAL)}


def test_despues_con_cero_se_publica_como_cero():
    """Sin contratos con proveedores en la lista, la rejilla sale entera en 0 (el resultado nulo se publica)."""
    assert combinar_q5([], {}, {"00": Decimal("10")}) == [
        q5(s, m, gasto=Decimal("10")) for s in ("definitivo", "presunto") for m in ("despues", "antes", "sin_fecha")]
    filas = combinar_q5([k5(RFC_UNO, date(2018, 1, 1))], {RFC_UNO: definitivo(RFC_UNO)}, {"00": Decimal("10")})
    assert por_celda(filas)[("definitivo", "despues")].contratos == 0
    assert por_celda(filas)[("definitivo", "antes")].contratos == 1


def test_definitivo_sin_fecha_de_listado_va_a_sin_fecha():
    """Sin fecha en el DOF ni en la página del SAT no hay contra qué comparar: «sin_fecha». Con solo la página del
    SAT, se usa esa (D29: el DOF y, si falta, la página)."""
    situaciones = {RFC_UNO: definitivo(RFC_UNO, dof=None),
                   RFC_DOS: definitivo(RFC_DOS, dof=None, pagina=date(2019, 2, 1))}
    filas = por_celda(combinar_q5([k5(RFC_UNO, date(2024, 1, 1)), k5(RFC_DOS, date(2019, 1, 1))], situaciones,
                                  {"00": Decimal("10")}))
    assert filas[("definitivo", "sin_fecha")].contratos == 1 and filas[("definitivo", "antes")].contratos == 1


def test_fuera_de_ti_va_aparte_sin_gasto_ti():
    """El conjunto «fuera_ti» sale de contratos_69b_fuera_ti.csv con la misma regla y sin gasto de TI (su
    proporción no existe). D28 se aplica a la lista entera."""
    fuera = [Contrato("F-1", 2024, "00001", "ZQA", "Dependencia Ficticia A", "UC", ("21101",), "AD", "",
                      date(2024, 1, 10), "firma", Decimal("30000.50"), "MXN", RFC_UNO, None),
             Contrato("F-2", 2024, "00001", "ZQA", "Dependencia Ficticia A", "UC", ("21101",), "AD", "",
                      date(2024, 1, 10), "firma", Decimal("7"), "MXN", RFC_DOS, None)]
    lista = [definitivo(RFC_UNO), Fila69B(RFC_DOS, "Desvirtuado", date(2017, 1, 1), None, date(2017, 1, 20), None,
                                          None)]
    filas = filas_q5_fuera_ti(fuera, lista)
    assert {(f.conjunto, f.gasto_ti_mxn) for f in filas} == {("fuera_ti", None)} and len(filas) == 6
    assert por_celda(filas)[("definitivo", "despues")] == q5("definitivo", "despues", 1, 1, Decimal("30000.50"), 1,
                                                             None, "fuera_ti")
    assert sum(f.contratos for f in filas) == 1


def test_consulta_5_lee_el_bloque_y_completa_la_rejilla():
    """El bloque `consulta_5` agrega en Cypher; Python completa la rejilla con ceros. Sin contratos que crucen, el
    bloque da un solo renglón sin situación (OPTIONAL MATCH) que solo trae el gasto de TI."""
    d = DriverFalso()
    d.q5 = [{"situacion": "definitivo", "momento": "antes", "contratos": 2, "proveedores": 1, "proveedores_mxn": 1,
             "monto_mxn": 150.5, "gasto_ti": 1000.25}]
    gasto = Decimal("1000.25")
    filas = consulta_5(d)
    assert filas == [q5("definitivo", "despues", gasto=gasto),
                     q5("definitivo", "antes", 2, 1, Decimal("150.50"), 1, gasto),
                     *[q5(s, m, gasto=gasto) for s, m in (("definitivo", "sin_fecha"), ("presunto", "despues"),
                                                          ("presunto", "antes"), ("presunto", "sin_fecha"))]]
    assert [n for n, _ in d.llamadas] == ["consulta_5"]
    d.q5 = [{"situacion": None, "momento": None, "contratos": 0, "proveedores": 0, "proveedores_mxn": 0,
             "monto_mxn": 0, "gasto_ti": 1000.25}]
    assert consulta_5(d) == [q5(s, m, gasto=gasto) for s in ("definitivo", "presunto")
                             for m in ("despues", "antes", "sin_fecha")]


def test_bloque_consulta_5_usa_la_situacion_y_la_fecha_de_la_carga():
    """El bloque lee `situacion_69b` y `fecha_lista` de :Proveedor (calculadas al cargar con REGLA_D28 y FUENTE_D29)
    y solo cuenta Definitivo y Presunto."""
    bloque = cargar_bloques(CYPHER)["consulta_5"]
    assert "p.situacion_69b IN [\"Definitivo\", \"Presunto\"]" in bloque and "p.fecha_lista" in bloque
    assert "c.fecha >= p.fecha_lista" in bloque


# --- resultados y preguntas --------------------------------------------------------------------------------------

def test_resultados_ida_y_vuelta_a_json(tmp_path):
    r = Resultados(
        regimenes=[regimen("r1", datetime(2026, 12, 10, tzinfo=UTC), datetime(2026, 12, 12, 15, tzinfo=UTC))],
        ventana_gob_mx={"desde": "2026-11-21T00:00:00Z", "hasta": "2026-12-12T15:00:00Z"},
        cobertura={"r1": {"buckets": 3, "esperados": 196608, "faltantes": 0, "parse_errors": 0}},
        limpieza={"filas": 10, "por_nivel": {"senal": 7, "mencion": 3}},
        menciones={"filas": 3, "dominios": 2},
        marcas_por_dia={"r1": {"2026-12-10": {"completa": True, "marcas": {"bbva": 5}}}},
        consulta_1=[camp(3, 1, ("bbva", "hsbc")), Campana(1, 0, 0, frozenset(), None, None)],
        consulta_1_revisada=True,
        consulta_2={"r1": {"2026-12-10": {"completa": False, "marcas": {"bbva": 5}}}},
        consulta_3=[FilaCA("r1", "CA Uno", 7, 1_000_000, 7.0)],
        consulta_4=[q4("00001", "ZQA", "Dependencia Ficticia A", 1, 1, 1, 1, Decimal("1500.50"), 1, 1), sin_dep(4, 2)],
        consulta_5=Consulta5([q5("definitivo", "despues", gasto=Decimal("1000.25")),
                              q5("presunto", "antes", 2, 1, Decimal("30000.50"), 1, None, "fuera_ti")],
                             3, "sin_reversa", "dof_definitivo"),
        estados=MapaEstados([FilaEstado("01", "Aguascalientes", 5, 0)], 3, 2, {"predial": 1}, {"01": 4}),
        configuracion={"motor": "gds", "max_por_llave": None})
    ruta = tmp_path / "privado" / "consultas.json"
    guardar(r, ruta, privado=tmp_path / "privado")
    assert leer(ruta) == r


def test_guardar_fuera_de_privado_falla(tmp_path):
    with pytest.raises(ValueError, match="privado"):
        guardar(Resultados(), tmp_path / "consultas.json", privado=tmp_path / "privado")
    assert not (tmp_path / "consultas.json").exists()


def test_preguntas_propuestas_pasan_el_vocabulario():
    preguntas = yaml.safe_load(PREGUNTAS.read_text())
    assert sorted(preguntas) == ["1", "2", "3", "4", "5"]
    vacio = Prohibidos(frozenset(), frozenset(), frozenset())
    for n, texto in preguntas.items():
        assert acusaciones(texto) == [], n
        assert fugas_en(texto, vacio, dominios_por_patron=True) == [], n
    assert "candidatos a campaña" in preguntas["1"]
    # D34, decidida por André el 13-dic: el encabezado ya no dice «propuesta».
    assert "decididas por André el 13-dic" in PREGUNTAS.read_text() and "propuesta" not in PREGUNTAS.read_text()
    # D38, decidida por André el 13-dic: la pregunta 2 va día a día.
    assert preguntas["2"] == ("¿Cómo cambia, día a día y dentro de cada régimen del detector, el número de dominios "
                              "con señal por marca?")


# --- CLI --------------------------------------------------------------------------------------------------------

FilaSenal = namedtuple("FilaSenal", "marca detectado_en dominio tbs_sha256 spki_sha256 score evidencia "
                                    "detector_version sans issuer_cn validation_type not_before not_after log_id idx "
                                    "estado nivel_atribucion nivel")
FilaConteo = namedtuple("FilaConteo", "log_id bucket esperados faltantes parse_errors ts_min por_emisor_tipo")


class SesionCliFalsa:
    """`senales`, `gob_mx` y `conteos_bucket` en memoria, con fechas sin zona como las da el driver."""

    def __init__(self, senales, conteos):
        self.senales, self.conteos, self.consultas = senales, conteos, []

    def execute(self, consulta, parametros=()):
        texto = getattr(consulta, "query_string", consulta)
        self.consultas.append((texto, parametros))
        assert "ALLOW FILTERING" not in texto.upper()
        if "ct.senales" in texto:
            marca, desde, hasta = parametros
            return [f for f in self.senales if f.marca == marca
                    and desde.replace(tzinfo=None) <= f.detectado_en < hasta.replace(tzinfo=None)]
        if "ct.gob_mx" in texto:
            return []
        if "ct.conteos_bucket" in texto:
            return [f for f in self.conteos if f.log_id == parametros[0]]
        raise AssertionError(texto)


class DriverCliFalso(DriverFalso):
    """`:Carga` = la configuración de la corrida (`base`, la pone `_cli`) con los cambios de `carga` encima."""

    def __init__(self, acceso="read-only", carga=None, **kw):
        super().__init__(**kw)
        self.acceso = acceso
        self.base: dict = {}
        self.carga = carga or {}

    def execute_query(self, cypher, parametros=None, database_=None, **kw):
        if cypher.startswith("SHOW DATABASE"):
            return SimpleNamespace(records=[{"access": self.acceso}])
        if cypher == self.bloques["carga"]:
            return SimpleNamespace(records=[{"carga": {"id": "actual", **self.base, **self.carga}}])
        return super().execute_query(cypher, parametros, database_, **kw)


HASTA_CLI = datetime(2026, 12, 12, 15, tzinfo=UTC)
DESDE_R1 = datetime(2026, 12, 10, tzinfo=UTC)


def _limpios_cli(tmp_path):
    """Los tres CSV limpios: 2 contratos de TI (uno de persona física, sin RFC), RFC_UNO definitivo en la 69-B y un
    contrato fuera de TI de RFC_UNO, después de su listado."""
    import procesamiento.limpieza as limpieza
    from procesamiento.limpieza import Lectura69B, escribir_limpios

    def contrato(id_, rfc, titulo, importe):
        return Contrato(id_, 2024, "00001", "ZQA", "Dependencia Ficticia A", "UC", ("33301",), "AD", titulo,
                        date(2024, 1, 10), "firma", Decimal(importe), "MXN", rfc, PROVEEDOR_UNO if rfc else None)

    destino = tmp_path / "privado" / "limpios"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(limpieza, "PRIVADO", tmp_path / "privado")
        escribir_limpios(destino, [contrato("T-1", RFC_UNO, "Licencias", "100"), contrato("T-2", None, "Soporte", "5")],
                         Lectura69B([definitivo(RFC_UNO)], date(2026, 10, 31), Counter()),
                         [Contrato("F-1", 2024, "00001", "ZQA", "Dependencia Ficticia A", "UC", ("21101",), "AD", "",
                                   date(2024, 1, 10), "firma", Decimal("30000.50"), "MXN", RFC_UNO, None)])
    return destino


def _cli(tmp_path, capsys, driver=None, faltantes=0, extra=(), args=(), hasta="2026-12-12T15:00Z"):
    from analisis.consultas import main
    from deteccion.catalogo import cargar_catalogo
    from pathlib import Path

    prueba = Path(__file__).resolve().parents[1] / "fixtures" / "catalogo_prueba"
    nb = datetime(2026, 12, 10, 6)
    senales = [FilaSenal("bbva", nb, D1, b"\x01" * 32, b"\x02" * 32, 6, {}, "0.2.0+abcd1234", [D1], "CN Uno", "DV",
                         nb, nb + timedelta(days=90), "log-a", 1, "09", 1, "senal"),
               FilaSenal("hsbc", nb, D2, b"\x03" * 32, b"\x04" * 32, 6, {}, "0.2.0+abcd1234", [D2], "CN Uno", "DV",
                         nb, nb + timedelta(days=90), "log-a", 2, None, 3, "mencion"), *extra]
    conteos = [FilaConteo("log-a", 1, 65536, faltantes, 0, datetime(2026, 12, 10, 1),
                          {"CA Uno|precert": 200_000})]
    emisores = tmp_path / "emisores.csv"
    emisores.write_text("issuer_cn,organizacion,nombre_publico\nCN Uno,CA Uno,CA Uno\n")
    regimenes = tmp_path / "regimenes.yaml"
    regimenes.write_text("regimenes:\n  - {id: r1, desde: '2026-12-10T00:00:00Z', hasta: null, "
                         "detector_version: 0.2.0+abcd1234, logs: [log-a]}\n")
    privado = tmp_path / "privado"
    driver = driver or DriverCliFalso(por_ca={DESDE_R1: {"CA Uno": 3}})
    cat = cargar_catalogo(prueba)
    limpios = _limpios_cli(tmp_path)
    driver.base = {**configuracion_carga(emisores, DEPENDENCIAS, EXCLUSIONES, cat.reglas.umbral, limpios),
                   "desde": DESDE_R1, "hasta": HASTA_CLI}
    codigo = main(["--regimenes", str(regimenes), "--desde-gobmx", "2026-11-21", "--hasta", hasta,
                   "--privado", str(privado / "consultas.json"), "--motor", "python", "--emisores", str(emisores),
                   "--revision", str(tmp_path / "no_existe.yaml"), "--limpios", str(limpios), *args],
                  driver=driver, sesion=SesionCliFalsa(senales, conteos), cat=cat, raiz_privada=privado)
    return codigo, privado / "consultas.json", capsys.readouterr()


def test_cli_un_bucket_que_empezo_antes_de_la_ventana_no_da_falsos_faltantes(tmp_path, capsys):
    codigo, _, salida = _cli(tmp_path, capsys, faltantes=35_239)
    assert codigo == 2 and "ALTO" in salida.err
    inicios = tmp_path / "inicios.yaml"
    inicios.write_text("inicios:\n  - {log: log-a, bucket: 1, inicio: '2026-12-09T00:00:00Z'}\n")
    codigo, ruta, salida = _cli(tmp_path, capsys, faltantes=35_239, args=("--inicios", str(inicios)))
    assert codigo == 0 and "ALTO" not in salida.err
    assert leer(ruta).cobertura["r1"]["buckets"] == 0 and leer(ruta).cobertura["r1"]["faltantes"] == 0


def test_cli_escribe_resultados_y_solo_imprime_conteos(tmp_path, capsys):
    codigo, ruta, salida = _cli(tmp_path, capsys)
    assert codigo == 0
    r = leer(ruta)
    assert [x.id for x in r.regimenes] == ["r1"] and r.regimenes[0].hasta == datetime(2026, 12, 12, 15, tzinfo=UTC)
    assert r.ventana_gob_mx == {"desde": "2026-11-21T00:00:00Z", "hasta": "2026-12-12T15:00:00Z"}
    assert r.cobertura["r1"]["buckets"] == 1 and r.cobertura["r1"]["faltantes"] == 0
    assert r.limpieza["filas"] == 2 and r.menciones == {"filas": 1, "dominios": 1}
    assert r.marcas_por_dia["r1"]["2026-12-10"]["marcas"]["bbva"] == 1
    assert r.consulta_2["r1"]["2026-12-10"]["marcas"]["bbva"] == 1
    assert r.consulta_3 == [FilaCA("r1", "CA Uno", 3, 200_000, 15.0)]
    assert r.estados.filas[8].nivel1 == 1 and r.consulta_1 and r.consulta_1_revisada is True
    assert r.configuracion["motor"] == "python" and "max_por_llave" in r.configuracion
    texto = salida.out + salida.err
    assert not any(d in texto for d in (D1, D2, D3, D4, "zq9otro.com"))
    assert str(ruta) in salida.out


def test_cli_cuenta_lo_que_llega_por_llave_compartida_como_mencion(tmp_path, capsys):
    """11 dominios con la misma llave, todos con estado: el tope la corta. Los 6 que solo llegan al umbral por
    `llave_repetida` salen del mapa, de `marcas_por_dia` y de la consulta 2; los 5 que llegan sin ella se quedan."""
    nb = datetime(2026, 12, 10, 6)
    llave = b"\x0c" * 32
    extra = [FilaSenal("banorte", nb, f"zq{i}norte.com", bytes([0x20 + i]) * 32, llave, 5 if i < 6 else 6,
                       {"marca_token": 3 if i < 6 else 4, "llave_repetida": 2}, "0.2.0+abcd1234", [f"zq{i}norte.com"],
                       "CN Uno", "DV", nb, nb + timedelta(days=90), "log-a", 10 + i, "09", 1, "senal")
             for i in range(11)]
    codigo, ruta, _ = _cli(tmp_path, capsys, extra=extra)
    assert codigo == 0
    r = leer(ruta)
    assert r.marcas_por_dia["r1"]["2026-12-10"]["marcas"]["banorte"] == 5
    assert r.consulta_2["r1"]["2026-12-10"]["marcas"]["banorte"] == 5
    assert r.estados.filas[8].nivel1 == 1 + 5  # D1 más los 5 que se quedan
    assert r.menciones == {"filas": 1 + 6, "dominios": 1 + 6}
    assert r.limpieza["rebajadas_por_llave_compartida"] == 6 and r.limpieza["llaves_compartidas"] == 1
    assert r.limpieza["por_nivel"] == {"senal": 1 + 5, "mencion": 1 + 6}
    assert r.configuracion["regla_recuento"] == REGLA_RECUENTO and r.configuracion["max_por_llave"] == 10


def test_cli_guarda_la_consulta_4_con_la_ventana_de_gobmx(tmp_path, capsys):
    """La consulta 4 usa la ventana de gob_mx (--desde-gobmx → --hasta), no la de los regímenes."""
    d = DriverCliFalso(por_ca={DESDE_R1: {"CA Uno": 3}})
    d.q4 = [{"clave": SIN_DEPENDENCIA_CLAVE, "siglas": "", "dependencia": SIN_DEPENDENCIA, "subdominios": 4,
             "certificados": 2, "contratos_ti": 0, "proveedores_ti": 0, "proveedores_ti_mxn": 0, "monto_ti_mxn": 0,
             "dominios_revisados": 0}]
    codigo, ruta, _ = _cli(tmp_path, capsys, driver=d)
    assert codigo == 0
    assert leer(ruta).consulta_4 == [sin_dep(4, 2)]
    [parametros] = [p for n, p in d.llamadas if n == "consulta_4"]
    assert (parametros["desde"], parametros["hasta"]) == (datetime(2026, 11, 21, tzinfo=UTC), HASTA_CLI)


def test_cli_guarda_la_consulta_5_en_dos_conjuntos(tmp_path, capsys):
    """La consulta 5 guarda dos conjuntos que no se traslapan (D40): «ti», del grafo (aquí, 1 contrato antes del
    listado), y «fuera_ti», de contratos_69b_fuera_ti.csv (1 contrato después). Y el número nacional de contratos
    de TI sin RFC ni nombre (persona física o RFC no válido), el mismo que cuenta la limpieza (1 aquí), con las
    reglas de D28 y D29 con que se calculó. Por pantalla, solo conteos por la celda."""
    d = DriverCliFalso(por_ca={DESDE_R1: {"CA Uno": 3}})
    d.q5 = [{"situacion": "definitivo", "momento": "antes", "contratos": 1, "proveedores": 1, "proveedores_mxn": 1,
             "monto_mxn": 100.0, "gasto_ti": 105.0}]
    codigo, ruta, salida = _cli(tmp_path, capsys, driver=d)
    assert codigo == 0
    c5 = leer(ruta).consulta_5
    assert (c5.contratos_ti_sin_rfc, c5.regla_d28, c5.fuente_d29) == (1, REGLA_D28, FUENTE_D29)
    ti = por_celda(f for f in c5.filas if f.conjunto == "ti")
    fuera = por_celda(f for f in c5.filas if f.conjunto == "fuera_ti")
    assert len(c5.filas) == 12 and len(ti) == len(fuera) == 6
    assert ti[("definitivo", "antes")] == q5("definitivo", "antes", 1, 1, Decimal("100.00"), 1, Decimal("105.00"))
    assert fuera[("definitivo", "despues")] == q5("definitivo", "despues", 1, 1, Decimal("30000.50"), 1, None,
                                                  "fuera_ti")
    assert not fugas_en(salida.out + salida.err, Prohibidos(frozenset(), frozenset({RFC_UNO}),
                                                              frozenset({PROVEEDOR_UNO})))


def test_cli_alto_sin_los_limpios(tmp_path, capsys):
    """Sin contratos_69b_fuera_ti.csv (limpios de antes de la Tarea 9) no hay consulta 5: se detiene sin escribir."""
    import os

    limpios = _limpios_cli(tmp_path / "otro")
    os.remove(limpios / "contratos_69b_fuera_ti.csv")
    codigo, ruta, salida = _cli(tmp_path, capsys, args=["--limpios", str(limpios)])
    assert codigo == 1 and not ruta.exists() and "procesamiento.limpieza" in salida.err


def test_cli_alto_si_el_grafo_no_trae_el_recuento(tmp_path, capsys):
    """Un grafo cargado sin `:Llave.compartida` (u otro tope) uniría por la llave compartida: no se consulta."""
    for carga in ({"max_dominios_por_llave": None, "regla_recuento": None}, {"max_dominios_por_llave": 5}):
        codigo, ruta, salida = _cli(tmp_path, capsys, driver=DriverCliFalso(carga=carga))
        assert codigo == 1 and not ruta.exists() and "recarga" in salida.err


@pytest.mark.parametrize("carga", [{"hasta": datetime(2026, 12, 12, 14, tzinfo=UTC)}, {"sha256_exclusiones_wcc": "0"},
                                   {"sha256_emisores": "0"}, {"sha256_dependencias": "0"}, {"sha256_limpios": "0"},
                                   {"max_dominios_por_cert": 5}], ids=lambda c: next(iter(c)))
def test_cli_alto_si_la_carga_no_coincide_con_la_configuracion(tmp_path, capsys, carga):
    """Cualquier diferencia entre `:Carga` y la configuración de la corrida detiene el CLI sin escribir: con otro
    --hasta o con otros archivos de decisión, las consultas 1 y 3 no hablarían del mismo grafo que lo demás."""
    codigo, ruta, salida = _cli(tmp_path, capsys, driver=DriverCliFalso(carga=carga))
    assert codigo == 1 and not ruta.exists()
    assert "recarga" in salida.err and next(iter(carga)) in salida.err


@pytest.mark.parametrize("desde", [None, datetime(2026, 12, 9, tzinfo=UTC)], ids=["sin_desde", "otro_desde"])
def test_cli_alto_si_la_carga_no_empieza_en_el_primer_regimen(tmp_path, capsys, desde):
    """El grafo debe leer `senales` desde el primer régimen, como el CLI: si no, la consulta 1 y las llaves
    compartidas cubren filas de antes del régimen."""
    codigo, ruta, salida = _cli(tmp_path, capsys, driver=DriverCliFalso(carga={"desde": desde}))
    assert codigo == 1 and not ruta.exists() and "desde" in salida.err and "--desde" in salida.err


def test_cli_rechaza_hasta_en_el_futuro(tmp_path, capsys):
    """Un --hasta futuro marcaría como completos días que todavía no terminan."""
    futuro = (datetime.now(UTC) + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%MZ")
    codigo, ruta, salida = _cli(tmp_path, capsys, hasta=futuro)
    assert codigo == 1 and not ruta.exists() and "futuro" in salida.err


def test_cli_total_impreso_descuenta_la_revision(tmp_path, capsys):
    """El total por pantalla usa la revisión cargada (D32), como el export: un componente de 201 dominios con señal
    marcado artefacto no cuenta."""
    nb = datetime(2026, 12, 10, 1, tzinfo=UTC)
    nombres = [f"zq{i}grupo.com" for i in range(201)]
    d = DriverCliFalso(por_ca={DESDE_R1: {"CA Uno": 3}})
    d.senal, d.certs, d.llaves = nombres, {"cg": nombres}, {}
    d.atributos = {n: (["bbva"], [{"cert": "cg", "not_before": nb, "plataforma": False}]) for n in nombres}
    revision = tmp_path / "r.yaml"
    revision.write_text("- {tamano_revisado: 201, veredicto: artefacto, nota: ''}\n")
    codigo, _, salida = _cli(tmp_path, capsys, driver=d, args=["--revision", str(revision)])
    assert codigo == 0 and "0 candidatos a campaña" in salida.out and "revisión D32 al día" in salida.out


def test_cli_cuenta_senal_con_san_de_gobmx_como_mencion(tmp_path, capsys):
    """Decidido por André el 13-dic: la señal cuyo certificado trae un SAN de gob.mx cuenta como mención en el mapa,
    en `marcas_por_dia` y en la consulta 2, y se cuenta aparte en `limpieza`."""
    nb = datetime(2026, 12, 10, 6)
    extra = [FilaSenal("bbva", nb, D3, b"\x05" * 32, b"\x06" * 32, 6, {}, "0.2.0+abcd1234", [D3, "www.zq9.gob.mx"],
                       "CN Uno", "DV", nb, nb + timedelta(days=90), "log-a", 3, "09", 1, "senal")]
    codigo, ruta, _ = _cli(tmp_path, capsys, extra=extra)
    assert codigo == 0
    r = leer(ruta)
    assert r.limpieza["rebajadas_por_gobmx"] == 1 and r.limpieza["rebajadas_por_llave_compartida"] == 0
    assert r.marcas_por_dia["r1"]["2026-12-10"]["marcas"]["bbva"] == 1  # solo D1
    assert r.consulta_2["r1"]["2026-12-10"]["marcas"]["bbva"] == 1
    assert r.estados.filas[8].nivel1 == 1 and r.menciones == {"filas": 2, "dominios": 2}


def test_cli_exige_neo4j_en_solo_lectura(tmp_path, capsys):
    codigo, ruta, salida = _cli(tmp_path, capsys, driver=DriverCliFalso(acceso="read-write"))
    assert codigo == 3 and not ruta.exists() and "solo lectura" in salida.err


def test_cli_con_faltantes_escribe_y_sale_con_2(tmp_path, capsys):
    codigo, ruta, salida = _cli(tmp_path, capsys, faltantes=3)
    assert codigo == 2 and ruta.exists() and "faltantes" in salida.err


def test_cli_rechaza_privado_fuera_de_datos_privado(tmp_path):
    from analisis.consultas import main

    with pytest.raises(SystemExit):
        main(["--desde-gobmx", "2026-11-21", "--hasta", "2026-12-12T15:00Z", "--privado",
              str(tmp_path / "consultas.json")], raiz_privada=tmp_path / "privado")


def test_registros_manda_las_fechas_con_desfase_utc():
    # Neo4j no da `>=` entre el mismo instante con zona nombrada ([UTC]) y con desfase (Z): un `desde` con zona
    # nombrada (el `to_native()` del driver, zoneinfo o pytz) perdía en la VM los 24 certificados con not_before a
    # la medianoche del corte. Toda fecha sale hacia Neo4j con desfase UTC, el mismo instante.
    from zoneinfo import ZoneInfo

    from analisis.consultas import senales_por_ca
    d = DriverFalso()
    desde = datetime(2026, 12, 10, tzinfo=ZoneInfo("UTC"))
    senales_por_ca(d, desde, datetime(2026, 12, 11, tzinfo=ZoneInfo("America/Mexico_City")))
    _, parametros = d.llamadas[-1]
    assert parametros["desde"].tzinfo is timezone.utc and parametros["desde"] == desde
    assert parametros["hasta"].tzinfo is timezone.utc and parametros["hasta"] == datetime(2026, 12, 11, 6, tzinfo=timezone.utc)


def test_consulta_2_cuenta_solo_las_filas_de_la_primera_lectura():
    """Auditoría I3 (c): la consulta 2 lee Cassandra después que marcas_por_dia; una fila que llegó entre las dos
    lecturas hacía que los dos bloques no contaran lo mismo. Con `solo` (marca, día, dominio) de la primera lectura,
    la consulta 2 cuenta las mismas filas."""
    r1 = regimen("r1", datetime(2026, 12, 10, tzinfo=UTC), datetime(2026, 12, 12, tzinfo=UTC))
    primera = [senal(D1, datetime(2026, 12, 10, 3, tzinfo=UTC)), senal(D2, datetime(2026, 12, 11, 3, tzinfo=UTC))]
    tarde = FilaQ2(D3, datetime(2026, 12, 11, 4), "senal")
    sesion = SesionFalsa({"bbva": [FilaQ2(D1, datetime(2026, 12, 10, 3), "senal"),
                                   FilaQ2(D2, datetime(2026, 12, 11, 3), "senal"), tarde]})
    solo = frozenset((s.marca, s.detectado_en.date().isoformat(), s.dominio) for s in primera)
    assert consulta_2(sesion, ["bbva"], [r1], solo=solo) == marcas_por_dia(primera, [r1], ["bbva"])
    assert consulta_2(sesion, ["bbva"], [r1])["r1"]["2026-12-11"]["marcas"] == {"bbva": 2}  # sin `solo`, la tarde
