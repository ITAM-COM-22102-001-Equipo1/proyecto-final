"""Detector de suplantación: de un certificado a candidatos por (dominio, marca), y de un candidato a una señal.

Es una biblioteca pura: no toca la red ni Cassandra. `candidatos` corre en el consumidor por cada evento,
así que los índices del catálogo se arman una vez en `__init__`. Las dos reglas que necesitan consultar la
base (`no_visto_24h` y `llave_repetida`) se suman en `finalizar`, que el store llama solo para los candidatos.

Reglas del spec §5.3 y de la Tarea 3 del Plan 2. Dos decisiones que no están en el spec:
- Cada regla cuenta una vez por (dominio, marca): `bbva-bbva.com` suma 3, no 6.
- La atribución por estado solo se hace si el nombre trae exactamente un estado; con dos o más es nivel 3.

La evidencia guarda `"<regla>:<término del catálogo>"`: nunca un pedazo del dominio observado.
"""

import re
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from rapidfuzz.distance import DamerauLevenshtein

from deteccion.catalogo import ESTATICOS, REGLAS_APOYO, REGLAS_IDENTIDAD, Catalogo, cargar_catalogo, es_oficial
from deteccion.tokens import Partes, esqueleto, partes, tokens
from ingesta.dominios import dominio_registrado, normalizar_san
from ingesta.modelo import Event

__all__ = ["REGLAS_IDENTIDAD", "REGLAS_APOYO", "Candidato", "Senal", "Detector", "cargar_detector"]

_GOB_MX = re.compile(r"gob[-.]?mx")
_TERMINO_GOB_MX = "gob.mx"
MAX_NGRAMA = 3  # `ciudad-de-mexico` → `ciudaddemexico`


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


def _unicos(valores) -> list[str]:
    return list(dict.fromkeys(valores))


class Detector:
    def __init__(self, cat: Catalogo):
        self.cat = cat
        self.version = cat.version
        reglas = cat.reglas
        self._pesos = reglas.pesos
        self._umbral = reglas.umbral
        self._engano_max = reglas.engano_max
        self._dv_corta = timedelta(days=reglas.dv_corta_dias)
        self._termino_dv = str(reglas.dv_corta_dias)
        self._distancia_max = reglas.distancia_max
        self._distancia_largo_minimo = reglas.distancia_largo_minimo

        self._nombres = [(n, m.id) for m in cat.marcas for n in m.nombres]
        self._cortos = {c: m.id for m in cat.marcas for c in m.cortos}
        self._contexto = {m.id: frozenset(m.contexto) for m in cat.marcas}

        etiquetas_oficiales = _unicos((e, m.id) for m in cat.marcas for o in m.oficiales
                                      if (e := _etiqueta_oficial(o, m.oficiales)))
        self._distancia = [(e, m) for e, m in etiquetas_oficiales if len(e) >= reglas.distancia_largo_minimo]
        # Un token que ya es palabra de una marca no se mide contra otra (`telcel` está a 2 de `telmex`).
        self._sin_distancia = {n for n, _ in self._nombres} | set(self._cortos) | {e for e, _ in etiquetas_oficiales}

        objetivos: dict[str, str] = {}
        for termino, marca in [*self._nombres, *etiquetas_oficiales]:
            objetivos.setdefault(termino, marca)
        self._esqueletos = [(esqueleto(t, cat.confusables), t, m) for t, m in objetivos.items()]

        self._inexistentes = [(i.etiqueta, i.marca) for i in cat.inexistentes]
        self._estado_de = {t: e.clave for e in cat.estados for t in e.tokens}

    # --- candidatos -------------------------------------------------------------------------------------

    def candidatos(self, ev: Event) -> list[Candidato]:
        """Un candidato por cada (dominio, marca) con al menos una regla de identidad."""
        if ev.parse_error or ev.not_before is None:
            return []
        grupos: dict[str, tuple[Partes, list[str]]] = {}
        for san in ev.sans:
            fqdn = normalizar_san(san)
            if fqdn is None or es_oficial(fqdn, self.cat):
                continue
            p = partes(fqdn, self.cat.plataformas)
            if p is None:
                continue
            if p.dominio in grupos:
                etiquetas = grupos[p.dominio][1]
                etiquetas.extend(e for e in p.evaluables if e not in etiquetas)
            else:
                grupos[p.dominio] = (p, list(p.evaluables))
        dv_corta = (ev.validation_type == "DV" and ev.not_after is not None
                    and ev.not_after - ev.not_before <= self._dv_corta)
        salida = []
        for p, etiquetas in grupos.values():
            salida.extend(self._evaluar(p, etiquetas, dv_corta))
        return salida

    def _evaluar(self, p: Partes, etiquetas: list[str], dv_corta: bool) -> list[Candidato]:
        toks = _unicos(t for e in etiquetas for t in tokens(e))
        presentes = set(toks)
        por_marca: dict[str, dict[str, int]] = {}
        reglas_vistas: set[tuple[str, str]] = set()

        def suma(marca: str, regla: str, termino: str) -> None:
            peso = self._pesos[regla]
            if peso <= 0 or (marca, regla) in reglas_vistas:
                return
            reglas_vistas.add((marca, regla))
            por_marca.setdefault(marca, {})[f"{regla}:{termino}"] = peso

        # marca_token: un nombre dentro de una etiqueta, o un corto con su contexto.
        for etiqueta in etiquetas:
            for nombre, marca in self._nombres:
                if nombre in etiqueta:
                    suma(marca, "marca_token", nombre)
        for t in toks:
            marca = self._cortos.get(t)
            if marca is not None and (presentes - {t}) & self._contexto[marca]:
                suma(marca, "marca_token", t)

        # distancia_edicion: un token largo a 1..distancia_max de la etiqueta de un oficial largo.
        for t in toks:
            if len(t) < self._distancia_largo_minimo or t in self._sin_distancia:
                continue
            for oficial, marca in self._distancia:
                if abs(len(t) - len(oficial)) > self._distancia_max:
                    continue
                d = DamerauLevenshtein.distance(t, oficial, score_cutoff=self._distancia_max)
                if 1 <= d <= self._distancia_max:
                    suma(marca, "distancia_edicion", oficial)

        # homoglifo: el esqueleto revela una marca que el texto original no trae.
        for etiqueta in etiquetas:
            if etiqueta.isascii() and not any(c.isdigit() for c in etiqueta):
                continue
            esq = esqueleto(etiqueta, self.cat.confusables)
            for objetivo, termino, marca in self._esqueletos:
                if objetivo in esq and termino not in etiqueta:
                    suma(marca, "homoglifo", termino)

        # estructura_gob: gob.mx, gob-mx o gobmx dentro de un nombre que no es *.gob.mx.
        imita_gob = bool(_GOB_MX.search(".".join(etiquetas)))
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
        servicio = next((t for t in toks if t in self.cat.servicios_estatales), None)
        if estados and servicio:
            suma(self.cat.marca_estatal, "servicio_estatal", servicio)
        estado = estados[0] if len(estados) == 1 else None
        if estado and imita_gob:
            nivel = 1
        elif estado and servicio:
            nivel = 2
        else:
            estado, nivel = None, 3

        if not por_marca:
            return []
        apoyo = self._apoyo(p, toks, dv_corta)
        return [Candidato(marca, p.dominio, p.dominio_registrado, {**identidad, **apoyo}, estado, nivel)
                for marca, identidad in por_marca.items()]

    def _estados(self, etiquetas: list[str]) -> list[str]:
        """Claves de los estados nombrados: por token o por la unión de hasta MAX_NGRAMA tokens seguidos."""
        claves = []
        for etiqueta in etiquetas:
            toks = tokens(etiqueta)
            for i in range(len(toks)):
                for n in range(1, MAX_NGRAMA + 1):
                    clave = self._estado_de.get("".join(toks[i:i + n])) if i + n <= len(toks) else None
                    if clave is not None and clave not in claves:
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
        """Suma las dos reglas que dependen de la base y aplica el umbral."""
        evidencia = dict(c.puntos)
        for regla, activa in (("no_visto_24h", no_visto_24h), ("llave_repetida", llave_repetida)):
            if activa and self._pesos[regla] > 0:
                evidencia[regla] = self._pesos[regla]
        score = sum(evidencia.values())
        if score < self._umbral:
            return None
        return Senal(c.marca, c.dominio, score, evidencia, c.estado, c.nivel_atribucion, self.version)


def cargar_detector(directorio: Path = ESTATICOS) -> Detector:
    return Detector(cargar_catalogo(directorio))
