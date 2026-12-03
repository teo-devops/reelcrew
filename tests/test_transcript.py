"""La transcripción para modelos (ADR-0011): frases con id, muletillas, repeticiones, dudas, plano, la vista
markdown, montar por frases y las pistas de vocabulario para Whisper."""

import json
from pathlib import Path

import pytest

from studio.transcript.view import clips_for, expand_ids, sentences, transcript_md


def _tr(words, lang="es", dur=10.0):
    return {"language": lang, "duration": dur, "source": "silver/c/a1/proxy.mp4", "original": "bronze/x/a.mp4",
            "segments": [{"start": words[0][1], "end": words[-1][2], "text": "",
                          "words": [{"word": w, "start": s, "end": e, "probability": p} for w, s, e, p in words]}]}


WORDS = [  # palabra, inicio, fin, probabilidad
    ("Hoy", 0.0, 0.3, 0.99), ("toca", 0.35, 0.6, 0.98), ("montar", 0.65, 1.0, 0.97), ("el", 1.05, 1.15, 0.99),
    ("el", 1.2, 1.3, 0.99), ("minirack.", 1.35, 1.9, 0.42),
    ("eh", 2.6, 2.8, 0.9), ("la", 3.4, 3.5, 0.99), ("ventilación", 3.55, 4.2, 0.95), ("importa.", 4.25, 4.8, 0.99),
    ("Sígueme", 6.0, 6.4, 0.99), ("para", 6.45, 6.6, 0.99), ("más.", 6.65, 7.0, 0.99)]
SCENES = {"scenes": [{"start": 0.0, "end": 3.0}, {"start": 3.0, "end": 10.0}]}


def test_sentences_cut_by_punctuation_and_pause_with_marks():
    s = sentences(_tr(WORDS), SCENES)["sentences"]
    assert [x["id"] for x in s] == ["s001", "s002", "s003", "s004"]
    assert s[0]["text"] == "Hoy toca montar el el minirack." and s[0]["shot"] == 1
    first = s[0]["words"]
    assert first[3].get("repeat") and not first[4].get("repeat")           # «el el»: sobra el primero
    assert first[5].get("doubt")                                           # probabilidad 0.42
    assert s[1]["text"] == "eh" and s[1]["words"][0].get("filler")         # pausa > 0.45 s corta la frase
    assert s[2]["shot"] == 2 and s[2]["pause_before"] == pytest.approx(0.6)


def test_markers_are_fillers_only_when_isolated():
    ws = [("Pues", 0.0, 0.2, 1), ("mira,", 0.25, 0.5, 1), ("esto", 0.55, 0.8, 1), ("es", 0.85, 0.9, 1),
          ("este", 0.95, 1.2, 1), ("cable.", 1.25, 1.6, 1), ("Este", 2.5, 2.7, 1), ("rack", 3.1, 3.4, 1)]
    s = sentences(_tr(ws), None)["sentences"]
    flags = {w["w"]: bool(w.get("filler")) for x in s for w in x["words"]}
    assert flags["este"] is False and flags["Pues"] is False               # «este cable» y «Pues mira»: con sentido
    assert flags["Este"] is True                                           # aislado por pausas: muletilla


def test_markdown_view_is_one_line_per_sentence():
    md = transcript_md(sentences(_tr(WORDS), SCENES))
    lines = [x for x in md.splitlines() if x.startswith("s0")]
    assert lines[0].startswith("s001 [0.00–1.90] (plano 1) Hoy toca montar el el minirack.(?)")
    assert "{repite: el}" in lines[0] and "{muletilla: eh}" in lines[1]
    assert "⟨pausa 0.7 s⟩" in lines[1] and "bronze/x/a.mp4" in md


def test_clips_from_ids_drop_fillers_repeats_and_long_pauses():
    sents = sentences(_tr(WORDS), SCENES)
    assert expand_ids(["s001-s002", "s004"], ["s001", "s002", "s003", "s004"]) == ["s001", "s002", "s004"]
    with pytest.raises(ValueError, match="desconocida"):
        expand_ids(["s009"], ["s001"])
    clips = clips_for(sents, ["s001-s003"])
    # s001 sin el primer «el» (se parte ahí), s002 (eh) fuera, s003 entera; márgenes de 0.08 s
    assert clips[0] == {"in_s": 0.0, "dur_s": 1.05}                       # hasta donde empieza el «el» quitado
    assert clips[1]["in_s"] == pytest.approx(1.15) and clips[-1]["in_s"] == pytest.approx(3.32)   # tras él
    assert all(not (2.6 <= c["in_s"] <= 2.8) for c in clips)
    full = clips_for(sents, ["s001"], trim_fillers=False)
    assert full == [{"in_s": 0.0, "dur_s": 1.98}]
    reordered = clips_for(sents, ["s004", "s001"])                         # el orden del montaje se respeta
    assert reordered[0]["in_s"] > reordered[-1]["in_s"]


def test_vocabulary_becomes_whisper_hints():
    from studio.edge.transcribe_worker import whisper_hints

    assert whisper_hints([]) == {}
    h = whisper_hints(["TECMOJO", "Raspberry Pi", "TECMOJO", " "])
    assert h["hotwords"] == "TECMOJO Raspberry Pi" and h["initial_prompt"].startswith("Vocabulario: TECMOJO")


def test_edit_from_sentences_writes_an_otio_with_proxy_and_original(tmp_path, monkeypatch):
    from studio.mcp import capabilities_server as cs
    from studio.timeline.otio_tools import loads

    sents = sentences(_tr(WORDS), SCENES)
    files = {"silver/c/a1/sentences.json": json.dumps(sents),
             "silver/c/a1/probe.json": json.dumps({"streams": [{"codec_type": "video", "r_frame_rate": "60/1"}]})}

    class Store:
        def get_file(self, ref, dest):
            dest.write_text(files[ref.path])
            return dest

        def exists(self, path, branch):
            return path in files

        def put_file(self, local, path, branch, kind="video", meta=None):
            files[path] = Path(local).read_text()

        def commit(self, *a, **k):
            return "c"
    monkeypatch.setattr(cs, "_store", lambda: Store())
    out = cs.edit_from_sentences([{"sentences": "silver/c/a1/sentences.json", "ids": ["s001", "s003"]}],
                                 "silver/c/v1/d1/edit_v1.otio", "b")
    tl = loads(files["silver/c/v1/d1/edit_v1.otio"])
    clip = tl.video_tracks()[0][0]
    assert out["fps"] == 60 and clip.media_reference.target_url == "silver/c/a1/proxy.mp4"
    assert clip.metadata["studio"]["source"] == "bronze/x/a.mp4" and len(out["clips"]) == 3
    with pytest.raises(ValueError, match="silver"):
        cs.edit_from_sentences([], "bronze/x.otio", "b")
