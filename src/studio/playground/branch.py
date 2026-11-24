"""La rama de experimentos de cada persona: `playground-<usuario>`, creada desde main y puesta al día con
main antes de cada experimento (para ver voces y kits publicados después de crearla).

Nunca se fusiona hacia main: lo que valga se PROMUEVE a la rama de una campaña (promote.py).
"""

from __future__ import annotations

import httpx

from studio.voice.takes import playground_branch

__all__ = ["ensure_playground", "playground_branch"]


def ensure_playground(store, user: str) -> str:  # noqa: ANN001 - MediaStore (import diferido en la API)
    branch = playground_branch(user)
    main = store.s.lakefs_main_branch
    store.ensure_branch(branch, main)
    try:
        store.merge(main, branch, f"playground {branch}: al día con {main}")
    except httpx.HTTPStatusError as e:
        text = e.response.text.lower()
        if e.response.status_code not in (400, 409) or not any(w in text for w in ("no changes", "no difference",
                                                                                     "nothing to merge")):
            raise
    return branch
