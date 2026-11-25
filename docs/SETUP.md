# Puesta en marcha

## 1. Local (portátil / servidor de desarrollo)
```bash
cp .env.example .env            # pon tu ANTHROPIC_API_KEY
make install
make up                         # Temporal, lakeFS, S3, Postgres, API, workers, web, Langfuse, Kitsu
make init                       # buckets (lakeFS, Langfuse) + repo lakeFS
studio-ingest /ruta/tarjeta --project demo --device cam-a --date 2026-11-19
make demo                       # lanza examples/brief.json
```
| Interfaz | URL | Para qué | Acceso inicial |
|---|---|---|---|
| **Web de producción** | http://localhost:3001 | resumen, campañas (vídeos con temática) con agentes en vivo, bandeja de aprobaciones, jobs, biblioteca (material bronze/silver/gold, voces, plantillas, marca) y sistema (capacidades, plataformas, agentes) | sin login (te pide tu nombre al decidir) |
| **Kitsu** | http://localhost:8090 | revisar media por fotograma: picture lock, look, versión final (Done = aprobar, Retake + comentario = rechazar) | admin@example.com / mysecretpassword |
| **Langfuse** | http://localhost:3000 | una traza por campaña: workflows, agentes, tool calls, coste | `LANGFUSE_INIT_USER_EMAIL` / `_PASSWORD` de .env |
| Temporal UI | http://localhost:8233 | operaciones; filtra por `CampaignId`, `VideoId`, `Platform`, `Stage` | — |
| lakeFS | http://localhost:8000 | versiones de media por campaña | claves de .env |
| API | http://localhost:8080/docs | integraciones | — |

Notas:
- Primer arranque con un volumen de Postgres ya existente: la BD `langfuse` no se crea sola
  (`init-db.sql` solo corre en volúmenes nuevos). Créala con
  `docker compose -f infra/compose/docker-compose.yml exec postgres createdb -U studio langfuse`.
- Kitsu: en el primer arranque entra, cambia la contraseña de admin y ponla en `.env`
  (`STUDIO_KITSU_PASSWORD`). Sin Kitsu (`COMPOSE_KITSU_URL=`) los gates de media se revisan en la web.
- Sin trazas: `COMPOSE_OTEL_ENDPOINT=`. Las trazas guardan estructura, coste y tiempos; el contenido de
  prompts y tools solo si activas `STUDIO_OTEL_LOG_CONTENT=true` (y tu política lo permite).
- Al actualizar desde una versión anterior: deja terminar o cancela las campañas en curso antes de
  reiniciar los workers (ver ADR-0003, despliegue).
- Web en desarrollo fuera de Docker: `cd web && npm install && STUDIO_API_URL=http://localhost:8080 npm run dev`.

## 1b. Kubernetes local (kind)
```bash
make kind-up      # clúster kind `studio` + GPU local si hay NVIDIA (pesos, ComfyUI y sus workers) y verifica.
                  # Solo reconstruye/recarga/reinicia las imágenes cuyo contenido cambió (FORCE_BUILD=1 fuerza).
                  # Primera vez: ~18 GB de pesos + imagen de ComfyUI (30-40 min); después, 1-2 min.
make kind-down    # lo borra
```
Mismas URLs que compose (web :3001, API :8080, Temporal UI :8233, lakeFS :8000). No pueden estar los dos
a la vez: comparten puertos. Sin GPU dentro: las colas `comfy-*` necesitan `infra/gpu-box`.

## 2. Workstation de edición (DaVinci Resolve Studio)
1. Instala Resolve Studio y abre un proyecto. `Preferences > General > External scripting using: Local`.
2. Instala el MCP de Resolve (recomendado: `samuelgursky/davinci-resolve-mcp`, modo compound por
   defecto, con modo `--full` si necesitas un tool por método de la API).
3. Clona este repo, `uv sync`, y en `.env`:
   `STUDIO_RESOLVE_MCP_COMMAND` y `STUDIO_RESOLVE_MCP_ARGS` apuntando a ese server,
   `STUDIO_TEMPORAL_ADDRESS` al frontend de Temporal (vía VPN/Tailscale o ingress gRPC con mTLS).
4. Crea los presets de render `SOCIAL_<plataforma>` (skill `tool-davinci-resolve`).
5. `make resolve-edge`. La estación recibe conform/render y las tareas de acabado
   (finishing-editor, colorist, sound-designer, motion-designer). El montaje (story-editor) NO
   necesita la estación: trabaja en OTIO en el cluster.
6. Asegura que la estación ve el almacenamiento de media (NAS/SAN) o usa `medallion.download_to_local`.

## 3. Equipo creativo (cabina de dirección)
Abre el repo en Claude Code o añade los MCP de `.mcp.json` a Claude Desktop. Ejemplos:
- "Lanza una campaña con el brief de examples/brief.json"
- "¿Qué aprobaciones tengo pendientes en cmp-xxxx?"
- "Rechaza el picture lock del TikTok: el hook tarda demasiado, empieza en el plano del salto"
- "Usa el rol colorist para proponerme 3 looks sobre el plano héroe" (subagente local)

## 3b. Operar con IA
`studio-ops` (en `.mcp.json`) da a Claude el diagnóstico de la instalación, de solo lectura: salud de
dependencias, colas sin worker, workflows atascados y por qué falló uno, overlays, pods, eventos y logs
de Kubernetes. Las skills `ops-desplegar` y `ops-operar` le dicen cómo desplegar y cómo diagnosticar.
- "¿Está todo bien?" · "¿Por qué no avanza cmp-xxxx?" · "Despliégalo en mi kind con el overlay dev"
- Sin IA: `uv run studio-doctor` (sale con 1 si algo falla), `studio-doctor stuck`,
  `studio-doctor explain <workflow_id>`, la API `GET /ops/health` y la web en Sistema → Salud.

## 4. Kubernetes (producción)
**Guía completa por modo (cloud, servidores propios, híbrido), proveedores de generación y Claude vía
Bedrock/Vertex: [DEPLOYMENT.md](DEPLOYMENT.md).**

Ver `infra/k8s/platform/README.md`: Argo CD instala operadores, Postgres (CNPG), Temporal, lakeFS,
Langfuse y el overlay `prod` (API, workers, web, puente de Kitsu). Registra una vez los search
attributes de Temporal (ahí está el comando). Kitsu va aparte (VM o Kitsu cloud). Construye y publica
las imágenes `studio-agents` y `studio-web` con CI.

## 5. ComfyUI (máquina GPU dedicada, por defecto)
Ver `infra/gpu-box/README.md`. Resumen: modelos en NVMe local, ComfyUI escuchando solo en 127.0.0.1,
un worker por GPU (`studio-comfy-edge` con `STUDIO_WORKER_QUEUE=comfy-video`, `comfy-image` o `comfy-voice`) que sale
hacia Temporal y lakeFS. Para GPUs dentro del cluster: activa el componente `infra/k8s/components/comfyui-gpu`.

Construye tu imagen de ComfyUI con los custom nodes fijados por versión. Exporta tus grafos con
"Export (API)" a `workflows/comfyui/<nombre>/workflow.json` y declara los parámetros en
`manifest.yaml`. Los agentes solo verán esos parámetros.
