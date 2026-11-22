"""Configuración del nodo que fija infra/cassandra/Dockerfile. Es de solo lectura y se puede correr en la VM."""


def test_alarma_de_particion_grande_encendida_en_100_mib(sesion_admin):
    """D8b: el umbral de ~100 MB se mide por SSTable, igual que esta alarma, que en 5.0 viene apagada."""
    fila = sesion_admin.execute(
        "SELECT value FROM system_views.settings WHERE name = 'partition_size_warn_threshold'"
    ).one()
    assert fila.value == "100MiB"
