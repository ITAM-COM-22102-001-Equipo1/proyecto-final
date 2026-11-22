#!/bin/bash
# Imprime usage_usec (cgroup v2) de cada nodo: "nodo usec"
for c in spike-c3-cassandra-1 spike-c3-cassandra-2 spike-c3-cassandra-3; do
  echo "$c $(docker exec $c awk '/^usage_usec/{print $2}' /sys/fs/cgroup/cpu.stat 2>/dev/null || echo NA)"
done
