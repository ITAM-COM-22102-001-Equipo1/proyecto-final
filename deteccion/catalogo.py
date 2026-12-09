"""El catálogo del detector: marcas, estados, reglas y listas, validado al cargarse.

Los cinco archivos que escribe el equipo (marcas.yaml, estados.yaml, reglas.yaml, plataformas.txt y
oficiales_gobierno.txt) se leen del directorio que se pase. `confusables.txt` y `psl.dat` se leen siempre
de `datos/estaticos/`, porque la PSL ya la cargó `ingesta.dominios` al importarse. La versión del catálogo
cubre los siete archivos: cualquier edición la cambia y queda en cada señal.

    uv run python -m deteccion.catalogo --verificar-dns

resuelve por DNS los dominios oficiales y los inexistentes del catálogo (nunca nombres del stream) y escribe
el resultado en pruebas/resultados/.
"""

import argparse
import re
import socket
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
from pathlib import Path

import yaml

from deteccion.tokens import cargar_confusables
from ingesta.dominios import PSL, normalizar_san

RAIZ = Path(__file__).resolve().parents[1]
ESTATICOS = RAIZ / "datos" / "estaticos"
RESULTADOS = RAIZ / "pruebas" / "resultados"
ARCHIVOS_DEL_EQUIPO = ("marcas.yaml", "estados.yaml", "reglas.yaml", "plataformas.txt", "oficiales_gobierno.txt")

REGLAS_IDENTIDAD = ("marca_token", "distancia_edicion", "homoglifo", "estructura_gob", "oficial_inexistente",
                    "servicio_estatal")
REGLAS_APOYO = ("engano", "tld_abusado", "dv_corta", "llave_repetida", "no_visto_24h")

_PALABRA = re.compile(r"^[a-z]+$")
_NOMBRE = re.compile(r"^[a-z0-9-]+$")
_CLAVE = re.compile(r"^\d{2}$")
LETRAS_MINIMAS = 4


class CatalogoInvalido(ValueError):
    """El catálogo no se puede usar; el mensaje nombra el archivo y la entrada."""


@dataclass(frozen=True)
class Marca:
    id: str
    nombre: str
    sector: str
    oficiales: tuple[str, ...]
    nombres: tuple[str, ...]
    cortos: tuple[str, ...]
    contexto: tuple[str, ...]
    no_confundir: tuple[str, ...] = ()  # palabras comunes que no cuentan como typo de esta marca (`copper`)


@dataclass(frozen=True)
class Inexistente:
    etiqueta: str
    marca: str
    verificado: date


@dataclass(frozen=True)
class Estado:
    clave: str
    nombre: str
    tokens: tuple[str, ...]
    oficiales: tuple[str, ...]


@dataclass(frozen=True)
class Reglas:
    version: str
    umbral: int
    pesos: dict[str, int]
    engano_max: int
    dv_corta_dias: int
    umbral_mencion: int  # de umbral_mencion a umbral - 1: «mención»; desde umbral: «señal»
    distancia_desde: dict[int, int]  # distancia de edición → largo mínimo de la etiqueta oficial


@dataclass(frozen=True)
class Catalogo:
    marcas: tuple[Marca, ...]
    inexistentes: tuple[Inexistente, ...]
    engano: frozenset[str]
    tlds_abusados: frozenset[str]
    plataformas: frozenset[str]
    oficiales_gobierno: frozenset[str]
    sufijos_oficiales: frozenset[str]
    estados: tuple[Estado, ...]
    servicios_estatales: frozenset[str]
    marca_estructura_gob: str
    marca_estatal: str
    reglas: Reglas
    confusables: dict[str, str]
    version: str
    oficiales: frozenset[str]  # todos los dominios oficiales juntos (marcas, gobierno y estados), para es_oficial


def _falla(archivo: str, mensaje: str) -> CatalogoInvalido:
    return CatalogoInvalido(f"{archivo}: {mensaje}")


def _yaml(directorio: Path, archivo: str) -> dict:
    try:
        datos = yaml.safe_load((directorio / archivo).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise _falla(archivo, f"no se pudo leer ({e})") from e
    if not isinstance(datos, dict):
        raise _falla(archivo, "se esperaba un mapa en la raíz")
    return datos


def _lista(directorio: Path, archivo: str) -> list[str]:
    """Un valor por línea; lo que sigue a `#` es comentario."""
    try:
        texto = (directorio / archivo).read_text(encoding="utf-8")
    except OSError as e:
        raise _falla(archivo, f"no se pudo leer ({e})") from e
    return [limpia for linea in texto.splitlines() if (limpia := linea.split("#", 1)[0].strip())]


def _dominio_normalizado(archivo: str, donde: str, dominio: object) -> str:
    if not isinstance(dominio, str) or normalizar_san(dominio) != dominio:
        raise _falla(archivo, f"{donde}: el dominio {dominio!r} no está normalizado (minúsculas, ASCII, sin esquema)")
    return dominio


def _tupla(archivo: str, donde: str, valor: object) -> tuple[str, ...]:
    if valor is None:
        return ()
    if not isinstance(valor, list) or not all(isinstance(v, str) for v in valor):
        raise _falla(archivo, f"{donde}: se esperaba una lista de textos")
    return tuple(valor)


def _marcas(datos: dict) -> tuple[Marca, ...]:
    archivo = "marcas.yaml"
    marcas, duenos = [], {}
    for crudo in datos.get("marcas") or []:
        id_ = crudo.get("id")
        if not isinstance(id_, str) or not id_:
            raise _falla(archivo, f"marca sin id: {crudo!r}")
        if any(m.id == id_ for m in marcas):
            raise _falla(archivo, f"la marca {id_!r} aparece dos veces")
        donde = f"marca {id_!r}"
        m = Marca(
            id=id_,
            nombre=str(crudo.get("nombre", id_)),
            sector=str(crudo.get("sector", "")),
            oficiales=tuple(_dominio_normalizado(archivo, donde, o) for o in _tupla(archivo, donde, crudo.get("oficiales"))),
            nombres=_tupla(archivo, donde, crudo.get("nombres")),
            cortos=_tupla(archivo, donde, crudo.get("cortos")),
            contexto=_tupla(archivo, donde, crudo.get("contexto")),
            no_confundir=_tupla(archivo, donde, crudo.get("no_confundir")),
        )
        for nombre in m.nombres:
            if not _NOMBRE.match(nombre) or sum(c.isalpha() for c in nombre) < LETRAS_MINIMAS:
                raise _falla(archivo, f"{donde}: el nombre {nombre!r} debe tener al menos {LETRAS_MINIMAS} letras "
                                      "(minúsculas, dígitos o guiones); si es más corto o choca, va en `cortos`")
        for palabra in (*m.cortos, *m.contexto, *m.no_confundir):
            if not _PALABRA.match(palabra):
                raise _falla(archivo, f"{donde}: {palabra!r} debe ser una sola palabra en minúsculas, sin separadores")
        if m.cortos and not m.contexto:
            raise _falla(archivo, f"{donde}: tiene cortos {list(m.cortos)} pero no tiene `contexto`")
        for palabra in m.no_confundir:
            if palabra in (*m.nombres, *m.cortos):
                raise _falla(archivo, f"{donde}: {palabra!r} es palabra de identidad, no puede ir en `no_confundir`")
        for palabra in (*m.nombres, *m.cortos):
            if palabra in duenos and duenos[palabra] != id_:
                raise _falla(archivo, f"la palabra de identidad {palabra!r} es de {duenos[palabra]!r} y de {id_!r}")
            duenos[palabra] = id_
        marcas.append(m)
    if not marcas:
        raise _falla(archivo, "no hay marcas")
    return tuple(marcas)


def _inexistentes(datos: dict, ids: set[str]) -> tuple[Inexistente, ...]:
    archivo = "marcas.yaml"
    salida = []
    for crudo in datos.get("inexistentes") or []:
        etiqueta, marca, verificado = crudo.get("etiqueta"), crudo.get("marca"), crudo.get("verificado")
        if not isinstance(etiqueta, str) or not _PALABRA.match(etiqueta):
            raise _falla(archivo, f"inexistente {etiqueta!r}: la etiqueta debe ser una palabra sin separadores")
        if marca not in ids:
            raise _falla(archivo, f"inexistente {etiqueta!r}: la marca {marca!r} no está en el catálogo")
        if not isinstance(verificado, date):
            raise _falla(archivo, f"inexistente {etiqueta!r}: falta la fecha `verificado` (AAAA-MM-DD)")
        salida.append(Inexistente(etiqueta, marca, verificado))
    return tuple(salida)


def _estados(datos: dict) -> tuple[Estado, ...]:
    archivo = "estados.yaml"
    estados = []
    for crudo in datos.get("estados") or []:
        clave = crudo.get("clave")
        if not isinstance(clave, str) or not _CLAVE.match(clave) or any(e.clave == clave for e in estados):
            raise _falla(archivo, f"clave INEGI inválida o repetida: {clave!r}")
        donde = f"estado {clave}"
        tokens_ = _tupla(archivo, donde, crudo.get("tokens"))
        for t in tokens_:
            if not _PALABRA.match(t):
                raise _falla(archivo, f"{donde}: el token {t!r} debe ser una sola palabra sin separadores")
        oficiales = tuple(_dominio_normalizado(archivo, donde, o) for o in _tupla(archivo, donde, crudo.get("oficiales")))
        estados.append(Estado(clave, str(crudo.get("nombre", clave)), tokens_, oficiales))
    return tuple(estados)


def _reglas(datos: dict) -> Reglas:
    archivo = "reglas.yaml"
    pesos = datos.get("pesos") or {}
    conocidas = set(REGLAS_IDENTIDAD) | set(REGLAS_APOYO)
    for regla in pesos:
        if regla not in conocidas:
            raise _falla(archivo, f"peso de una regla desconocida: {regla!r}")
    for regla in sorted(conocidas - set(pesos)):
        raise _falla(archivo, f"falta el peso de la regla {regla!r} (usa 0 para apagarla)")
    for regla, peso in pesos.items():
        if not isinstance(peso, int) or peso < 0:
            raise _falla(archivo, f"el peso de {regla!r} debe ser un entero ≥ 0")
    enteros = {}
    for campo in ("umbral", "engano_max", "dv_corta_dias", "umbral_mencion"):
        valor = datos.get(campo)
        if not isinstance(valor, int) or valor < 0:
            raise _falla(archivo, f"{campo!r} debe ser un entero ≥ 0")
        enteros[campo] = valor
    if enteros["umbral_mencion"] > enteros["umbral"]:
        raise _falla(archivo, "'umbral_mencion' no puede pasar el umbral (igual al umbral: sin nivel «mención»)")
    distancia = datos.get("distancia_desde")
    if (not isinstance(distancia, dict) or not distancia
            or not all(isinstance(d, int) and d >= 1 and isinstance(n, int) and n >= 1 for d, n in distancia.items())
            or [distancia[d] for d in sorted(distancia)] != sorted(distancia.values())):
        raise _falla(archivo, "'distancia_desde' debe mapear distancias ≥ 1 a largos ≥ 1 que no bajan al subir "
                              f"la distancia, como {{1: 5, 2: 10}}; no {distancia!r}")
    version = datos.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise _falla(archivo, f"`version` debe ser un texto como \"0.1.0\", no {version!r}")
    return Reglas(version=version, pesos=dict(pesos), distancia_desde=dict(distancia), **enteros)


def _plataformas(directorio: Path) -> frozenset[str]:
    salida = set()
    for p in _lista(directorio, "plataformas.txt"):
        base = p[:-2] if p.endswith(".*") else p
        _dominio_normalizado("plataformas.txt", "plataforma", base)
        salida.add(p)
    return frozenset(salida)


def _huella(directorio: Path) -> str:
    h = sha256()
    rutas = [directorio / a for a in ARCHIVOS_DEL_EQUIPO] + [ESTATICOS / "confusables.txt", PSL]
    for ruta in rutas:
        h.update(ruta.name.encode() + b"\0" + ruta.read_bytes() + b"\0")
    return h.hexdigest()[:8]


def cargar_catalogo(directorio: Path = ESTATICOS) -> Catalogo:
    """Lee y valida el catálogo. Lanza CatalogoInvalido con el archivo y la entrada que fallan."""
    marcas_yaml = _yaml(directorio, "marcas.yaml")
    estados_yaml = _yaml(directorio, "estados.yaml")
    marcas = _marcas(marcas_yaml)
    ids = {m.id for m in marcas}
    for campo in ("marca_estructura_gob", "marca_estatal"):
        if marcas_yaml.get(campo) not in ids:
            raise _falla("marcas.yaml", f"{campo}: la marca {marcas_yaml.get(campo)!r} no está en el catálogo")
    estados = _estados(estados_yaml)
    oficiales_gobierno = frozenset(_dominio_normalizado("oficiales_gobierno.txt", "portal", d)
                                   for d in _lista(directorio, "oficiales_gobierno.txt"))
    sufijos = frozenset(_dominio_normalizado("marcas.yaml", "sufijos_oficiales", s)
                        for s in _tupla("marcas.yaml", "sufijos_oficiales", marcas_yaml.get("sufijos_oficiales")))
    reglas = _reglas(_yaml(directorio, "reglas.yaml"))
    return Catalogo(
        marcas=marcas,
        inexistentes=_inexistentes(marcas_yaml, ids),
        engano=frozenset(_tupla("marcas.yaml", "engano", marcas_yaml.get("engano"))),
        tlds_abusados=frozenset(_tupla("marcas.yaml", "tlds_abusados", marcas_yaml.get("tlds_abusados"))),
        plataformas=_plataformas(directorio),
        oficiales_gobierno=oficiales_gobierno,
        sufijos_oficiales=sufijos,
        estados=estados,
        servicios_estatales=frozenset(_tupla("estados.yaml", "servicios_estatales",
                                             estados_yaml.get("servicios_estatales"))),
        marca_estructura_gob=marcas_yaml["marca_estructura_gob"],
        marca_estatal=marcas_yaml["marca_estatal"],
        reglas=reglas,
        confusables=cargar_confusables(ESTATICOS / "confusables.txt"),
        version=f"{reglas.version}+{_huella(directorio)}",
        oficiales=frozenset([o for m in marcas for o in m.oficiales] + [o for e in estados for o in e.oficiales])
        | oficiales_gobierno | sufijos,
    )


def es_oficial(fqdn: str, cat: Catalogo) -> bool:
    """True si el nombre es un dominio oficial o un subdominio de uno (incluye todo *.gob.mx)."""
    etiquetas = fqdn.split(".")
    return any(".".join(etiquetas[i:]) in cat.oficiales for i in range(len(etiquetas)))


@dataclass(frozen=True)
class FilaDns:
    nombre: str
    tipo: str  # "marca", "estado", "gobierno" o "inexistente"
    esperado: bool  # True: debe resolver
    obtenido: bool

    @property
    def ok(self) -> bool:
        return self.esperado == self.obtenido


def _resuelve(nombre: str) -> bool:
    """True si el nombre o su www resuelven. Solo se usa con nombres del catálogo."""
    for candidato in (nombre, f"www.{nombre}"):
        try:
            socket.getaddrinfo(candidato, None)
            return True
        except (socket.gaierror, UnicodeError, OSError):
            continue
    return False


def verificar_dns(cat: Catalogo, resuelve: Callable[[str], bool] = _resuelve) -> list[FilaDns]:
    """Cada oficial debe resolver; cada inexistente (`<etiqueta>.gob.mx`) no."""
    nombres: dict[str, tuple[str, bool]] = {}
    for m in cat.marcas:
        for o in m.oficiales:
            nombres.setdefault(o, ("marca", True))
    for e in cat.estados:
        for o in e.oficiales:
            nombres.setdefault(o, ("estado", True))
    for o in sorted(cat.oficiales_gobierno):
        nombres.setdefault(o, ("gobierno", True))
    for i in cat.inexistentes:
        nombres.setdefault(f"{i.etiqueta}.gob.mx", ("inexistente", False))
    return [FilaDns(n, tipo, esperado, resuelve(n)) for n, (tipo, esperado) in nombres.items()]


def _reporte_dns(filas: list[FilaDns], cat: Catalogo, fecha: str) -> str:
    diferencias = [f for f in filas if not f.ok]
    lineas = [
        f"# Verificación DNS del catálogo ({fecha})",
        "",
        f"Catálogo `{cat.version}`. Se resolvió cada dominio oficial (o su `www.`) y cada oficial inexistente bajo",
        "`gob.mx`, con el resolvedor del sistema. Solo nombres del catálogo; ningún nombre del stream.",
        "",
        f"- Nombres revisados: {len(filas)}",
        f"- Como se esperaba: {len(filas) - len(diferencias)}",
        f"- Diferencias: {len(diferencias)}",
        "",
        "| Nombre | Tipo | Esperado | Obtenido |",
        "|---|---|---|---|",
    ]
    texto = {True: "resuelve", False: "no resuelve"}
    for f in diferencias + [f for f in filas if f.ok]:
        marca = "" if f.ok else " **≠**"
        lineas.append(f"| `{f.nombre}` | {f.tipo} | {texto[f.esperado]} | {texto[f.obtenido]}{marca} |")
    return "\n".join(lineas) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description="Valida el catálogo del detector.")
    args.add_argument("--verificar-dns", action="store_true", help="resuelve los oficiales y los inexistentes")
    opciones = args.parse_args(argv)
    cat = cargar_catalogo()
    print(f"catálogo {cat.version}: {len(cat.marcas)} marcas, {len(cat.estados)} estados, "
          f"{len(cat.oficiales_gobierno)} portales de gobierno, {len(cat.plataformas)} plataformas")
    if not opciones.verificar_dns:
        return 0
    filas = verificar_dns(cat)
    fecha = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    RESULTADOS.mkdir(parents=True, exist_ok=True)
    salida = RESULTADOS / f"{fecha}-oficiales-dns.md"
    salida.write_text(_reporte_dns(filas, cat, fecha))
    diferencias = [f for f in filas if not f.ok]
    print(f"{len(filas)} nombres, {len(diferencias)} diferencias → {salida.relative_to(RAIZ)}")
    for f in diferencias:
        print(f"  {f.nombre} ({f.tipo}): se esperaba {'que resolviera' if f.esperado else 'NXDOMAIN'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
