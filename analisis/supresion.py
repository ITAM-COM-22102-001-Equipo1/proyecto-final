"""Supresión de celdas chicas para todo lo que se publica (spec §5.7; Plan 3, Tarea 1).

- Un conteo de 1 a 4 sale como «<5». En un desglose cuyo total se publica, otra celda sale como «x» mientras el
  total y las visibles dejen despejar una oculta (una sola oculta, o un resto que solo cabe de una forma).
- Un monto sale `None` con menos de 5 proveedores distintos. Una tasa, proporción o mediana sale `None` si su
  conteo publicado no es un entero o si su grupo tiene menos de 5.

No importa nada de `deteccion` ni de `ingesta`: la usan el detector y el análisis.
"""

import math
import statistics
from collections.abc import Mapping, Sequence
from decimal import Decimal
from statistics import NormalDist

CELDA_MINIMA = 5
MINIMO_MEDIANA = 5
Z_95 = NormalDist().inv_cdf(0.975)
MENOR = f"<{CELDA_MINIMA}"  # conteo de 1 a 4
SUPRIMIDA = "x"  # celda de 5 o más que se oculta para que la resta del total no despeje otra
OTRAS = "otras"  # el desglose que no se puede publicar sin despejarse se junta en una sola celda
CLAVE_TOTAL = "00"  # en `montos`, la clave del total
TOLERANCIA = 0.01  # los montos son reales: una celda «despejada» queda dentro de un centavo

Conteo = int | str


def _numero(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _entero(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def celda(n: int) -> Conteo:
    """Ningún conteo de 1 a 4 se publica: con tan pocos, la marca y la fecha bastarían para encontrarlos."""
    return MENOR if 0 < n < CELDA_MINIMA else n


def wilson(exitos: int, n: int, z: float = Z_95) -> tuple[float, float]:
    """Intervalo de Wilson para una proporción (Wilson, JASA 1927): no sale de [0, 1] y se porta bien con n chico."""
    if n <= 0 or not 0 <= exitos <= n:
        raise ValueError(f"se necesitan 0 ≤ éxitos ≤ n y n > 0, no {exitos} de {n}")
    p, z2 = exitos / n, z * z
    denominador = 1 + z2 / n
    centro = (p + z2 / (2 * n)) / denominador
    margen = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denominador
    bajo = 0.0 if exitos == 0 else max(0.0, centro - margen)
    alto = 1.0 if exitos == n else min(1.0, centro + margen)
    return bajo, alto


def rango(v: object, techo: float = math.inf) -> tuple[float, float]:
    """Lo que dice una celda publicada de su valor: un número es él mismo; «<5» va de 1 a 4; «x» de 5 a `techo`;
    `None` (un monto) de 0 a infinito."""
    if _numero(v):
        return (v, v)
    if v == MENOR:
        return (1, CELDA_MINIMA - 1)
    if v == SUPRIMIDA:
        return (CELDA_MINIMA, techo)
    return (0, math.inf)


def despejadas(total: float, partes: Sequence[object],
               limites: Mapping[int, tuple[float, float]] | None = None) -> list[int]:
    """Índices de las partes ocultas cuyo valor sale del total y de las partes visibles.

    Cada oculta tiene un rango (`rango`): «<5» va de 1 a 4; «x» va de 5 a la menor de las visibles de 5 o más (la
    «x» de `grupo` es la menor de las grandes); `None` (un monto) va de 0 a infinito. `limites` (índice → (bajo,
    alto)) lo acota más: una parte oculta que es a su vez el total de otra relación (la fila de una entidad en la
    relación nacional) vale lo que dejan sus propias partes (auditoría C1). Una oculta queda despejada si el resto
    (total menos visibles), menos lo que pueden sumar las demás ocultas, la deja en un solo valor. Eso cubre una
    sola oculta, k celdas «<5» con resto k o 4k, y «<5» más «x» con resto 6 o con la «x» igual a la menor visible.
    Un resto que no cabe en ningún reparto también se reporta: el documento no cuadra.
    """
    limites = limites or {}
    visibles = [p for p in partes if _numero(p)]
    ocultas = [i for i, p in enumerate(partes) if not _numero(p)]
    if not ocultas:
        return []
    resto = total - sum(visibles)
    techo = min((p for p in visibles if p >= CELDA_MINIMA), default=math.inf)
    rangos = {}
    for i in ocultas:
        bajo, alto = rango(partes[i], techo)
        if i in limites:
            bajo, alto = max(bajo, limites[i][0]), min(alto, limites[i][1])
        rangos[i] = (bajo, alto)
    salida = []
    for i, (bajo, alto) in rangos.items():
        otras_bajo = sum(r[0] for j, r in rangos.items() if j != i)
        otras_alto = sum(r[1] for j, r in rangos.items() if j != i)
        if min(alto, resto - otras_bajo) - max(bajo, resto - otras_alto) <= TOLERANCIA:
            salida.append(i)
    return salida


def acotar(rangos: Mapping[object, tuple[float, float]],
           desigualdades: Sequence[tuple[Sequence[object], Sequence[object]]],
           vueltas: int = 100) -> dict[object, tuple[float, float]]:
    """Propaga intervalos por un sistema de desigualdades Σ izquierda ≤ Σ derecha (una igualdad son dos) hasta que
    nada cambia: es la resta conjunta que haría quien lee todo el documento a la vez (auditoría C1). Devuelve el
    intervalo final de cada clave; uno vacío (bajo > alto) quiere decir que el documento no cuadra."""
    v = {k: (float(a), float(b)) for k, (a, b) in rangos.items()}
    for _ in range(vueltas):
        cambio = False
        for izquierda, derecha in desigualdades:
            bajo_i = sum(v[k][0] for k in izquierda)  # los bajos siempre son finitos
            altos_d = [v[k][1] for k in derecha]
            infinitos = sum(math.isinf(a) for a in altos_d)
            finitos = sum(a for a in altos_d if not math.isinf(a))
            alto_d = math.inf if infinitos else finitos
            for k in izquierda:  # cada término de la izquierda cabe bajo la derecha menos los demás
                alto = alto_d - (bajo_i - v[k][0])
                if alto < v[k][1] - TOLERANCIA / 2:
                    v[k], cambio = (v[k][0], alto), True
            for k in derecha:  # cada término de la derecha cubre la izquierda menos los demás
                propio = v[k][1]
                otros = math.inf if infinitos - math.isinf(propio) else finitos - (0 if math.isinf(propio) else propio)
                bajo = bajo_i - otros
                if bajo > v[k][0] + TOLERANCIA / 2:
                    v[k], cambio = (bajo, v[k][1]), True
        if not cambio or any(alto < bajo - TOLERANCIA for bajo, alto in v.values()):
            break  # sin cambios, o ya no cuadra: seguir solo lo estrecharía poco a poco
    return v


def fijas(rangos: Mapping[object, tuple[float, float]]) -> list[object]:
    """Claves cuyo intervalo quedó en un solo valor (o vacío)."""
    return [k for k, (bajo, alto) in rangos.items() if alto - bajo <= TOLERANCIA]


def grupo(valores: Mapping[str, int]) -> dict[str, Conteo]:
    """Celdas de un desglose cuyo total también se publica (como `celda(sum(valores))`).

    De 1 a 4 van como «<5». Mientras alguna oculta se pueda despejar restando, la menor de las visibles (distinta
    de 0) va como «x». Si ya no queda cuál ocultar, el desglose entero se junta en «otras».
    """
    salida: dict[str, Conteo] = {k: celda(v) for k, v in valores.items()}
    total = sum(valores.values())
    if not _entero(celda(total)):  # el total sale «<5»: no hay de dónde restar
        return salida
    while despejadas(total, list(salida.values())):
        visibles = sorted((v, k) for k, v in salida.items() if _entero(v) and v >= CELDA_MINIMA)
        if not visibles:
            return {OTRAS: celda(total)}
        salida[visibles[0][1]] = SUPRIMIDA
    return salida


def tasa(publicado: Conteo, n: int, base: int, por: int = 100_000) -> float | None:
    """n por cada `por` de la base, con 2 decimales. `None` si el conteo publicado no es un entero: la tasa lo
    despejaría."""
    if not _entero(publicado) or base == 0:
        return None
    return round(n / base * por, 2)


def fila(nivel1: int, nivel2: int, pob: int) -> dict:
    """Un renglón del mapa: nivel 1, nivel 2 y su total publicado, y la tasa por 100 mil habitantes.

    Con un nivel de 1 a 4 y un total menor que 10, el total también se oculta (auditoría I1 i). Sin esa regla, el
    patrón se invertía: («<5», «x», «x») solo salía de (1, 5) y («<5», «<5», «x») solo de (4, 4). Con ella, todo
    patrón con un nivel oculto sale de al menos 4 pares distintos."""
    total = nivel1 + nivel2
    chico = 0 < nivel1 < CELDA_MINIMA or 0 < nivel2 < CELDA_MINIMA
    partes = grupo({"nivel1": nivel1, "nivel2": nivel2})
    if OTRAS in partes or (chico and CELDA_MINIMA <= total < 2 * CELDA_MINIMA):
        partes = {"nivel1": celda(nivel1) if nivel1 < CELDA_MINIMA else SUPRIMIDA,
                  "nivel2": celda(nivel2) if nivel2 < CELDA_MINIMA else SUPRIMIDA}
        publicado = SUPRIMIDA
    else:
        publicado = celda(total)
    return {**partes, "total": publicado, "por_100k": tasa(publicado, total, pob)}


def segunda_etapa(partes: Mapping[str, Conteo]) -> bool:
    """¿El desglose que dio `grupo` deja leer al revés la supresión? La «x» de primera etapa acompaña a un solo «<5»
    y sale de la forma del desglose. Una «x» de más, o el desglose juntado en «otras», solo aparece cuando el resto
    era forzado (1 + 1, 4 + 4, «<5» + «x» = 6…), así que verla lo despeja (auditoría I1 ii)."""
    if OTRAS in partes:
        return True
    menores = sum(v == MENOR for v in partes.values())
    return sum(v == SUPRIMIDA for v in partes.values()) > (1 if menores == 1 else 0)


def monto(importe: Decimal, proveedores: int) -> float | None:
    """Un monto con menos de 5 proveedores distintos señala a esos proveedores: no se publica."""
    return None if proveedores < CELDA_MINIMA else float(importe)


def montos(importes: Mapping[str, tuple[Decimal, int]]) -> dict[str, float | None]:
    """Montos de un desglose; la clave `CLAVE_TOTAL` es su total. Si una parte queda `None` y el total se ve, la
    menor de las visibles también, para que la resta del total no la despeje. Sin cuál ocultar, se oculta el total."""
    salida = {k: monto(importe, proveedores) for k, (importe, proveedores) in importes.items()}
    if salida.get(CLAVE_TOTAL) is None:
        return salida
    partes = [k for k in salida if k != CLAVE_TOTAL]
    while despejadas(salida[CLAVE_TOTAL], [salida[k] for k in partes]):
        visibles = sorted((salida[k], k) for k in partes if salida[k] is not None)
        if not visibles:
            salida[CLAVE_TOTAL] = None
            break
        salida[visibles[0][1]] = None
    return salida


def mediana_publicable(valores: Sequence[float]) -> float | None:
    """La mediana de menos de 5 valores deja ver casi cada uno: no se publica."""
    return float(statistics.median(valores)) if len(valores) >= MINIMO_MEDIANA else None


def proporcion(en: int, de: int, *celdas: Conteo) -> tuple[float, float, float] | None:
    """(proporción, intervalo de Wilson), solo si sus conteos se publican: con k y n chicos, el intervalo los
    despeja."""
    if not de or not all(_entero(c) for c in celdas):
        return None
    return (en / de, *wilson(en, de))
