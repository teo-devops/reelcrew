"""Subida de material a bronze desde la web (ADR-0008): tipo por contenido, convención de rutas, sidecar,
inmutabilidad y quién lo subió."""

import pytest
from test_voice_studio import api  # noqa: F401 - fixture: API con almacén en memoria

from studio.api.routers import material

MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 64
FAKE = b"esto no es un video" + b"\x00" * 64


@pytest.fixture
def client(api, monkeypatch):  # noqa: F811
    monkeypatch.setattr(material, "store", lambda: api.store)
    monkeypatch.setattr("studio.medallion.media.probe", lambda p: {"format": {"duration": "12.5"},
                                                                    "streams": [{"codec_type": "video", "width": 1080,
                                                                                 "height": 1920}]})
    return api


def _up(c, name, data, user="Ana", **form):
    body = {"project": "lanzamiento-x", "device": "movil", "date": "2026-11-20", **form}
    headers = {"x-studio-user": user} if user else {}
    return c.post("/assets/upload", data=body, files={"file": (name, data)}, headers=headers)


def test_upload_video_and_photo_to_bronze(client):
    r = _up(client, "Clip 01.MOV", MP4)
    assert r.status_code == 200, r.text
    body = r.json()
    # extensión del tipo real (era un MP4 aunque se llamara .MOV); convención de bronze
    assert body["asset"]["path"] == "bronze/lanzamiento-x/2026-11-20/movil/Clip-01.mp4"
    assert body["asset"]["kind"] == "video" and body["skipped"] is False
    assert body["probe"] == {"duration_s": 12.5, "width": 1080, "height": 1920}
    assert ("main", "bronze/lanzamiento-x/2026-11-20/movil/Clip-01.mp4.probe.json") in client.store.objs
    assert any("por Ana" in m for m in client.store.commits)
    assert _up(client, "foto.jpg", JPG).json()["asset"]["kind"] == "image"
    assert _up(client, "IMG_1.HEIC", HEIC).json()["asset"]["path"].endswith("IMG_1.heic")


def test_upload_is_immutable_and_validated(client):
    assert _up(client, "a.mp4", MP4).json()["skipped"] is False
    assert _up(client, "a.mp4", MP4).json()["skipped"] is True                # bronze no se reemplaza
    assert _up(client, "a.mp4", MP4, user=None).status_code == 401
    assert _up(client, "x.mp4", FAKE).status_code == 415                      # tipo por contenido
    assert _up(client, "a.mp4", MP4, project="../etc").status_code == 422
    assert _up(client, "a.mp4", MP4, date="ayer").status_code == 422


def test_projects_lists_existing_bronze_projects(client):
    _up(client, "a.mp4", MP4)
    _up(client, "b.jpg", JPG, project="otro")
    assert client.get("/assets/projects").json() == ["lanzamiento-x", "otro"]
