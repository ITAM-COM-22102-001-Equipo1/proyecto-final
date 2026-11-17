#!/bin/bash
# uso: muestrear_mem.sh <contenedor>  (escribe a stdout cada 0.5 s)
# columnas: epoch memory.current anon file inactive_file VmRSS_kB_java
docker exec "$1" sh -c 'pid=$(pgrep -f org.neo4j.server | head -1); while true; do t=$(date +%s.%N | cut -c1-14); cur=$(cat /sys/fs/cgroup/memory.current); anon=$(grep "^anon " /sys/fs/cgroup/memory.stat | cut -d" " -f2); file=$(grep "^file " /sys/fs/cgroup/memory.stat | cut -d" " -f2); inact=$(grep "^inactive_file " /sys/fs/cgroup/memory.stat | cut -d" " -f2); rss=$(grep VmRSS /proc/$pid/status | tr -s " " | cut -d" " -f2); echo "$t $cur $anon $file $inact $rss"; sleep 0.5; done'
