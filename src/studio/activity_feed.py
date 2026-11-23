"""Actividad en vivo de los agentes: lo que hace cada rol mientras trabaja, para la web de revisión.

Los agentes corren dentro de activities de Temporal (no en una petición HTTP), así que publican cada
mensaje del Agent SDK en un canal de Postgres (`NOTIFY studio_activity`) y la API lo reemite como
eventos AG-UI por SSE (`studio.agui`). Nunca debe romper al agente: si Postgres no responde, se
registra y se sigue.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from studio.config import get_settings

log = logging.getLogger("studio.activity")
CHANNEL = "studio_activity"
MAX_PAYLOAD = 7000          # NOTIFY admite ~8000 bytes
MAX_TEXT = 1500


@dataclass
class FeedContext:
    campaign_id: str
    role: str
    task_id: str = ""
    deliverable_id: str = ""
    video_id: str = ""
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])


def _clip(v: Any, n: int = MAX_TEXT) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[: n - 1] + "…"


def events_from_message(ctx: FeedContext, msg: Any) -> list[dict[str, Any]]:
    """Traduce un mensaje del Agent SDK a eventos neutros del feed (puro, testeable)."""
    base = {"campaign_id": ctx.campaign_id, "role": ctx.role, "task_id": ctx.task_id,
            "deliverable_id": ctx.deliverable_id, "video_id": ctx.video_id, "run_id": ctx.run_id}
    out: list[dict[str, Any]] = []
    kind = type(msg).__name__
    if kind == "AssistantMessage":
        for b in getattr(msg, "content", []):
            bk = type(b).__name__
            if bk == "TextBlock" and getattr(b, "text", "").strip():
                out.append({**base, "type": "text", "text": _clip(b.text)})
            elif bk == "ToolUseBlock":
                out.append({**base, "type": "tool_call", "tool_call_id": b.id, "name": b.name,
                            "args": _clip(b.input, 800)})
    elif kind == "UserMessage":
        for b in getattr(msg, "content", []) if isinstance(getattr(msg, "content", None), list) else []:
            if type(b).__name__ == "ToolResultBlock":
                out.append({**base, "type": "tool_result", "tool_call_id": b.tool_use_id,
                            "content": _clip(b.content, 800), "is_error": bool(getattr(b, "is_error", False))})
    elif kind == "ResultMessage":
        out.append({**base, "type": "run_error" if msg.is_error else "run_finished",
                    "cost_usd": msg.total_cost_usd or 0.0,
                    "message": _clip(msg.result or "", 500) if msg.is_error else ""})
    return out


class Feed:
    """Publicador en un hilo propio: el bucle del agente nunca espera a Postgres.

    Si la conexión falla, se desactiva para el resto de la ejecución (la actividad en vivo es un extra).
    """

    def __init__(self, ctx: FeedContext) -> None:
        self.ctx = ctx
        self._off = not get_settings().activity_feed
        self._q: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=1000)
        self._thread: threading.Thread | None = None
        if not self._off:
            self._thread = threading.Thread(target=self._run, name=f"feed-{ctx.run_id}", daemon=True)
            self._thread.start()

    def _run(self) -> None:
        conn: Any = None
        while (event := self._q.get()) is not None:
            if self._off:
                continue
            try:
                if conn is None:
                    import psycopg
                    conn = psycopg.connect(get_settings().database_url, autocommit=True, connect_timeout=3)
                conn.execute("SELECT pg_notify(%s, %s)", (CHANNEL, encode(event)))
            except Exception as e:  # noqa: BLE001 - la actividad en vivo nunca rompe al agente
                log.warning("activity feed desactivado: %s", e)
                self._off = True
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    def _send(self, event: dict[str, Any]) -> None:
        if self._off:
            return
        try:
            self._q.put_nowait({**event, "ts": time.time()})
        except queue.Full:
            pass  # mejor perder un evento de actividad que frenar al agente

    def started(self) -> None:
        c = self.ctx
        self._send({"campaign_id": c.campaign_id, "role": c.role, "task_id": c.task_id,
                    "deliverable_id": c.deliverable_id, "video_id": c.video_id, "run_id": c.run_id,
                    "type": "run_started"})

    def message(self, msg: Any) -> None:
        for ev in events_from_message(self.ctx, msg):
            self._send(ev)

    def close(self, timeout_s: float = 5.0) -> None:
        if self._thread is not None:
            self._q.put(None)
            self._thread.join(timeout_s)


def encode(event: dict[str, Any]) -> str:
    """JSON dentro del límite de NOTIFY, recortando textos pero conservando ids y `ts`."""
    payload = json.dumps(event, ensure_ascii=False)
    if len(payload.encode()) > MAX_PAYLOAD:
        payload = json.dumps({k: (_clip(v, 300) if isinstance(v, str) else v) for k, v in event.items()},
                             ensure_ascii=False)
    return payload
