#!/usr/bin/env bash
# Prueba de caos (etapa 3): mata al consumidor de un log con SIGKILL desde dentro, a mitad de un bloque,
# y demuestra que se recupera solo (init + restart: unless-stopped) sin perder entradas.
# Nadie lo levanta a mano: `docker kill` no sirve, porque Docker lo trata como una parada manual.
#
#   pruebas/recuperacion/caos_consumidor.sh <log_id>
#   CAOS_ENSAYO=1 pruebas/recuperacion/caos_consumidor.sh <log_id>   # todo igual, pero `true` en vez del kill
#
# A mitad de un bloque: con el consumidor al día, la mayor parte del tiempo está dormido esperando al log
# (en producción procesa bloques ~25 % del tiempo), así que matarlo a una hora fija casi siempre lo mata
# dormido. Por eso espera una línea "bloque" con al menos CAOS_UMBRAL entradas pendientes (1,024 por
# omisión): mientras tiene pendientes encadena bloques, así que en ese instante hay uno en vuelo. Mata en
# cuanto ve esa línea y lee el checkpoint con una sesión ya abierta. La corrida es válida si
#   - al morir quedaba al menos un bloque completo por escribir (tree_size − K ≥ 256),
#   - el consumidor no registró avisos ni errores entre la línea del disparo y su muerte (no estaba en
#     espera tras un error), y
#   - K se leyó a más tardar 1 s después de la línea del disparo (antes de que el consumidor reiniciado
#     pueda mover el checkpoint).
#
# Se aprueba si es válida, RestartCount sube, el checkpoint avanza más de un bloque después de la muerte
# (B > K + 256) y el verificador no encuentra huecos en [A, B). Los huecos mandan: con huecos el resultado
# es "falló" aunque la corrida no sea válida. El resultado se escribe en pruebas/resultados/.
set -euo pipefail
cd "$(dirname "$0")/../.."

LOG="${1:?uso: caos_consumidor.sh <log_id>}"
UMBRAL="${CAOS_UMBRAL:-1024}"
ENSAYO="${CAOS_ENSAYO:-0}"
SERVICIO="consumidor-$LOG"
CONTENEDOR="$(docker compose ps -q "$SERVICIO")"
if [ -z "$CONTENEDOR" ]; then
  echo "El servicio $SERVICIO no está corriendo: docker compose up -d $SERVICIO" >&2
  exit 1
fi
INICIO="$(date -u +%Y-%m-%d-%H%MZ)"
NODOS="$(docker compose config --services | grep -c '^cassandra' || true)"

checkpoint() {  # imprime next_index
  uv run --env-file .env python - "$LOG" 2>/dev/null <<'PY'
import os, sys
from ingesta.conexion import conectar
s = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
print(s.execute("SELECT next_index FROM ct.checkpoints WHERE log_id = %s", (sys.argv[1],)).one().next_index)
s.cluster.shutdown()
PY
}

# Espera la línea del disparo, mata (o `true` en ensayo) y lee el checkpoint de inmediato. Después junta lo
# que el consumidor alcanzó a escribir hasta morir (hasta 3 s). Imprime una sola línea:
#   lag K tree_size ms_exec ms_lectura bloques_tras_disparo avisos_tras_disparo ultimo_next_index
# o SIN_DRENAR (venció la espera de 15 min) o LOGS_CORTADOS <código> (el seguimiento terminó antes).
# En ninguno de esos dos casos se mató nada. Los diagnósticos van a stderr.
disparar() {
  uv run --env-file .env python - "$LOG" "$CONTENEDOR" "$UMBRAL" "$ENSAYO" <<'PY'
import json, os, queue, subprocess, sys, threading, time
from ingesta.conexion import conectar
log_id, contenedor, umbral, ensayo = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4] == "1"
s = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
consulta = s.prepare("SELECT next_index, tree_size FROM ct.checkpoints WHERE log_id = ?")
seguidor = subprocess.Popen(["timeout", "900", "docker", "logs", "-f", "--tail", "0", contenedor],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
cola = queue.Queue()

def leer():
    for linea in iter(seguidor.stdout.readline, ""):
        cola.put(linea)
    cola.put(None)  # venció el timeout o el contenedor se detuvo

threading.Thread(target=leer, daemon=True).start()

def evento(linea):
    try:
        d = json.loads(linea)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None

def cerrar_seguidor():
    seguidor.terminate()  # timeout reenvía el SIGTERM a docker logs
    try:
        seguidor.wait(timeout=10)
    except subprocess.TimeoutExpired:
        seguidor.kill()
        seguidor.wait()

lag = None
while lag is None:
    linea = cola.get()
    if linea is None:
        break
    d = evento(linea)
    if d and d.get("evento") == "bloque" and d.get("lag", 0) >= umbral:
        lag = d["lag"]
if lag is None:
    seguidor.wait()
    print("SIN_DRENAR" if seguidor.returncode == 124 else f"LOGS_CORTADOS {seguidor.returncode}")
    sys.exit(0)

# Primero matar y leer; la limpieza del seguidor va al final para no comerse el margen.
t0 = time.monotonic()
ex = subprocess.run(["docker", "exec", contenedor, "sh", "-c", "true" if ensayo else "kill -9 -1"],
                    capture_output=True, text=True, timeout=60)
t1 = time.monotonic()
fila = s.execute(consulta, (log_id,)).one()
t2 = time.monotonic()
print(f"docker exec: código {ex.returncode}; stderr: {ex.stderr.strip()[:200]!r}", file=sys.stderr)

bloques, avisos, ultimo = 0, 0, "-"
limite = time.monotonic() + 3
while (restante := limite - time.monotonic()) > 0:
    try:
        linea = cola.get(timeout=restante)
    except queue.Empty:
        break
    if linea is None:
        break
    d = evento(linea)
    if not d:
        continue
    if d.get("evento") == "bloque":
        bloques += 1
        ultimo = d.get("next_index", "-")
    elif d.get("nivel") in ("WARN", "ERROR"):
        avisos += 1
        print(f"aviso tras el disparo: {linea.strip()[:300]}", file=sys.stderr)
cerrar_seguidor()
print(lag, fila.next_index, fila.tree_size, round((t1 - t0) * 1000), round((t2 - t0) * 1000), bloques, avisos, ultimo)
s.cluster.shutdown()
PY
}
reinicios() { docker inspect -f '{{.RestartCount}}' "$CONTENEDOR"; }
corriendo() { docker inspect -f '{{.State.Running}}' "$CONTENEDOR"; }
esperar_reinicio() {  # hasta 60 s a que RestartCount pase de R0 y el contenedor vuelva a running; deja R1
  R1="$R0"
  for _ in $(seq 1 60); do
    R1="$(reinicios)"
    if [ "$R1" -gt "$R0" ] && [ "$(corriendo)" = "true" ]; then return 0; fi
    sleep 1
  done
  return 1
}
es_numero() { [[ "$1" =~ ^[0-9]+$ ]]; }

A="$(checkpoint)"
echo "A = $A; esperando 120 s de ingesta normal…"
sleep 120

R0="$(reinicios)"
echo "Esperando a que el consumidor esté drenando (≥ $UMBRAL entradas pendientes)…"
DISPARO="$(disparar || true)"
case "$DISPARO" in
  SIN_DRENAR)
    echo "FALLA: en 15 min el consumidor nunca tuvo $UMBRAL entradas pendientes; no se mató nada" >&2
    exit 1 ;;
  LOGS_CORTADOS*)
    echo "FALLA: el seguimiento de los logs terminó antes del disparo ($DISPARO); no se mató nada" >&2
    exit 1 ;;
esac
read -r LAG K T MS_EXEC MS_LECTURA BLOQUES_TRAS AVISOS_TRAS ULTIMO <<<"$DISPARO" || true
for v in "${LAG:-}" "${K:-}" "${T:-}" "${MS_EXEC:-}" "${MS_LECTURA:-}" "${BLOQUES_TRAS:-}" "${AVISOS_TRAS:-}"; do
  if ! es_numero "$v"; then
    echo "FALLA: no se pudo leer el checkpoint al disparar (salida: '$DISPARO')" >&2
    if [ "$ENSAYO" != "1" ]; then
      esperar_reinicio || true
      echo "Estado del consumidor 60 s después: RestartCount $R0 → $(reinicios), running = $(corriendo)" >&2
    fi
    exit 1
  fi
done
PEND=$((T - K))
if [ "$PEND" -ge 256 ] && [ "$AVISOS_TRAS" -eq 0 ] && [ "$MS_LECTURA" -le 1000 ]; then
  VALIDA=1; MITAD="sí"
else
  VALIDA=0; MITAD="no"
fi
echo "Disparo: lag en la línea = $LAG; K = $K; tree_size = $T; pendientes al morir = $PEND;" \
     "docker exec = $MS_EXEC ms; lectura de K = $MS_LECTURA ms; bloques tras el disparo = $BLOQUES_TRAS" \
     "(último next_index = $ULTIMO); avisos tras el disparo = $AVISOS_TRAS → a mitad de un bloque: $MITAD"

if [ "$ENSAYO" = "1" ]; then
  echo "Ensayo: no se mató nada (RestartCount = $(reinicios), running = $(corriendo))"
  [ "$VALIDA" -eq 1 ] && exit 0 || exit 2
fi
echo "SIGKILL enviado; RestartCount antes = $R0"

if ! esperar_reinicio; then
  echo "FALLA: el consumidor no se reinició solo en 60 s (RestartCount $R0 → $R1, running = $(corriendo))" >&2
  exit 1
fi
echo "Reiniciado solo (RestartCount = $R1); esperando 120 s…"
sleep 120

B="$(checkpoint)"
if [ "$B" -le $((K + 256)) ]; then
  echo "FALLA: el checkpoint no avanzó más de un bloque después del reinicio (K = $K, B = $B)" >&2
  exit 1
fi

set +e
SALIDA="$(uv run --env-file .env python -m ingesta.verificador --log "$LOG" --desde "$A" --hasta "$B" 2>/dev/null)"
RC=$?
set -e
HUECOS="$(printf '%s' "$SALIDA" | python3 -c 'import json, sys; print(json.loads(sys.stdin.read().strip().splitlines()[-1])["huecos"])')"

if [ "$RC" -ne 0 ] || [ "$HUECOS" -ne 0 ]; then
  VEREDICTO="**falló**: hay huecos."
elif [ "$VALIDA" -ne 1 ]; then
  VEREDICTO="**no válida**: no hay evidencia de que muriera a mitad de un bloque (ver las filas del disparo); hay que repetirla."
else
  VEREDICTO="**aprobada**: murió a mitad de un bloque, se reinició solo, avanzó y no perdió entradas."
fi

RESULTADO="pruebas/resultados/$INICIO-caos-$LOG.md"
mkdir -p pruebas/resultados
cat > "$RESULTADO" <<MD
# Prueba de caos: $LOG ($(date -u +%Y-%m-%d), $(date -u +%H:%M) UTC)

SIGKILL al proceso del consumidor desde dentro del contenedor, a mitad de un bloque, sin intervención manual.
Clúster con $NODOS nodo(s) de Cassandra. El disparo esperó una línea "bloque" con al menos $UMBRAL entradas
pendientes, mató en ese instante y leyó el checkpoint (K) con una sesión ya abierta. La corrida es válida
si al morir quedaba un bloque completo por escribir (tree_size − K ≥ 256), el consumidor no registró
avisos ni errores después de la línea del disparo y K se leyó a más tardar 1 s después de esa línea.

| Medida | Valor |
|---|---|
| Checkpoint antes (A) | $A |
| Entradas pendientes en la línea del disparo | $LAG |
| Milisegundos de esa línea al regreso de \`docker exec\` / a la lectura de K | $MS_EXEC / $MS_LECTURA |
| Bloques confirmados entre el disparo y la muerte (último next_index) | $BLOQUES_TRAS ($ULTIMO) |
| Avisos o errores del consumidor entre el disparo y la muerte | $AVISOS_TRAS |
| Checkpoint al matar (K) | $K |
| Pendientes al morir (tree_size − K) | $PEND |
| A mitad de un bloque | $MITAD |
| Checkpoint 120 s después del reinicio (B) | $B |
| RestartCount antes → después | $R0 → $R1 |
| Entradas verificadas en [A, B) | $((B - A)) |
| Huecos | $HUECOS |

Resultado: $VEREDICTO
MD
cat "$RESULTADO"
[ "$VALIDA" -eq 1 ] && [ "$RC" -eq 0 ] && [ "$HUECOS" -eq 0 ]
