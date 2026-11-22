#!/bin/bash
# uso: probar_cfg2.sh <sufijo> <pass> [args extra de docker run...]
# Volumen nuevo -> primero arranque en escritura (inicializa), apagado limpio, luego arranque con la config a probar.
n="spike-neo4j-cfg-$1"; v="spike-neo4j-cfg-vol-$1"; pass="$2"; shift 2
docker rm -f "$n" >/dev/null 2>&1; docker volume rm "$v" >/dev/null 2>&1; docker volume create "$v" >/dev/null
base=(--memory 768m -v "$v":/data -e NEO4J_AUTH="neo4j/$pass" -e NEO4J_server_memory_heap_max__size=256m -e NEO4J_server_memory_pagecache_size=32m)
espera(){ for i in $(seq 1 40); do st=$(docker inspect -f '{{.State.Status}}' "$1"); docker logs "$1" 2>&1 | grep -q 'Started\.' && break; [ "$st" = exited ] && break; sleep 2; done; sleep 2; }
if [ -z "$SIN_INIT" ]; then
  docker run -d --name "$n" "${base[@]}" neo4j:5.26.33-community >/dev/null; espera "$n"
  docker stop -t 120 "$n" >/dev/null; docker rm "$n" >/dev/null
fi
docker run -d --name "$n" "${base[@]}" "$@" neo4j:5.26.33-community >/dev/null; espera "$n"
st=$(docker inspect -f '{{.State.Status}} exit={{.State.ExitCode}}' "$n"); echo "== $n :: $st"
docker logs "$n" 2>&1 | grep -iE 'error|unrecognized|deprecated|invalid|minimum|replaced|read_only' | grep -viE 'anonymous|routing table' | cut -c1-260 | head -6
if [[ "$st" == running* ]]; then
  docker exec "$n" cypher-shell -u neo4j -p "$pass" -d system --format plain "SHOW DATABASE neo4j YIELD access, currentStatus RETURN access, currentStatus" 2>&1 | tail -1
  docker exec "$n" cypher-shell -u neo4j -p "$pass" --format plain "CREATE (n:Prueba) RETURN count(n) AS creados" 2>&1 | tail -1 | cut -c1-150
  docker exec "$n" sh -c 'grep -iE "deprecated|replaced|migrat" /logs/debug.log | cut -c1-260 | head -3'
fi
docker rm -f "$n" >/dev/null 2>&1; docker volume rm "$v" >/dev/null 2>&1
