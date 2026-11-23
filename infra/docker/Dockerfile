# Imagen única para api / workers / MCP servers (el comando decide el rol del contenedor)
FROM python:3.12-slim AS base

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml README.md ./
COPY src ./src
RUN uv sync --no-dev --extra kitsu

# Roles, skills, configuración y plantillas viajan con la imagen (versionadas con el código)
COPY .claude ./.claude
COPY config ./config
COPY workflows ./workflows
COPY CLAUDE.md ./

RUN useradd -m -u 10001 studio && chown -R studio /app
USER studio
EXPOSE 8080
CMD ["studio-api"]
