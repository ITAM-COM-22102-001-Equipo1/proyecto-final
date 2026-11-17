#!/bin/bash
# Un nodo con la memoria de PRODUCCION de la Tarea 7 (MAX_HEAP_SIZE=1200M, mem_limit 2g) y SIN swap
# (--memory-swap = --memory), como en una VM de Oracle sin swap. Mide anon/file y eventos OOM.
S=/private/tmp/claude-501/-Users-andrebutron-Code-datos-mexico-proyecto-bdnr/3e4de5de-dc6a-4bbf-bc56-1b12fb49baf9/scratchpad/revision/spike-cassandra-3-nodos
L=$S/logs/prod1.txt
M=$S/logs/prod1-memoria.tsv
: > $M
docker network create spike-c3-prodnet >/dev/null
docker volume create spike-c3-prod1-datos >/dev/null
docker events --filter container=spike-c3-prod1 --filter event=oom --filter event=die --format '{{.Time}} {{.Action}}' > $S/logs/prod1-eventos.txt 2>&1 &
EV=$!
echo "inicio $(date +%H:%M:%S)" > $L
docker run -d --name spike-c3-prod1 --network spike-c3-prodnet --memory 2g --memory-swap 2g \
  -e MAX_HEAP_SIZE=1200M -e HEAP_NEWSIZE=200M -v spike-c3-prod1-datos:/var/lib/cassandra \
  --health-cmd "bash -c '</dev/tcp/127.0.0.1/9042' || exit 1" --health-interval 15s \
  --health-start-period 300s --health-start-interval 3s spike-c3-cassandra:5.0.9 >/dev/null
docker run -d --name spike-c3-cliente-prod --network spike-c3-prodnet --memory 512m \
  -v $S/scripts:/scripts:ro -v $S/cql:/cql:ro --entrypoint sleep spike-c3-cliente:latest infinity >/dev/null
(
  while true; do
    ts=$(date +%H:%M:%S)
    docker exec spike-c3-prod1 bash -c 'cg=/sys/fs/cgroup; a=$(awk "/^anon /{print \$2}" $cg/memory.stat); f=$(awk "/^file /{print \$2}" $cg/memory.stat); t=$(awk "/^anon_thp /{print \$2}" $cg/memory.stat); echo "cur=$(( $(cat $cg/memory.current)/1048576 )) anon=$((a/1048576)) anon_thp=$((t/1048576)) file=$((f/1048576)) swap=$(( $(cat $cg/memory.swap.current)/1048576 )) $(grep -E "^(max|oom_kill) " $cg/memory.events | tr "\n" " ")"' 2>/dev/null | sed "s/^/$ts	/" >> $M
    sleep 3
  done
) &
SAMP=$!
t0=$(date +%s)
while true; do
  h=$(docker inspect -f '{{.State.Status}}/{{.State.Health.Status}}' spike-c3-prod1)
  [ "$h" = "running/healthy" ] && break
  case $h in exited*) break;; esac
  [ $(( $(date +%s) - t0 )) -gt 300 ] && break
  sleep 2
done
echo "arranque: $h tras $(( $(date +%s) - t0 )) s" >> $L
docker logs spike-c3-prod1 2>&1 | grep -oE '\-Xm[sx][0-9]+M|MaxDirectMemorySize=[0-9]+M' | sort -u | tr '\n' ' ' >> $L; echo >> $L
docker exec spike-c3-cliente-prod python /scripts/init_c3.py --rf 1 --orden corregido --hosts spike-c3-prod1 > $S/logs/prod1-init.txt 2>&1
echo "init rc=$? ($(tail -1 $S/logs/prod1-init.txt | cut -c1-60))" >> $L
sleep 30
echo "reposo: $(tail -1 $M)" >> $L
echo "--- carga sostenida 1500/s x 180 s $(date +%H:%M:%S)" >> $L
docker exec spike-c3-cliente-prod python /scripts/carga_c3.py escribir --filas 270000 --idx0 0 --tasa 1500 --hosts spike-c3-prod1 --etiqueta prod1-1500 >> $L 2>&1
echo "--- rafaga a velocidad maxima 150000 filas $(date +%H:%M:%S)" >> $L
docker exec spike-c3-cliente-prod python /scripts/carga_c3.py escribir --filas 150000 --idx0 300000 --hosts spike-c3-prod1 --etiqueta prod1-rafaga >> $L 2>&1
echo "--- flush + compactacion $(date +%H:%M:%S)" >> $L
docker exec spike-c3-prod1 nodetool flush ct >> $L 2>&1
docker exec spike-c3-prod1 nodetool compact ct >> $L 2>&1
sleep 10
echo "fin $(date +%H:%M:%S): estado=$(docker inspect -f '{{.State.Status}} OOMKilled={{.State.OOMKilled}} exit={{.State.ExitCode}}' spike-c3-prod1)" >> $L
kill $SAMP $EV 2>/dev/null
awk -F'\t' '{split($2,a," "); for(i in a){split(a[i],kv,"="); v[kv[1]]=kv[2]} if(v["anon"]>ma)ma=v["anon"]; if(v["cur"]>mc)mc=v["cur"]; if(v["anon_thp"]>mt)mt=v["anon_thp"]; n++} END{printf "RESUMEN muestras=%d anon_max=%dMiB cur_max=%dMiB anon_thp_max=%dMiB\n", n, ma, mc, mt}' $M >> $L
grep -E '^[0-9:]+	' $M | tail -1 | sed 's/^/ultima muestra: /' >> $L
echo "eventos docker: $(tr '\n' ' ' < $S/logs/prod1-eventos.txt)" >> $L
cat $L
