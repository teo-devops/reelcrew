"""Biblioteca de voces en bronze (inmutable, versionada en lakeFS `main`).

    bronze/_voices/<voice_id>/v<n>/reference.wav   10-30 s de voz limpia (mono, sin reverb ni ruido)
    bronze/_voices/<voice_id>/v<n>/consent.pdf     documento de consentimiento del dueño (OPCIONAL)
    bronze/_voices/<voice_id>/v<n>/voice.yaml      idioma, modelo, léxico de pronunciación y presets

El documento de consentimiento es opcional (ADR-0008): si se sube, se guarda con la versión y la web lo
muestra; si no, la voz se registra igual. Una referencia nueva es una versión nueva: lo ya generado sigue
apuntando a la versión con la que se hizo.

Revocar una voz no borra nada (bronze es inmutable): añade `bronze/_voices/<voice_id>/revoked.yaml` y desde
ese momento no se genera con ninguna de sus versiones.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from studio.config import get_settings
from studio.medallion import voice_path
from studio.medallion.store import MediaStore
from studio.models import AssetRef, Layer

VOICE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")

# Ajustes de partida por función dramática del bloque. Se afinan por voz en voice.yaml (`presets`).
DEFAULT_PRESETS: dict[str, dict[str, float]] = {
    "hook":       {"exaggeration": 0.7, "cfg_weight": 0.4, "temperature": 0.85},
    "desarrollo": {"exaggeration": 0.5, "cfg_weight": 0.5, "temperature": 0.75},
    "cierre":     {"exaggeration": 0.6, "cfg_weight": 0.45, "temperature": 0.8},
}
FUNCTIONS = tuple(DEFAULT_PRESETS)


class VoiceProfile(BaseModel):
    voice_id: str
    version: int = 1
    display_name: str = ""
    language: str = "es"                     # código del modelo (es, en, pt...)
    accent: str = "es-ES"                    # decide el modelo de la plantilla (es-ES, es-LATAM...)
    owner: str = ""                          # dueño de la voz (opcional)
    consent_file: str = ""                   # documento de consentimiento en la versión; vacío = sin documento
    lexicon: dict[str, str] = Field(default_factory=dict)          # término -> cómo se pronuncia
    presets: dict[str, dict[str, float]] = Field(default_factory=dict)
    notes: str = ""

    def reference_path(self) -> str:
        return voice_path(self.voice_id, self.version, "reference.wav")

    def consent_path(self) -> str:
        """Ruta del documento de consentimiento ("" si la versión no tiene)."""
        return voice_path(self.voice_id, self.version, self.consent_file) if self.consent_file else ""

    def preset(self, function: str) -> dict[str, float]:
        if function not in DEFAULT_PRESETS:
            raise ValueError(f"Función '{function}' desconocida. Usa una de {list(FUNCTIONS)}")
        return {**DEFAULT_PRESETS[function], **self.presets.get(function, {})}


def _main() -> str:
    return get_settings().lakefs_main_branch


def versions(store: MediaStore, voice_id: str) -> list[int]:
    prefix = f"{Layer.BRONZE}/_voices/{voice_id}/"
    found = {int(m.group(1)) for k in store.list(prefix, _main())
             if (m := re.match(rf"{re.escape(prefix)}v(\d+)/voice\.yaml$", k))}
    return sorted(found)


def list_voices(store: MediaStore) -> list[str]:
    prefix = f"{Layer.BRONZE}/_voices/"
    return sorted({k[len(prefix):].split("/", 1)[0] for k in store.list(prefix, _main()) if k.endswith("voice.yaml")})


def load_voice(voice_id: str, store: MediaStore | None = None, version: int | None = None) -> VoiceProfile:
    """Perfil de una voz (la última versión si no se indica). Falla si la voz está revocada."""
    if not VOICE_ID.match(voice_id):
        raise ValueError(f"voice_id inválido '{voice_id}' (minúsculas, números y guiones)")
    store = store or MediaStore()
    vs = versions(store, voice_id)
    if not vs:
        raise KeyError(f"La voz '{voice_id}' no está en la biblioteca. Regístrala: studio-voice register ...")
    v = version or vs[-1]
    with tempfile.TemporaryDirectory() as tmp:
        ref = AssetRef(layer=Layer.BRONZE, path=voice_path(voice_id, v, "voice.yaml"), branch=_main(), kind="other")
        data: dict[str, Any] = yaml.safe_load(store.get_file(ref, Path(tmp) / "voice.yaml").read_text("utf-8")) or {}
    profile = VoiceProfile(**{**data, "voice_id": voice_id, "version": v})
    if (rev := revocation(voice_id, store)) is not None:
        raise PermissionError(f"La voz '{voice_id}' está revocada desde {rev.get('at', '?')} "
                              f"por {rev.get('by', '?')}: {rev.get('reason', '')}")
    return profile


def _revoked_path(voice_id: str) -> str:
    return f"{Layer.BRONZE}/_voices/{voice_id}/revoked.yaml"


def _read_yaml(store: MediaStore, path: str) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        ref = AssetRef(layer=Layer.BRONZE, path=path, branch=_main(), kind="other")
        return yaml.safe_load(store.get_file(ref, Path(tmp) / "f.yaml").read_text("utf-8")) or {}


def revocation(voice_id: str, store: MediaStore) -> dict[str, Any] | None:
    """Datos de la revocación (quién, cuándo, por qué) o None si la voz se puede usar."""
    path = _revoked_path(voice_id)
    return _read_yaml(store, path) if store.exists(path, _main()) else None


def read_profile(voice_id: str, version: int, store: MediaStore) -> VoiceProfile:
    """Perfil tal cual está guardado, sin comprobar la revocación (para mostrarlo)."""
    data = _read_yaml(store, voice_path(voice_id, version, "voice.yaml"))
    return VoiceProfile(**{**data, "voice_id": voice_id, "version": version})


def revoke(voice_id: str, by: str, reason: str, store: MediaStore | None = None) -> dict[str, Any]:
    """Revoca la voz (todas sus versiones). Solo añade un fichero: lo generado antes queda trazado."""
    from datetime import UTC, datetime

    store = store or MediaStore()
    if not versions(store, voice_id):
        raise KeyError(f"La voz '{voice_id}' no está en la biblioteca")
    if revocation(voice_id, store) is not None:
        raise FileExistsError(f"La voz '{voice_id}' ya está revocada")
    if not reason.strip():
        raise ValueError("Indica el motivo de la revocación")
    data = {"by": by, "reason": reason.strip(), "at": datetime.now(UTC).isoformat(timespec="seconds")}
    with tempfile.TemporaryDirectory() as tmp:
        y = Path(tmp) / "revoked.yaml"
        y.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        store.put_file(y, _revoked_path(voice_id), _main(), "other")
    store.commit(_main(), f"voz {voice_id} revocada por {by}", {"voice_id": voice_id, "revoked": "true"})
    return data


def new_version(voice_id: str, *, by: str, reference: Path | None = None, lexicon: dict[str, str] | None = None,
                presets: dict[str, dict[str, float]] | None = None, notes: str | None = None,
                store: MediaStore | None = None) -> VoiceProfile:
    """Versión nueva a partir de la última: cambia lo que se pase y copia el resto (referencia y
    documento de consentimiento incluidos, si lo hay)."""
    store = store or MediaStore()
    current = load_voice(voice_id, store)     # falla si está revocada
    for fn, values in (presets or {}).items():
        if fn not in DEFAULT_PRESETS:
            raise ValueError(f"Preset de función desconocida '{fn}'. Usa una de {list(FUNCTIONS)}")
        bad = set(values) - set(DEFAULT_PRESETS[fn])
        if bad:
            raise ValueError(f"Parámetros desconocidos en el preset '{fn}': {sorted(bad)}")
    update: dict[str, Any] = {}
    if lexicon is not None:
        update["lexicon"] = lexicon
    if presets is not None:
        update["presets"] = presets
    if notes is not None:
        update["notes"] = notes
    profile = current.model_copy(update=update)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        ref = reference or store.get_file(
            AssetRef(layer=Layer.BRONZE, path=current.reference_path(), branch=_main(), kind="audio"),
            work / "reference.wav")
        consent = None
        if current.consent_file and store.exists(current.consent_path(), _main()):
            consent = store.get_file(
                AssetRef(layer=Layer.BRONZE, path=current.consent_path(), branch=_main(), kind="other"),
                work / current.consent_file)
        return register_voice(profile, ref, consent, store, by=by)


def register_voice(profile: VoiceProfile, reference: Path, consent: Path | None = None,
                   store: MediaStore | None = None, by: str = "") -> VoiceProfile:
    """Sube una versión nueva de la voz a bronze (rama main) y la confirma en lakeFS."""
    if not VOICE_ID.match(profile.voice_id):
        raise ValueError(f"voice_id inválido '{profile.voice_id}' (minúsculas, números y guiones)")
    if reference.suffix.lower() != ".wav":
        raise ValueError("La referencia debe ser WAV (mono, 44.1/48 kHz, 10-30 s)")
    store = store or MediaStore()
    vs = versions(store, profile.voice_id)
    profile = profile.model_copy(update={"version": (vs[-1] + 1) if vs else 1,
                                         "consent_file": f"consent{consent.suffix.lower()}" if consent else ""})
    main = _main()
    store.put_file(reference, profile.reference_path(), main, "audio")
    if consent is not None:
        store.put_file(consent, profile.consent_path(), main, "other")
    with tempfile.TemporaryDirectory() as tmp:
        y = Path(tmp) / "voice.yaml"
        y.write_text(yaml.safe_dump(profile.model_dump(exclude={"voice_id", "version"}), allow_unicode=True,
                                    sort_keys=False), encoding="utf-8")
        store.put_file(y, voice_path(profile.voice_id, profile.version, "voice.yaml"), main, "other")
    owner = f" (dueño: {profile.owner})" if profile.owner else ""
    store.commit(main, f"voz {profile.voice_id} v{profile.version}{owner}",
                 {"voice_id": profile.voice_id, "version": str(profile.version), "by": by or profile.owner or "?"})
    return profile
