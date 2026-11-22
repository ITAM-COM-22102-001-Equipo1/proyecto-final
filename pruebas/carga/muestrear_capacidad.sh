#!/usr/bin/env bash
# Compuerta de capacidad en la VM (cambio [11] de la revisión). Se corre desde la raíz del repo, con nohup:
#   nohup bash pruebas/carga/muestrear_capacidad.sh 60 > /dev/null 2>&1 &
#   nohup bash pruebas/carga/muestrear_capacidad.sh 60 --neo4j > /dev/null 2>&1 &   # con carga en Neo4j
# Cada minuto escribe una fila por contenedor y una del host en pruebas/resultados/<inicio>-capacidad-*.csv.
# En paralelo registra los eventos oom de Docker: con restart: unless-stopped, OOMKilled vuelve a false
# después del reinicio, así que un OOM real solo se ve en docker events, en memory.events y en RestartCount.
# Con --neo4j corre infra/neo4j/carga_wcc.cypher en los minutos 20 y 40; antes hay que cargar
# infra/neo4j/carga_sintetica.cypher en escritura y, al terminar, borrarlo con borrar_sintetica.cypher.
# Al final guarda en <base>-bloques.csv las líneas "bloque" de cada consumidor durante la corrida: con ellas
# el resumen cuenta los saltos de cada log y cuánto tarda el consumidor en drenarlos.
# Al terminar: uv run python pruebas/carga/resumir_capacidad.py pruebas/resultados/<inicio>-capacidad
set -uo pipefail
minutos="${1:-60}"
neo4j="${2:-}"
inicio="$(date -u +%Y-%m-%d-%H%MZ)"
desde="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
base="pruebas/resultados/${inicio}-capacidad"
contenedores="${base}-contenedores.csv"
host="${base}-host.csv"
oom="${base}-oom.log"

echo "minuto,ts,contenedor,cpu_pct,mem_uso,mem_pct,anon_bytes,oom,oom_kill,reinicios,iniciado" > "$contenedores"
echo "minuto,ts,us,sy,id,wa,st,mem_available_mb,swap_usado_mb,lag_elephant2027h1,lag_parcelyard2027h1" > "$host"
docker events --filter event=oom --format '{{.Time}} {{.Actor.Attributes.name}}' > "$oom" &
pid_eventos=$!
trap 'kill "$pid_eventos" 2>/dev/null' EXIT

ultimo_lag() {  # último lag de una línea "bloque" de los últimos 5 min; vacío si no hay (consumidor atorado)
  # 5 min > el mayor hueco entre checkpoints de elephant medido (184 s): un consumidor al día siempre tiene líneas.
  docker logs --since 5m --tail 200 "huella-consumidor-$1-1" 2>/dev/null | grep '"evento": "bloque"' | tail -1 \
    | grep -o '"lag": [0-9]*' | grep -o '[0-9]*$'
}

for ((m = 1; m <= minutos; m++)); do
  t0=$(date +%s)
  ts="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  docker stats --no-stream --format '{{.ID}},{{.Name}},{{.CPUPerc}},{{.MemUsage}},{{.MemPerc}}' | while IFS=, read -r id nombre cpu uso pct; do
    largo="$(docker inspect -f '{{.Id}}' "$id")"
    cg="/sys/fs/cgroup/system.slice/docker-${largo}.scope"
    anon="$(awk '$1 == "anon" {print $2}' "$cg/memory.stat" 2>/dev/null)"
    ev_oom="$(awk '$1 == "oom" {print $2}' "$cg/memory.events" 2>/dev/null)"
    ev_kill="$(awk '$1 == "oom_kill" {print $2}' "$cg/memory.events" 2>/dev/null)"
    estado="$(docker inspect -f '{{.RestartCount}},{{.State.StartedAt}}' "$id")"
    echo "$m,$ts,$nombre,${cpu%\%},\"$uso\",${pct%\%},${anon},${ev_oom},${ev_kill},$estado" >> "$contenedores"
  done
  read -r us sy id_ wa st <<< "$(vmstat 50 2 | tail -1 | awk '{print $13, $14, $15, $16, $17}')"   # promedio de 50 s
  disp="$(awk '/^MemAvailable/ {print int($2 / 1024)}' /proc/meminfo)"
  swap="$(free -m | awk '/^Swap/ {print $3}')"
  echo "$m,$ts,$us,$sy,$id_,$wa,$st,$disp,$swap,$(ultimo_lag elephant2027h1),$(ultimo_lag parcelyard2027h1)" >> "$host"
  if [[ "$neo4j" == "--neo4j" && ( $m -eq 20 || $m -eq 40 ) ]]; then
    docker compose exec -T neo4j sh -c 'cypher-shell -u neo4j -p "${NEO4J_AUTH#neo4j/}" --format plain' \
      < infra/neo4j/carga_wcc.cypher > "${base}-neo4j-min${m}.txt" 2>&1 &
  fi
  espera=$((60 - ($(date +%s) - t0)))
  ((espera > 0)) && sleep "$espera"
done
for log in elephant2027h1 parcelyard2027h1; do
  docker logs --since "$desde" "huella-consumidor-${log}-1" 2>/dev/null | grep '"evento": "bloque"'
done | python3 -c 'import csv, json, sys
w = csv.writer(sys.stdout)
w.writerow(["ts", "log_id", "next_index", "tree_size", "lag"])
for linea in sys.stdin:
    e = json.loads(linea)
    w.writerow([e["ts"], e["log_id"], e["next_index"], e["tree_size"], e["lag"]])' > "${base}-bloques.csv"
echo "listo: ${base}-*"
