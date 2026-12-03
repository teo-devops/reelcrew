"""Sesión interactiva en Resolve (ADR-0010): `make resolve-session CAMPAIGN=… DELIVERABLE=…`.

Se ejecuta en la estación con Resolve Studio. Busca el gate `resolve-session` pendiente del entregable, abre su
proyecto y su timeline en Resolve (página Color) y lanza Claude Code con el agente `interactive-finisher` y solo los
MCP de la sesión (.mcp.resolve.json): el MCP oficial de Resolve, `studio` (gate_detail / decide), `medallion` y
`capabilities`. La persona dice qué quiere; el agente lo aplica, lo registra y, con «listo», aprueba el gate.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
from typing import Any

from studio.config import get_settings


def find_gate(gates: list[dict[str, Any]], deliverable: str) -> dict[str, Any] | None:
    """El gate de sesión pendiente de ese entregable (el de revisión más alta, si hubiera varios)."""
    mine = [g for g in gates if g.get("kind") == "resolve-session" and g.get("status") == "pending"
            and g.get("deliverable_id") == deliverable]
    return sorted(mine, key=lambda g: g["id"])[-1] if mine else None


def session_prompt(gate: dict[str, Any]) -> str:
    """Contexto del agente: qué sesión es, qué hay aplicado, qué falta y dónde registrar."""
    p = gate.get("payload", {})
    log_dir = (p.get("master_ffmpeg", "").rsplit("/", 1)[0] or
               f"silver/{gate['campaign_id']}/{gate.get('video_id', '')}/{gate.get('deliverable_id', '')}")
    return "\n".join([
        "## Sesión en curso",
        f"- Gate: `{gate['id']}` (campaña {gate['campaign_id']}, entregable {gate.get('deliverable_id')})",
        f"- Proyecto de Resolve: `{p.get('project')}` · timeline `{p.get('timeline')}`"
        f" · {p.get('size', ['?', '?'])[0]}x{p.get('size', ['?', '?'])[1]} a {p.get('fps')} fps",
        f"- Caduca: {p.get('expires_at')} (después se usa el master ffmpeg)",
        f"- Master ffmpeg de referencia: `{p.get('master_ffmpeg') or 'ninguno'}`",
        f"- Rama del lago: `campaign-{gate['campaign_id']}` · registro en `{log_dir}/finishing-session/`",
        "- Pendiente de la preparación: " + ("; ".join(p.get("notes") or []) or "nada"),
        *(["- La revisión anterior NO cumplió: " + "; ".join(p["problems"])] if p.get("problems") else []),
    ])


def _open_in_resolve(project: str, timeline: str) -> str:
    """Abre proyecto y timeline en Resolve. Devuelve un aviso si no se pudo (el agente lo intentará por MCP)."""
    try:
        from studio.edge.resolve_adapter import _resolve, _timeline_by_name

        r = _resolve()
        pm = r.GetProjectManager()
        proj = pm.LoadProject(project)
        if proj is None:
            return f"No pude abrir el proyecto '{project}' en Resolve."
        tl = _timeline_by_name(proj, timeline)
        if tl is None:
            return f"El proyecto está abierto pero no encuentro la timeline '{timeline}'."
        proj.SetCurrentTimeline(tl)
        r.OpenPage("color")
        return ""
    except Exception as e:  # noqa: BLE001 - sin scripting se sigue: el agente usa el MCP de Resolve
        return f"No pude conectar con Resolve por scripting ({e})."


async def _gates(campaign: str) -> list[dict[str, Any]]:
    from studio.orchestrator.client import Studio

    st = await Studio.create()
    return [g.model_dump(mode="json") for g in await st.gates(campaign)]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Abre la sesión interactiva en Resolve de un entregable")
    ap.add_argument("--campaign", required=True)
    ap.add_argument("--deliverable", required=True)
    ap.add_argument("--dry-run", action="store_true", help="enseña el contexto y el comando sin lanzar nada")
    a = ap.parse_args(argv)
    if not a.campaign or not a.deliverable:
        raise SystemExit("Uso: make resolve-session CAMPAIGN=cmp-… DELIVERABLE=…")
    gate = find_gate(asyncio.run(_gates(a.campaign)), a.deliverable)
    if gate is None:
        raise SystemExit(f"No hay sesión de Resolve pendiente para {a.deliverable} en {a.campaign} "
                         "(¿ya se decidió, caducó o la estación no la preparó?).")
    p = gate["payload"]
    warn = "" if a.dry_run else _open_in_resolve(p["project"], p["timeline"])
    prompt = session_prompt(gate) + (f"\n- Aviso al abrir: {warn}" if warn else "")
    root = get_settings().repo_root
    cmd = ["claude", "--agent", "interactive-finisher", "--mcp-config", str(root / ".mcp.resolve.json"),
           "--strict-mcp-config", "--append-system-prompt", prompt,
           "Hola. Dime qué hay aplicado en la sesión y qué falta, y espera mis indicaciones."]
    if a.dry_run:
        print(json.dumps({"gate": gate["id"], "cmd": cmd}, ensure_ascii=False, indent=2))
        return
    if warn:
        print(f"Aviso: {warn}", file=sys.stderr)
    if not shutil.which("claude"):
        raise SystemExit("No encuentro el CLI `claude` (Claude Code) en esta estación.")
    os.chdir(root)
    os.execvp("claude", cmd)


if __name__ == "__main__":
    main()
