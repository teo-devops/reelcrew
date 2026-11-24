"""Marcas: varios brand kits versionados (bronze/_brand), importación desde estándares y exportación.

Importar es en dos pasos: `POST /brand-kits/import` devuelve una propuesta (kit parcial + roles asignados +
tokens sin asignar) y la persona la completa en la web; `POST /brand-kits/{id}/versions` la publica.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ValidationError

from studio.api.deps import current_user, store, with_preview_urls
from studio.api.uploads import received

router = APIRouter(prefix="/brand-kits", tags=["marca"])
User = Annotated[str, Depends(current_user)]


def _http(e: Exception) -> HTTPException:
    from studio.brand.fetch import FetchError

    if isinstance(e, HTTPException):
        return e
    if isinstance(e, KeyError):
        return HTTPException(404, str(e).strip("'\""))
    if isinstance(e, FileExistsError):
        return HTTPException(409, str(e))
    if isinstance(e, ValidationError):
        return HTTPException(422, "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()))
    if isinstance(e, FetchError | ValueError):
        return HTTPException(422, str(e))
    return HTTPException(503, f"No se pudo acceder a los brand kits: {e}")


async def _run(fn: Any, *args: Any, **kw: Any) -> Any:
    try:
        return await asyncio.to_thread(fn, *args, **kw)
    except Exception as e:  # noqa: BLE001
        raise _http(e) from e


def _store_or_none() -> Any:
    """El lago si responde; sin él, solo las semillas de config/brand (lectura)."""
    try:
        s = store()
        s.list("bronze/_brand/", s.s.lakefs_main_branch, 1)
        return s
    except Exception:  # noqa: BLE001
        return None


def _summary(kit: Any, versions: list[int]) -> dict:
    return {"id": kit.id, "name": kit.name, "version": kit.version, "versions": versions,
            "description": kit.description, "colors": kit.colors, "fonts": kit.fonts, "motion": kit.motion,
            "source": kit.source.model_dump(), "logos": len(kit.logos)}


@router.get("")
async def list_brand_kits() -> list[dict]:
    """Todos los kits: los publicados en el lago (última versión) y las semillas de config/brand (v0)."""
    from studio.brand.library import list_kits, load_kit, versions

    def load() -> list[dict]:
        s = _store_or_none()
        out = []
        for kit_id in list_kits(s):
            vs = versions(s, kit_id) if s is not None else []
            out.append(_summary(load_kit(kit_id, None, s), vs))
        return out
    return await _run(load)


@router.get("/{kit_id}")
async def brand_kit(kit_id: str, version: int | None = Query(None, ge=0)) -> dict:
    """Un kit completo con sus versiones, la comprobación de contraste y URLs de logos y tipografías."""
    from studio.brand.library import asset_ref, load_kit, versions
    from studio.brand.validate import check

    def load() -> dict:
        s = _store_or_none()
        kit = load_kit(kit_id, version, s)
        vs = versions(s, kit_id) if s is not None else []
        data = {**kit.model_dump(mode="json"), "versions": vs, "checks": check(kit),
                "logo_files": [{**lg.model_dump(), "asset": asset_ref(kit, "logos", lg.file).model_dump(mode="json")}
                               for lg in kit.logos] if kit.version else [],
                "font_assets": [{**f.model_dump(), "asset": asset_ref(kit, "fonts", f.file).model_dump(mode="json")}
                                for f in kit.font_files if f.file] if kit.version else []}
        return with_preview_urls(data) if s is not None else data
    return await _run(load)


class CheckBody(BaseModel):
    colors: dict[str, str]


@router.post("/check")
async def check_colors(body: CheckBody) -> dict:
    """Contraste WCAG y daltonismo de una paleta (el editor lo llama mientras se edita)."""
    from studio.brand.model import REQUIRED_COLORS, BrandKit
    from studio.brand.validate import check

    if missing := [r for r in REQUIRED_COLORS if r not in body.colors]:
        raise HTTPException(422, f"Faltan roles de color: {', '.join(missing)}")
    try:
        kit = BrandKit(id="tmp", name="tmp", colors=body.colors,
                       fonts={"display": "x", "heading": "x", "body": "x", "mono": "x"})
    except ValidationError as e:
        raise _http(e) from e
    return check(kit)


# ------------------------------------------------------------------ importar (propuesta, no guarda)
class ImportBody(BaseModel):
    source: str                                   # dtcg | url | figma
    doc: dict[str, Any] | None = None             # dtcg: contenido del fichero de tokens
    url: str = ""                                 # url: tokens.json o web pública; figma: URL o clave del fichero
    figma_token: str = ""                         # figma por API (no se guarda)
    mapping: dict[str, str] | None = None         # rol -> ruta de token elegida por la persona


@router.post("/import")
async def import_preview(body: ImportBody, user: User) -> dict:
    from studio.brand import dtcg, figma, web
    from studio.config import get_settings

    def preview() -> dict:
        extra: dict[str, Any] = {}
        if body.source == "dtcg":
            if not body.doc:
                raise ValueError("Falta el documento de tokens")
            doc = body.doc
        elif body.source == "url":
            got = web.from_url(body.url.strip())
            doc = got["doc"]
            extra = {"kind": got["kind"], "logos": got.get("logos", []), "suggested_name": got.get("name", ""),
                     "url": got["url"]}
        elif body.source == "figma":
            if body.doc:   # JSON exportado por un plugin / Tokens Studio / respuesta de la API pegada
                doc = figma.variables_to_dtcg(body.doc) if "variables" in json.dumps(body.doc)[:2000] else body.doc
            else:
                token = body.figma_token or get_settings().figma_token
                doc = figma.variables_to_dtcg(figma.fetch_variables(figma.file_key_from(body.url), token))
        else:
            raise ValueError("source debe ser dtcg, url o figma")
        res = dtcg.from_dtcg(doc, body.mapping)
        return {**res, **extra, "source": body.source, "requested_by": user}
    return await _run(preview)


@router.get("/fonts/google/{family}")
async def google_font_license(family: str) -> dict:
    """Si una familia está en Google Fonts y con qué licencia (solo se admiten OFL y Apache-2.0)."""
    from studio.brand.fonts import ACCEPTED, license_of

    lic = await _run(license_of, family)
    return {"family": family, "license": lic, "accepted": lic in ACCEPTED}


# ------------------------------------------------------------------ publicar una versión
@router.post("/{kit_id}/versions")
async def publish_kit(kit_id: str, user: User,
                      kit: Annotated[str, Form(description="JSON del kit (BrandKit sin id/version)")],
                      create: Annotated[bool, Form()] = False,
                      google_fonts: Annotated[str, Form(description='JSON [{"family", "weights": [..]}]')] = "[]",
                      logos: Annotated[list[UploadFile] | None, File()] = None,
                      fonts: Annotated[list[UploadFile] | None, File()] = None) -> dict:
    """Publica la versión siguiente del kit (v1 si es nuevo o era una semilla). Los logos y tipografías que
    no se suban se copian de la versión anterior."""
    from studio.brand.fonts import download
    from studio.brand.library import list_kits, register_kit, versions
    from studio.brand.model import BrandKit, FontFile
    from studio.brand.validate import check

    try:
        data = json.loads(kit)
        gfonts = json.loads(google_fonts or "[]")
    except json.JSONDecodeError as e:
        raise HTTPException(422, f"JSON inválido: {e}") from e
    try:
        model = BrandKit(**{**data, "id": kit_id, "version": 0})
    except ValidationError as e:
        raise _http(e) from e

    def publish(files: dict[str, Path], tmp: Path) -> dict:
        s = store()
        if create and kit_id in list_kits(s):
            raise FileExistsError(f"Ya existe el kit '{kit_id}': edítalo desde su ficha")
        if not create and kit_id not in list_kits(s):
            raise KeyError(f"El kit '{kit_id}' no existe")
        font_files = [f for f in model.font_files if f.source != "google" or f.file]
        for g in gfonts[:6]:
            got = download(str(g.get("family", "")), list(g.get("weights") or [400]), tmp / "gfonts")
            for f in got:
                files[f"fonts/{f['file']}"] = tmp / "gfonts" / f["file"]
            font_files += [FontFile(**f) for f in got]
        final = model.model_copy(update={"font_files": font_files})
        out = register_kit(final, s, by=user, assets=files)
        return {"id": out.id, "version": out.version, "previous": versions(s, kit_id)[:-1][-1:] or [0],
                "checks": check(out)}

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        files: dict[str, Path] = {}
        for kind, uploads, folder in (("image", logos or [], "logos"), ("font", fonts or [], "fonts")):
            for up in uploads:
                with received(up, kind) as r:
                    target = tmp / folder / r.name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(r.path.read_bytes())
                    files[f"{folder}/{r.name}"] = target
        return await _run(publish, files, tmp)


# ------------------------------------------------------------------ exportar
@router.get("/{kit_id}/tokens.json")
async def export_tokens(kit_id: str, version: int | None = Query(None, ge=0)) -> JSONResponse:
    """El kit como W3C Design Tokens (DTCG): para Style Dictionary, Tokens Studio o Figma."""
    from studio.brand.dtcg import to_dtcg
    from studio.brand.library import load_kit

    kit = await _run(load_kit, kit_id, version, _store_or_none())
    return JSONResponse(to_dtcg(kit), headers={
        "Content-Disposition": f'attachment; filename="{kit_id}-v{kit.version}.tokens.json"'})


@router.get("/{kit_id}/brand.css")
async def export_css(kit_id: str, version: int | None = Query(None, ge=0)) -> PlainTextResponse:
    """Variables CSS del kit (--brand-*) y @font-face con URLs firmadas (1 h) para previsualizar."""
    from studio.brand.css import brand_css
    from studio.brand.library import asset_ref, load_kit

    def css() -> str:
        s = _store_or_none()
        kit = load_kit(kit_id, version, s)
        urls = {}
        if s is not None and kit.version:
            for f in kit.font_files:
                if f.file:
                    try:
                        urls[f.file] = s.presigned_url(asset_ref(kit, "fonts", f.file))
                    except Exception:  # noqa: BLE001
                        pass
        text = brand_css(kit)
        for file, url in urls.items():
            text = text.replace(f'url("fonts/{file}")', f'url("{url}")')
        return text
    return PlainTextResponse(await _run(css), media_type="text/css")
