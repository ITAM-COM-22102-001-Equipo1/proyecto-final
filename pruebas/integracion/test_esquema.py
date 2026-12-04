TABLAS_PLAN_1 = {"entradas", "por_dominio", "gob_mx", "conteos_bucket", "checkpoints", "migraciones"}
TABLAS = TABLAS_PLAN_1 | {"senales", "llaves_senal"}
# Valores del perfil de desarrollo (init_db --ttl 7200 --gc-grace 3600)
TTL_DEV, GC_GRACE_DEV = 7200, 3600


def _tablas(sesion):
    filas = sesion.execute("SELECT table_name, default_time_to_live, gc_grace_seconds, compaction "
                           "FROM system_schema.tables WHERE keyspace_name = 'ct'")
    return {f.table_name: f for f in filas}


def test_datacenter_es_dc1(sesion_admin):
    assert sesion_admin.execute("SELECT data_center FROM system.local").one().data_center == "dc1"


def test_tablas_del_plan_1_y_del_plan_2(sesion_admin):
    assert set(_tablas(sesion_admin)) == TABLAS


def test_sin_tabla_certificates(sesion_admin):  # D9
    assert "certificates" not in _tablas(sesion_admin)


def test_tablas_con_ttl_usan_twcs(sesion_admin):
    tablas = _tablas(sesion_admin)
    for nombre in ("entradas", "por_dominio"):
        t = tablas[nombre]
        assert t.default_time_to_live == TTL_DEV
        assert t.gc_grace_seconds == GC_GRACE_DEV
        assert t.compaction["class"].endswith("TimeWindowCompactionStrategy")
        assert t.compaction["compaction_window_unit"] == "HOURS"
        assert t.compaction["compaction_window_size"] == "1"


def test_tablas_permanentes_sin_ttl(sesion_admin):
    tablas = _tablas(sesion_admin)
    for nombre in ("gob_mx", "conteos_bucket", "senales", "llaves_senal"):
        assert tablas[nombre].default_time_to_live == 0
        assert tablas[nombre].compaction["class"].endswith("UnifiedCompactionStrategy")


def test_por_dominio_ordena_por_not_before_desc(sesion_admin):  # D8
    columnas = {c.column_name: c for c in sesion_admin.execute(
        "SELECT column_name, kind, clustering_order, position FROM system_schema.columns "
        "WHERE keyspace_name = 'ct' AND table_name = 'por_dominio'")}
    claves = {n: (c.kind, c.position, c.clustering_order) for n, c in columnas.items() if c.kind != "regular"}
    assert claves == {"dominio_registrado": ("partition_key", 0, "none"), "not_before": ("clustering", 0, "desc"),
                      "tbs_sha256": ("clustering", 1, "asc")}


def _claves(sesion, tabla):
    columnas = sesion.execute("SELECT column_name, kind, clustering_order, position FROM system_schema.columns "
                              "WHERE keyspace_name = 'ct' AND table_name = %s", (tabla,))
    return {c.column_name: (c.kind, c.position, c.clustering_order) for c in columnas if c.kind != "regular"}


def test_senales_por_marca_y_lo_mas_reciente_primero(sesion_admin):
    assert _claves(sesion_admin, "senales") == {"marca": ("partition_key", 0, "none"),
                                                "detectado_en": ("clustering", 0, "desc"),
                                                "dominio": ("clustering", 1, "asc")}
    assert _claves(sesion_admin, "llaves_senal") == {"spki_sha256": ("partition_key", 0, "none"),
                                                     "dominio": ("clustering", 0, "asc"),
                                                     "tbs_sha256": ("clustering", 1, "asc")}
