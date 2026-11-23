"""Registro de roles. La definición vive en .claude/agents/<rol>.md (formato estándar de Claude Code).

Ventaja clave: el MISMO fichero sirve para
  1) que el orquestador ejecute el rol de forma autónoma (Claude Agent SDK), y
  2) que un humano del equipo invoque ese rol desde Claude Code / Claude Desktop.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from studio.config import get_settings


@dataclass(frozen=True)
class RoleDef:
    name: str
    description: str
    prompt: str
    tools: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    model: str | None = None
    path: Path | None = None


def parse_agent_md(path: Path) -> RoleDef:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        raise ValueError(f"{path}: falta frontmatter YAML")
    _, fm, body = text.split("---", 2)
    meta = yaml.safe_load(fm) or {}

    def _list(v: object) -> list[str]:
        if v is None:
            return []
        if isinstance(v, str):
            return [x.strip() for x in v.split(",") if x.strip()]
        return [str(x) for x in v]  # type: ignore[union-attr]

    return RoleDef(
        name=meta["name"],
        description=meta.get("description", ""),
        prompt=body.strip(),
        tools=_list(meta.get("tools")),
        skills=_list(meta.get("skills")),
        model=meta.get("model"),
        path=path,
    )


@lru_cache
def load_roles(agents_dir: Path | None = None) -> dict[str, RoleDef]:
    d = agents_dir or get_settings().repo_root / ".claude" / "agents"
    roles = {r.name: r for r in (parse_agent_md(p) for p in sorted(d.glob("*.md")))}
    if not roles:
        raise RuntimeError(f"No hay roles definidos en {d}")
    return roles


def get_role(name: str) -> RoleDef:
    roles = load_roles()
    if name not in roles:
        raise KeyError(f"Rol '{name}' no definido. Roles: {sorted(roles)}")
    return roles[name]
