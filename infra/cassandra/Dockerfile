# Imagen de Cassandra del proyecto: la oficial 5.0.9 con autenticación, autorización,
# topología con nombre de datacenter (dc1) y límites de memoria y disco para una VM chica.
FROM cassandra:5.0.9
# -E es obligatorio: en BRE "#?" es literal. concurrent_compactors, commitlog_total_space,
# file_cache_size, networking_cache_size y partition_size_warn_threshold vienen comentadas en el
# yaml de 5.0.9. Esa última es la alarma de partición grande (D8b): mide cada SSTable por separado.
# La guarda exige que cada línea quede exactamente una vez: 5.0.9 acepta claves duplicadas
# y se queda con la última, así que un reemplazo que no se aplicó fallaría en silencio.
RUN set -eux; y=/etc/cassandra/cassandra.yaml; \
    sed -i -E \
      -e 's/^authenticator:.*/authenticator: PasswordAuthenticator/' \
      -e 's/^authorizer:.*/authorizer: CassandraAuthorizer/' \
      -e 's/^endpoint_snitch:.*/endpoint_snitch: GossipingPropertyFileSnitch/' \
      -e 's/^#?[[:space:]]*concurrent_compactors:.*/concurrent_compactors: 1/' \
      -e 's/^#?[[:space:]]*commitlog_total_space:.*/commitlog_total_space: 1024MiB/' \
      -e 's/^#?[[:space:]]*file_cache_size:.*/file_cache_size: 64MiB/' \
      -e 's/^#?[[:space:]]*networking_cache_size:.*/networking_cache_size: 64MiB/' \
      -e 's/^#?[[:space:]]*partition_size_warn_threshold:.*/partition_size_warn_threshold: 100MiB/' \
      "$y"; \
    for l in 'authenticator: PasswordAuthenticator' 'authorizer: CassandraAuthorizer' \
             'endpoint_snitch: GossipingPropertyFileSnitch' 'concurrent_compactors: 1' \
             'commitlog_total_space: 1024MiB' 'file_cache_size: 64MiB' 'networking_cache_size: 64MiB' \
             'partition_size_warn_threshold: 100MiB'; do \
      test "$(grep -cx "$l" "$y")" -eq 1; \
    done
