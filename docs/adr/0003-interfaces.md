# ADR-0003 · Interfaces: web de revisión (AG-UI), Kitsu para media y Langfuse para trazas

Fecha: 2026-11-19 · Estado: aceptado

## Contexto
La plataforma solo tenía interfaces técnicas (Temporal UI, lakeFS UI) y la cabina MCP. Los gates
exponían un id, no qué había que revisar; no había forma de ver a los agentes trabajar ni de seguir
una campaña de punta a punta en una traza. Además, el estudio produce series (vlog): una campaña
con varios vídeos, cada uno con su temática.

## Decisión
1. **Observabilidad con OpenTelemetry → Langfuse** (self-hosted). Una traza por campaña: span raíz
   al lanzarla, `TracingInterceptor` de Temporal, span `agent <rol>` por ejecución y spans del CLI del
   Agent SDK colgando por `TRACEPARENT`. Contenido de prompts/tools desactivado por defecto.
2. **Revisión de media en Kitsu**; texto y estructura en la web propia. Decidido por la persona:
   «media en Kitsu, texto en web». `config/review.yaml` lo fija por rol y tipo de gate.
3. **Web de revisión propia en `web/`** (Next.js + shadcn/ui-style + tokens en un único `theme.css`).
   Los agentes corren en activities de Temporal, no en una petición HTTP, así que la actividad en
   vivo se publica por Postgres `NOTIFY` y la API la reemite como eventos **AG-UI** por SSE.
4. **Campaña → vídeos → entregables.** `Brief.videos[]` (temática, material, plataformas);
   `DeliverableSpec.video_id`; fan-out por vídeo × plataforma. Un brief sin vídeos equivale a uno.

## Alternativas descartadas
- Constructores visuales de flujos (n8n, Langflow, Dify): duplican la orquestación de Temporal y
  romperían «un rol = un fichero».
- Construir anotación por fotograma en la web propia: Kitsu ya lo resuelve y es open source.
- CopilotKit como cliente del stream: está pensado para chat con un agente por petición; aquí hay
  varios runs intercalados por campaña. La web consume los eventos AG-UI con `EventSource` y los
  tipos de `@ag-ui/core`, sin acoplarse a un runtime de agente.

## Consecuencias
- Nuevos servicios: Langfuse (+ ClickHouse, Redis), Kitsu, `studio-kitsu-bridge`, `studio-web`.
- Los search attributes de Temporal (`CampaignId`, `VideoId`, `Platform`, `Stage`) hay que
  registrarlos por cluster, o desactivarlos con `STUDIO_TEMPORAL_SEARCH_ATTRIBUTES=false`.
- Identidad del revisor en la web: nombre libre (`X-Studio-User`) hasta integrar SSO.
- Kitsu es AGPL-3.0: se usa como servicio aparte, sin modificarlo.
- **Despliegue con campañas en curso:** este cambio altera los comandos que emiten los workflows (ids
  de los entregables `cmp--<vídeo>--<entregable>`, activity de Kitsu antes de los gates de media,
  local activity que fija `review.yaml`, id `:final-review:0`). Un historial antiguo reproducido con el
  código nuevo da error de no determinismo. Antes de desplegar, deja terminar (o cancela) las campañas
  en curso, o despliega con Worker Versioning.
- El destino de revisión de cada gate y el uso de search attributes se fijan al arrancar la campaña y
  quedan en el historial: cambiar `review.yaml` solo afecta a campañas nuevas.
- El coste de las activities de planificación (plan creativo, plan de producción) y de QA aún no se
  suma a `cost_by_role`; sí el de todas las tareas de producción.
