# ADR-0001 · Stack de la plataforma agéntica

**Estado:** aceptado · **Fecha:** 2026-11-19

## Contexto
Plataforma profesional para dirección, control y edición de vídeo social con agentes especializados,
integración con DaVinci Resolve y ComfyUI, datos en capas medallón y despliegue en Kubernetes.
Requisitos: tareas largas (renders, aprobaciones de días), paralelismo, trazabilidad, humanos en el bucle,
fácil de usar para perfiles creativos.

## Decisión
| Capa            | Elección                          | Alternativas consideradas                      |
|-----------------|-----------------------------------|------------------------------------------------|
| Agentes         | Claude Agent SDK + Skills + subagentes | LangGraph, CrewAI, OpenAI Agents SDK, Google ADK |
| Orquestación    | Temporal (durable execution)      | LangGraph checkpoints, Prefect, Argo Workflows, Restate |
| Herramientas    | MCP (Resolve, ComfyUI, medallion, studio) | APIs ad-hoc por agente                    |
| Datos           | lakeFS sobre S3 + Postgres/pgvector | Delta/Iceberg (para tablas, no para binarios), DVC |
| Infra           | Kubernetes + Argo CD + KEDA + GPU Operator | Docker Swarm, Nomad                      |

## Razones
- **Agent SDK + Skills**: el formato de roles y skills es el mismo que usan las personas en Claude Code;
  el equipo creativo y la plataforma comparten conocimiento versionado. MCP nativo.
- **Temporal**: estado durable, reintentos, signals para aprobaciones humanas, child workflows para
  fan-out, colas por tipo de máquina (cluster vs workstation). Sustituye "colas + crons + estados en BD".
- **LangGraph** es buena opción si prefieres grafos dinámicos dentro de un agente; aquí el grafo lo
  genera el producer como datos (TaskGraph) y Temporal lo ejecuta, lo que es más auditable.
- **lakeFS**: Git para objetos binarios. Ramas por campaña y merge como promoción a gold.

## Consecuencias
- Workflows deben ser deterministas (validado por el sandbox de Temporal en tests).
- Resolve no se containeriza: patrón edge worker en workstations.
- Coste LLM controlado por `max_budget_usd` por tarea y contabilizado por campaña.
