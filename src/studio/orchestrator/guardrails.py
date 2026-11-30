"""Guardrails deterministas sobre lo que entrega un agente (ADR-0007, regla 3 de CLAUDE.md).

Se ejecutan en `run_task` en cuanto el agente dice "done" y ANTES de cualquier gate humano. Si algo no
cuadra, el mismo agente recibe un reintento con el problema exacto como feedback; si vuelve a fallar, la
tarea queda FAILED (gate de fallo). Una persona nunca revisa un entregable que declara ficheros que no
existen, que escribe en bronze o que no dice de qué vídeo es.

Puro salvo por el almacén, que se inyecta (tests con un almacén falso).
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from studio.models import AssetRef, Layer, TaskResult, TaskSpec


class Store(Protocol):
    def exists(self, path: str, branch: str) -> bool: ...
    def get_file(self, ref: AssetRef, dest: Path) -> Path: ...


def _common(outputs: list[AssetRef], branch: str, video_id: str, store: Store) -> list[str]:
    problems: list[str] = []
    for o in outputs:
        if o.layer == Layer.BRONZE or o.path.startswith("bronze/"):
            problems.append(f"{o.path}: está en bronze, que es inmutable. Escribe en silver.")
            continue
        if not store.exists(o.path, branch):
            problems.append(f"{o.path}: no existe en la rama {branch}. Escríbelo (medallion) o no lo declares.")
        if video_id and video_id not in o.path.split("/"):
            problems.append(f"{o.path}: la ruta no lleva el video_id '{video_id}' (silver/<proyecto>/{video_id}/...).")
    return problems


def _otio(outputs: list[AssetRef], branch: str, store: Store) -> list[str]:
    from studio.timeline.otio_tools import loads, summarize

    problems: list[str] = []
    for o in outputs:
        if not o.path.endswith(".otio"):
            continue
        try:
            with tempfile.TemporaryDirectory() as tmp:
                f = store.get_file(AssetRef(layer=Layer.SILVER, path=o.path, branch=branch, kind="json"),
                                   Path(tmp) / "t.otio")
                tl = loads(f.read_text(encoding="utf-8"))
                summarize(tl)
                bad = sorted({u for c in tl.find_clips()
                              if (u := str(getattr(c.media_reference, "target_url", "") or ""))
                              and not u.startswith(("bronze/", "silver/", "gold/"))})
                if bad:
                    problems.append(
                        f"{o.path}: referencia media fuera del lago ({', '.join(bad[:4])}). El conform solo lee "
                        "bronze/silver/gold: sube esos ficheros a silver (medallion.upload_local_file) o "
                        "referencia el stem ya mezclado.")
        except (ValueError, KeyError, json.JSONDecodeError, OSError) as e:
            problems.append(f"{o.path}: el timeline OTIO no es válido ({e}).")
        except Exception as e:  # noqa: BLE001 - el parser de OTIO lanza sus propios tipos
            problems.append(f"{o.path}: el timeline OTIO no es válido ({type(e).__name__}: {e}).")
    return problems


_STOP = {"de", "la", "el", "los", "las", "y", "a", "en", "para", "pa", "por", "con", "un", "una", "que", "mi", "tu",
         "the", "to", "for", "and", "of", "my", "your", "me", "te", "lo", "más", "mas", "more"}


def cta_mismatch(written: str, spoken: str) -> bool:
    """¿El CTA escrito dice otra cosa que el hablado? Compara palabras con contenido (sin artículos ni
    preposiciones): si no comparten al menos la mitad de las del hablado, no es el mismo CTA."""
    from studio.transcript.view import norm

    def content(s: str) -> set[str]:
        return {w for w in (norm(t) for t in s.split()) if w and w not in _STOP}

    sp, wr = content(spoken), content(written)
    if not sp or not wr:
        return False
    return len(sp & wr) / len(sp) < 0.5


def _copy(outputs: list[AssetRef], branch: str, store: Store) -> list[str]:
    """copy*.json: si declara el CTA hablado (`spoken_cta`, de semantics.json), el CTA escrito tiene que decir lo
    mismo; si es distinto a propósito, `cta_note` lo explica (la persona lo verá en el gate)."""
    problems: list[str] = []
    for o in outputs:
        name = o.path.rsplit("/", 1)[-1]
        if not (name.startswith("copy") and name.endswith(".json")):
            continue
        try:
            with tempfile.TemporaryDirectory() as tmp:
                data = json.loads(store.get_file(AssetRef(layer=Layer.SILVER, path=o.path, branch=branch,
                                                          kind="json"), Path(tmp) / "c.json").read_text("utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            problems.append(f"{o.path}: no es un JSON válido ({e}).")
            continue
        spoken, written = str(data.get("spoken_cta") or ""), str(data.get("cta") or "")
        if spoken and written and cta_mismatch(written, spoken) and not str(data.get("cta_note") or "").strip():
            problems.append(f"{o.path}: el CTA escrito («{written}») no dice lo mismo que el hablado («{spoken}»). "
                            "Alinéalo con lo que se dice en el vídeo o explica en `cta_note` por qué difiere.")
    return problems


# Guardrails propios de cada rol, además de los comunes
BY_ROLE: dict[str, Callable[[list[AssetRef], str, Store], list[str]]] = {
    "story-editor": _otio,
    "sound-designer": _otio,
    "finishing-editor": _otio,
    "social-strategist": _copy,
}


def check(task: TaskSpec, result: TaskResult, *, branch: str, video_id: str, store: Store) -> list[str]:
    """Problemas de la salida (vacío = pasa). Solo se mira lo que el agente da por terminado."""
    if result.status != "done":
        return []
    outs = list(result.outputs)
    problems = _common(outs, branch, video_id, store)
    extra = BY_ROLE.get(str(task.role))
    if extra and not problems:
        problems += extra(outs, branch, store)
    return problems


def feedback(problems: list[str]) -> str:
    return ("Comprobación automática de la plataforma (no la ha hecho una persona): tu entrega no cumple:\n"
            + "\n".join(f"- {p}" for p in problems)
            + "\nCorrígelo y vuelve a entregar. Si no puedes, devuelve status=failed y explica por qué.")


def summary(problems: list[str]) -> dict[str, Any]:
    return {"guardrails": problems}
