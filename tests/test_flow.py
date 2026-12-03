"""Fase 3 · flujo de creación: enriquecimiento en paralelo y sin duplicados."""

import asyncio
import threading
import time
from pathlib import Path

from temporalio.testing import ActivityEnvironment

from studio.models import AssetRef
from studio.orchestrator import activities as acts


class _Store:
    def __init__(self, files: dict[str, bytes]):
        self.files, self.saved, self.lock = files, {}, threading.Lock()

    def get_file(self, ref, dest: Path):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.files[ref.path])
        return dest

    def put_file(self, local, path, branch, kind="video", meta=None):
        with self.lock:
            self.saved[path] = meta or {}
        return AssetRef(layer="silver", path=path, branch=branch, kind=kind, meta=meta or {})

    def put_json(self, data, path, branch):
        with self.lock:
            self.saved[path] = data
        return AssetRef(layer="silver", path=path, branch=branch, kind="json")

    def commit(self, *a, **k):
        return "c"


def test_enrich_runs_videos_in_parallel_and_processes_each_content_once(monkeypatch):
    store = _Store({"bronze/a.mp4": b"A", "bronze/a_copia.mp4": b"A", "bronze/b.mp4": b"B", "bronze/c.mp4": b"C"})
    monkeypatch.setattr(acts, "MediaStore", lambda: store)
    live, peak, proxies = [0], [0], []

    def slow(dst: Path) -> Path:
        live[0] += 1
        peak[0] = max(peak[0], live[0])
        time.sleep(0.2)
        live[0] -= 1
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(b"x")
        return dst

    class Media:
        sha256 = staticmethod(lambda p: Path(p).read_bytes().hex() * 16)
        probe = staticmethod(lambda p: {"format": {"duration": "3"}})
        extract_audio = staticmethod(lambda s, d: slow(d))
        contact_sheet = staticmethod(lambda s, d: slow(d))

        @staticmethod
        def make_proxy(src, dst):
            proxies.append(src)
            return slow(dst)
    monkeypatch.setattr(acts, "media", Media)
    srcs = [AssetRef(layer="bronze", path=p) for p in ("bronze/a.mp4", "bronze/a_copia.mp4", "bronze/b.mp4",
                                                       "bronze/c.mp4")]
    t0 = time.monotonic()
    out = asyncio.run(ActivityEnvironment().run(acts.enrich_to_silver, "cmp-1", "campaign-cmp-1", srcs))
    took = time.monotonic() - t0
    assert len(proxies) == 3                                      # a y su copia: una vez
    assert peak[0] >= 2 and took < 3 * 3 * 0.2                    # en paralelo (en serie serían 1,8 s)
    summary = store.saved["silver/cmp-1/enrich.json"]
    assert len(summary["assets"]) == 3 and list(summary["duplicates"].values()) == [["bronze/a.mp4",
                                                                                     "bronze/a_copia.mp4"]]
    proxy_meta = next(m for p, m in store.saved.items() if p.endswith("proxy.mp4") and m["source"] == "bronze/a.mp4")
    assert proxy_meta["duplicates"] == "bronze/a_copia.mp4"
    assert out[-1].path == "silver/cmp-1/enrich.json" and sum(r.path.endswith("proxy.mp4") for r in out) == 3


def test_cut_times_come_from_the_first_video_track():
    from studio.timeline.otio_tools import build, cut_times

    tl = build("e", 30, [{"path": "bronze/a.mp4", "in_s": 2, "dur_s": 1.5}, {"gap_s": 0.5},
                         {"path": "bronze/b.mp4", "in_s": 0, "dur_s": 2},
                         {"path": "bronze/c.mp4", "in_s": 1, "dur_s": 1}])
    assert cut_times(tl) == [2.0, 4.0]                 # inicio de cada clip salvo el primero (el hueco no es corte)


def test_plan_overlay_takes_the_cuts_from_the_latest_edit(monkeypatch, tmp_path):
    import json

    from studio.mcp import capabilities_server as cs
    from studio.timeline.otio_tools import build, dumps

    d = "silver/cmp-1/v1/ig"
    edit = dumps(build("e", 30, [{"path": "bronze/a.mp4", "in_s": 0, "dur_s": 1.2},
                                 {"path": "bronze/b.mp4", "in_s": 0, "dur_s": 2}]))
    files = {f"{d}/edit_v2.otio": dumps(build("old", 30, [{"path": "bronze/a.mp4", "in_s": 0, "dur_s": 3}])),
             f"{d}/edit_v10.otio": edit, f"{d}/transcript.json": "{}"}
    got = {}

    class Store:
        def list(self, prefix, branch, limit=1000):
            return [p for p in files if p.startswith(prefix)]

        def exists(self, path, branch):
            return path in files

        def get_file(self, ref, dest):
            dest.write_text(files[ref.path])
            return dest

        def put_json(self, data, path, branch):
            got["plan"] = data

        def put_file(self, *a, **k):
            pass

        def commit(self, *a, **k):
            pass

    def fake_plan(template, params, transcript, duration_s, sources, semantics=None):
        got["params"] = params
        return {"timeline": {"duration": 3.2}, "params": params}
    monkeypatch.setattr(cs, "_store", lambda: Store())
    monkeypatch.setattr("studio.gfx.plan.make_plan", fake_plan)
    monkeypatch.setattr("studio.gfx.plan.srt", lambda plan: "")
    monkeypatch.setattr("studio.gfx.plan.summary", lambda plan: {})
    out = cs.plan_overlay("t", {"hook": {}}, f"{d}/transcript.json", f"{d}/conform.mp4", "b", f"{d}/gfx/plan_v1.json")
    assert out["cuts_from"].endswith("edit_v10.otio") and got["params"]["cuts"] == [1.2]   # v10 > v2
    out = cs.plan_overlay("t", {"cuts": [9.0]}, f"{d}/transcript.json", f"{d}/conform.mp4", "b",
                          f"{d}/gfx/plan_v2.json")
    assert "cuts_from" not in out and got["params"]["cuts"] == [9.0]                        # los forzados mandan
    json.dumps(got["plan"])


def test_conform_size_is_the_largest_of_the_aspect_the_footage_allows():
    from studio.platforms import platform_spec
    from studio.timeline.ffmpeg_conform import conform_key, conform_size

    tiktok, ig = platform_spec("tiktok"), platform_spec("instagram_reels")
    assert conform_size(tiktok, [2160]) == (1440, 2560) == conform_size(ig, [3840, 2160])   # comparten conform
    assert conform_size(tiktok, [1080]) == (1080, 1920)            # sin ampliar material pequeño
    assert conform_size(ig, [1080]) == (1440, 2560)                # nunca por debajo de lo que pide su red
    assert conform_size(platform_spec("youtube"), [3840]) == (3840, 2160)
    k = conform_key("otio", 1440, 2560, 30)
    assert k == conform_key("otio", 1440, 2560, 30) != conform_key("otio", 1440, 2560, 25) != conform_key("x", 1440,
                                                                                                         2560, 30)


def test_second_deliverable_of_the_same_edit_reuses_the_conform(tmp_path, monkeypatch):
    import shutil
    import subprocess

    import pytest
    if not shutil.which("ffmpeg"):
        pytest.skip("necesita ffmpeg")
    from studio.models import CapabilityJob
    from studio.timeline import ffmpeg_conform as fc
    from studio.timeline.otio_tools import build, dumps

    src = tmp_path / "a.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=2",
                    "-f", "lavfi", "-i", "sine=duration=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-shortest", str(src)], check=True)
    files = {"bronze/x/a.mp4": src.read_bytes(),
             "silver/cmp-1/v1/edit_v1.otio": dumps(build("e", 30, [{"path": "bronze/x/a.mp4", "in_s": 0,
                                                                     "dur_s": 1.5}])).encode()}
    puts = []

    class Store:
        def get_file(self, ref, dest):
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(files[ref.path])
            return dest

        def put_file(self, local, path, branch, kind="video", meta=None):
            files[path] = Path(local).read_bytes()
            puts.append(path)
            return AssetRef(layer="silver", path=path, branch=branch)

        def exists(self, path, branch):
            return path in files

        def commit(self, *a, **k):
            return "c"
    monkeypatch.setattr(fc, "MediaStore", Store)
    calls = []
    real = fc.conform_local
    monkeypatch.setattr(fc, "conform_local", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    env = ActivityEnvironment()
    job = lambda d, plat: CapabilityJob(id=d, capability="timeline.conform", branch="b", params={   # noqa: E731
        "otio_path": "silver/cmp-1/v1/edit_v1.otio", "platform": plat, "out_path": f"silver/cmp-1/v1/{d}/conform.mp4"})
    r1 = env.run(fc.conform_master_ffmpeg, job("tt", "tiktok"))
    r2 = env.run(fc.conform_master_ffmpeg, job("yt", "youtube_shorts"))
    assert len(calls) == 1 and r2.detail["reused"].startswith("silver/cmp-1/_conform/")   # el segundo no recodifica
    assert r1.detail["size"] == [1080, 1920]           # material de 1080: no se amplía
    assert files["silver/cmp-1/v1/tt/conform.mp4"] == files["silver/cmp-1/v1/yt/conform.mp4"]


def test_after_the_picture_lock_a_fixed_duration_becomes_the_locked_one():
    from studio.models import DeliverableSpec, TaskGraph, TaskSpec
    from studio.orchestrator.treatments import LOCKED_DURATION, normalize_graph

    d = DeliverableSpec(id="d1", name="R", platform="tiktok", duration_s=45, aspect="9:16")
    g = TaskGraph(deliverable_id="d1", tasks=[
        TaskSpec(id="edit-otio", role="story-editor", objective="m",
                 acceptance_criteria=["timeline.otio válido; duración 45 s ± 0.5 s"]),
        TaskSpec(id="voiceover", role="voice-artist", objective="v", acceptance_criteria=["duración total 30 s ± 2 s"]),
        TaskSpec(id="conform", role="finishing-editor", objective="c", depends_on=["edit-otio"]),
        TaskSpec(id="render-master", role="finishing-editor", objective="r", depends_on=["conform"],
                 acceptance_criteria=["base intacta; duración 45 s ± 0.1 s; loudness -14 LUFS ± 1"])])
    normalize_graph(g, d)
    by = {t.id: t for t in g.tasks}
    assert by["edit-otio"].acceptance_criteria == ["timeline.otio válido; duración 45 s ± 0.5 s"]   # el montaje manda
    assert by["voiceover"].acceptance_criteria == ["duración total 30 s ± 2 s"]                    # no va tras él
    assert by["render-master"].acceptance_criteria == [f"base intacta; {LOCKED_DURATION}; loudness -14 LUFS ± 1"]
