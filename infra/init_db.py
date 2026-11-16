"""Prepara Cassandra: superusuario propio, keyspace `ct`, migraciones, TTL y roles. Es idempotente.

    uv run --env-file .env python infra/init_db.py --rf 1 --ttl 7200 --gc-grace 3600   # solo en la Mac
    uv run --env-file .env python infra/init_db.py --rf 3                              # solo en la VM

Nunca baja el RF ni pide más réplicas que nodos: el comando de una máquina corrido en la otra se detiene.

Orden (spec, sección 5.2, y revisión del 16-nov, cambio [16]):
 1. Intenta entrar como admin_huella; si entra, salta al paso 7.
 2. Entra como cassandra/cassandra, reintentando mientras el nodo arranca.
 3. Verifica que el datacenter sea dc1.
 4. Sube system_auth al RF pedido.
 5. Con RF > 1, relee la fila de cassandra en ALL para no crear el superusuario sobre una réplica vieja.
 6. Crea admin_huella y reconecta con él.
 7. Desactiva cassandra/cassandra.
 8. Crea el keyspace y aplica las migraciones pendientes.
 9. Ajusta el TTL de las tablas que lo tienen.
10. Crea o actualiza los roles y sus permisos.
11. Verifica que existan todas las tablas.
"""

import argparse
import contextlib
import logging
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))  # se corre como script: así encuentra el paquete `ingesta`

from cassandra import AuthenticationFailed, ConsistencyLevel  # noqa: E402
from cassandra.cluster import NoHostAvailable, Session  # noqa: E402
from cassandra.query import SimpleStatement  # noqa: E402

from ingesta.conexion import DATACENTER, conectar  # noqa: E402

MIGRACIONES = RAIZ / "infra" / "cql"
ESPERA_ARRANQUE = 180  # segundos
ROLES = {  # rol → (variable con su contraseña, permisos sobre el keyspace ct)
    "ingestor": ("CASS_INGESTOR_PASS", ["MODIFY", "SELECT"]),
    "analista": ("CASS_ANALISTA_PASS", ["SELECT"]),
    "ct_admin": ("CASS_CTADMIN_PASS", ["ALL PERMISSIONS"]),
}


class ErrorDeAcceso(Exception):
    """Cassandra respondió, pero rechazó las credenciales."""


def secreto(nombre: str) -> str:
    valor = os.environ.get(nombre)
    if not valor:
        sys.exit(f"Falta {nombre} en el entorno: corre con `uv run --env-file .env python infra/init_db.py`.")
    return valor


@contextlib.contextmanager
def _sin_ruido_del_driver():
    """Los intentos de login que fallan a propósito no deben llenar la salida de errores del driver."""
    logger = logging.getLogger("cassandra")
    nivel = logger.level
    logger.setLevel(logging.CRITICAL)
    try:
        yield
    finally:
        logger.setLevel(nivel)


def entrar(usuario: str, password: str, *, reintentar_credenciales: bool = False) -> Session:
    """Conecta reintentando cada 2 s mientras el nodo no responde (hasta ESPERA_ARRANQUE).

    Si el servidor rechaza las credenciales lanza ErrorDeAcceso, salvo con `reintentar_credenciales`:
    en el primer arranque hay ~10 s en los que cassandra/cassandra todavía no existe.
    """
    limite = time.monotonic() + ESPERA_ARRANQUE
    while True:
        try:
            with _sin_ruido_del_driver():
                return conectar(usuario, password)
        except NoHostAvailable as e:
            rechazos = [str(x) for x in e.errors.values() if isinstance(x, AuthenticationFailed)]
            if rechazos and (not reintentar_credenciales or "not permitted to log in" in rechazos[0]):
                raise ErrorDeAcceso(rechazos[0]) from None
            if time.monotonic() >= limite:
                raise
            time.sleep(2)


def replicacion(rf: int) -> str:
    return f"{{'class': 'NetworkTopologyStrategy', '{DATACENTER}': {rf}}}"


def validar_rf(pedido: int, actual: int, nodos: int) -> None:
    """init_db nunca baja el RF ni pide más réplicas que nodos (revisión de la Tarea 3).

    Cassandra 5.0.9 deja bajar el RF sin aviso: correr en la VM el comando de la Mac (--rf 1) dejaría
    producción con una sola réplica. Y con más réplicas que nodos, system_auth se queda sin quórum.
    """
    if pedido > nodos:
        sys.exit(f"--rf {pedido} con {nodos} nodo(s): system_auth quedaría sin quórum (en la Mac es --rf 1).")
    if pedido < actual:
        sys.exit(f"init_db no baja el RF (actual {actual}, pedido {pedido}): ¿es el comando de la otra máquina?")


def rf_actual(sesion: Session, keyspace: str) -> int:
    """RF del keyspace en dc1 (o el de SimpleStrategy en un nodo nuevo); 0 si el keyspace no existe."""
    fila = sesion.execute("SELECT replication FROM system_schema.keyspaces WHERE keyspace_name = %s", (keyspace,)).one()
    if fila is None:
        return 0
    return int(fila.replication.get(DATACENTER) or fila.replication.get("replication_factor") or 0)


def nodos_del_cluster(sesion: Session) -> int:
    return 1 + len(list(sesion.execute("SELECT peer FROM system.peers")))


def ajustar_replicacion(sesion: Session, keyspace: str, rf: int) -> None:
    """ALTER solo si cambia: repetir init_db con un nodo detenido no debe fallar por un ALTER innecesario."""
    validar_rf(rf, max(rf_actual(sesion, "system_auth"), rf_actual(sesion, "ct")), nodos_del_cluster(sesion))
    if rf_actual(sesion, keyspace) != rf:
        sesion.execute(f"ALTER KEYSPACE {keyspace} WITH replication = {replicacion(rf)}")


def sentencias(cql: str) -> list[str]:
    sin_comentarios = "\n".join(linea for linea in cql.splitlines() if not linea.strip().startswith("--"))
    return [s.strip() for s in sin_comentarios.split(";") if s.strip()]


def tablas_definidas() -> set[str]:
    nombres = {"migraciones"}
    for archivo in MIGRACIONES.glob("[0-9][0-9][0-9]_*.cql"):
        nombres |= set(re.findall(r"CREATE TABLE IF NOT EXISTS ct\.(\w+)", archivo.read_text()))
    return nombres


def preparar_superusuario(rf: int) -> Session:
    """Pasos 1 a 7. Devuelve una sesión como admin_huella."""
    admin_pass = secreto("CASS_ADMIN_PASS")
    try:
        sesion = entrar("admin_huella", admin_pass)
        print("admin_huella ya existe: se salta la creación del superusuario.")
    except ErrorDeAcceso:
        try:
            sesion = entrar("cassandra", "cassandra", reintentar_credenciales=True)
        except ErrorDeAcceso as e:
            sys.exit(f"No se pudo entrar como admin_huella ni como cassandra ({e}). Revisa CASS_ADMIN_PASS.")
        verificar_datacenter(sesion)
        ajustar_replicacion(sesion, "system_auth", rf)
        if rf > 1:
            releer_rol_cassandra(sesion)
        sesion.execute(
            "CREATE ROLE IF NOT EXISTS admin_huella WITH PASSWORD = %s AND SUPERUSER = true AND LOGIN = true",
            (admin_pass,),
        )
        sesion.cluster.shutdown()
        sesion = entrar("admin_huella", admin_pass, reintentar_credenciales=True)
        print("admin_huella creado.")
    verificar_datacenter(sesion)
    ajustar_replicacion(sesion, "system_auth", rf)
    sesion.execute("ALTER ROLE cassandra WITH SUPERUSER = false AND LOGIN = false")
    print("cassandra/cassandra desactivado.")
    return sesion


def verificar_datacenter(sesion: Session) -> None:
    dc = sesion.execute("SELECT data_center FROM system.local").one().data_center
    if dc != DATACENTER:
        sys.exit(f"El datacenter se llama {dc!r}, no {DATACENTER!r}: revisa el snitch del Dockerfile y borra el volumen.")


def releer_rol_cassandra(sesion: Session) -> None:
    consulta = SimpleStatement("SELECT * FROM system_auth.roles WHERE role = 'cassandra'",
                               consistency_level=ConsistencyLevel.ALL)
    ultimo: Exception | None = None
    for intento in range(5):
        try:
            sesion.execute(consulta)
            return
        except Exception as e:  # noqa: BLE001 - se reintenta y, al final, se reporta el error real
            ultimo = e
            time.sleep(2 * (intento + 1))
    sys.exit(f"No se pudo leer system_auth en ALL ({ultimo}): si falta un nodo, levántalo; si no, corre "
             "`nodetool repair -full system_auth` y repite init_db.")


def aplicar_migraciones(sesion: Session, rf: int) -> None:
    """Paso 8."""
    validar_rf(rf, max(rf_actual(sesion, "system_auth"), rf_actual(sesion, "ct")), nodos_del_cluster(sesion))
    sesion.execute(f"CREATE KEYSPACE IF NOT EXISTS ct WITH replication = {replicacion(rf)}")
    ajustar_replicacion(sesion, "ct", rf)
    sesion.execute("CREATE TABLE IF NOT EXISTS ct.migraciones (nombre text PRIMARY KEY, aplicada timestamp)")
    aplicadas = {f.nombre for f in sesion.execute("SELECT nombre FROM ct.migraciones")}
    for archivo in sorted(MIGRACIONES.glob("[0-9][0-9][0-9]_*.cql")):
        if archivo.name in aplicadas:
            continue
        for sentencia in sentencias(archivo.read_text()):
            sesion.execute(sentencia)
        sesion.execute("INSERT INTO ct.migraciones (nombre, aplicada) VALUES (%s, %s)",
                       (archivo.name, datetime.now(timezone.utc)))
        print(f"Migración aplicada: {archivo.name}")


def ajustar_ttl(sesion: Session, ttl: int, gc_grace: int) -> None:
    """Paso 9: solo toca las tablas que ya tienen TTL (las crudas)."""
    filas = sesion.execute("SELECT table_name, default_time_to_live, gc_grace_seconds "
                           "FROM system_schema.tables WHERE keyspace_name = 'ct'")
    for t in filas:
        if t.default_time_to_live > 0 and (t.default_time_to_live, t.gc_grace_seconds) != (ttl, gc_grace):
            sesion.execute(f"ALTER TABLE ct.{t.table_name} WITH default_time_to_live = {ttl} "
                           f"AND gc_grace_seconds = {gc_grace}")
            print(f"TTL de ct.{t.table_name}: {ttl} s (gc_grace {gc_grace} s)")


def _password_vigente(rol: str, password: str) -> bool:
    try:
        with _sin_ruido_del_driver():
            conectar(rol, password).cluster.shutdown()
        return True
    except NoHostAvailable:
        return False


def aplicar_roles(sesion: Session) -> None:
    """Paso 10: crea cada rol con la contraseña del .env (o la actualiza si cambió) y le da sus permisos.

    Cassandra 5.0 rechaza dos cambios de contraseña del mismo rol en menos de 5 s, así que la
    contraseña solo se toca cuando hace falta: al crear el rol o si la del .env ya no sirve para entrar.
    """
    for rol, (variable, permisos) in ROLES.items():
        password = secreto(variable)
        existe = sesion.execute("SELECT role FROM system_auth.roles WHERE role = %s", (rol,)).one()
        if not existe:
            sesion.execute(f"CREATE ROLE {rol} WITH PASSWORD = %s AND LOGIN = true", (password,))
        elif not _password_vigente(rol, password):
            sesion.execute(f"ALTER ROLE {rol} WITH PASSWORD = %s AND LOGIN = true", (password,))
            print(f"Contraseña de {rol} actualizada desde el .env.")
        for permiso in permisos:
            sesion.execute(f"GRANT {permiso} ON KEYSPACE ct TO {rol}")
    print("Roles listos: " + ", ".join(ROLES))


def verificar_tablas(sesion: Session) -> None:
    """Paso 11."""
    existentes = {f.table_name for f in sesion.execute(
        "SELECT table_name FROM system_schema.tables WHERE keyspace_name = 'ct'")}
    faltan = tablas_definidas() - existentes
    if faltan:
        sys.exit(f"Faltan tablas en ct: {sorted(faltan)}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rf", type=int, required=True, choices=[1, 2, 3], help="factor de replicación")
    parser.add_argument("--ttl", type=int, default=86400, help="TTL de las tablas crudas, en segundos")
    parser.add_argument("--gc-grace", type=int, default=10800, help="gc_grace_seconds de las tablas crudas")
    args = parser.parse_args(argv)
    if args.ttl <= 0 or args.gc_grace <= 0:
        parser.error("--ttl y --gc-grace deben ser mayores a 0")

    sesion = preparar_superusuario(args.rf)
    try:
        aplicar_migraciones(sesion, args.rf)
        ajustar_ttl(sesion, args.ttl, args.gc_grace)
        aplicar_roles(sesion)
        verificar_tablas(sesion)
    finally:
        sesion.cluster.shutdown()
    print("Listo.")
    if args.rf > 1:
        print("Falta en cada nodo: docker compose exec <nodo> nodetool repair -full system_auth")


if __name__ == "__main__":
    main()
