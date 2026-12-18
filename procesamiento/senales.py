"""Lectura de `senales` y `gob_mx`, limpieza del stream y cobertura desde `conteos_bucket` (Plan 3, Tarea 3).

Solo lectura, como `analista`. Cada consulta usa `%s` y lee por partición (una por marca o por log); `gob_mx` es
chica y se lee completa. Nunca `ALLOW FILTERING`: los filtros por columnas que no son clave se hacen aquí.
El driver devuelve fechas sin zona (en UTC); aquí salen con zona.
"""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime

from cassandra.query import SimpleStatement

from deteccion.tasa_base import _utc
from ingesta.dominios import normalizar_san

_COLUMNAS = ("marca, detectado_en, dominio, tbs_sha256, spki_sha256, score, evidencia, detector_version, sans, "
             "issuer_cn, validation_type, not_before, not_after, log_id, idx, estado, nivel_atribucion, nivel")


@dataclass(frozen=True)
class SenalCompleta:
    marca: str
    detectado_en: datetime  # el not_before del certificado
    dominio: str  # la clave del detector (clave_del_dominio)
    tbs_sha256: bytes
    spki_sha256: bytes | None
    score: int
    evidencia: dict[str, int]
    detector_version: str
    sans: tuple[str, ...]
    issuer_cn: str | None
    validation_type: str | None
    not_before: datetime | None
    not_after: datetime | None
    log_id: str
    idx: int
    estado: str | None
    nivel_atribucion: int
    nivel: str  # «senal» o «mencion»; nulo (reglas 0.1.0) cuenta como «senal»


def _sans(sans: Iterable[str] | None) -> tuple[str, ...]:
    """Normalizados y sin repetir. Uno que `normalizar_san` rechaza se queda como vino: `limpiar` lo cuenta."""
    return tuple(dict.fromkeys(normalizar_san(s) or s for s in sans or ()))


def leer_senales_completas(sesion, marcas: Iterable[str], desde: datetime | None = None,
                           hasta: datetime | None = None) -> list[SenalCompleta]:
    """Todas las filas de `senales` de cada marca, con `desde <= detectado_en < hasta`. Una consulta por partición."""
    salida = []
    for marca in marcas:
        consulta, parametros = f"SELECT {_COLUMNAS} FROM ct.senales WHERE marca = %s", [marca]
        if desde is not None:
            consulta, parametros = consulta + " AND detectado_en >= %s", parametros + [desde]
        if hasta is not None:
            consulta, parametros = consulta + " AND detectado_en < %s", parametros + [hasta]
        for f in sesion.execute(consulta, tuple(parametros)):
            salida.append(SenalCompleta(
                f.marca, _utc(f.detectado_en), f.dominio, f.tbs_sha256, f.spki_sha256, f.score, dict(f.evidencia or {}),
                f.detector_version, _sans(f.sans), f.issuer_cn, f.validation_type, _utc(f.not_before),
                _utc(f.not_after), f.log_id, f.idx, f.estado, f.nivel_atribucion, f.nivel or "senal"))
    return salida


def separar(filas: Iterable[SenalCompleta]) -> tuple[list[SenalCompleta], list[SenalCompleta]]:
    """(señales, menciones). Las menciones nunca entran al grafo, al WCC ni a un conteo de señales."""
    senales, menciones = [], []
    for f in filas:
        (menciones if f.nivel == "mencion" else senales).append(f)
    return senales, menciones


@dataclass
class Limpieza:
    filas: int = 0
    por_nivel: Counter = field(default_factory=Counter)
    por_version: Counter = field(default_factory=Counter)
    duplicados_tbs: int = 0
    san_descartados: int = 0
    fechas_invalidas: int = 0
    certs_plataforma: int = 0  # los llena quien arma las aristas (campanas): plataforma o exclusión
    certs_multiinquilino: int = 0


def limpiar(filas: Iterable[SenalCompleta]) -> tuple[list[SenalCompleta], Limpieza]:
    """Un renglón por certificado, para las aristas, y lo que se quitó.

    - Descarta las filas con `not_after < not_before`.
    - Colapsa por `tbs_sha256`: el mismo certificado puede venir en dos marcas o con dos dominios. Se queda el
      primero, salvo que sea mención y llegue una señal del mismo certificado. La salida no sirve para contar
      dominios ni marcas (eso se cuenta con `separar` sobre lo leído); sí para certificados y aristas.
    - Quita de `sans` lo que `normalizar_san` rechaza, contado una vez por certificado.
    """
    l = Limpieza()
    por_tbs: dict[bytes, SenalCompleta] = {}
    sin_tbs: list[SenalCompleta] = []
    for f in filas:
        l.filas += 1
        l.por_nivel[f.nivel] += 1
        l.por_version[f.detector_version] += 1
        if f.not_before is not None and f.not_after is not None and f.not_after < f.not_before:
            l.fechas_invalidas += 1
            continue
        if f.tbs_sha256 is None:
            sin_tbs.append(f)
            continue
        previa = por_tbs.get(f.tbs_sha256)
        if previa is None:
            por_tbs[f.tbs_sha256] = f
            continue
        l.duplicados_tbs += 1
        if previa.nivel == "mencion" and f.nivel != "mencion":
            por_tbs[f.tbs_sha256] = f  # conserva el lugar del primero
    salida = []
    for f in list(por_tbs.values()) + sin_tbs:
        validos = [s for x in f.sans if (s := normalizar_san(x)) is not None]
        l.san_descartados += len(f.sans) - len(validos)
        sans = tuple(dict.fromkeys(validos))
        salida.append(f if sans == f.sans else replace(f, sans=sans))
    return salida, l


# --- gob_mx ---------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class CertGobMx:
    dominio_registrado: str
    fqdn: str
    tbs_sha256: bytes
    sans: tuple[str, ...]
    not_before: datetime | None
    not_after: datetime | None
    issuer_dn: str | None
    issuer_cn: str | None
    validation_type: str | None
    log_id: str
    idx: int
    log_timestamp: datetime | None


def leer_gob_mx(sesion, desde: datetime | None = None, hasta: datetime | None = None) -> list[CertGobMx]:
    """Toda la tabla (es chica), de 1,000 en 1,000. Con `desde` y `hasta`, solo certificados con
    `desde <= not_before < hasta` (un `not_before` nulo queda fuera en cuanto hay un límite)."""
    consulta = SimpleStatement("SELECT dominio_registrado, fqdn, tbs_sha256, sans, not_before, not_after, issuer_dn, "
                               "issuer_cn, validation_type, log_id, idx, log_timestamp FROM ct.gob_mx", fetch_size=1000)
    salida = []
    for f in sesion.execute(consulta):
        not_before = _utc(f.not_before)
        if (desde is not None or hasta is not None) and not_before is None:
            continue
        if (desde is not None and not_before < desde) or (hasta is not None and not_before >= hasta):
            continue
        salida.append(CertGobMx(f.dominio_registrado, f.fqdn, f.tbs_sha256, _sans(f.sans), not_before,
                                _utc(f.not_after), f.issuer_dn, f.issuer_cn, f.validation_type, f.log_id, f.idx,
                                _utc(f.log_timestamp)))
    return salida


# --- cobertura ------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Cobertura:
    buckets: int
    esperados: int
    faltantes: int
    parse_errors: int
    por_emisor_log: Counter  # (log, organización, tipo) → entradas, de `por_emisor_tipo`


def cobertura(sesion, logs: Iterable[str], desde: datetime, hasta: datetime,
              inicios: Mapping[tuple[str, int], datetime] | None = None) -> Cobertura:
    """Suma los buckets completos de cada log con `desde <= ts_min < hasta`. Una consulta por partición (log).

    `inicios` trae el inicio real, ya revisado, de los buckets que tardaron más que el TTL de `entradas` en llenarse
    (`analisis/inicios_buckets.yaml`): su `ts_min` es el de la entrada más vieja que quedaba, no el de la primera.

    `por_emisor_tipo` tiene claves `organización|tipo`; la organización puede traer `|`, así que se corta en el
    último.
    """
    buckets = esperados = faltantes = parse_errors = 0
    por_emisor: Counter = Counter()
    for log in logs:
        filas = sesion.execute("SELECT log_id, bucket, esperados, faltantes, parse_errors, ts_min, por_emisor_tipo "
                               "FROM ct.conteos_bucket WHERE log_id = %s", (log,))
        for f in filas:
            ts_min = _utc(f.ts_min)
            if ts_min is not None and inicios:
                ts_min = min(ts_min, inicios.get((log, f.bucket), ts_min))
            if ts_min is None or not desde <= ts_min < hasta:
                continue
            buckets += 1
            esperados += f.esperados or 0
            faltantes += f.faltantes or 0
            parse_errors += f.parse_errors or 0
            for clave, n in (f.por_emisor_tipo or {}).items():
                organizacion, _, tipo = clave.rpartition("|")
                por_emisor[(log, organizacion, tipo)] += n
    return Cobertura(buckets, esperados, faltantes, parse_errors, por_emisor)
