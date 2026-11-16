#!/usr/bin/env bash
# Crea .env a partir de .env.example y llena cada *_PASS vacía con una contraseña aleatoria.
# Si .env ya existe, solo agrega las *_PASS que le falten (no cambia ninguna que ya tenga).
# Nunca imprime las contraseñas.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
if [ ! -e .env ]; then
  while IFS= read -r linea || [ -n "$linea" ]; do
    if [[ "$linea" =~ ^([A-Z0-9_]+_PASS)=$ ]]; then
      printf '%s=%s\n' "${BASH_REMATCH[1]}" "$(openssl rand -hex 24)"
    else
      printf '%s\n' "$linea"
    fi
  done < .env.example > .env
  echo ".env creado con contraseñas nuevas (permisos 600)."
  exit 0
fi
agregadas=0
while IFS= read -r linea || [ -n "$linea" ]; do
  if [[ "$linea" =~ ^([A-Z0-9_]+_PASS)=$ ]] && ! grep -q "^${BASH_REMATCH[1]}=" .env; then
    printf '%s=%s\n' "${BASH_REMATCH[1]}" "$(openssl rand -hex 24)" >> .env
    agregadas=$((agregadas + 1))
  fi
done < .env.example
echo ".env ya existía: se agregaron $agregadas contraseña(s) que faltaban; las demás no se tocaron."
