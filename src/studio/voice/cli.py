"""`studio-voice`: biblioteca de voces y preparación de guiones desde la terminal.

    studio-voice register mi-voz grabacion.wav [--consent consentimiento.pdf] [--owner "Nombre Apellido"] \\
        [--accent es-ES|en-US|en-GB|...] [--name "Mi voz"] [--lexicon lexico.yaml]
    studio-voice list
    studio-voice show mi-voz
    studio-voice prepare guion.txt [--voice mi-voz | --language en] [--max-seconds 30]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from studio.voice.jobs import ACCENTS
from studio.voice.library import VoiceProfile, list_voices, load_voice, register_voice
from studio.voice.qa import check_reference
from studio.voice.script import prepare


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="studio-voice", description="Biblioteca de voces y guiones de locución")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("register", help="registra una versión nueva de una voz")
    r.add_argument("voice_id")
    r.add_argument("reference", type=Path, help="WAV de 10-30 s, mono, sin ruido ni reverberación")
    r.add_argument("--consent", type=Path, default=None, help="documento de consentimiento del dueño (opcional)")
    r.add_argument("--owner", default="", help="dueño de la voz (opcional)")
    r.add_argument("--accent", default="es-ES", choices=sorted(ACCENTS),
                   help="decide el modelo y el idioma (el acento US/UK lo pone la grabación)")
    r.add_argument("--name", default="")
    r.add_argument("--lexicon", type=Path, help="YAML término: pronunciación")

    sub.add_parser("list", help="voces registradas")
    s = sub.add_parser("show", help="perfil de una voz")
    s.add_argument("voice_id")

    p = sub.add_parser("prepare", help="normaliza un guion y lo divide en bloques (no genera nada)")
    p.add_argument("script", type=Path)
    p.add_argument("--voice", default="")
    p.add_argument("--language", default="", help="es | en (por defecto, el de la voz o es)")
    p.add_argument("--max-seconds", type=float, default=30)

    a = ap.parse_args(argv)
    if a.cmd == "register":
        for issue in check_reference(a.reference):
            print(f"aviso: referencia {issue}", file=sys.stderr)
        lexicon = yaml.safe_load(a.lexicon.read_text("utf-8")) if a.lexicon else {}
        prof = register_voice(VoiceProfile(voice_id=a.voice_id, owner=a.owner, accent=a.accent,
                                           language=ACCENTS[a.accent], display_name=a.name, lexicon=lexicon or {}),
                              a.reference, a.consent)
        print(f"Registrada {prof.voice_id} v{prof.version} -> {prof.reference_path()}")
    elif a.cmd == "list":
        print("\n".join(list_voices(_store())) or "(biblioteca vacía)")
    elif a.cmd == "show":
        print(yaml.safe_dump(load_voice(a.voice_id).model_dump(), allow_unicode=True, sort_keys=False))
    elif a.cmd == "prepare":
        voice = load_voice(a.voice) if a.voice else None
        blocks = prepare(a.script.read_text("utf-8"), voice.lexicon if voice else {}, a.max_seconds,
                         language=a.language or (voice.language if voice else "es"))
        print(json.dumps([b.model_dump() for b in blocks], ensure_ascii=False, indent=2))
    return 0


def _store():  # noqa: ANN202
    from studio.medallion.store import MediaStore
    return MediaStore()


if __name__ == "__main__":
    raise SystemExit(main())
