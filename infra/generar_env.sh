#!/usr/bin/env bash
# Crea .env a partir de .env.example y llena cada *_PASS vacía con una contraseña aleatoria.
# No sobrescribe un .env existente y nunca imprime las contraseñas.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -e .env ]; then
  echo ".env ya existe; no se toca." >&2
  exit 0
fi
umask 077
while IFS= read -r linea || [ -n "$linea" ]; do
  if [[ "$linea" =~ ^([A-Z0-9_]+_PASS)=$ ]]; then
    printf '%s=%s\n' "${BASH_REMATCH[1]}" "$(openssl rand -hex 24)"
  else
    printf '%s\n' "$linea"
  fi
done < .env.example > .env
echo ".env creado con contraseñas nuevas (permisos 600)."
