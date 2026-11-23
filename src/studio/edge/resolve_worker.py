"""Worker 'edge' para workstations con DaVinci Resolve Studio.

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

from studio.config import get_settings


def main() -> None:
    from studio.edge.resolve_adapter import conform_otio_resolve, render_resolve
    from studio.orchestrator.activities import run_task
    from studio.orchestrator.worker import run_worker

    logging.basicConfig(level=logging.INFO)
    s = get_settings()
    if not s.resolve_mcp_args:
        raise SystemExit("Define STUDIO_RESOLVE_MCP_ARGS (ruta al server.py del MCP de DaVinci Resolve)")
    queue = os.environ.get("STUDIO_WORKER_QUEUE", s.queue_resolve)
    asyncio.run(run_worker(queue, [run_task, conform_otio_resolve, render_resolve],
                           with_workflows=False, max_concurrent_activities=1))


if __name__ == "__main__":
    main()
