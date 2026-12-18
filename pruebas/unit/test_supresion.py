import subprocess
import sys
from decimal import Decimal
from pathlib import Path

from analisis.supresion import celda, fila, grupo, mediana_publicable, monto, montos, tasa

RAIZ = Path(__file__).resolve().parents[2]


def test_celda_suprime_de_1_a_4():
    assert [celda(n) for n in (0, 1, 4, 5)] == [0, "<5", "<5", 5]


def test_grupo_suprime_complementaria():
    assert grupo({"a": 3, "b": 7, "c": 20}) == {"a": "<5", "b": "x", "c": 20}
    assert grupo({"a": 3, "b": 2, "c": 20}) == {"a": "<5", "b": "<5", "c": 20}


def test_grupo_resto_forzado():
    for v in ({"a": 1, "b": 1, "c": 20}, {"a": 4, "b": 4, "c": 20}):
        assert list(grupo(v).values()).count("x") == 1


def test_fila_nivel1_nivel2_total_suprime_complementaria():
    assert fila(3, 20, 1_000_000) == {"nivel1": "<5", "nivel2": "x", "total": 23, "por_100k": 2.3}
    assert fila(2, 1, 1_000_000)["total"] == "<5" and fila(2, 1, 1_000_000)["por_100k"] is None


def test_monto_nulo_con_menos_de_5_proveedores():
    assert monto(Decimal("1000000.50"), 4) is None
    assert monto(Decimal("1000000.50"), 5) == 1000000.5


def test_tasa_nula_si_la_celda_es_x():
    assert tasa("<5", 3, 9_209_944) is None and tasa("x", 7, 9_209_944) is None
    assert tasa(0, 0, 9_209_944) == 0.0 and tasa(46, 46, 9_209_944) == 0.5


def test_mediana_nula_con_menos_de_5():
    assert mediana_publicable([1.0] * 4) is None


def test_monto_complementario_con_total_nacional():
    salida = montos({"00": (100, 9), "A": (60, 6), "B": (30, 3), "C": (10, 5)})
    assert salida["B"] is None and salida["C"] is None  # C tiene 5 proveedores, pero B sola saldría del nacional
    assert salida["A"] == 60.0


def test_supresion_no_importa_deteccion():
    codigo = "import sys, analisis.supresion; print('deteccion' in sys.modules, 'ingesta' in sys.modules)"
    salida = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True, check=True)
    assert salida.stdout.split() == ["False", "False"]


def test_ningun_patron_de_fila_tiene_una_sola_preimagen():
    """Auditoría I1 (i): quien conoce `fila` puede invertirla. Antes, («<5», «x», «x») solo salía de (1, 5) y
    («<5», «<5», «x») solo de (4, 4). Con un nivel de 1 a 4 y un total menor que 10, el total también se oculta:
    todo patrón con un nivel oculto tiene al menos 4 preimágenes y ninguno fija un nivel."""
    import collections
    import itertools

    preimagenes = collections.defaultdict(list)
    for n1, n2 in itertools.product(range(61), repeat=2):
        f = fila(n1, n2, 1_000_000)
        preimagenes[(f["nivel1"], f["nivel2"], f["total"])].append((n1, n2))
    lejos = {pub: lst for pub, lst in preimagenes.items()
             if any(isinstance(v, str) for v in pub[:2]) and max(max(p) for p in lst) < 50}  # sin el borde
    fijados = [pub for pub, lst in lejos.items()
               if any(isinstance(pub[i], str) and len({p[i] for p in lst}) == 1 for i in (0, 1))]
    assert fijados == []
    assert min(len(lst) for lst in lejos.values()) >= 4
    assert fila(3, 5, 1_000_000) == {"nivel1": "<5", "nivel2": "x", "total": "x", "por_100k": None}
    assert fila(3, 20, 1_000_000)["total"] == 23  # con total de 10 o más, el total sigue viéndose
