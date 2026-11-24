.PHONY: help install up up-gpu down init test lint worker resolve-edge comfy-edge demo k8s-dev kind-up kind-down

help:            ## Lista de comandos
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-14s %s\n",$$1,$$2}'

install:         ## Dependencias de desarrollo
	uv sync --all-extras

up:              ## Levanta Temporal, lakeFS, S3, Postgres, API y workers
	docker compose -f infra/compose/docker-compose.yml --env-file .env up -d --build

up-gpu:          ## Igual que up + ComfyUI con GPU
	docker compose -f infra/compose/docker-compose.yml --env-file .env --profile gpu up -d --build

down:            ## Para el entorno local
	docker compose -f infra/compose/docker-compose.yml down

init:            ## Crea bucket y repo lakeFS (idempotente)
	uv run python scripts/bootstrap.py

test:            ## Tests
	uv run pytest -q

lint:            ## Lint + tipos
	uv run ruff check src tests && uv run mypy src --ignore-missing-imports

worker:          ## Worker local de la cola de agentes
	STUDIO_WORKER_QUEUE=studio-agents uv run studio-worker

resolve-edge:    ## Worker edge en una workstation con DaVinci Resolve Studio abierto
	uv run studio-resolve-edge

comfy-edge:      ## Worker edge junto a un ComfyUI local (STUDIO_WORKER_QUEUE=comfy-video|comfy-image)
	uv run studio-comfy-edge

demo:            ## Lanza una campaña de ejemplo
	curl -s -X POST localhost:8080/campaigns -H 'content-type: application/json' -d @examples/brief.json | tee /dev/stderr

k8s-dev:         ## Render de manifiestos del overlay dev
	kubectl kustomize infra/k8s/overlays/dev

kind-up:         ## Plataforma entera en un clúster kind propio (construye, carga, aplica y verifica)
	scripts/kind-up.sh

kind-down:       ## Borra el clúster kind de studio
	scripts/kind-down.sh
