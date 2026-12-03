#!/usr/bin/env bash
# Borra el clúster kind `studio` creado por scripts/kind-up.sh (y con él todos sus datos) y para la GPU
# local (ComfyUI + workers). Los pesos de los modelos se conservan (MODELS_DIR) para la próxima vez.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose -p studio-gpu -f infra/gpu-box/docker-compose.local.yml down 2>/dev/null || true
kind delete cluster --name studio
