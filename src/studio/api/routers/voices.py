"""Estudio de voz: alta (consentimiento opcional, ADR-0008), versiones, optimización de la referencia,
lotes A/B, borrador de léxico y presets, y revocación. Lo que genera se queda en la rama
playground-<usuario>; lo que se publica es una versión nueva en bronze (main) por la librería de voz.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import secrets
import subprocess
import tempfile
from pathlib import Path
from typing import Annotated, Any

import yaml
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from studio.api.deps import current_user, not_found, store, studio, with_preview_urls
from studio.api.uploads import received
from studio.jobs import submit_capability
from studio.models import AssetRef, Layer

router = APIRouter(prefix="/voices", tags=["voces"])
User = Annotated[str, Depends(current_user)]


def _main() -> str:
    from studio.config import get_settings
    return get_settings().lakefs_main_branch


def _http(e: Exception) -> HTTPException:
    if isinstance(e, HTTPException):
        return e
    if isinstance(e, KeyError):
        return HTTPException(404, str(e).strip("'\""))
    if isinstance(e, PermissionError):
        return HTTPException(403, str(e))
    if isinstance(e, FileExistsError):
        return HTTPException(409, str(e))
    if isinstance(e, ValueError):
        return HTTPException(422, str(e))
    return HTTPException(503, f"No se pudo acceder a la biblioteca de voces: {e}")


async def _run(fn: Any, *args: Any, **kw: Any) -> Any:
    try:
        return await asyncio.to_thread(fn, *args, **kw)
    except Exception as e:  # noqa: BLE001
        raise _http(e) from e


# ------------------------------------------------------------------ ficha
@router.get("/{voice_id}")
async def voice_detail(voice_id: str) -> dict:
    from studio.voice.jobs import GENERAL_MODEL, MODEL_BY_ACCENT
    from studio.voice.library import DEFAULT_PRESETS, VOICE_ID, read_profile, revocation, versions

    if not VOICE_ID.match(voice_id):
        raise HTTPException(422, "voice_id inválido")

    def load() -> dict:
        s = store()
        vs = versions(s, voice_id)
        if not vs:
            raise KeyError(f"La voz '{voice_id}' no está en la biblioteca")
        rows = []
        for v in vs:
            p = read_profile(voice_id, v, s)
            rows.append({"version": v, "display_name": p.display_name, "accent": p.accent, "language": p.language,
                         "owner": p.owner, "notes": p.notes, "lexicon": p.lexicon,
                         "presets": {f: p.preset(f) for f in DEFAULT_PRESETS},
                         "custom_presets": p.presets,
                         "model": MODEL_BY_ACCENT.get(p.accent, GENERAL_MODEL),
                         "consent": bool(p.consent_file) and s.exists(p.consent_path(), _main()),
                         "reference": {"layer": "bronze", "path": p.reference_path(), "branch": _main(),
                                       "kind": "audio"},
                         "consent_file": {"layer": "bronze", "path": p.consent_path(), "branch": _main(),
                                          "kind": "document"} if p.consent_file else None})
        return with_preview_urls({"id": voice_id, "latest": vs[-1], "versions": rows[::-1],
                                  "revoked": revocation(voice_id, s)})
    return await _run(load)


# ------------------------------------------------------------------ alta
def _to_wav(src: Path, dst: Path) -> Path:
    try:
        subprocess.run(["ffmpeg", "-hide_banner", "-y", "-i", str(src), "-ac", "1", "-ar", "44100",
                        "-c:a", "pcm_s24le", str(dst)], check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError) as e:
        raise HTTPException(422, "No se pudo convertir la referencia a WAV: súbela como WAV mono 44.1 kHz") from e
    return dst


@router.post("")
async def create_voice(user: User,
                       voice_id: Annotated[str, Form()],
                       reference: Annotated[UploadFile, File()],
                       consent: Annotated[UploadFile | None, File()] = None,
                       owner: Annotated[str, Form()] = "",
                       display_name: Annotated[str, Form()] = "", accent: Annotated[str, Form()] = "es-ES",
                       notes: Annotated[str, Form()] = "",
                       lexicon: Annotated[str, Form(description="JSON {término: pronunciación}")] = "{}") -> dict:
    """Registra una voz nueva (v1) con su referencia. El documento de consentimiento es opcional (ADR-0008).
    El idioma sale del acento (es-ES -> es, en-GB -> en)."""
    from studio.voice.jobs import ACCENTS
    from studio.voice.library import VOICE_ID, VoiceProfile, register_voice, versions
    from studio.voice.qa import check_reference

    if not VOICE_ID.match(voice_id):
        raise HTTPException(422, "Id inválido: minúsculas, números y guiones (2-48)")
    if accent not in ACCENTS:
        raise HTTPException(422, f"Acento desconocido '{accent}': {sorted(ACCENTS)}")
    try:
        lex = {str(k): str(v) for k, v in (json.loads(lexicon or "{}") or {}).items()}
    except (json.JSONDecodeError, AttributeError) as e:
        raise HTTPException(422, "El léxico debe ser un objeto JSON {término: pronunciación}") from e
    profile = VoiceProfile(voice_id=voice_id, owner=owner.strip(), display_name=display_name.strip() or voice_id,
                           accent=accent, language=ACCENTS[accent], notes=notes, lexicon=lex)
    has_consent = consent is not None and bool(consent.filename)
    with received(reference, "audio") as ref, \
            (received(consent, "consent") if has_consent else contextlib.nullcontext()) as cons:
        def register() -> tuple[VoiceProfile, list[str]]:
            s = store()
            if versions(s, voice_id):
                raise FileExistsError(f"Ya existe la voz '{voice_id}': crea una versión nueva desde su ficha")
            with tempfile.TemporaryDirectory() as tmp:
                wav = ref.path if ref.type == "wav" else _to_wav(ref.path, Path(tmp) / "reference.wav")
                warnings = check_reference(wav)
                consent_file = None
                if cons is not None:
                    consent_file = Path(tmp) / f"consent.{cons.type}"
                    consent_file.write_bytes(cons.path.read_bytes())
                return register_voice(profile, wav, consent_file, s, by=user), warnings
        out, warnings = await _run(register)
    return {"id": out.voice_id, "version": out.version, "warnings": warnings}


# ------------------------------------------------------------------ versiones y revocación
class NewVersion(BaseModel):
    reference_path: str | None = Field(None, description="WAV preparado en silver (playground): nueva referencia")
    lexicon: dict[str, str] | None = None
    presets: dict[str, dict[str, float]] | None = None
    notes: str | None = None


@router.post("/{voice_id}/versions")
async def publish_version(voice_id: str, body: NewVersion, user: User) -> dict:
    """Publica una versión nueva (bronze, main) con los cambios; lo no indicado se copia de la última."""
    from studio.playground.branch import playground_branch
    from studio.voice.library import new_version

    def publish() -> dict:
        s = store()
        with tempfile.TemporaryDirectory() as tmp:
            ref = None
            if body.reference_path:
                if not body.reference_path.startswith("silver/") or not body.reference_path.endswith(".wav"):
                    raise ValueError("reference_path debe ser un .wav de silver (sale de «Optimizar referencia»)")
                ref = s.get_file(AssetRef(layer=Layer.SILVER, path=body.reference_path,
                                          branch=playground_branch(user), kind="audio"), Path(tmp) / "reference.wav")
            p = new_version(voice_id, by=user, reference=ref, lexicon=body.lexicon, presets=body.presets,
                            notes=body.notes, store=s)
        return {"id": p.voice_id, "version": p.version}
    return await _run(publish)


class Revoke(BaseModel):
    reason: str


@router.post("/{voice_id}/revoke")
async def revoke_voice(voice_id: str, body: Revoke, user: User) -> dict:
    from studio.voice.library import revoke
    return await _run(revoke, voice_id, user, body.reason, store())


# ------------------------------------------------------------------ optimizar la referencia (voice.prepare)
class Prepare(BaseModel):
    version: int | None = None
    denoise: bool = True
    start_s: float = Field(0, ge=0)
    max_s: float = Field(30, gt=5, le=30)


@router.post("/{voice_id}/prepare")
async def prepare_reference(voice_id: str, body: Prepare, user: User) -> dict:
    """Lanza voice.prepare sobre la referencia: el resultado queda en tu playground para escucharlo y, si
    gusta, publicarlo como versión nueva."""
    from studio.playground.branch import ensure_playground
    from studio.voice.library import load_voice

    def setup() -> tuple[str, str, str]:
        s = store()
        p = load_voice(voice_id, s, body.version)
        branch = ensure_playground(s, user)
        out = f"silver/_voicelab/{voice_id}/reference/v{p.version}-{secrets.token_hex(3)}.wav"
        return branch, p.reference_path(), out
    branch, src, out = await _run(setup)
    job = await submit_capability(studio(), "voice.prepare",
                                  {"source_path": src, "out_path": out, "denoise": body.denoise,
                                   "start_s": body.start_s, "max_s": body.max_s},
                                  branch=branch, project="_voicelab", requested_by=user)
    return {"job_id": job, "out_path": out, "branch": branch}


# ------------------------------------------------------------------ laboratorio: lotes A/B
@router.post("/{voice_id}/batches")
async def start_batch(voice_id: str, body: dict[str, Any], user: User) -> dict:
    """Lote A/B: el mismo texto con cada combinación de la rejilla y cada semilla (máx. 12 takes).
    body: {text, function, version?, seeds: [..], grid: {exaggeration: [..], cfg_weight: [..], temperature: [..]}}"""
    from studio.voice.lab import build_batch
    from studio.voice.takes import BatchRequest

    try:
        req = BatchRequest(voice_id=voice_id, version=int(body.get("version") or 0), text=str(body.get("text", "")),
                           function=str(body.get("function", "desarrollo")), seeds=body.get("seeds") or [4242],
                           grid=body.get("grid") or {})
    except (ValueError, TypeError) as e:
        raise HTTPException(422, f"Petición de lote inválida: {e}") from e
    inp = await _run(build_batch, store(), req, user)
    wid = await studio().start_voice_batch(inp)
    return {"batch_id": inp.batch_id, "workflow_id": wid, "takes": len(inp.takes), "branch": inp.branch}


@router.get("/{voice_id}/batches")
async def list_batches(voice_id: str) -> list[dict]:
    try:
        return await studio().voice_batches(voice_id)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"No se pudieron listar los lotes: {e}") from e


def _ratings_path(voice_id: str, batch_id: str) -> str:
    from studio.voice.takes import batch_dir
    return f"{batch_dir(voice_id, batch_id)}/ratings.json"


def _read_json(s: Any, path: str, branch: str) -> dict:
    if not s.exists(path, branch):
        return {}
    with tempfile.TemporaryDirectory() as tmp:
        f = s.get_file(AssetRef(layer=Layer.SILVER, path=path, branch=branch, kind="json"), Path(tmp) / "f.json")
        return json.loads(f.read_text(encoding="utf-8"))


@router.get("/{voice_id}/batches/{batch_id}")
async def batch_detail(voice_id: str, batch_id: str, user: User) -> dict:
    from studio.playground.branch import playground_branch

    try:
        snap = await studio().voice_batch(voice_id, batch_id)
    except Exception as e:  # noqa: BLE001
        if not_found(e):
            raise HTTPException(404, f"Lote no encontrado: {batch_id}") from e
        raise HTTPException(503, f"No se pudo consultar el lote: {e}") from e
    branch = playground_branch(user)

    def enrich() -> dict:
        s = store()
        ratings = _read_json(s, _ratings_path(voice_id, batch_id), branch)
        for t in snap.get("takes", []):
            t["rating"] = ratings.get(t["take_id"], {})
            if t.get("audio_path"):
                t["audio"] = {"layer": "silver", "path": t["audio_path"], "branch": branch, "kind": "audio"}
        return with_preview_urls({**snap, "branch": branch})
    try:
        return await asyncio.to_thread(enrich)
    except Exception:  # noqa: BLE001 - sin lakeFS se devuelve el estado sin audio
        return snap


class Rating(BaseModel):
    stars: int = Field(0, ge=0, le=5)
    favorite: bool = False
    notes: str = ""


@router.patch("/{voice_id}/batches/{batch_id}/takes/{take_id}")
async def rate_take(voice_id: str, batch_id: str, take_id: str, body: Rating, user: User) -> dict:
    from studio.playground.branch import ensure_playground

    def save() -> dict:
        s = store()
        branch = ensure_playground(s, user)
        path = _ratings_path(voice_id, batch_id)
        ratings = _read_json(s, path, branch)
        ratings[take_id] = {**body.model_dump(), "by": user}
        s.put_json(ratings, path, branch)
        s.commit(branch, f"[{user}] valoración {voice_id}/{batch_id}/{take_id}", {"voice_id": voice_id})
        return ratings[take_id]
    return await _run(save)


# ------------------------------------------------------------------ borrador de léxico y presets
class Draft(BaseModel):
    lexicon: dict[str, str] = Field(default_factory=dict)
    presets: dict[str, dict[str, float]] = Field(default_factory=dict)
    notes: str = ""


@router.get("/{voice_id}/draft")
async def get_draft(voice_id: str, user: User) -> dict:
    """Borrador en tu playground; si no hay, el de la última versión publicada."""
    from studio.playground.branch import playground_branch
    from studio.voice.library import load_voice
    from studio.voice.takes import draft_path

    def load() -> dict:
        s = store()
        branch, path = playground_branch(user), draft_path(voice_id)
        p = load_voice(voice_id, s)
        if s.exists(path, branch):
            with tempfile.TemporaryDirectory() as tmp:
                f = s.get_file(AssetRef(layer=Layer.SILVER, path=path, branch=branch, kind="other"),
                               Path(tmp) / "draft.yaml")
                data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            return {**Draft(**data).model_dump(), "base_version": p.version, "saved": True}
        return {**Draft(lexicon=p.lexicon, presets=p.presets, notes=p.notes).model_dump(), "base_version": p.version,
                "saved": False}
    return await _run(load)


@router.put("/{voice_id}/draft")
async def put_draft(voice_id: str, body: Draft, user: User) -> dict:
    from studio.playground.branch import ensure_playground
    from studio.voice.jobs import check_overrides
    from studio.voice.library import FUNCTIONS
    from studio.voice.takes import draft_path

    for fn, values in body.presets.items():
        if fn not in FUNCTIONS:
            raise HTTPException(422, f"Preset de función desconocida '{fn}'")
        try:
            check_overrides(values)
        except ValueError as e:
            raise HTTPException(422, f"Preset '{fn}': {e}") from e

    def save() -> dict:
        s = store()
        branch = ensure_playground(s, user)
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "draft.yaml"
            f.write_text(yaml.safe_dump(body.model_dump(), allow_unicode=True, sort_keys=False), encoding="utf-8")
            s.put_file(f, draft_path(voice_id), branch, "other")
        s.commit(branch, f"[{user}] borrador de voz {voice_id}", {"voice_id": voice_id})
        return {"ok": True}
    return await _run(save)
