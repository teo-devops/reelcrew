"""Rutas por tema. main.py conserva el catálogo, campañas, gates y operación; aquí va lo que escribe en
las bibliotecas (voz, marca) y el Playground."""

from __future__ import annotations

from fastapi import FastAPI


def register_routers(app: FastAPI) -> None:
    from studio.api.routers import brand, material, playground, references, voices

    app.include_router(voices.router)
    app.include_router(brand.router)
    app.include_router(playground.router)
    app.include_router(material.router)
    app.include_router(references.router)
