"""Capa semántica de la transcripción (ADR-0011): el LLM propone, el código valida; y sus consumidores."""

import asyncio
import json

from studio.models import Chapter, Entity, HookCandidate, SpokenCTA, Term, TranscriptSemantics
from studio.transcript.semantics import canonicalize, plan_terms, validate
from studio.transcript.view import sentences

WORDS = [("Hoy", 0.0, 0.3), ("montamos", 0.35, 0.8), ("el", 0.85, 0.95), ("homelab.", 1.0, 1.6),
         ("La", 2.5, 2.6), ("ventilación", 2.65, 3.3), ("es", 3.35, 3.45), ("una", 3.5, 3.6), ("chimba.", 3.65, 4.2),
         ("Pero", 5.0, 5.2), ("el", 5.25, 5.3), ("manual", 5.35, 5.7), ("estaba", 5.75, 6.0), ("en", 6.05, 6.1),
         ("alemán,", 6.15, 6.6), ("paila.", 6.7, 7.2),
         ("Sígueme", 8.0, 8.4), ("para", 8.45, 8.6), ("más", 8.65, 8.8), ("actualizaciones.", 8.85, 9.6)]


def _sents():
    tr = {"language": "es", "duration": 10.0, "source": "silver/c/a/proxy.mp4",
          "segments": [{"start": 0, "end": 9.6, "text": "", "words": [
              {"word": w, "start": s, "end": e, "probability": 0.99} for w, s, e in WORDS]}]}
    return sentences(tr)


RAW = TranscriptSemantics(
    summary="Montaje del minirack",
    chapters=[Chapter(start=0.2, end=2.0, headline="HOME LAB FASE UNO EXTRA", icon="rack"),
              Chapter(start=1.9, end=4.5, headline="VENTILACIÓN", icon="fan"),
              Chapter(start=4.6, end=4.9, headline="CORTO", icon="none"),
              Chapter(start=5.0, end=9.7, headline="MANUAL EN ALEMÁN", icon="dragon")],
    terms=[Term(text="ventilación", cls="tech"), Term(text="chimba", cls="slang"), Term(text="paila", cls="negative"),
           Term(text="GPU", cls="tech")],
    entities=[Entity(canonical="home lab", variants=["homelab"]), Entity(canonical="Kubernetes", variants=["k8s"])],
    hook_candidates=[HookCandidate(sentence_id="s003", why="giro"), HookCandidate(sentence_id="s099", why="x")],
    cta=SpokenCTA(text="Sígueme para más actualizaciones", start=0))


def test_validate_keeps_only_what_is_said_and_snaps_times():
    sents = _sents()
    sem, dropped = validate(RAW, sents)
    assert [t.text for t in sem.terms] == ["ventilación", "chimba", "paila"]            # «GPU» no se dice
    assert [e.canonical for e in sem.entities] == ["home lab"]
    ch = sem.chapters
    assert ch[0].start == 0.0 and ch[0].headline == "HOME LAB FASE UNO"                 # ≤4 palabras
    assert ch[0].end <= ch[1].start                                                    # sin solapes
    assert ch[-1].icon == "none" and all(c.headline != "CORTO" for c in ch)             # icono raro, capítulo corto
    assert [h.sentence_id for h in sem.hook_candidates] == ["s003"]
    assert sem.cta and sem.cta.start == 8.0                                             # ajustado a su frase
    assert any("GPU" in d for d in dropped) and any("s099" in d for d in dropped)


def test_semantics_feed_the_overlay_plan():
    sem, _ = validate(RAW, _sents())
    doc = sem.model_dump(mode="json")
    assert plan_terms(doc) == {"tech": ["ventilación"], "slang": ["chimba"], "negative": ["paila"]}
    words = [{"s": 1.0, "e": 1.6, "w": "homelab."}, {"s": 2.0, "e": 2.2, "w": "rack"}]
    assert [w["w"] for w in canonicalize(words, doc["entities"])] == ["home lab.", "rack"]


def test_cta_guardrail_flags_a_written_cta_that_says_something_else():
    from studio.orchestrator.guardrails import _copy, cta_mismatch

    assert cta_mismatch("Pa' más IA en colombiano", "para desenredar más la pita")      # la primera campaña
    assert not cta_mismatch("Sígueme para más actualizaciones del rack", "Sígueme para más actualizaciones")
    docs = {"silver/c/v/d/copy_v1.json": {"cta": "Pa' más IA", "spoken_cta": "para desenredar más la pita"},
            "silver/c/v/d/copy_v2.json": {"cta": "Pa' más IA", "spoken_cta": "para desenredar más la pita",
                                          "cta_note": "la marca prefiere el CTA de serie"}}

    class Store:
        def get_file(self, ref, dest):
            dest.write_text(json.dumps(docs[ref.path]))
            return dest
    from studio.models import AssetRef
    bad = _copy([AssetRef(layer="silver", path="silver/c/v/d/copy_v1.json")], "b", Store())
    ok = _copy([AssetRef(layer="silver", path="silver/c/v/d/copy_v2.json")], "b", Store())
    assert bad and "no dice lo mismo" in bad[0] and ok == []


def test_analyze_job_validates_writes_and_caches(monkeypatch):
    from temporalio.testing import ActivityEnvironment

    from studio.models import CapabilityJob
    from studio.orchestrator import activities as acts

    files = {"silver/c/a/sentences.json": json.dumps(_sents())}
    calls = []

    class Store:
        def get_file(self, ref, dest):
            dest.write_text(files[ref.path])
            return dest

        def exists(self, path, branch):
            return path in files

        def put_json(self, data, path, branch):
            from studio.models import AssetRef
            files[path] = json.dumps(data)
            return AssetRef(layer="silver", path=path, branch=branch, kind="json")

        def commit(self, *a, **k):
            return "c"

    class Res:
        total_cost_usd = 0.01

    async def fake_role(role, prompt, model, feed=None):
        calls.append(prompt)
        return RAW, Res()
    monkeypatch.setattr(acts, "MediaStore", lambda: Store())
    monkeypatch.setattr(acts, "run_role", fake_role)
    job = CapabilityJob(id="j", capability="text.semantics", branch="b",
                        params={"sentences_path": "silver/c/a/sentences.json", "vocabulary": ["home lab"]})
    r1 = asyncio.run(ActivityEnvironment().run(acts.analyze_transcript_job, job))
    doc = json.loads(files["silver/c/a/semantics.json"])
    assert r1.detail["terms"] == 3 and doc["dropped"] and doc["sentences_hash"]
    assert "s001 [0.00–1.60]" in calls[0] and "home lab" in calls[0]                     # el modelo lee la vista md
    r2 = asyncio.run(ActivityEnvironment().run(acts.analyze_transcript_job, job))
    assert r2.detail == {"cached": True} and len(calls) == 1                            # misma transcripción: gratis


def test_make_plan_uses_semantics_terms_and_chapters():
    import pytest
    pytest.importorskip("numpy")
    from studio.gfx.plan import make_plan

    sem, _ = validate(RAW, _sents())
    tr = json.loads(json.dumps({"language": "es", "duration": 10.0, "segments": [{"start": 0, "end": 9.6, "text": "",
                     "words": [{"word": w, "start": s, "end": e} for w, s, e in WORDS]}]}))
    params = {"hook": {"series": "S", "nodes": [["A", "na"], ["B", "nb"], ["C", "nc"]]},
              "blocks": [{"key": "b1", "label": "A", "start": {"word": "montamos"}, "title": "A"},
                         {"key": "b2", "label": "B", "start": {"word": "ventilación"}, "title": "B"},
                         {"key": "b3", "label": "C", "start": {"word": "manual"}, "title": "C"}],
              "close_card": {"title": "R", "items": [["A", "1"]], "cta": ["S"]},
              "cues": {"na": {"word": "Hoy"}, "nb": {"word": "el"}, "nc": {"word": "La"}}}
    plan = make_plan("a-b-c-explainer", params, tr, 10.0, semantics=sem.model_dump(mode="json"))
    assert "ventilación" in plan["params"]["keywords"] and "chimba" in plan["params"]["colombian"]
    assert plan["chapters"][0]["headline"].startswith("HOME LAB") and plan["cta"]["text"].startswith("Sígueme")
    text = " ".join(c["text"] for c in plan["timeline"]["chunks"])
    assert "home lab" in text.lower() and "homelab" not in text.lower()                  # grafía canónica
    off = make_plan("a-b-c-explainer", {**params, "use_semantics": False}, tr, 10.0,
                    semantics=sem.model_dump(mode="json"))
    assert "chapters" not in off
