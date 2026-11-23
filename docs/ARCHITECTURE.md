# Arquitectura

## Las 5 capas

```mermaid
flowchart TB
  subgraph UX["1 · Interfaces (humanos)"]
    CD["Claude Desktop / Claude Code<br/>MCP studio + medallion + comfyui"]
    WEB["Web de revisión (Next.js)<br/>campañas · gates de texto · agentes en vivo (AG-UI)"]
    KIT["Kitsu<br/>gates de media: picture lock · look · final"]
    LF["Langfuse<br/>trazas OTel por campaña"]
    TUI["Temporal UI<br/>(operaciones)"]
    LUI["lakeFS UI<br/>(versiones de media)"]
  end

  subgraph ORQ["2 · Orquestación durable (Temporal)"]
    CW["CampaignWorkflow<br/>1 por brief"]
    DW1["DeliverableWorkflow<br/>TikTok"]
    DW2["DeliverableWorkflow<br/>Reels"]
    DW3["DeliverableWorkflow<br/>Shorts"]
    CW -->|fan-out| DW1 & DW2 & DW3
  end

  subgraph AG["3 · Agentes (Claude Agent SDK + Skills) — deciden"]
    direction LR
    DIR[creative-director] --- PROD[producer]
    ED[story-editor] --- FIN[finishing-editor] --- COL[colorist] --- SND[sound-designer] --- MOT[motion-designer]
    GEN[genai-artist] --- SOC[social-strategist] --- QA[qa-supervisor] --- DATA[data-wrangler]
  end

  subgraph CAP["4 · Capacidades (MCP capabilities → jobs durables) — ejecutan"]
    C1["gen.image / gen.video<br/>GPU propia · RunPod · Higgsfield"]
    C2["timeline.preview"]
    C3["timeline.conform / render.master"]
    C4["gfx.overlay<br/>reelkit · hyperframes"]
  end

  subgraph EDGE["Adaptadores junto a cada herramienta (workers edge, pull)"]
    GPU["GPU box: ComfyUI + worker<br/>colas comfy-image / comfy-video / comfy-voice"]
    FFM["Cluster: ffmpeg<br/>cola studio-media"]
    RES["Workstation: Resolve + worker<br/>cola resolve-edge"]
  end
  C1 --> GPU
  C2 --> FFM
  C3 --> RES
  C4 --> FFM

  subgraph DATA["5 · Datos (medallón)"]
    B[(BRONZE<br/>raw inmutable)] --> S[(SILVER<br/>proxies · transcripts · escenas · genAI · cortes)] --> G[(GOLD<br/>entregables aprobados)]
  end

  UX --> ORQ --> AG --> CAP
  EDGE --> DATA
```

## Principios de diseño

0. **Decidir ≠ ejecutar.** Los agentes deciden; las herramientas ejecutan jobs durables junto a ellas
   (workers edge en pull). Ver [ADR-0002](adr/0002-gpu-y-desacople.md).
1. **Separar coordinación de ejecución.** Temporal decide *qué y cuándo* (determinista, durable,
   reanudable). Los agentes deciden *cómo* (no determinista, dentro de activities con reintentos).
   Si un pod o una workstation se cae a mitad de un render, el workflow continúa desde la última
   activity completada. Un LangGraph o un CrewAI solos no dan esto con aprobaciones de días.
2. **Un rol = un fichero.** `.claude/agents/<rol>.md` define prompt, tools y skills. El mismo fichero
   lo usan los agentes autónomos y las personas desde Claude Code. Cero duplicación.
3. **Skills = conocimiento del oficio.** Cómo hace color este estudio, qué loudness pide cada red...
   vive en `.claude/skills/*/SKILL.md` con scripts. Se versiona y se revisa en PR como el código.
4. **Mínimo privilegio por rol.** `config/routing.yaml` da a cada rol solo sus MCP; `medallion-mcp`
   aplica la política de escritura por capa. Un genAI-artist no puede tocar gold ni Resolve.
5. **Lo determinista no lo hace un LLM.** Medir loudness, resolución o hacer proxies es ffmpeg.
   El agente lee el resultado y decide.
6. **Humano en el bucle donde importa.** Gates en plan creativo, picture lock, look y versión final.
   Un rechazo con notas re-ejecuta el mismo rol con ese feedback (bucle de revisión acotado).
7. **Capacidades, no herramientas.** Roles y skills de oficio piden `gen.video`, `timeline.conform`,
   `render.master`… `config/capabilities.yaml` decide proveedor y máquina. Un test lo garantiza.
8. **El montaje es OTIO.** El corte es un dato versionado; la NLE solo entra en el acabado.
9. **La media es Git.** Cada campaña trabaja en una rama de lakeFS; promover a gold es un merge
   auditado y revertible. Siempre sabes qué versión de qué clip acabó en qué entregable.

## Interfaces: quién mira qué

| Quién | Dónde | Qué ve / hace |
|---|---|---|
| Dirección, producción | **Web de revisión** (`web/`) | lanza campañas con N vídeos (cada uno con su temática), sigue cada entregable (DAG con estados), ve a los agentes trabajar en vivo, aprueba el plan creativo, el copy y la revisión final |
| Montaje, color, acabado, cliente | **Kitsu** | revisa el preview por fotograma; Done aprueba, Retake + comentario rechaza (el agente rehace con esas notas) |
| Ingeniería | **Langfuse** | una traza por campaña: workflows → activities → `agent <rol>` → `claude_code.llm_request` / `claude_code.tool` |
| Operaciones | Temporal UI · lakeFS UI | reintentos, colas, versiones de media |

Cómo llegan los datos:
- **Gates**: cada gate guarda un `GateInfo` (qué revisar, dónde, cómo acabó) en el estado del workflow;
  la API lo expone en `GET /gates/{id}` con su historial. `config/review.yaml` decide web o Kitsu por rol.
- **Kitsu**: la activity `publish_gate_to_kitsu` crea proyecto (campaña) › secuencia (vídeo) › plano
  (entregable) › tarea (rol) con el preview en "WFA". El worker `studio-kitsu-bridge` convierte
  Done/Retake en el signal del gate. Sin Kitsu configurado, todo se revisa en la web.
- **Agentes en vivo**: `run_role()` publica cada mensaje del Agent SDK en `NOTIFY studio_activity`;
  la API los reemite como eventos **AG-UI** por SSE (`GET /campaigns/{id}/activity`) junto con
  snapshots de estado, y la web los pinta.
- **Trazas**: span raíz al lanzar la campaña → `TracingInterceptor` de Temporal → span `agent <rol>`
  en la activity → el CLI del Agent SDK hereda `TRACEPARENT` y exporta sus spans al mismo backend OTLP.

## De un fin a tareas independientes (fan-out)

```
Brief (M vídeos con temática) ─▶ creative-director ─▶ CreativePlan (N entregables = vídeo × plataforma)
                                   │  [gate: plan creativo]
                                   ▼
                              producer ─▶ ProductionPlan = N × TaskGraph (DAG)
                                   │
          ┌────────────────────────┼────────────────────────┐
          ▼                        ▼                        ▼
   DeliverableWorkflow       DeliverableWorkflow      DeliverableWorkflow     ← en paralelo
   oleada 1: genai-broll · copy                                                ← en paralelo
   oleada 2: edit-otio (cluster, preview ffmpeg)    [gate picture lock]
   oleada 3: conform (workstation)
   oleada 4: color · audio · gfx                                               ← en paralelo
   oleada 5: render-master                          [gate versión final]       
   QA ─▶ (fallo) re-ejecuta hojas con feedback ─▶ QA
          └────────────────────────┬────────────────────────┘
                                   ▼
                        [gate: revisión final] ─▶ merge lakeFS ─▶ GOLD
```

`dag.topo_order()` calcula las "oleadas": todo lo que no depende entre sí corre a la vez.

## Dónde corre cada cosa

| Componente            | Dónde                                   | Por qué                                         |
|-----------------------|-----------------------------------------|-------------------------------------------------|
| API, workers agentes  | Kubernetes (CPU), escalado con KEDA      | elástico, barato, sin estado                    |
| Workers media         | Kubernetes (CPU/GPU), scale-to-zero      | ffmpeg/whisper/preview OTIO a demanda           |
| ComfyUI               | **GPU box dedicada** (por defecto) · k8s opcional | rendimiento nativo, NVMe, modelos calientes |
| Generación en la nube | worker `gen-cloud` en el cluster (sin GPU) | Higgsfield (a elección) y RunPod (desborde) son APIs |
| ComfyUI remoto        | GPU en la nube con URL + worker `comfy-remote` | RunPod Pod, Modal o VM con GPU |
| DaVinci Resolve       | **Workstations** (worker edge)           | requiere Studio, GPU, UI y scripting local      |
| Temporal, lakeFS, PG  | Kubernetes (Helm + CloudNativePG)        | estado durable, HA                              |
| Object storage        | S3/GCS/Azure o Ceph RGW                  | volumen de media                                |

### El patrón "edge worker" (Resolve y GPUs)
La workstation ejecuta `studio-resolve-edge`: se conecta **saliente** a Temporal y consume la cola
`resolve-edge`. No hay que abrir puertos ni meter Resolve en un contenedor. Varias workstations =
varias réplicas. Para afinidad por proyecto, usa colas `resolve-edge-<estación>`.
Las GPUs siguen el mismo patrón: cada ComfyUI tiene a su lado un worker que toma un job cada vez
de su cola (`comfy-video`/`comfy-image`/`comfy-voice`). Backpressure natural: si la GPU está ocupada, el job espera.

**Nunca** pongas un worker de generación en una workstation de edición con una sola GPU: competiría
por VRAM con Resolve. Con dos GPUs, sepáralas con `CUDA_VISIBLE_DEVICES`.
