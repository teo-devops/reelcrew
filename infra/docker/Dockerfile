# syntax=docker/dockerfile:1
# Redes con inspección TLS (WARP, proxy corporativo): kind-up pasa la CA como secreto de build (`--secret id=ca`);
# los RUN que salen a internet la usan si está y no queda en ninguna capa.
# Node 22 para el worker gfx-html (HyperFrames exige node>=22): se copia de la imagen oficial, sin NodeSource
FROM node:22-trixie-slim AS node

# Imagen única para api / workers / MCP servers (el comando decide el rol del contenedor)
FROM python:3.12-slim AS base
SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# ffmpeg + fuentes y cairo para el grafismo (gfx.overlay / reelkit). Fuentes del brand kit: Inter y DejaVu.
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg git ca-certificates \
        fonts-inter fonts-dejavu-core fonts-montserrat libcairo2 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml README.md ./
COPY src ./src
# pycairo no publica wheels: se compila contra libcairo y se retiran las cabeceras/compilador después
RUN --mount=type=secret,id=ca,required=false if [ -s /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca REQUESTS_CA_BUNDLE=/run/secrets/ca PIP_CERT=/run/secrets/ca GIT_SSL_CAINFO=/run/secrets/ca NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev pkg-config libcairo2-dev \
    && uv sync --no-dev --extra kitsu --extra gfx --extra enrich \
    && apt-get purge -y gcc libc6-dev pkg-config libcairo2-dev && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

# Roles, skills, configuración y plantillas viajan con la imagen (versionadas con el código)
COPY .claude ./.claude
COPY config ./config
COPY workflows ./workflows
COPY CLAUDE.md ./

RUN useradd -m -u 10001 studio && chown -R studio /app
USER studio
EXPOSE 8080
CMD ["studio-api"]

# ---------------------------------------------------------------------------------------------------
# Worker gfx-html: overlays HTML con HyperFrames (Node 22 + Chromium headless). Solo para la cola
# gfx-html; el resto de servicios usa la imagen base. Build: --target gfx-html
FROM base AS gfx-html
USER root
ARG HYPERFRAMES_VERSION=0.9.82
ENV HYPERFRAMES_NO_TELEMETRY=1 DO_NOT_TRACK=1 NPM_CONFIG_UPDATE_NOTIFIER=false
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN --mount=type=secret,id=ca,required=false if [ -s /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca REQUESTS_CA_BUNDLE=/run/secrets/ca PIP_CERT=/run/secrets/ca GIT_SSL_CAINFO=/run/secrets/ca NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && apt-get update && apt-get install -y --no-install-recommends \
        libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 libxkbcommon0 libxcomposite1 libxdamage1 \
        libxfixes3 libxrandr2 libgbm1 libasound2 libpango-1.0-0 unzip \
    && npm install -g "hyperframes@${HYPERFRAMES_VERSION}" \
    && hyperframes --version \
    && rm -rf /var/lib/apt/lists/*
USER studio
# Chrome Headless Shell en la capa de la imagen (no en el primer job). `doctor` solo diagnostica: no lo descarga.
# Fuera de /tmp: en k8s /tmp es un emptyDir y taparía el navegador.
RUN --mount=type=secret,id=ca,required=false,uid=10001 if [ -s /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca REQUESTS_CA_BUNDLE=/run/secrets/ca PIP_CERT=/run/secrets/ca GIT_SSL_CAINFO=/run/secrets/ca NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    hyperframes browser ensure && hyperframes browser path
CMD ["studio-gfx-html"]

# ---------------------------------------------------------------------------------------------------
# Imagen por defecto (sin --target): la base. Debe ser la ÚLTIMA etapa para que CI y compose no
# construyan gfx-html por accidente.
FROM base AS app
