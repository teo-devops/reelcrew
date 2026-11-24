"""Piezas compartidas por las rutas de la API: el Studio, quién llama, 404 de Temporal y URLs de vista previa."""

from __future__ import annotations

from typing import Any

from fastapi import Header, HTTPException

from studio.medallion.layers import KIND_BY_EXT, kind_of  # noqa: F401 - reexportado para las rutas
from studio.models import AssetRef

state: dict[str, Any] = {}   # "studio": Studio (los tests inyectan uno falso)


def studio() -> Any:
    return state["studio"]


def current_user(x_studio_user: str | None = Header(default=None)) -> str:
    """Quién hace el cambio (cabecera x-studio-user, hasta que haya SSO). Obligatorio al escribir."""
    user = (x_studio_user or "").strip()
    if not user:
        raise HTTPException(401, "Falta tu nombre (cabecera x-studio-user): ponlo en la web antes de cambiar nada")
    return user


def not_found(e: Exception) -> bool:
    from temporalio.service import RPCError, RPCStatusCode
    return isinstance(e, RPCError) and e.status == RPCStatusCode.NOT_FOUND


def store() -> Any:
    from studio.medallion.store import MediaStore
    return MediaStore()


def with_preview_urls(payload: Any) -> Any:
    """Añade `url` presignada a cada fichero del lago ({layer, path}) para verlo o escucharlo en la web."""
    s = None

    def walk(x: Any) -> Any:
        nonlocal s
        if isinstance(x, dict):
            x = {k: walk(v) for k, v in x.items()}
            if {"layer", "path"} <= x.keys() and isinstance(x.get("path"), str):
                try:
                    s = s or store()
                    x["url"] = s.presigned_url(AssetRef.model_validate(x))
                except Exception:  # noqa: BLE001 - sin lakeFS se muestra solo la ruta
                    pass
            return x
        if isinstance(x, list):
            return [walk(v) for v in x]
        return x
    return walk(payload)
