"""Biblioteca de voces en bronze (inmutable, versionada en lakeFS `main`).

    bronze/_voices/<voice_id>/v<n>/reference.wav   10-30 s de voz limpia (mono, sin reverb ni ruido)
    bronze/_voices/<voice_id>/v<n>/consent.pdf     consentimiento escrito del dueño de la voz
    bronze/_voices/<voice_id>/v<n>/voice.yaml      idioma, modelo, léxico de pronunciación y presets

Sin consentimiento registrado no se genera con esa voz. Una referencia nueva es una versión nueva:
lo ya generado sigue apuntando a la versión con la que se hizo.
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
    owner: str                               # dueño de la voz (quien firmó el consentimiento)
    consent_file: str = "consent.pdf"
    lexicon: dict[str, str] = Field(default_factory=dict)          # término -> cómo se pronuncia
    presets: dict[str, dict[str, float]] = Field(default_factory=dict)
    notes: str = ""

    def reference_path(self) -> str:
        return voice_path(self.voice_id, self.version, "reference.wav")

    def consent_path(self) -> str:
        return voice_path(self.voice_id, self.version, self.consent_file)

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
    """Perfil de una voz (la última versión si no se indica). Falla si no hay consentimiento."""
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
    if not store.exists(profile.consent_path(), _main()):
        raise PermissionError(f"La voz '{voice_id}' v{v} no tiene consentimiento registrado: no se genera")
    return profile


def register_voice(profile: VoiceProfile, reference: Path, consent: Path,
                   store: MediaStore | None = None) -> VoiceProfile:
    """Sube una versión nueva de la voz a bronze (rama main) y la confirma en lakeFS."""
    if not VOICE_ID.match(profile.voice_id):
        raise ValueError(f"voice_id inválido '{profile.voice_id}' (minúsculas, números y guiones)")
    if reference.suffix.lower() != ".wav":
        raise ValueError("La referencia debe ser WAV (mono, 44.1/48 kHz, 10-30 s)")
    store = store or MediaStore()
    vs = versions(store, profile.voice_id)
    profile = profile.model_copy(update={"version": (vs[-1] + 1) if vs else 1,
                                         "consent_file": f"consent{consent.suffix.lower()}"})
    main = _main()
    store.put_file(reference, profile.reference_path(), main, "audio")
    store.put_file(consent, profile.consent_path(), main, "other")
    with tempfile.TemporaryDirectory() as tmp:
        y = Path(tmp) / "voice.yaml"
        y.write_text(yaml.safe_dump(profile.model_dump(exclude={"voice_id", "version"}), allow_unicode=True,
                                    sort_keys=False), encoding="utf-8")
        store.put_file(y, voice_path(profile.voice_id, profile.version, "voice.yaml"), main, "other")
    store.commit(main, f"voz {profile.voice_id} v{profile.version} (dueño: {profile.owner})",
                 {"voice_id": profile.voice_id, "version": str(profile.version)})
    return profile
