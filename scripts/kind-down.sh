#!/usr/bin/env bash
# Borra el clúster kind `studio` creado por scripts/kind-up.sh (y con él todos sus datos).
set -euo pipefail
kind delete cluster --name studio
