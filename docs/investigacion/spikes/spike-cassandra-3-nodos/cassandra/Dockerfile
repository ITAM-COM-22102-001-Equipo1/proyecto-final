FROM cassandra:5.0.9
# authenticator/authorizer son lineas simples en 5.0.9; concurrent_compactors viene COMENTADO
# ("# concurrent_compactors: 1") y endpoint_snitch es SimpleSnitch (DC = datacenter1).
# GossipingPropertyFileSnitch toma dc=dc1 / rack=rack1 de cassandra-rackdc.properties (valores por defecto).
# Los grep -qx hacen fallar el build si algun sed no aplico.
RUN set -eux; \
    y=/etc/cassandra/cassandra.yaml; \
    sed -i -E \
      -e 's/^authenticator:.*/authenticator: PasswordAuthenticator/' \
      -e 's/^authorizer:.*/authorizer: CassandraAuthorizer/' \
      -e 's/^#?[[:space:]]*concurrent_compactors:.*/concurrent_compactors: 1/' \
      -e 's/^endpoint_snitch:.*/endpoint_snitch: GossipingPropertyFileSnitch/' \
      "$y"; \
    grep -qx 'authenticator: PasswordAuthenticator' "$y"; \
    grep -qx 'authorizer: CassandraAuthorizer' "$y"; \
    grep -qx 'role_manager: CassandraRoleManager' "$y"; \
    grep -qx 'concurrent_compactors: 1' "$y"; \
    grep -qx 'endpoint_snitch: GossipingPropertyFileSnitch' "$y"; \
    grep -qx 'dc=dc1' /etc/cassandra/cassandra-rackdc.properties
