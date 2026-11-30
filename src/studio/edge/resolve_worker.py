"""Workers 'edge' para workstations con DaVinci Resolve Studio.

- `make resolve-jobs` (studio-resolve-jobs): cola `resolve-jobs`, solo jobs deterministas (conform, render y la
  sesión interactiva de ADR-0010). No necesita el MCP. 1 a la vez.
- `make resolve-edge` (studio-resolve-edge): cola `resolve-edge`, agentes de acabado que conducen Resolve por MCP.
Separadas: un agente largo ya no bloquea los jobs (antes compartían el único hueco).

Resolve necesita GPU, licencia Studio y su API de scripting LOCAL
(Preferences > General > External scripting using: Local). No se mete en un pod.
La workstation ejecuta este worker, que SALE hacia Temporal (sin puertos entrantes) y atiende
la cola `resolve-edge` con dos tipos de trabajo:

1. Adaptadores deterministas (sin LLM): timeline.conform (OTIO -> timeline) y render.master.
2. Agentes de acabado (colorist, sound-designer, motion-designer, finishing-editor), que necesitan
   una sesión interactiva con Resolve vía su MCP nativo.

Resolve es un recurso exclusivo: 1 actividad a la vez por workstation.
Si un editor humano está trabajando, para el worker (o usa una cola dedicada por estación).
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil

from studio.config import get_settings


def main() -> None:
    """Agentes de acabado (cola resolve-edge): necesitan el MCP de Resolve."""
    from studio.orchestrator.activities import run_task
    from studio.orchestrator.worker import run_worker

    logging.basicConfig(level=logging.INFO)
    s = get_settings()
    if not shutil.which(s.resolve_mcp_command):
        raise SystemExit(f"No encuentro el MCP de Resolve ({s.resolve_mcp_command}). En Resolve Studio 21.1+: "
                         "File › Setup AI Assistants; o fija STUDIO_RESOLVE_MCP_COMMAND.")
    queue = os.environ.get("STUDIO_WORKER_QUEUE", s.queue_resolve)
    asyncio.run(run_worker(queue, [run_task], with_workflows=False, max_concurrent_activities=1))


def main_jobs() -> None:
    """Jobs deterministas de Resolve (cola resolve-jobs): conform, render y la sesión interactiva."""
    from studio.edge.resolve_adapter import (
        conform_otio_resolve,
        prepare_resolve_session,
        render_resolve,
        render_resolve_session,
    )
    from studio.orchestrator.worker import run_worker

    logging.basicConfig(level=logging.INFO)
    s = get_settings()
    queue = os.environ.get("STUDIO_WORKER_QUEUE", s.queue_resolve_jobs)
    asyncio.run(run_worker(queue, [conform_otio_resolve, render_resolve, prepare_resolve_session,
                                   render_resolve_session], with_workflows=False, max_concurrent_activities=1))


if __name__ == "__main__":
    main()
