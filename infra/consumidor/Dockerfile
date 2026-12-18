# Consumidor de un log de CT. Contexto de construcción: la raíz del repo (ver compose).
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
WORKDIR /app
# Primero solo las dependencias: esta capa se reutiliza mientras no cambie uv.lock.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev
COPY ingesta ./ingesta
# El detector corre dentro del consumidor (Plan 2): su código y el catálogo con la PSL, confusables y listas.
COPY deteccion ./deteccion
COPY datos/estaticos ./datos/estaticos
RUN useradd --system --uid 10001 consumidor
USER consumidor
ENTRYPOINT ["python", "-m", "ingesta.consumidor"]
