# ADR-0007 · Orquestación robusta de agentes y oficina gráfica

Fecha: 2026-11-24 · Estado: aceptado

## Contexto
Una auditoría del orquestador (Temporal → activity `run_task` → Claude Agent SDK → feed de actividad →
AG-UI por SSE) encontró fallos de fiabilidad y huecos de control:

| # | Hallazgo |
|---|---|
| A1 | `run_task` pedía `heartbeat_timeout=10min`, pero `run_role` nunca latía: un agente de más de 10 min se reintentaba mientras el original seguía vivo (dos agentes, doble coste). Sin latido, la cancelación tampoco llegaba. |
| A2 | El DAG se ejecutaba por oleadas de Kahn: una tarea lenta frenaba toda su oleada. |
| A3 | Un fallo terminaba el entregable sin dar opción a reintentar o saltar la tarea. |
| A4 | Revisiones y reintentos empezaban de cero, aunque `session_id` estaba guardado. |
| A5 | El QA rehacía todas las tareas hoja, no la culpable. |
| A6 | Los criterios de aceptación solo los comprobaba el LLM; llegaban a la persona entregas con ficheros inexistentes. |
| A7 | Había tope de coste por tarea, no por campaña. |
| A8 | No se podía pausar ni cancelar una campaña en marcha. |
| A9 | El feed era `NOTIFY`: sin historia al recargar, límite de 8 KB, solo por campaña. |
| A10 | Usábamos 7 de los 31 eventos de AG-UI (el rol iba en `metadata` en vez de `SUBAGENT_*`). |

Se compararon AG-UI (protocolo que ya usamos) y CrewAI.

## Decisión
1. **No adoptamos el runtime de CrewAI.** Temporal ya da durabilidad, reintentos, gates y fan-out; CrewAI
   pasa por LiteLLM y esquivaría el Agent SDK, las skills, el enrutado MCP por rol y la telemetría.
   Tomamos sus patrones, reimplementados: guardrails por tarea, checkpoint/resume, router (gate de fallo)
   y event listeners (eventos persistidos).
2. **Latido de los agentes** (`agents/runtime.py`): `run_role` late cada 30 s dentro de una activity; el
   timeout de latido es de 2 min; una cancelación cierra el CLI del agente (`aclosing`).
3. **Planificador por tareas listas** (`DeliverableWorkflow._run_graph`): cada tarea arranca en cuanto
   terminan sus dependencias. Un fallo no lanza nada nuevo, espera a lo que corre y abre un **gate de
   fallo** (`task-failed`): reintentar, seguir sin ella (solo si nada depende) o abortar.
4. **Guardrails deterministas** (`orchestrator/guardrails.py`) antes de cualquier gate: cada salida existe
   en la rama, no está en bronze y lleva el `video_id`; el story-editor entrega OTIO válido. Si falla, el
   mismo agente recibe un reintento con el problema exacto; si vuelve a fallar, la tarea queda FAILED.
5. **Sesiones que sobreviven al pod** (`agents/sessions.py`): el transcript se copia a
   `silver/_sessions/<campaña>/` y una revisión lo restaura y continúa (`resume` + `fork_session`).
6. **QA dirigido**: `QAReport.retry_tasks` dice qué rehacer; vacío = las hojas, como antes.
7. **Presupuesto por campaña**: `Brief.max_budget_usd` (por defecto `max_budget_usd_per_campaign`, fijado
   al lanzar). Cada entregable recibe una parte igual de lo que queda tras planificar; al agotarla abre un
   gate `budget` (ampliar otra parte o parar).
8. **Pausar, reanudar y cancelar**: signal `control` en la campaña, propagada a sus entregables; API
   `POST /campaigns/{id}/{pause|resume|cancel}`, tool `control_campaign` del MCP `studio` y botones en la
   web. Cancelar cierra los gates pendientes como `cancelled` y no publica en gold.
9. **Eventos persistidos** (`agent_events` en Postgres, retención de 30 días): el feed inserta y avisa por
   `NOTIFY` solo con el id. La API reemite con replay (`Last-Event-ID`/`?since=`), hay stream global
   `/activity` y `GET /agents/state` (último evento por rol).
10. **AG-UI completo**: cada ejecución de un rol es un subagente (`SUBAGENT_*`, `subagent_run_id`); qué
    hace cada rol viaja como `ACTIVITY_SNAPSHOT` (`studio.agent`); razonamiento como `REASONING_*`; estado
    de campaña como snapshot + `STATE_DELTA`; etapas como `STEP_*`; gates como `interrupts` en el estado.
11. **Compatibilidad**: todo el comportamiento nuevo de los workflows va tras `workflow.patched(
    "orchestration-v2")`. Un test reproduce un historial grabado con el código anterior.
12. **Oficina gráfica** en Sistema → Agentes: motor pixel-art de pixel-agents (MIT, commit fijado,
    vendorizado en `web/src/vendor/pixel-agents`; arte CC0 de JIK-A-4) movido por los eventos de arriba: un
    personaje por rol que teclea, lee, espera a la GPU o levanta la mano con un gate pendiente.

## Consecuencias
- Un agente colgado se detecta en 2 min, no en 2 h, y nunca se duplica.
- Una tarea fallida ya no tira el trabajo hecho del entregable; la decide una persona.
- La web recupera la historia al recargar; la oficina parte del último estado guardado.
- El presupuesto por entregable es una aproximación (reparto igual): un entregable caro pide ampliar
  aunque otro haya gastado poco.

## Trabajo futuro (P2)
- **Memoria entre campañas** al estilo de la memoria con scopes de CrewAI: lecciones de los rechazos
  humanos por rol y marca, recuperadas en el prompt de la siguiente campaña.
- **Replanificación dinámica**: que el producer pueda añadir o quitar tareas del grafo en marcha.
- Interrupts de AG-UI de verdad (cliente que resuelve el gate dentro del stream) cuando la web lo necesite.
