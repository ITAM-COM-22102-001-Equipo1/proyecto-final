#!/bin/bash
# uso: probar_cfg.sh <sufijo> <pass> [args extra de docker run...]
n="spike-neo4j-cfg-$1"; pass="$2"; shift 2
docker rm -f "$n" >/dev/null 2>&1
docker run -d --name "$n" --memory 768m -e NEO4J_AUTH="neo4j/$pass" -e NEO4J_server_memory_heap_max__size=256m -e NEO4J_server_memory_pagecache_size=32m "$@" neo4j:5.26.33-community >/dev/null
for i in $(seq 1 40); do
  st=$(docker inspect -f '{{.State.Status}}' "$n")
  docker logs "$n" 2>&1 | grep -q 'Started\.' && break
  [ "$st" = "exited" ] && break
  sleep 2
done
st=$(docker inspect -f '{{.State.Status}} exit={{.State.ExitCode}}' "$n")
echo "== $n :: $st"
docker logs "$n" 2>&1 | grep -E 'ERROR|WARN|Unrecognized|deprecated|Invalid|minimum|read_only|read-only' | grep -v 'Anonymous' | cut -c1-300 | head -8
if [[ "$st" == running* ]]; then
  docker exec "$n" cypher-shell -u neo4j -p "$pass" --format plain "SHOW DATABASES YIELD name, access RETURN name, access" 2>&1 | tr '\n' ' '; echo
  docker exec "$n" cypher-shell -u neo4j -p "$pass" --format plain "CREATE (n:Prueba) RETURN count(n) AS creados" 2>&1 | tr '\n' ' '; echo
  docker exec "$n" sh -c 'grep -nE "read_only|server.jvm.additional|dbms.security.procedures" /var/lib/neo4j/conf/neo4j.conf | head -5; ls /var/lib/neo4j/conf/'
fi
docker rm -f "$n" >/dev/null 2>&1
