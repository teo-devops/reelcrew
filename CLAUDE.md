# ReelCrew — instrucciones de proyecto

ReelCrew es una plataforma agéntica end-to-end y open source (Apache-2.0) para producir vídeo para redes
sociales: entra un brief y un equipo de agentes lo convierte en masters por red, con personas aprobando
cada hito. Los identificadores técnicos (módulo `studio`, colas `studio-*`, variables `STUDIO_*`, MCP
`studio`) conservan el nombre anterior a propósito (ADR-0013).

Este repo es una plataforma de producción audiovisual multi-agente. Lo leen tanto los agentes
autónomos (Claude Agent SDK, `setting_sources=["project"]`) como las personas del equipo que usan
Claude Code / Claude Desktop con los MCP de `.mcp.json`.

## Mapa
- `.claude/agents/` → roles del equipo (prompt + tools + skills). Un fichero = un rol.
- `.claude/skills/` → conocimiento del oficio (neutral) + `tool-*` (cómo se hace en cada herramienta)
  + `ops-*` (operar y desplegar la propia plataforma: `ops-operar`, `ops-desplegar`).
- `config/capabilities.yaml` → capacidad (gen.video, timeline.conform...) → proveedores → cola/máquina,
  desborde a GPU en la nube. Proveedor: explícito > campaña > rol > plantilla > por defecto.
- `config/platforms.yaml` → specs técnicas por red social (fuente única para QA y render).
- `config/routing.yaml` → qué cola (dónde corre) y qué MCP (qué puede tocar) tiene cada rol.
- `config/review.yaml` → dónde se revisa cada gate humano (web o Kitsu).
- `workflows/reelkit/` · `workflows/hyperframes/` → plantillas de grafismo (capacidad `gfx.overlay`); `config/brand/`
  → brand kits (colores, fuentes, movimiento). Ver ADR-0006.
- `workflows/comfyui/` · `workflows/higgsfield/` → plantillas de generación aprobadas: un nombre lógico,
  una implementación por familia de proveedor (GPU propia/RunPod usan las de ComfyUI).
- `src/studio/orchestrator/` → workflows durables de Temporal (coordinación): planificador por tareas listas,
  gates de fallo y presupuesto, pausa/cancelación y guardrails deterministas (`guardrails.py`). Ver ADR-0007.
- `src/studio/medallion/` → capas bronze/silver/gold sobre lakeFS + S3.
- `src/studio/timeline/` → OTIO como contrato del montaje (+ adaptador ffmpeg).
- `src/studio/benchmark/` → estilo de vídeos de referencia: medir, leer el diseño, aplicar a una campaña y
  comparar (ADR-0012; Biblioteca → Referencias).
- `src/studio/edge/` → workers junto a las herramientas (Resolve: `resolve-jobs` y sesión interactiva ADR-0010;
  GPUs con ComfyUI), `gen-cloud` (Higgsfield, RunPod) y puente Kitsu.
- `src/studio/llm.py` → Claude vía API de Anthropic, Bedrock o Vertex. `docs/DEPLOYMENT.md` → cloud,
  servidores propios o híbrido.
- `src/studio/ops/` → diagnóstico de la instalación (una fuente): CLI `studio-doctor`, API `/ops/*`, MCP
  `studio-ops` (solo lectura) y la página Sistema → Salud.
- `src/studio/telemetry.py` · `activity_feed.py` · `agui.py` → trazas OTel, actividad en vivo, eventos AG-UI.
- `web/` → web de producción (Next.js): una página por tema (Producción · Biblioteca · Sistema). Valores visuales solo en `web/src/styles/theme.css`; piezas
  compartidas en `web/src/components/studio/`. Sistema → Agentes es una oficina pixel-art en vivo (motor
  vendorizado en `web/src/vendor/pixel-agents`).

## Reglas comunes
1. Bronze es inmutable. Silver es el espacio de trabajo. Gold solo vía QA + aprobación humana.
2. Cada campaña trabaja en su rama de lakeFS `campaign-<id>`; nunca escribas en `main` a mano.
3. Lo determinista (medir, convertir, validar) se hace con herramientas, no "a ojo" por un LLM.
4. Cita siempre assets por ruta lakeFS y timecode en segundos.
5. Ni roles ni skills de oficio nombran aplicaciones: piden capacidades. Lo específico vive en `tool-*`
   (y la operación de la plataforma, en `ops-*`).
6. El montaje se entrega como OTIO; el acabado es sin NLE (ffmpeg en el cluster) salvo que la instalación
   habilite Resolve (`STUDIO_RESOLVE_ENABLED`). Lo que la persona marca en cada vídeo (`treatments`) se cumple
   siempre (ADR-0009).
7. Idioma de trabajo: español. Locución, copy y subtítulos van en el idioma de cada vídeo del brief (es / en).
8. Una campaña puede tener varios vídeos (`Brief.videos`, cada uno con su temática): todo entregable
   lleva el `video_id` de su vídeo.
9. Por defecto se genera en la GPU propia. Higgsfield solo se usa si la campaña, el rol o la persona lo
   eligen. RunPod se usa si se elige o, si está configurado, como desborde cuando la GPU propia no
   arranca el job a tiempo.
10. El grafismo es una capa (overlay con alfa); si la base llega montada (`edit_mode: overlay_on_base`) no se
   toca: ni recortes ni borrar sus subtítulos. Las skills de terceros viven fijadas en `tool-*/vendor/`.
