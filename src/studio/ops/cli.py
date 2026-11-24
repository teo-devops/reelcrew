"""`studio-doctor`: diagnóstico de la instalación desde el terminal (o en CI con --json).

    studio-doctor                 todas las comprobaciones
    studio-doctor --area workers  solo un área (config, llm, temporal, storage, database, observability,
                                  workers, providers)
    studio-doctor --json          informe completo en JSON
    studio-doctor stuck           workflows que no avanzan
    studio-doctor explain <id>    estado y fallos de un workflow

Sale con código 1 si alguna comprobación falla (útil como readiness o en un pipeline).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from studio.ops.checks import Report, diagnose

MARK = {"ok": "✔", "warn": "!", "fail": "✘", "skip": "·"}


def _print(report: Report, verbose: bool) -> None:
    area = ""
    for c in sorted(report.checks, key=lambda c: c.area):
        if c.area != area:
            area = c.area
            print(f"\n{area.upper()}")
        print(f"  {MARK[c.status]} {c.summary}")
        if c.hint and c.status in ("warn", "fail"):
            print(f"      → {c.hint}")
        if verbose and c.detail:
            print(f"      {json.dumps(c.detail, ensure_ascii=False)[:400]}")
    n = report.counts
    print(
        f"\nEstado: {report.status.upper()} · {n['ok']} ok, {n['warn']} avisos, {n['fail']} fallos "
        f"({report.duration_ms} ms)"
    )


async def _workflows(cmd: str, wid: str | None) -> int:
    from studio.ops.temporal import client_or_none, explain, stuck

    client, err = await client_or_none()
    if client is None:
        print(f"Temporal no responde: {err}", file=sys.stderr)
        return 1
    data = await (explain(client, wid) if cmd == "explain" and wid else stuck(client))
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="studio-doctor", description="Diagnóstico de studio-agents")
    ap.add_argument("cmd", nargs="?", default="check", choices=["check", "stuck", "explain"])
    ap.add_argument("workflow_id", nargs="?")
    ap.add_argument("--area", action="append", help="limita a un área (repetible)")
    ap.add_argument("--json", action="store_true", help="informe en JSON")
    ap.add_argument("-v", "--verbose", action="store_true", help="incluye el detalle medido")
    ap.add_argument(
        "--source",
        choices=["auto", "api", "local"],
        default="auto",
        help="auto: la API del despliegue (STUDIO_OPS_API_URL) si responde; local: este proceso",
    )
    a = ap.parse_args(argv)
    if a.cmd != "check":
        if a.cmd == "explain" and not a.workflow_id:
            ap.error("explain necesita el id del workflow")
        return asyncio.run(_workflows(a.cmd, a.workflow_id))
    try:
        report, origin = asyncio.run(diagnose(a.source, set(a.area) if a.area else None))
    except RuntimeError as e:
        print(f"{e}. Usa --source local para diagnosticar desde esta máquina.", file=sys.stderr)
        return 2
    if not a.json:
        print(f"Origen del diagnóstico: {origin}")
    if a.json:
        print(report.model_dump_json(indent=2))
    else:
        _print(report, a.verbose)
    return 1 if report.status == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
