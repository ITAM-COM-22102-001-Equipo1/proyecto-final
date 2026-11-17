#!/bin/bash
# Muestrea cada $1 s (def. 5) la memoria/CPU de los nodos spike-c3 (cgroup v2 via docker exec)
# y el docker stats de TODOS los contenedores (para ver competencia de otros agentes).
INT=${1:-5}; OUT=${2:-/dev/stdout}
while true; do
  ts=$(date +%H:%M:%S)
  for c in spike-c3-cassandra-1 spike-c3-cassandra-2 spike-c3-cassandra-3; do
    st=$(docker inspect -f '{{.State.Status}}' $c 2>/dev/null) || continue
    [ "$st" = running ] || { echo -e "$ts\t$c\t$st" >> $OUT; continue; }
    docker exec $c bash -c 'cg=/sys/fs/cgroup; cur=$(cat $cg/memory.current); peak=$(cat $cg/memory.peak 2>/dev/null||echo 0); sw=$(cat $cg/memory.swap.current 2>/dev/null||echo 0); anon=$(awk "/^anon /{print \$2}" $cg/memory.stat); file=$(awk "/^file /{print \$2}" $cg/memory.stat); mx=$(awk "/^max /{print \$2}" $cg/memory.events); oom=$(awk "/^oom_kill /{print \$2}" $cg/memory.events); cpu=$(awk "/^usage_usec/{print \$2}" $cg/cpu.stat); echo "cur_mib=$((cur/1048576)) anon_mib=$((anon/1048576)) file_mib=$((file/1048576)) swap_mib=$((sw/1048576)) peak_mib=$((peak/1048576)) ev_max=$mx oom_kill=$oom cpu_usec=$cpu"' 2>/dev/null | sed "s/^/$ts\t$c\t/" >> $OUT
  done
  docker stats --no-stream --format "$ts\tSTATS\t{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}" >> $OUT 2>/dev/null
  docker exec spike-c3-cassandra-1 awk '/MemTotal|MemAvailable|SwapFree/{printf "%s=%dMiB ", $1, $2/1024} END{print ""}' /proc/meminfo 2>/dev/null | sed "s/^/$ts\tVM\t/" >> $OUT
  sleep $INT
done
