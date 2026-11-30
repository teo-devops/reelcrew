"""Entrega a redes: perfiles de config/platforms.yaml, fps de la fuente sin inventar fotogramas, bitrate
objetivo, HDR -> SDR y el QA determinista (spec_check) que comparten render, QA y MCP."""

import shutil
import subprocess
from pathlib import Path

import pytest

from studio.platforms import (
    delivery_fps,
    layout_scale,
    platform_spec,
    safe_zone_px,
    spec_check,
    spec_problems,
    target_bitrate_mbps,
)

ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="necesita ffmpeg")


def test_instagram_delivers_2k_at_source_fps_and_1080p30_lite():
    ig, lite = platform_spec("instagram_reels"), platform_spec("instagram_reels_1080")
    assert ig["resolution"] == [1440, 2560] and lite["resolution"] == [1080, 1920]
    assert delivery_fps(60, ig) == 60 and delivery_fps(59.94, ig) == 59.94 and delivery_fps(24, ig) == 24
    assert delivery_fps(23.976, ig) == 23.976
    assert delivery_fps(60, lite) == 30                       # la ligera nunca pasa de 30
    assert delivery_fps(48, ig) == 30                         # nunca por encima de la fuente
    assert delivery_fps(12, ig) == 23.976                     # por debajo de todo: el menor admitido
    assert target_bitrate_mbps(ig, 30) == 24 and target_bitrate_mbps(ig, 60) == 36
    assert target_bitrate_mbps(platform_spec("tiktok"), 30) is None   # sin tabla: CRF


def test_safe_zone_scales_from_the_1080_reference():
    ig = platform_spec("instagram_reels")
    assert layout_scale(ig) == pytest.approx(4 / 3)
    assert safe_zone_px(ig) == {"top_px": 293, "bottom_px": 600, "right_px": 160}
    assert safe_zone_px(platform_spec("tiktok"))["top_px"] == 150


def test_spec_check_names_each_problem():
    ig = platform_spec("instagram_reels")
    good = {"width": 1440, "height": 2560, "fps": 60.0, "codec": "h264", "pix_fmt": "yuv420p", "video_mbps": 30,
            "duration_s": 30, "loudness_lufs": -14.2, "true_peak_dbtp": -1.6, "black_segments": []}
    assert spec_problems(good, ig, source_fps=60) == []
    bad = {**good, "width": 1080, "height": 1920, "fps": 60.0, "pix_fmt": "yuv420p10le", "video_mbps": 9.5,
           "loudness_lufs": -11, "true_peak_dbtp": -0.2, "black_segments": [[3.0, 3.6]]}
    c = spec_check(bad, ig, source_fps=30)
    assert c["resolution"] and c["codec"] and c["video_bitrate"] and c["loudness"] and c["true_peak"]
    assert c["black_frames"] and any("inventados" in p for p in c["fps"]) and not c["duration"]


def _clip(path: Path, *, size: str, rate: str, hlg: bool = False, dur: int = 2) -> Path:
    vf = ["-vf", "setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc"] if hlg else []
    tags = (["-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc"] if hlg else [])
    src = f"testsrc2=size={size}:rate={rate}:duration={dur}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", src,
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}", *vf, "-c:v", "libx264",
                    "-pix_fmt", "yuv420p10le" if hlg else "yuv420p", *tags, "-c:a", "aac", "-shortest", str(path)],
                   check=True)
    return path


@ffmpeg
def test_hdr_60fps_source_comes_out_sdr_2k60_with_bitrate_floor(tmp_path: Path):
    """Un original tipo iPhone (HLG 10 bit, 60 fps) sale a 1440x2560@60, SDR Rec.709 8 bit, ≥ suelo."""
    from studio.gfx.composite import compose_master, probe

    src = _clip(tmp_path / "iphone.mp4", size="1080x1920", rate="60", hlg=True)
    ig = platform_spec("instagram_reels")
    m = compose_master(src, [], ig, tmp_path / "master.mp4")
    v = next(s for s in probe(tmp_path / "master.mp4")["streams"] if s["codec_type"] == "video")
    assert m["source_hdr"] and m["source_fps"] == 60 and m["fps"] == 60
    assert (v["color_transfer"], v["pix_fmt"]) == ("bt709", "yuv420p")
    assert spec_problems(m, ig, source_fps=m["source_fps"]) == []


@ffmpeg
def test_deterministic_qa_fails_a_master_out_of_spec(tmp_path: Path):
    """El QA determinista mide de verdad: un 1080p sin normalizar no pasa como Reel 2K."""
    from studio.orchestrator.activities import deterministic_checks

    bad = _clip(tmp_path / "bad.mp4", size="1080x1920", rate="30")
    checks = {c.name: c for c in deterministic_checks(bad, platform_spec("instagram_reels"))}
    assert not checks["resolution"].passed and "1080x1920" in checks["resolution"].detail
    assert checks["fps"].passed and checks["codec"].passed
    assert set(checks) == {"resolution", "fps", "codec", "video_bitrate", "duration", "loudness", "true_peak",
                           "black_frames"}


def test_variant_profiles_are_not_brief_targets():
    from studio.platforms import publish_variants, target_platforms

    assert "instagram_reels" in target_platforms() and "instagram_reels_1080" not in target_platforms()
    assert "archive_4k_vertical" not in target_platforms()
    ig = [v["id"] for v in publish_variants("instagram_reels")]
    assert ig == ["2k", "1080p30"]                                     # el archivo es opcional
    assert [v["id"] for v in publish_variants("instagram_reels", include_optional=True)][-1] == "archivo-4k"
    assert publish_variants("tiktok") == [{"id": "main", "label": "Master", "profile": "tiktok", "recommended": True,
                                           "why": ""}]


def test_publish_manifest_recommends_a_variant_that_passes():
    from studio.publish import package_manifest, publish_dir, recipe_path, skip_reason

    master = "silver/cmp-1/vid_1/ig/master_v3.mp4"
    assert recipe_path(master) == "silver/cmp-1/vid_1/ig/master_v3.recipe.json"
    assert publish_dir(master) == "silver/cmp-1/vid_1/ig/publish"
    archive = {"id": "archivo-4k", "profile": "archive_4k_vertical"}
    assert skip_reason(archive, 1080) and not skip_reason(archive, 2160)
    rows = [{"id": "2k", "recommended": True, "path": "a.mp4", "problems": ["true peak 0.4 dBTP por encima de -1"]},
            {"id": "1080p30", "path": "b.mp4", "problems": []}]
    m = package_manifest("instagram_reels", rows, copy={"caption": "hola"})
    assert m["recommended"] == "1080p30"                    # la recomendada con problemas no se recomienda
    assert m["network"] == "Instagram" and any("máxima calidad" in g for g in m["guide"])
    assert package_manifest("tiktok", [])["guide"]          # guía genérica para las redes sin guía propia


@ffmpeg
def test_archive_variant_is_prores_10bit_with_pcm(tmp_path: Path):
    from studio.gfx.composite import compose_master, probe

    src = _clip(tmp_path / "src.mp4", size="2160x3840", rate="30", dur=1)
    spec = platform_spec("archive_4k_vertical")
    m = compose_master(src, [], spec, tmp_path / "archivo.mov")
    st = {s["codec_type"]: s for s in probe(tmp_path / "archivo.mov")["streams"]}
    assert (m["codec"], m["pix_fmt"], m["width"]) == ("prores", "yuv422p10le", 2160)
    assert st["audio"]["codec_name"] == "pcm_s24le"
    assert spec_problems(m, spec, source_fps=30) == []


class _MemStore:
    def __init__(self) -> None:
        self.objs: dict[tuple[str, str], bytes] = {}

    def put_file(self, local, path, branch, kind="video", meta=None):
        from studio.models import AssetRef
        self.objs[(branch, path)] = Path(local).read_bytes()
        return AssetRef(layer=path.split("/", 1)[0], path=path, branch=branch, kind=kind, meta=meta or {})

    def put_json(self, data, path, branch):
        import json

        from studio.models import AssetRef
        self.objs[(branch, path)] = json.dumps(data).encode()
        return AssetRef(layer=path.split("/", 1)[0], path=path, branch=branch, kind="json")

    def get_file(self, ref, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.objs[(ref.branch, ref.path)])
        return dest

    def exists(self, path, branch):
        return (branch, path) in self.objs

    def commit(self, branch, message, metadata=None):
        return "c"


@ffmpeg
def test_package_rebuilds_variants_from_the_master_recipe(tmp_path: Path, monkeypatch):
    """render.master deja su receta; el paquete re-compone la 1080p30 desde la base (no desde el master),
    reutiliza el master como variante 2K, mide las dos y escribe publish.json con copy y guía."""
    import json

    from temporalio.testing import ActivityEnvironment

    from studio.edge import gfx_worker as gw
    from studio.models import AssetRef, CapabilityJob, DeliverableSpec, PackageInput, Role, TaskResult, TaskStatus

    store = _MemStore()
    monkeypatch.setattr(gw, "MediaStore", lambda: store)
    br, base_path = "campaign-cmp-1", "silver/cmp-1/vid_1/ig/conform_v1.mp4"
    store.put_file(_clip(tmp_path / "base.mp4", size="1080x1920", rate="60"), base_path, br)
    store.put_json({"caption": "Un LLM no es un agente", "hashtags": ["#ia"]}, "silver/cmp-1/vid_1/ig/copy_v1.json", br)
    master_path = "silver/cmp-1/vid_1/ig/master_v1.mp4"
    env = ActivityEnvironment()
    job = CapabilityJob(id="j1", capability="render.master", requested_by="finishing-editor", branch=br,
                        params={"base_path": base_path, "platform": "instagram_reels", "out_path": master_path})
    env.run(gw.render_master_ffmpeg, job)
    assert store.exists("silver/cmp-1/vid_1/ig/master_v1.recipe.json", br)

    outs = [AssetRef(layer="silver", path=master_path, branch=br, kind="video"),
            AssetRef(layer="silver", path="silver/cmp-1/vid_1/ig/copy_v1.json", branch=br, kind="json")]
    d = DeliverableSpec(id="ig", video_id="vid_1", name="Reel", platform="instagram_reels", duration_s=2,
                        aspect="9:16")
    res = env.run(gw.package_deliverable, PackageInput(campaign_id="cmp-1", branch=br, deliverable=d, results=[
        TaskResult(task_id="render-master", role=Role.FINISHING_EDITOR, status=TaskStatus.DONE, summary="",
                   outputs=outs)]))
    pkg = json.loads(store.objs[(br, "silver/cmp-1/vid_1/ig/publish/publish.json")])
    rows = {r["id"]: r for r in pkg["variants"]}
    assert res.status == TaskStatus.DONE and pkg["recommended"] == "2k"
    assert rows["2k"]["path"] == master_path and (rows["2k"]["width"], rows["2k"]["fps"]) == (1440, 60.0)
    assert rows["1080p30"]["path"].endswith("publish/1080p30.mp4")
    assert (rows["1080p30"]["width"], rows["1080p30"]["fps"]) == (1080, 30.0) and rows["1080p30"]["problems"] == []
    assert pkg["copy"]["caption"].startswith("Un LLM") and pkg["guide"]
