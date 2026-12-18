import csv
import re
from collections import namedtuple
from datetime import datetime

import pytest

from analisis import fugas
from analisis.contrato import Prohibidos
from pruebas.ficticios import DOMINIO_UNO, PROVEEDOR_UNO, RFC_UNO

PROHIBIDOS = Prohibidos(dominios=frozenset({DOMINIO_UNO}), rfc=frozenset({RFC_UNO}),
                        nombres=frozenset({PROVEEDOR_UNO}))
VACIOS = Prohibidos(frozenset(), frozenset(), frozenset())
# Inventado (letras QQQ, fecha 2000-01-01, como pide el patrón del tablero desde M4). Se arma por partes para que
# este archivo no lo traiga.
RFC_SIN_EXCEPCION = "QQQ" + "000101" + "QQ0"
Fila = namedtuple("Fila", "marca detectado_en dominio nivel")


class SesionFalsa:
    def execute(self, consulta, parametros):
        assert consulta.startswith("SELECT") and "ct.senales" in consulta
        return [Fila("bbva", datetime(2026, 12, 9), DOMINIO_UNO, "senal")] if parametros[0] == "bbva" else []


def _arbol(tmp_path, archivos: dict[str, str]):
    for ruta, texto in archivos.items():
        (tmp_path / ruta).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / ruta).write_text(texto)
    return tmp_path


def _limpios(tmp_path):
    limpios = tmp_path / "limpios"
    limpios.mkdir()
    with (limpios / "contratos_ti.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "rfc", "proveedor"])
        w.writerow(["c1", RFC_UNO, PROVEEDOR_UNO])
    return limpios


def test_reporte_con_dominio_rfc_o_nombre_falla(tmp_path, capsys):
    assert fugas.revisar_texto(f"señal en {DOMINIO_UNO}", PROHIBIDOS) == ["dominio"]
    assert fugas.revisar_texto(f"contrato con {RFC_UNO}", PROHIBIDOS) == ["rfc"]
    assert fugas.revisar_texto(f"contrato con {PROVEEDOR_UNO.lower()}, S.A.", PROHIBIDOS) == ["nombre"]
    assert fugas.revisar_texto(f"contrato con {RFC_SIN_EXCEPCION}", VACIOS) == ["rfc"]
    assert fugas.revisar_texto("subdominio de www." + DOMINIO_UNO, PROHIBIDOS) == ["dominio"]
    assert fugas.revisar_texto("banco y proveedor ficticio", PROHIBIDOS) == []
    raiz = _arbol(tmp_path / "repo", {
        "pruebas/resultados/r.md": f"# Reporte\n{RFC_UNO}\n{PROVEEDOR_UNO}\nsin nada\n{DOMINIO_UNO}\n",
        "publico/nota.md": "una campaña de fraude\n",
        "docs/diseno.md": "aquí se habla de fraude y de campañas\n",
        "datos/privado/crudo.csv": f"{RFC_UNO},{PROVEEDOR_UNO}\n",
        ".venv/x.py": f"{RFC_SIN_EXCEPCION}\n",
    })
    salida = fugas.main(["--raiz", str(raiz), "--limpios", str(_limpios(tmp_path)), "--senales"], sesion=SesionFalsa())
    assert salida == 1
    assert capsys.readouterr().out.splitlines() == [
        "pruebas/resultados/r.md:2:rfc",
        "pruebas/resultados/r.md:3:nombre",
        "pruebas/resultados/r.md:5:dominio",
        "publico/nota.md:1:vocabulario",
    ]


def test_ficticios_no_cuentan(tmp_path, capsys):
    assert fugas.revisar_texto(f"{RFC_UNO} {PROVEEDOR_UNO} {DOMINIO_UNO}", VACIOS) == []
    raiz = _arbol(tmp_path, {"pruebas/ficticios.py": f'RFC = "{RFC_UNO}"\nNOMBRE = "{PROVEEDOR_UNO}"\n'})
    assert fugas.main(["--raiz", str(raiz), "--limpios", str(tmp_path / "no-existe")]) == 0
    assert capsys.readouterr().out == ""


def test_escritor_privado_rechaza_ruta_fuera_de_privado(tmp_path):
    with pytest.raises(ValueError):
        fugas.escribir_privado(tmp_path / "fuga.txt", ["x"])
    with pytest.raises(ValueError):
        fugas.escribir_privado(fugas.PRIVADO / ".." / "fuga.txt", ["x"])
    assert not (tmp_path / "fuga.txt").exists() and not (fugas.PRIVADO.parent / "fuga.txt").exists()


def test_fugas_no_imprime_el_valor(tmp_path, capsys):
    raiz = _arbol(tmp_path / "repo", {"README.md": f"{RFC_UNO} {PROVEEDOR_UNO} {DOMINIO_UNO}\n"})
    assert fugas.main(["--raiz", str(raiz), "--limpios", str(_limpios(tmp_path)), "--senales"],
                      sesion=SesionFalsa()) == 1
    capturado = capsys.readouterr()
    for valor in (RFC_UNO, PROVEEDOR_UNO, DOMINIO_UNO, "zq1banco", "ficticio"):
        assert valor.casefold() not in (capturado.out + capturado.err).casefold()
    assert all(re.fullmatch(r"[^:]+:\d+:(rfc|nombre|dominio|vocabulario)", r) for r in capturado.out.splitlines())
    assert capturado.out.splitlines() == ["README.md:1:dominio", "README.md:1:nombre", "README.md:1:rfc"]


def test_archivos_vendorizados_no_se_revisan(tmp_path, capsys):
    # psl.dat y confusables.txt son copias sin editar de fuentes públicas (PSL, Unicode): no son salida nuestra,
    # y un nombre con señal puede coincidir con una entrada suya.
    raiz = _arbol(tmp_path / "repo", {
        "datos/estaticos/psl.dat": f"// sufijos\n{DOMINIO_UNO}\n",
        "datos/estaticos/confusables.txt": f"{DOMINIO_UNO}\n",
        "datos/estaticos/marcas.yaml": f"oficiales: [{DOMINIO_UNO}]\n",
    })
    assert fugas.main(["--raiz", str(raiz), "--limpios", str(_limpios(tmp_path)), "--senales"],
                      sesion=SesionFalsa()) == 1
    assert capsys.readouterr().out.splitlines() == ["datos/estaticos/marcas.yaml:1:dominio"]


def test_campana_como_nombre_de_modulo_no_es_vocabulario():
    from analisis.contrato import acusaciones
    assert acusaciones("Generado con `python -m procesamiento.campanas --resumen`.") == []
    assert acusaciones("ver procesamiento/campanas.py y campanas.py") == []
    assert acusaciones("Hubo 3 campañas.") == ["campana"]
    assert acusaciones("una campaña de phishing") == ["campana"]


def test_compuerta_atrapa_rfc_con_separadores_y_dominio_disfrazado():
    """La compuerta usa los mismos patrones estrictos que el export (los del tablero): un RFC con guiones y un dominio
    prohibido con el punto disfrazado también son fuga. Un RFC ficticio con guiones sigue exento."""
    con_guiones = f"{RFC_SIN_EXCEPCION[:3]}-{RFC_SIN_EXCEPCION[3:9]}-{RFC_SIN_EXCEPCION[9:]}"
    assert fugas.revisar_texto(f"contrato con {con_guiones}", VACIOS) == ["rfc"]
    assert fugas.revisar_texto(f"ficticio {RFC_UNO[:3]}-{RFC_UNO[3:9]}-{RFC_UNO[9:]}", VACIOS) == []
    nombre, tld = DOMINIO_UNO.rsplit(".", 1)
    assert fugas.revisar_texto(f"visto en {nombre}[.]{tld}", PROHIBIDOS) == ["dominio"]
    assert fugas.revisar_texto(f"visto en {nombre}．{tld}", PROHIBIDOS) == ["dominio"]
    assert fugas.revisar_texto(f"visto en {nombre}[.]{tld}", VACIOS) == []  # la compuerta no prohíbe por patrón
