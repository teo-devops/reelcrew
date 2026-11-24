"""Lectura del despliegue en Kubernetes con `kubectl` (solo verbos de lectura, argumentos fijos).

Sirve igual a la IA (MCP) que a una persona: qué overlays hay, qué crearía uno, qué pods hay en el
namespace y sus logs. Nunca aplica ni borra nada.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

from studio.config import get_settings

NAMESPACE = "studio"
TIMEOUT_S = 20
NAME_RE = re.compile(r"^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$")  # nombres DNS de k8s: nada de opciones colables


def _kubectl(*args: str, timeout: int = TIMEOUT_S) -> tuple[bool, str]:
    if not shutil.which("kubectl"):
        return False, "kubectl no está instalado en esta máquina"
    try:
        p = subprocess.run(["kubectl", *args], capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return False, f"kubectl {' '.join(args[:2])} no respondió en {timeout} s"
    return p.returncode == 0, (p.stdout if p.returncode == 0 else p.stderr.strip()[-2000:])


def overlays() -> list[dict[str, Any]]:
    """Overlays de infra/k8s/overlays con sus componentes (onprem, cloud, hybrid, dev, prod)."""
    import yaml

    base = get_settings().repo_root / "infra" / "k8s" / "overlays"
    out = []
    for d in sorted(p for p in base.iterdir() if (p / "kustomization.yaml").exists()):
        k = yaml.safe_load((d / "kustomization.yaml").read_text(encoding="utf-8")) or {}
        out.append(
            {
                "name": d.name,
                "path": str(d.relative_to(get_settings().repo_root)),
                "resources": k.get("resources", []),
                "components": [c.rsplit("/", 1)[-1] for c in k.get("components", [])],
                "images": [f"{i.get('newName', i.get('name'))}:{i.get('newTag', '')}" for i in k.get("images", [])],
            }
        )
    return out


def render(overlay: str) -> dict[str, Any]:
    """Lo que crearía `kubectl apply -k` con ese overlay (tipo y nombre de cada recurso), sin aplicarlo."""
    if overlay not in {o["name"] for o in overlays()}:
        raise ValueError(f"Overlay desconocido '{overlay}'. Disponibles: {[o['name'] for o in overlays()]}")
    path = get_settings().repo_root / "infra" / "k8s" / "overlays" / overlay
    ok, out = _kubectl("kustomize", str(path))
    if not ok:
        return {"ok": False, "error": out}
    import yaml

    docs = [d for d in yaml.safe_load_all(out) if d]
    return {
        "ok": True,
        "overlay": overlay,
        "resources": [
            {
                "kind": d.get("kind"),
                "name": d.get("metadata", {}).get("name"),
                "namespace": d.get("metadata", {}).get("namespace", ""),
            }
            for d in docs
        ],
    }


def context() -> dict[str, Any]:
    ok, ctx = _kubectl("config", "current-context", timeout=5)
    if not ok:
        return {"ok": False, "error": ctx}
    reach, err = _kubectl("get", "namespace", NAMESPACE, "-o", "name", timeout=8)
    return {
        "ok": True,
        "context": ctx.strip(),
        "cluster_reachable": reach or "NotFound" in err,
        "namespace_exists": reach,
        "error": "" if reach else err,
    }


def pods(namespace: str = NAMESPACE) -> dict[str, Any]:
    """Pods del namespace con su estado, reinicios y el motivo si no están sanos."""
    if not NAME_RE.match(namespace):
        raise ValueError("namespace inválido")
    ok, out = _kubectl("get", "pods", "-n", namespace, "-o", "json")
    if not ok:
        return {"ok": False, "error": out}
    rows = []
    for p in json.loads(out).get("items", []):
        st = p.get("status", {})
        cs = st.get("containerStatuses", []) or []
        waiting = [c["state"]["waiting"].get("reason", "") for c in cs if "waiting" in c.get("state", {})]
        terminated = [c.get("lastState", {}).get("terminated", {}).get("reason", "") for c in cs]
        rows.append(
            {
                "name": p["metadata"]["name"],
                "phase": st.get("phase"),
                "ready": f"{sum(c.get('ready', False) for c in cs)}/{len(cs)}",
                "restarts": sum(c.get("restartCount", 0) for c in cs),
                "app": p["metadata"].get("labels", {}).get("app", ""),
                # problema = lo que pasa AHORA; el motivo del último reinicio va aparte (puede ser antiguo)
                "problem": ", ".join(r for r in waiting if r),
                "last_restart_reason": ", ".join(r for r in terminated if r),
            }
        )
    return {"ok": True, "namespace": namespace, "pods": rows}


def logs(pod: str, namespace: str = NAMESPACE, tail: int = 200, previous: bool = False) -> dict[str, Any]:
    """Últimas líneas del log de un pod (o del contenedor anterior si reinició)."""
    if not NAME_RE.match(pod) or not NAME_RE.match(namespace):
        raise ValueError("nombre de pod o namespace inválido")
    args = ["logs", pod, "-n", namespace, f"--tail={max(1, min(tail, 2000))}", "--all-containers=true"]
    if previous:
        args.append("--previous")
    ok, out = _kubectl(*args)
    return {"ok": ok, "pod": pod, "log": out}


def events(namespace: str = NAMESPACE, limit: int = 50) -> dict[str, Any]:
    """Eventos recientes del namespace que no son normales (CrashLoop, ImagePull, FailedScheduling…)."""
    if not NAME_RE.match(namespace):
        raise ValueError("namespace inválido")
    ok, out = _kubectl(
        "get", "events", "-n", namespace, "--field-selector", "type!=Normal", "--sort-by=.lastTimestamp", "-o", "json"
    )
    if not ok:
        return {"ok": False, "error": out}
    items = json.loads(out).get("items", [])[-limit:]
    return {
        "ok": True,
        "events": [
            {
                "object": f"{e['involvedObject'].get('kind')}/{e['involvedObject'].get('name')}",
                "reason": e.get("reason"),
                "message": e.get("message", "")[:500],
                "count": e.get("count", 1),
                "last": e.get("lastTimestamp"),
            }
            for e in items
        ],
    }
