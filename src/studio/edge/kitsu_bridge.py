"""Puente Kitsu -> Temporal: convierte "Done" / "Retake" en Kitsu en la decisión del gate.

Reconcilia por sondeo (cada STUDIO_KITSU_POLL_S): recorre los gates pendientes que viven en Kitsu,
lee el estado de su tarea y, si está decidido, envía el signal al workflow dueño. Además escucha los
eventos de Kitsu (`task:update`) para reaccionar al momento; si los eventos no llegan, el sondeo basta.
Es idempotente: un gate ya resuelto deja de estar pendiente y no se vuelve a enviar.
"""

from __future__ import annotations

import asyncio
import logging
import threading

from studio.config import get_settings
from studio.integrations.kitsu import _lock, decision_from_status, login
from studio.orchestrator.client import Studio

log = logging.getLogger("studio.kitsu-bridge")


def _read_task(task_id: str) -> tuple[str, str, str]:
    """(estado, último comentario, persona) de una tarea de Kitsu."""
    with _lock:
        gazu = login()
        task = gazu.task.get_task(task_id)
        status = gazu.task.get_task_status(task["task_status_id"])
        last = gazu.task.get_last_comment_for_task(task) or {}
        person = (last.get("person") or {}).get("full_name", "") if isinstance(last.get("person"), dict) else ""
        return status.get("short_name", ""), last.get("text", "") or "", person


async def reconcile(studio: Studio) -> int:
    """Una pasada: devuelve cuántos gates se decidieron."""
    decided = 0
    for c in await studio.list_campaigns(running_only=True, limit=1000):
        try:
            gates = await studio.gates(c["campaign_id"])
        except Exception:  # noqa: BLE001 - una campaña que no responde no bloquea a las demás
            log.exception("no se pudieron leer los gates de %s", c["campaign_id"])
            continue
        for g in gates:
            if g.status != "pending" or g.review_in != "kitsu" or not g.kitsu_task_id:
                continue
            try:
                status, comment, person = await asyncio.to_thread(_read_task, g.kitsu_task_id)
                d = decision_from_status(status, comment, person)
                if d is None:
                    continue
                await studio.approve(g.id, d["approved"], d["notes"], d["by"])
            except Exception:  # noqa: BLE001 - un gate roto no bloquea al resto
                log.exception("no se pudo reconciliar el gate %s con Kitsu", g.id)
                continue
            decided += 1
            log.info("gate %s <- Kitsu %s (%s)", g.id, status, person)
    return decided


def _listen(wake: asyncio.Event, loop: asyncio.AbstractEventLoop) -> None:
    try:
        import gazu

        with _lock:
            login()
        client = gazu.events.init()
        gazu.events.add_listener(client, "task:update", lambda _data: loop.call_soon_threadsafe(wake.set))
        gazu.events.run_client(client)
    except Exception as e:  # noqa: BLE001 - sin eventos seguimos con el sondeo
        log.warning("eventos de Kitsu no disponibles (%s); solo sondeo", e)


async def run() -> None:
    s = get_settings()
    if not s.kitsu_url:
        raise SystemExit("STUDIO_KITSU_URL vacío: el puente de Kitsu no tiene nada que hacer")
    studio = await Studio.create()
    wake = asyncio.Event()
    threading.Thread(target=_listen, args=(wake, asyncio.get_running_loop()), daemon=True).start()
    while True:
        try:
            await reconcile(studio)
        except Exception:  # noqa: BLE001
            log.exception("fallo reconciliando con Kitsu; reintento en el siguiente ciclo")
        wake.clear()
        try:
            await asyncio.wait_for(wake.wait(), timeout=s.kitsu_poll_s)
        except TimeoutError:
            pass


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run())


if __name__ == "__main__":
    main()
