"""Catálogo de marcas, estados y reglas del detector (Plan 2, Tarea 2)."""

import re
import shutil
from pathlib import Path

import pytest
import yaml

from deteccion.catalogo import CatalogoInvalido, cargar_catalogo, es_oficial, verificar_dns

PRUEBA = Path(__file__).resolve().parents[1] / "fixtures" / "catalogo_prueba"


@pytest.fixture(scope="module")
def real():
    return cargar_catalogo()


def _variante(tmp_path: Path, archivo: str, cambiar) -> Path:
    """Copia el catálogo de prueba a tmp_path y aplica `cambiar` al YAML indicado."""
    destino = tmp_path / "catalogo"
    shutil.copytree(PRUEBA, destino)
    datos = yaml.safe_load((destino / archivo).read_text())
    cambiar(datos)
    (destino / archivo).write_text(yaml.safe_dump(datos, allow_unicode=True))
    return destino


def _marca(datos: dict, id_: str) -> dict:
    return next(m for m in datos["marcas"] if m["id"] == id_)


def test_catalogo_real_carga_y_valida(real):
    assert len(real.marcas) >= 20 and len(real.estados) == 32
    assert {"gobmx", "gobierno-estatal"} <= {m.id for m in real.marcas}
    assert "vercel.app" in real.plataformas and "blogspot.*" in real.plataformas
    assert re.fullmatch(r"\d+\.\d+\.\d+\+[0-9a-f]{8}", real.version)


def test_portales_de_gobierno_son_oficiales(real):
    assert es_oficial("www.aifa.aero", real)
    assert es_oficial("x.fgr.org.mx", real)
    assert es_oficial("lo-que-sea.gob.mx", real)


def test_subdominio_de_oficial_es_oficial_y_el_parecido_no(real):
    assert es_oficial("www.bbva.mx", real)
    assert not es_oficial("bbva.mx.pagos.com", real)
    assert not es_oficial("gob.mx.pagos.com", real)


def test_becasbenitojuarez_es_oficial_y_no_inexistente(real):
    assert es_oficial("becasbenitojuarez.gob.mx", real)
    assert "becasbenitojuarez" not in {i.etiqueta for i in real.inexistentes}


def test_catalogo_de_prueba_lee_archivos_sin_comentarios():
    cat = cargar_catalogo(PRUEBA)
    assert cat.plataformas == frozenset({"plataforma-prueba.com"})
    assert cat.oficiales_gobierno == frozenset({"portal-prueba.org.mx", "buengobierno.gob.mx"})
    assert cat.reglas.pesos["oficial_inexistente"] == 4 and cat.reglas.umbral == 4


def test_token_en_dos_marcas_es_invalido(tmp_path):
    d = _variante(tmp_path, "marcas.yaml", lambda m: _marca(m, "hsbc")["nombres"].append("banorte"))
    with pytest.raises(CatalogoInvalido, match=r"marcas\.yaml.*'banorte'"):
        cargar_catalogo(d)


def test_corto_sin_contexto_es_invalido(tmp_path):
    d = _variante(tmp_path, "marcas.yaml", lambda m: _marca(m, "hsbc")["cortos"].append("hb"))
    with pytest.raises(CatalogoInvalido, match=r"marcas\.yaml.*hsbc"):
        cargar_catalogo(d)


def test_corto_con_separador_es_invalido(tmp_path):
    def cambiar(m):
        _marca(m, "hsbc")["cortos"].append("h-b")
        _marca(m, "hsbc")["contexto"].append("banco")
    with pytest.raises(CatalogoInvalido, match=r"marcas\.yaml.*'h-b'"):
        cargar_catalogo(_variante(tmp_path, "marcas.yaml", cambiar))


@pytest.mark.parametrize("palabra", ["ban-orta", "Banorta", "banorte"])
def test_no_confundir_invalido(tmp_path, palabra):  # una palabra sin separadores que no sea de identidad
    d = _variante(tmp_path, "marcas.yaml", lambda m: _marca(m, "banorte")["no_confundir"].append(palabra))
    with pytest.raises(CatalogoInvalido, match=rf"marcas\.yaml.*'{palabra}'"):
        cargar_catalogo(d)


def test_no_confundir_se_lee(real):
    assert next(m for m in real.marcas if m.id == "coppel").no_confundir == ("copper",)
    marcas = {m.id: m.no_confundir for m in cargar_catalogo(PRUEBA).marcas}
    assert (marcas["banorte"], marcas["hsbc"]) == (("banorta",), ())

def test_nombre_de_menos_de_4_letras_es_invalido(tmp_path):
    d = _variante(tmp_path, "marcas.yaml", lambda m: _marca(m, "hsbc")["nombres"].append("hsb"))
    with pytest.raises(CatalogoInvalido, match=r"marcas\.yaml.*'hsb'"):
        cargar_catalogo(d)


def test_oficial_sin_normalizar_es_invalido(tmp_path):
    d = _variante(tmp_path, "marcas.yaml", lambda m: _marca(m, "bbva")["oficiales"].append("BBVA.com.mx"))
    with pytest.raises(CatalogoInvalido, match=r"marcas\.yaml.*'BBVA\.com\.mx'"):
        cargar_catalogo(d)


def test_oficial_de_gobierno_sin_normalizar_es_invalido(tmp_path):
    destino = tmp_path / "catalogo"
    shutil.copytree(PRUEBA, destino)
    (destino / "oficiales_gobierno.txt").write_text("https://aifa.aero/\n")
    with pytest.raises(CatalogoInvalido, match=r"oficiales_gobierno\.txt.*aifa"):
        cargar_catalogo(destino)


def test_peso_de_regla_desconocida_es_invalido(tmp_path):
    d = _variante(tmp_path, "reglas.yaml", lambda r: r["pesos"].update(marca_bonita=5))
    with pytest.raises(CatalogoInvalido, match=r"reglas\.yaml.*marca_bonita"):
        cargar_catalogo(d)


def test_peso_faltante_es_invalido(tmp_path):
    d = _variante(tmp_path, "reglas.yaml", lambda r: r["pesos"].pop("homoglifo"))
    with pytest.raises(CatalogoInvalido, match=r"reglas\.yaml.*homoglifo"):
        cargar_catalogo(d)


def test_inexistente_de_marca_desconocida_es_invalido(tmp_path):
    d = _variante(tmp_path, "marcas.yaml", lambda m: m["inexistentes"][0].update(marca="nadie"))
    with pytest.raises(CatalogoInvalido, match=r"marcas\.yaml.*pensionbienestar"):
        cargar_catalogo(d)


def test_version_cambia_si_cambia_un_peso(tmp_path):
    antes = cargar_catalogo(PRUEBA).version
    despues = cargar_catalogo(_variante(tmp_path, "reglas.yaml", lambda r: r["pesos"].update(engano=2))).version
    assert antes != despues and antes.startswith("0.1.0+") and despues.startswith("0.1.0+")


def test_verificar_dns_reporta_lo_esperado_y_las_diferencias():
    cat = cargar_catalogo(PRUEBA)
    resuelven = {o for e in cat.estados for o in e.oficiales} | {
        "bbva.mx", "banorte.com", "scotiabank.com.mx", "sat.gob.mx", "gob.mx", "portal-prueba.org.mx",
        "buengobierno.gob.mx"}
    # falta hsbc.com.mx a propósito
    filas = verificar_dns(cat, resuelve=lambda nombre: nombre in resuelven)
    por_nombre = {f.nombre: f for f in filas}
    assert por_nombre["pensionbienestar.gob.mx"].esperado is False and por_nombre["pensionbienestar.gob.mx"].ok
    assert not por_nombre["hsbc.com.mx"].ok
    assert [f.nombre for f in filas if not f.ok] == ["hsbc.com.mx"]


def test_extraer_oficiales_toma_dominios_registrables_fuera_de_gobmx():
    from deteccion.extraer_oficiales import dominios_fuera_de_gobmx
    js = ('{name:"A",url:"https://www.aifa.aero/"},{name:"B",url:"https://www.sat.gob.mx/x"},'
          '{name:"C",url:"http://portal.fgr.org.mx/a"},{name:"D",url:"https://aifa.aero/otra"}')
    assert dominios_fuera_de_gobmx(js) == ["aifa.aero", "fgr.org.mx"]


# --- calibración 0.2.0 (7-dic) ------------------------------------------------------------------------------

def test_umbral_de_mencion_no_puede_pasar_el_umbral(tmp_path):
    d = _variante(tmp_path, "reglas.yaml", lambda r: r.update(umbral_mencion=5))
    with pytest.raises(CatalogoInvalido, match=r"reglas\.yaml.*umbral_mencion"):
        cargar_catalogo(d)


@pytest.mark.parametrize("distancia", [None, {}, {0: 5}, {1: 0}, {1: 10, 2: 5}, {"uno": 5}])
def test_distancia_desde_invalida(tmp_path, distancia):
    d = _variante(tmp_path, "reglas.yaml", lambda r: r.update(distancia_desde=distancia))
    with pytest.raises(CatalogoInvalido, match=r"reglas\.yaml.*distancia_desde"):
        cargar_catalogo(d)


def test_catalogo_de_prueba_lee_la_distancia_por_largo():
    cat = cargar_catalogo(PRUEBA)
    assert cat.reglas.distancia_desde == {1: 5, 2: 10} and cat.reglas.umbral_mencion == 4
