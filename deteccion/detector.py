"""Detector de suplantación: de un certificado a candidatos por (dominio, marca), y de un candidato a una señal.

Es una biblioteca pura: no toca la red ni Cassandra. `candidatos` corre en el consumidor por cada evento,
así que los índices del catálogo se arman una vez en `__init__`. Las dos reglas que necesitan consultar la
base (`no_visto_24h` y `llave_repetida`) se suman en `finalizar`, que el store llama solo para los candidatos.

Reglas del spec §5.3 y de la Tarea 3 del Plan 2. Decisiones que no están en el spec (ver el ledger del plan):
- Cada regla cuenta una vez por (dominio, marca): `bbva-bancomer.com` suma 3, no 6.
- Un hecho no cuenta dos veces: si la marca ya salió por `marca_token` u `homoglifo`, no se mide su distancia.
- Lo que depende de qué va junto a qué (un corto con su contexto, la estructura de gob.mx, la etiqueta oficial
  de un estado) se evalúa dentro de cada SAN, no mezclando las etiquetas de SANs distintos.
- `homoglifo` no busca marcas cortas (`nu`, `sat`) ni palabras que necesitan contexto: serían subcadenas.
- La distancia de edición depende del largo de la etiqueta oficial (`distancia_desde`): Moore y Edelman (FC 2010)
  midieron que a 1 edición casi todo es typo desde 5 letras, y a 2 ediciones solo desde 10.
- Una señal tiene nivel: «senal» desde el umbral; «mencion» entre `umbral_mencion` y el umbral (una marca sin
  segundo indicio). Con `umbral_mencion == umbral` no hay menciones.
- La atribución por estado pide exactamente un estado. Nivel 1: la etiqueta oficial del estado pegada a gob.mx
  (`cdmx.gob.mx.pagos.com`); nivel 2: un token de estado y un servicio estatal; lo demás, nivel 3.

La evidencia guarda `"<regla>:<término del catálogo>"`: nunca un pedazo del dominio observado.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from rapidfuzz.distance import DamerauLevenshtein

from deteccion.catalogo import (ESTATICOS, LETRAS_MINIMAS, REGLAS_APOYO, REGLAS_IDENTIDAD, Catalogo, cargar_catalogo,
                                es_oficial)
from deteccion.tokens import Partes, esqueleto, partes, tokens
from ingesta.dominios import dominio_registrado, normalizar_san
from ingesta.modelo import Event

__all__ = ["REGLAS_IDENTIDAD", "REGLAS_APOYO", "Candidato", "Senal", "Detector", "cargar_detector"]

_GOB_MX = re.compile(r"gob[-._]?mx")
_TERMINO_GOB_MX = "gob.mx"
MAX_NGRAMA = 4  # `programas-para-el-bienestar` → `programasparaelbienestar`


@dataclass(frozen=True)
class Candidato:
    marca: str
    dominio: str
    dominio_registrado: str | None
    puntos: dict[str, int]
    estado: str | None
    nivel_atribucion: int

    @property
    def score_parcial(self) -> int:
        return sum(self.puntos.values())


@dataclass(frozen=True)
class Senal:
    marca: str
    dominio: str
    score: int
    evidencia: dict[str, int]
    estado: str | None
    nivel_atribucion: int
    detector_version: str
    nivel: str = "senal"  # "senal" o "mencion"


def _etiqueta_oficial(oficial: str, oficiales: tuple[str, ...]) -> str | None:
    """La etiqueta que identifica a un oficial: la registrable, o la de su izquierda si lo registrable no es de la marca.

    `consultas.curp.gob.mx` → `curp`; `bancodelbienestar.fin.mx` (fin.mx no está en la PSL) → `bancodelbienestar`.
    """
    registrado = dominio_registrado(oficial)
    if registrado is None:
        return None
    if registrado == oficial or registrado in oficiales:
        return registrado.split(".", 1)[0]
    return oficial[: -len(registrado) - 1].split(".")[-1]


def _distancia_permitida(largo: int, distancia_desde: dict[int, int]) -> int:
    """La mayor distancia cuyo largo mínimo alcanza la etiqueta oficial; 0 si ninguna."""
    return max((d for d, minimo in distancia_desde.items() if largo >= minimo), default=0)


def _unicos(valores) -> list:
    return list(dict.fromkeys(valores))


def _sin_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c))


def _uniones(toks: list[str]):
    """Uniones de 2 a MAX_NGRAMA tokens seguidos: `mercado-pago` → `mercadopago`."""
    for i in range(len(toks)):
        for n in range(2, min(MAX_NGRAMA, len(toks) - i) + 1):
            yield "".join(toks[i:i + n])


class Detector:
    def __init__(self, cat: Catalogo):
        self.cat = cat
        self.version = cat.version
        reglas = cat.reglas
        self._pesos = reglas.pesos
        self._umbral = reglas.umbral
        self._umbral_mencion = reglas.umbral_mencion
        self._engano_max = reglas.engano_max
        self._dv_corta = timedelta(days=reglas.dv_corta_dias)
        self._termino_dv = str(reglas.dv_corta_dias)

        self._nombres = [(n, m.id) for m in cat.marcas for n in m.nombres]
        self._nombre_exacto = dict(self._nombres)
        self._cortos = {c: m.id for m in cat.marcas for c in m.cortos}
        self._contexto = {m.id: frozenset(m.contexto) for m in cat.marcas}
        self._no_confundir = {m.id: frozenset(m.no_confundir) for m in cat.marcas}

        etiquetas_oficiales = _unicos((e, m.id) for m in cat.marcas for o in m.oficiales
                                      if (e := _etiqueta_oficial(o, m.oficiales)))
        # Cada etiqueta oficial con la distancia que le toca por su largo. Una que también es corto (`bienestar`)
        # necesita contexto: su typo también.
        self._distancia = [(e, m, d) for e, m in etiquetas_oficiales
                           if e not in self._cortos and (d := _distancia_permitida(len(e), reglas.distancia_desde))]
        # Un token que ya es palabra de una marca no se mide contra otra (`telcel` está a 2 de `telmex`).
        self._sin_distancia = {n for n, _ in self._nombres} | set(self._cortos) | {e for e, _ in etiquetas_oficiales}

        objetivos: dict[str, str] = {}
        for termino, marca in [*self._nombres, *etiquetas_oficiales]:
            if len(termino) >= LETRAS_MINIMAS and termino not in self._cortos:  # `nu` y `sat` serían subcadenas
                objetivos.setdefault(termino, marca)
        self._esqueletos = [(esqueleto(t, cat.confusables), t, m) for t, m in objetivos.items()]

        self._inexistentes = [(i.etiqueta, i.marca) for i in cat.inexistentes]
        self._estado_de = {t: e.clave for e in cat.estados for t in e.tokens}
        self._estado_por_etiqueta = {o.removesuffix(".gob.mx"): e.clave for e in cat.estados for o in e.oficiales
                                     if o.endswith(".gob.mx")}
        alternativas = "|".join(re.escape(x) for x in sorted(self._estado_por_etiqueta, key=len, reverse=True))
        self._nivel_1 = re.compile(rf"(?:^|\.)({alternativas})[-._]?gob[-._]?mx") if alternativas else None

    # --- candidatos -------------------------------------------------------------------------------------

    def candidatos(self, ev: Event) -> list[Candidato]:
        """Un candidato por cada (dominio, marca) con al menos una regla de identidad."""
        if ev.parse_error or ev.not_before is None:
            return []
        grupos: dict[str, tuple[Partes, dict[tuple[str, ...], None], dict[str, None]]] = {}
        for san in ev.sans:
            fqdn = normalizar_san(san)
            if fqdn is None or es_oficial(fqdn, self.cat):
                continue
            p = partes(fqdn, self.cat.plataformas)
            if p is None:
                continue
            grupo = grupos.setdefault(p.dominio, (p, {}, {}))
            grupo[1][p.evaluables] = None  # las etiquetas de cada SAN, en orden y sin repetir
            grupo[2].update(dict.fromkeys(p.evaluables))  # la unión de todas, para las reglas por token
        dv_corta = (ev.validation_type == "DV" and ev.not_after is not None
                    and ev.not_after - ev.not_before <= self._dv_corta)
        salida = []
        for p, por_san, union in grupos.values():
            salida.extend(self._evaluar(p, list(por_san), list(union), dv_corta))
        return salida

    def _evaluar(self, p: Partes, sans: list[tuple[str, ...]], etiquetas: list[str],
                 dv_corta: bool) -> list[Candidato]:
        toks = _unicos(t for e in etiquetas for t in tokens(e))
        por_marca: dict[str, dict[str, int]] = {}
        reglas_vistas: set[tuple[str, str]] = set()

        def suma(marca: str, regla: str, termino: str) -> None:
            peso = self._pesos[regla]
            if peso <= 0 or (marca, regla) in reglas_vistas:
                return
            reglas_vistas.add((marca, regla))
            por_marca.setdefault(marca, {})[f"{regla}:{termino}"] = peso

        # marca_token: un nombre dentro de una etiqueta o partido en tokens enteros (`mercado-pago`),
        # o un corto con una palabra de su contexto en el mismo SAN.
        for etiqueta in etiquetas:
            for nombre, marca in self._nombres:
                if nombre in etiqueta:
                    suma(marca, "marca_token", nombre)
            for union in _uniones(tokens(etiqueta)):
                marca = self._nombre_exacto.get(union)
                if marca is not None:
                    suma(marca, "marca_token", union)
        for evaluables in sans:
            del_san = _unicos(t for e in evaluables for t in tokens(e))
            presentes = set(del_san)
            for t in del_san:
                marca = self._cortos.get(t)
                if marca is not None and (presentes - {t}) & self._contexto[marca]:
                    suma(marca, "marca_token", t)

        # homoglifo: el esqueleto (sin acentos) revela una marca que el texto original no trae.
        for etiqueta in etiquetas:
            if etiqueta.isascii() and not any(c.isdigit() for c in etiqueta) and "rn" not in etiqueta:
                continue
            esq = _sin_acentos(esqueleto(etiqueta, self.cat.confusables))
            for objetivo, termino, marca in self._esqueletos:
                if objetivo in esq and termino not in etiqueta:
                    suma(marca, "homoglifo", termino)

        # distancia_edicion: un token a 1..d de la etiqueta de un oficial, con d según el largo del oficial,
        # salvo que la marca ya haya salido por marca_token u homoglifo o que el token esté en su `no_confundir`.
        identificadas = set(por_marca)
        for t in toks:
            if t in self._sin_distancia:
                continue
            for oficial, marca, maxima in self._distancia:
                if marca in identificadas or t in self._no_confundir[marca] or abs(len(t) - len(oficial)) > maxima:
                    continue
                d = DamerauLevenshtein.distance(t, oficial, score_cutoff=maxima)
                if 1 <= d <= maxima:
                    suma(marca, "distancia_edicion", oficial)

        # estructura_gob: gob.mx, gob-mx, gob_mx o gobmx dentro de un SAN (con su sufijo) que no es *.gob.mx.
        imita_gob = any(_GOB_MX.search(".".join((*evaluables, p.sufijo))) for evaluables in sans)
        if imita_gob:
            suma(self.cat.marca_estructura_gob, "estructura_gob", _TERMINO_GOB_MX)

        # oficial_inexistente: la etiqueta, sin guiones, contiene un oficial que no existe.
        for etiqueta in etiquetas:
            plana = etiqueta.replace("-", "").replace("_", "")
            for inexistente, marca in self._inexistentes:
                if inexistente in plana:
                    suma(marca, "oficial_inexistente", inexistente)

        # servicio_estatal y atribución (spec §5.6b).
        estados = self._estados(etiquetas)
        servicio = next((t for e in etiquetas for t in tokens(_sin_acentos(e)) if t in self.cat.servicios_estatales),
                        None)
        if estados and servicio:
            suma(self.cat.marca_estatal, "servicio_estatal", servicio)
        oficiales_estatales = self._estados_oficiales(p, sans)
        if len(oficiales_estatales) == 1:
            estado, nivel = oficiales_estatales[0], 1
        elif len(estados) == 1 and servicio:
            estado, nivel = estados[0], 2
        else:
            estado, nivel = None, 3

        if not por_marca:
            return []
        apoyo = self._apoyo(p, toks, dv_corta)
        return [Candidato(marca, p.dominio, p.dominio_registrado, {**identidad, **apoyo}, estado, nivel)
                for marca, identidad in por_marca.items()]

    def _estados(self, etiquetas: list[str]) -> list[str]:
        """Claves de los estados nombrados, sin acentos, por token o por la unión más larga de tokens seguidos."""
        claves = []
        for etiqueta in etiquetas:
            toks = tokens(_sin_acentos(etiqueta))
            i = 0
            while i < len(toks):
                for n in range(min(MAX_NGRAMA, len(toks) - i), 0, -1):
                    clave = self._estado_de.get("".join(toks[i:i + n]))
                    if clave is not None:
                        if clave not in claves:
                            claves.append(clave)
                        i += n
                        break
                else:
                    i += 1
        return claves

    def _estados_oficiales(self, p: Partes, sans: list[tuple[str, ...]]) -> list[str]:
        """Estados cuya etiqueta oficial aparece entera y pegada a gob.mx en algún SAN (`cdmx.gob.mx.pagos.com`)."""
        if self._nivel_1 is None:
            return []
        claves = []
        for evaluables in sans:
            for hallado in self._nivel_1.finditer(".".join((*evaluables, p.sufijo))):
                clave = self._estado_por_etiqueta[hallado.group(1)]
                if clave not in claves:
                    claves.append(clave)
        return claves

    def _apoyo(self, p: Partes, toks: list[str], dv_corta: bool) -> dict[str, int]:
        apoyo: dict[str, int] = {}
        peso, total = self._pesos["engano"], 0
        if peso > 0:
            for t in toks:
                if total >= self._engano_max:
                    break
                if t in self.cat.engano:
                    puntos = min(peso, self._engano_max - total)
                    apoyo[f"engano:{t}"] = puntos
                    total += puntos
        tld = p.sufijo.rsplit(".", 1)[-1]
        if p.plataforma is None and tld in self.cat.tlds_abusados and self._pesos["tld_abusado"] > 0:
            apoyo[f"tld_abusado:{tld}"] = self._pesos["tld_abusado"]
        if dv_corta and self._pesos["dv_corta"] > 0:
            apoyo[f"dv_corta:{self._termino_dv}"] = self._pesos["dv_corta"]
        return apoyo

    # --- señal ------------------------------------------------------------------------------------------

    def finalizar(self, c: Candidato, *, no_visto_24h: bool, llave_repetida: bool) -> Senal | None:
        """Suma las dos reglas que dependen de la base y aplica los umbrales: señal, mención o nada."""
        evidencia = dict(c.puntos)
        for regla, activa in (("no_visto_24h", no_visto_24h), ("llave_repetida", llave_repetida)):
            if activa and self._pesos[regla] > 0:
                evidencia[regla] = self._pesos[regla]
        score = sum(evidencia.values())
        if score < self._umbral_mencion:
            return None
        nivel = "senal" if score >= self._umbral else "mencion"
        return Senal(c.marca, c.dominio, score, evidencia, c.estado, c.nivel_atribucion, self.version, nivel)


def cargar_detector(directorio: Path = ESTATICOS) -> Detector:
    return Detector(cargar_catalogo(directorio))
