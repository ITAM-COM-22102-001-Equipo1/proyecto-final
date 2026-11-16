#!/usr/bin/env bash
# Prueba de caos (etapa 3): mata al consumidor de un log con SIGKILL desde dentro, a mitad de un bloque,
# y demuestra que se recupera solo (init + restart: unless-stopped) sin perder entradas.
# Nadie lo levanta a mano: `docker kill` no sirve, porque Docker lo trata como una parada manual.
#
#   pruebas/recuperacion/caos_consumidor.sh <log_id>
#
# Se aprueba si RestartCount sube, el checkpoint avanza más de un bloque después de la muerte (B > K + 256)
# y el verificador no encuentra huecos en [A, B). El resultado se escribe en pruebas/resultados/.
set -euo pipefail
cd "$(dirname "$0")/../.."

LOG="${1:?uso: caos_consumidor.sh <log_id>}"
SERVICIO="consumidor-$LOG"
CONTENEDOR="$(docker compose ps -q "$SERVICIO")"
if [ -z "$CONTENEDOR" ]; then
  echo "El servicio $SERVICIO no está corriendo: docker compose up -d $SERVICIO" >&2
  exit 1
fi

checkpoint() {
  uv run --env-file .env python - "$LOG" 2>/dev/null <<'PY'
import os, sys
from ingesta.conexion import conectar
s = conectar("analista", os.environ["CASS_ANALISTA_PASS"])
print(s.execute("SELECT next_index FROM ct.checkpoints WHERE log_id = %s", (sys.argv[1],)).one().next_index)
s.cluster.shutdown()
PY
}
reinicios() { docker inspect -f '{{.RestartCount}}' "$CONTENEDOR"; }
corriendo() { docker inspect -f '{{.State.Running}}' "$CONTENEDOR"; }

A="$(checkpoint)"
echo "A = $A; esperando 120 s de ingesta normal…"
sleep 120

R0="$(reinicios)"
docker compose exec -T "$SERVICIO" sh -c 'kill -9 -1' || true
K="$(checkpoint)"
echo "SIGKILL enviado; K = $K; RestartCount antes = $R0"

R1="$R0"
for _ in $(seq 1 60); do
  R1="$(reinicios)"
  if [ "$R1" -gt "$R0" ] && [ "$(corriendo)" = "true" ]; then break; fi
  sleep 1
done
if [ "$R1" -le "$R0" ] || [ "$(corriendo)" != "true" ]; then
  echo "FALLA: el consumidor no se reinició solo en 60 s" >&2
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

FECHA="$(date -u +%Y-%m-%d)"
RESULTADO="pruebas/resultados/$FECHA-caos-$LOG.md"
mkdir -p pruebas/resultados
cat > "$RESULTADO" <<MD
# Prueba de caos: $LOG ($FECHA, $(date -u +%H:%M) UTC)

SIGKILL al proceso del consumidor desde dentro del contenedor, a mitad de la ingesta, sin intervención manual.

| Medida | Valor |
|---|---|
| Checkpoint antes (A) | $A |
| Checkpoint al matar (K) | $K |
| Checkpoint 120 s después del reinicio (B) | $B |
| RestartCount antes → después | $R0 → $R1 |
| Entradas verificadas en [A, B) | $((B - A)) |
| Huecos | $HUECOS |

Resultado: $( [ "$RC" -eq 0 ] && [ "$HUECOS" -eq 0 ] && echo "**aprobada**: se reinició solo, avanzó y no perdió entradas." || echo "**falló**: hay huecos." )
MD
cat "$RESULTADO"
[ "$RC" -eq 0 ] && [ "$HUECOS" -eq 0 ]
