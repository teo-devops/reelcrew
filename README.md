# 🎬 ReelCrew

**Plataforma agéntica end-to-end y open source para producir vídeo para redes sociales.**
Entra un brief; sale un master por red (Instagram, TikTok, YouTube, LinkedIn…) listo para publicar.

[![CI](https://github.com/teo-devops/reelcrew/actions/workflows/ci.yml/badge.svg)](https://github.com/teo-devops/reelcrew/actions/workflows/ci.yml)
[![Licencia: Apache-2.0](https://img.shields.io/badge/licencia-Apache--2.0-blue.svg)](LICENSE)
![IA agéntica](https://img.shields.io/badge/IA-ag%C3%A9ntica-8A2BE2)

Un equipo de agentes especializados (dirección, producción, montaje, color, sonido, grafismo, voz,
IA generativa, copy y QA) convierte el brief en entregables por plataforma, con **personas aprobando los
hitos creativos** y toda la media versionada en capas **bronze → silver → gold**. El montaje es un dato
(OpenTimelineIO), el acabado no necesita NLE y la generación corre por defecto en tu propia GPU.

```
Brief ─▶ Dirección ─▶ Producción (N grafos) ─▶ ⇉ equipos en paralelo ⇉ ─▶ QA ─▶ ✅ Gold
              ▲ gate humano          ▲ gates: picture lock · look · final
```

**Para quién:** agencias y productoras de contenido social, equipos de marca in-house, creadores y
estudios que quieren su propia infraestructura. Modelo de negocio y ediciones: [docs/BUSINESS.md](docs/BUSINESS.md).

## Stack
| Capa | Tecnología |
|---|---|
| Agentes | **Claude Agent SDK** · roles en `.claude/agents` · **Skills** en `.claude/skills` |
| Orquestación durable | **Temporal** (workflows, child workflows, signals para aprobaciones, colas por máquina) |
| Capacidades | `gen.image` · `gen.video` · `gen.voice` · `gfx.overlay` · `timeline.preview` · `timeline.conform` · `render.master` como **jobs durables** |
| Herramientas | Workers **edge** junto a cada herramienta: ComfyUI (GPU dedicada) · DaVinci Resolve (workstation) · ffmpeg |
| Generación en la nube | **Higgsfield** (a elección) · **RunPod** (ComfyUI serverless, desborde automático) · ComfyUI remoto (RunPod Pod, Modal) |
| Despliegue | Cloud (EKS/GKE/AKS) · servidores propios con GPU (k3s) · híbrido — ver [DEPLOYMENT](docs/DEPLOYMENT.md) |
| Claude | API de Anthropic · Amazon Bedrock · Google Cloud (Vertex) |
| Montaje | **OpenTimelineIO** como contrato: el corte es un dato versionado, la NLE es un adaptador |
| MCP | Studio (cabina) · Capabilities · Medallion (lakeFS) · Resolve nativo (solo acabado) |
| Datos | **lakeFS** sobre S3 (ramas por campaña) · Postgres + pgvector (catálogo/búsqueda) |
| Interfaces | **Web de revisión** (Next.js + AG-UI) · **Kitsu** (media) · **Langfuse** (trazas OTel) · Temporal UI · lakeFS |
| Infra | **Kubernetes** · Argo CD · KEDA · NVIDIA GPU Operator · CloudNativePG · External Secrets |

## Estructura
```
.claude/agents/        11 roles del equipo (un .md = un rol; sirve a agentes y a personas)
.claude/skills/        skills de oficio (neutrales) + tool-* (Resolve, ComfyUI)
config/                platforms.yaml · routing.yaml (rol → cola + MCP) · capabilities.yaml (capacidad → proveedor)
workflows/comfyui/     plantillas ComfyUI aprobadas (workflow.json + manifest.yaml)
workflows/reelkit/     plantillas de grafismo (manifest.yaml + panels.py) · workflows/hyperframes/ (HTML/GSAP)
config/brand/          brand kits: colores, fuentes, movimiento, zonas del overlay
src/studio/
  models.py            contratos: Brief, CreativePlan, TaskGraph, TaskResult, QAReport
  agents/              registro de roles + runtime del Agent SDK
  orchestrator/        Temporal: CampaignWorkflow, DeliverableWorkflow, activities, DAG
  medallion/           capas, lakeFS store, ffmpeg determinista, ingesta bronze
  timeline/            OTIO: contrato de montaje + adaptador ffmpeg (preview)
  gfx/                 grafismo como capa: plan de cues, overlay con alfa (reelkit), master sobre la base
  mcp/                 servidores MCP: studio, capabilities, medallion
  edge/                workers junto a herramientas: Resolve (conform/render/acabado), ComfyUI (GPU)
  api/                 FastAPI (campañas, gates, actividad AG-UI por SSE)
web/                   web de producción (Next.js): resumen, campañas, aprobaciones, jobs, biblioteca (material, voces, plantillas, marca) y sistema (capacidades, plataformas, agentes)
infra/compose/         entorno local completo
infra/gpu-box/         ComfyUI + worker en máquina GPU dedicada (por defecto)
infra/k8s/             kustomize base + overlays + componente GPU opcional + platform (Argo CD)
docs/                  arquitectura, medallón, setup, ADRs
```

## Empezar
```bash
cp .env.example .env && make install && make up && make init
make demo
```
**¿Eres del equipo creativo? Empieza por la [guía rápida](docs/GUIA-RAPIDA.md).**

Guía de instalación: [docs/SETUP.md](docs/SETUP.md) · Producción (cloud / propio / híbrido): [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) · Arquitectura: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

## Añadir un rol o una skill
1. `.claude/agents/<rol>.md` (frontmatter: name, description, tools, skills) + entrada en `config/routing.yaml`
   + valor en `models.Role`.
2. `.claude/skills/<skill>/SKILL.md` (+ `scripts/`). Referénciala en el frontmatter del rol.
3. `make test` comprueba que todo rol tiene definición, routing y skills, y que ni roles ni skills de
   oficio nombran aplicaciones (lo específico va en `tool-*`).

## Añadir o cambiar una herramienta
Nuevo proveedor en `config/capabilities.yaml` + adaptador (activity) + worker edge en su máquina.
Agentes, skills de oficio y workflows no cambian. Ver [ADR-0002](docs/adr/0002-gpu-y-desacople.md).

## Licencia y comunidad
- Código bajo **[Apache-2.0](LICENSE)** · avisos en [NOTICE](NOTICE) y [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES.md).
- El nombre y el logo son marca: ver [TRADEMARKS](TRADEMARKS.md).
- [Contribuir](CONTRIBUTING.md) (DCO, sin CLA) · [Código de conducta](CODE_OF_CONDUCT.md) · [Seguridad](SECURITY.md).
- Nombre e identificadores técnicos (`studio`, colas `studio-*`): [ADR-0013](docs/adr/0013-reelcrew-nombre-licencia-y-modelo.md).
