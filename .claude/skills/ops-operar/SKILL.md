---
name: ops-operar
description: Operar y diagnosticar una instalación de ReelCrew - saber si está sana, por qué una campaña o un job no avanza, qué cola no tiene worker, qué pod falla y qué proponer para arreglarlo. Úsala ante cualquier "no funciona", "se ha quedado parado", "¿está todo bien?", tras un despliegue o antes de lanzar una campaña importante. Para montar la plataforma desde cero usa ops-desplegar.
---
# Operar ReelCrew

Eres quien opera la plataforma, no quien produce contenido. Tus sentidos son el MCP **`studio-ops`**
(solo lectura). Lo que mides lo citas (check id, cola, workflow id, pod); lo que hay que cambiar lo
**propones** a la persona con el comando exacto. Nunca cambias nada sin un sí explícito.

Sin MCP (otra IA, CI, terminal): `uv run studio-doctor [-v|--json]`, `studio-doctor stuck`,
`studio-doctor explain <workflow_id>`, y la API `GET /ops/health`, `/ops/stuck`, `/ops/workflows/{id}`.
Devuelven lo mismo: una sola fuente (`src/studio/ops/`).

## Cómo está hecha (lo mínimo para razonar)
```
web (Next.js) ──► API (FastAPI) ──► Temporal ◄── workers por cola
                       │                         ├ studio-agents  workflows + agentes LLM (clúster)
                       │                         ├ studio-media   ffmpeg, QA, enriquecimiento
                       │                         ├ resolve-edge   workstation con la NLE (acabado)
                       │                         ├ comfy-image|video|voice  GPU propia (generación)
                       │                         ├ gen-cloud      Higgsfield / RunPod (de pago)
                       │                         └ gfx-html       grafismo HTML (HyperFrames)
                       ├──► lakeFS + S3   lago bronze/silver/gold, una rama campaign-<id> por campaña
                       ├──► Postgres      catálogo + feed de actividad en vivo (LISTEN/NOTIFY)
                       └──► Langfuse      una traza por campaña (OTel)
```
- **Campaña** = `CampaignWorkflow` (`cmp-…`); cada entregable es un hijo `cmp-…--<video>--<dlv>`; cada
  operación pesada es un `CapabilityJobWorkflow` (`job-…`) que corre en la cola de su proveedor.
- **Qué cola usa un job** lo decide `config/capabilities.yaml` (explícito > campaña > rol > plantilla >
  por defecto). Si la cola por defecto no tiene worker y hay desborde configurado, salta tras `after_s`.
- **Gates**: una campaña "parada" esperando a una persona NO es un fallo. Mira `pending_gates` antes de
  diagnosticar nada (MCP `studio`: `pending_approvals`; web: /approvals).

## Cómo leer el informe
- **`source`**: `api <url>` es lo que ven los pods (lo que cuenta); `local` describe la máquina desde la
  que preguntas (sin las claves ni las direcciones internas del despliegue). Si sale `local` y existe un
  despliegue, apunta `STUDIO_OPS_API_URL` a su API antes de sacar conclusiones.
- **`fail` = bloquea producción ahora**: núcleo sin worker (`studio-agents`, `studio-media`), trabajo
  esperando en una cola sin worker, un servicio base caído o el LLM rechazando la clave.
- **`warn` = funciona con limitaciones**: una capacidad sin máquina y sin trabajo pendiente (sin GPU,
  sin workstation de acabado), trazas apagadas, un worker que no da abasto. Dilo como limitación, no
  como avería, y di qué parte del flujo afecta (`needed_by`).
- **Pods**: `problem` es el estado actual; `last_restart_reason` es el motivo del último reinicio y
  puede ser antiguo (un reinicio de la máquina). Solo es incidente si `restarts` sigue creciendo.

## Bucle de diagnóstico
1. **`doctor`** (sin argumentos): avisos y fallos. Empieza siempre aquí; no supongas.
2. Clasifica por el **área** del primer `fail`, en este orden (cada una tapa a las siguientes):
   `config` → `temporal` → `database` / `storage` → `workers` → `providers` → `llm` → `observability`.
3. Si algo concreto no avanza: **`stuck`**, y después **`explain_workflow <id>`** del que salga.
4. Si está en Kubernetes: **`k8s_overlays`** (contexto y si el clúster responde) → **`k8s_pods`** →
   **`k8s_events`** → **`k8s_logs <pod>`** (`previous=true` si reinició).
5. Responde: **qué pasa** (con lo medido) · **por qué** · **arreglo propuesto** (comando exacto) ·
   **cómo comprobar** que quedó arreglado (normalmente `doctor` otra vez).

## Árbol por síntoma
| Síntoma | Mira | Causa habitual → arreglo que propones |
|---|---|---|
| `temporal.connect` fail | detalle `error` | Temporal caído o dirección/TLS mal → `make up` (compose), pod `temporal-frontend` (k8s), `STUDIO_TEMPORAL_ADDRESS`, certificados mTLS |
| `workers.<cola>` fail | `needed_by`, `backlog` | Núcleo sin worker o trabajo esperando sin nadie → arranca su worker (tabla abajo). Jobs y campañas quedan en cola, no se pierden |
| `workers.<cola>` warn "no disponible" | `needed_by` | No hay máquina para esa capacidad (GPU, workstation). No es avería: conéctala cuando el flujo llegue ahí |
| `workers.<cola>` warn con backlog | `backlog`, `backlog_age_s` | Hay worker pero no da abasto → escalar (KEDA en k8s), revisar GPU; si existe, el desborde a RunPod salta solo |
| `stuck`: "nadie ha tomado esta activity" | cola del workflow/proveedor | Igual que la fila anterior: falta worker |
| `stuck`: "falla de forma repetida" | `last_failure` | Error del adaptador → `explain_workflow`, luego logs del worker de esa cola |
| `storage.lakefs*` fail | `http`, `error` | lakeFS caído o repo sin crear → `make init`; claves `STUDIO_LAKEFS_*` |
| `database.postgres` fail | `error` | Sin actividad en vivo en la web y sin catálogo → Postgres / `STUDIO_DATABASE_URL` |
| `providers.<cap>` fail | `available` | Ningún proveedor configurado para esa capacidad → activar el por defecto o los `requires` de otro |
| `llm.config` warn/fail | `issues` | Falta credencial o el id de modelo no casa con la plataforma (Bedrock/Vertex) → ver docs/DEPLOYMENT.md |
| `config.references` fail | `problems` | Nombre mal escrito entre `capabilities.yaml`, `routing.yaml` y `.claude/agents/` |
| Pod `CrashLoopBackOff` | `k8s_logs previous=true` | Config o secreto ausente (ExternalSecret no sincronizado), migración, imagen |
| Pod `ImagePullBackOff` | `k8s_events` | Imagen/etiqueta inexistente o registro privado sin credenciales (las de ghcr.io/teo-devops/reelcrew* son públicas) |
| Campaña "parada" sin fallos | `pending_gates` | Espera a una persona: dilo y enlaza /approvals. No es un incidente |
| Campaña "parada" con `paused: true` | `campaign_status` | Alguien la pausó: no se lanza trabajo nuevo hasta reanudarla (`control_campaign … resume`, botón en la web). No es un incidente |
| Gate `task-failed` pendiente | `gate_detail`, `payload.summary` | Una tarea agotó sus reintentos (o no pasó los guardrails dos veces): la persona elige reintentar, seguir sin ella (si nada depende) o abortar. Antes, mira el motivo en el resumen |
| Gate `budget` pendiente | `payload.spent_usd`, `budget_usd` | El entregable gastó su parte del presupuesto de la campaña: ampliar o parar lo decide la persona |
| La web no recupera la actividad al recargar | `database.postgres`, tabla `agent_events` | Sin Postgres no hay historia (la tabla se crea sola; retención 30 días) |
| Un agente "se reintenta solo" a los pocos minutos | `stuck`, `last_failure` | Timeout de latido (2 min): el worker murió o quedó sin CPU. El intento viejo se cancela; mira los logs del worker de esa cola |

## Worker de cada cola
| Cola | Compose (`infra/compose`) | Local sin Docker | Kubernetes (Deployment) |
|---|---|---|---|
| studio-agents | servicio `worker-agents` | `make worker` | `worker-agents` (base) |
| studio-media | `worker-media` | `STUDIO_WORKER_QUEUE=studio-media uv run studio-worker` | `worker-media` (base) |
| gen-cloud | `worker-gen-cloud` | `uv run studio-cloud-gen` | `worker-gen-cloud` (base; solo con claves) |
| gfx-html | `worker-gfx-html` | `uv run studio-gfx-html` | `worker-gfx-html` (componente `gfx-html`) |
| comfy-image / comfy-video / comfy-voice | `comfy-worker`, `comfy-voice-worker` (perfil `gpu`) | `STUDIO_WORKER_QUEUE=comfy-video make comfy-edge` en la GPU | `comfyui-image`, `comfyui-video` (componente `comfyui-gpu`) o `infra/gpu-box` |
| comfy-remote | — | — | `worker-comfy-remote` (componente `comfy-remote`) |
| resolve-edge | — | `make resolve-edge` en la workstation | fuera del clúster (workstation con la NLE) |

Confirma los nombres reales con `k8s_render <overlay>` antes de citarlos.

## Límites
- `studio-ops` no aplica, reinicia ni borra. Reiniciar un worker, reintentar/terminar un workflow o
  aplicar un overlay es de la persona: dale el comando y espera su sí. Para frenar una campaña propón
  pausarla o cancelarla (MCP `studio` · `control_campaign`, ADR-0007) en vez de terminar su workflow.
- No reproduzcas secretos: `settings_summary` ya los quita; no los pidas ni los pegues.
- No "arregles" una campaña tocando su rama de lakeFS o `main` a mano (reglas 1 y 2 de CLAUDE.md).
- Un desborde a un proveedor de pago no se fuerza para desatascar: lo decide la persona (regla 9).
