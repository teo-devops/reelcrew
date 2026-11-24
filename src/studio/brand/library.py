"""Brand kits en bronze (inmutables, versionados en lakeFS `main`), con config/brand como semilla.

    bronze/_brand/<kit_id>/v<n>/brand.yaml      colores, tipografías, movimiento, overlay, audio, generación
    bronze/_brand/<kit_id>/v<n>/logos/<file>    logos (svg/png/webp)
    bronze/_brand/<kit_id>/v<n>/fonts/<file>    tipografías con su licencia (OFL/Apache) en brand.yaml

Guardar un cambio = versión nueva. Una campaña fija la versión que usa (Brief.brand + brand_version): lo ya
renderizado no cambia aunque el kit evolucione. Un kit de config/brand sin publicar se ve como versión 0.
"""

from __future__ import annotations

import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from studio.brand.model import KIT_ID, BrandKit, Source
from studio.config import get_settings
from studio.models import AssetRef, Layer

ASSET_DIRS = ("logos", "fonts")


def _main() -> str:
    return get_settings().lakefs_main_branch


def kit_path(kit_id: str, version: int, name: str = "") -> str:
    return f"{Layer.BRONZE}/_brand/{kit_id}/v{version}" + (f"/{name}" if name else "")


def seeds() -> dict[str, dict[str, Any]]:
    out = {}
    for f in sorted((get_settings().repo_root / "config" / "brand").glob("*.yaml")):
        out[f.stem] = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    return out


def seed_kit(kit_id: str) -> BrandKit:
    data = seeds().get(kit_id)
    if data is None:
        raise KeyError(f"Brand kit '{kit_id}' no existe")
    src = Source(type="seed", url=f"config/brand/{kit_id}.yaml")
    return BrandKit(**{**data, "id": kit_id, "version": 0, "source": src})


def versions(store: Any, kit_id: str) -> list[int]:
    prefix = f"{Layer.BRONZE}/_brand/{kit_id}/"
    return sorted({int(m.group(1)) for k in store.list(prefix, _main())
                   if (m := re.match(rf"{re.escape(prefix)}v(\d+)/brand\.yaml$", k))})


def list_kits(store: Any | None) -> list[str]:
    ids = set(seeds())
    if store is not None:
        prefix = f"{Layer.BRONZE}/_brand/"
        ids |= {k[len(prefix):].split("/", 1)[0] for k in store.list(prefix, _main()) if k.endswith("brand.yaml")}
    return sorted(ids)


def load_kit(kit_id: str, version: int | None = None, store: Any | None = None) -> BrandKit:
    """La versión pedida (o la última) del lago; si el kit solo existe como semilla, la semilla (v0)."""
    if not KIT_ID.match(kit_id):
        raise ValueError(f"Id de kit inválido '{kit_id}'")
    vs = versions(store, kit_id) if store is not None else []
    if not vs or version == 0:
        if version not in (None, 0):
            raise KeyError(f"El kit '{kit_id}' no tiene la versión {version}")
        return seed_kit(kit_id)
    v = version or vs[-1]
    if v not in vs:
        raise KeyError(f"El kit '{kit_id}' no tiene la versión {v} (hay {vs})")
    with tempfile.TemporaryDirectory() as tmp:
        ref = AssetRef(layer=Layer.BRONZE, path=kit_path(kit_id, v, "brand.yaml"), branch=_main(), kind="other")
        data = yaml.safe_load(store.get_file(ref, Path(tmp) / "brand.yaml").read_text("utf-8")) or {}
    return BrandKit(**{**data, "id": kit_id, "version": v})


def asset_ref(kit: BrandKit, folder: str, file: str) -> AssetRef:
    kind = "font" if folder == "fonts" else "image"
    return AssetRef(layer=Layer.BRONZE, path=kit_path(kit.id, kit.version, f"{folder}/{file}"), branch=_main(),
                    kind=kind)


def register_kit(kit: BrandKit, store: Any, *, by: str, assets: dict[str, Path] | None = None) -> BrandKit:
    """Publica una versión nueva. `assets`: {"logos/x.svg": Path, "fonts/y.ttf": Path} nuevos; los que el kit
    referencia y no se pasan se copian de la versión anterior. Falla si alguno no existe en ningún sitio."""
    assets = dict(assets or {})
    vs = versions(store, kit.id)
    prev = vs[-1] if vs else None
    out = kit.model_copy(update={"version": (prev or 0) + 1})
    if not out.source.imported_at:
        out.source = out.source.model_copy(update={"imported_at": datetime.now(UTC).isoformat(timespec="seconds"),
                                                   "by": out.source.by or by})
    needed = {f"logos/{lg.file}" for lg in out.logos} | {f"fonts/{f.file}" for f in out.font_files if f.file}
    main = _main()
    with tempfile.TemporaryDirectory() as tmp:
        for name in sorted(needed - set(assets)):
            if prev is None or not store.exists(kit_path(kit.id, prev, name), main):
                raise ValueError(f"Falta el fichero {name}: súbelo con el kit")
            ref = AssetRef(layer=Layer.BRONZE, path=kit_path(kit.id, prev, name), branch=main, kind="other")
            assets[name] = store.get_file(ref, Path(tmp) / name)
        for name, local in sorted(assets.items()):
            folder = name.split("/", 1)[0]
            if folder not in ASSET_DIRS or ".." in name:
                raise ValueError(f"Ruta de fichero de marca no válida: {name}")
            if name in needed:
                kind = "font" if folder == "fonts" else "image"
                store.put_file(local, kit_path(kit.id, out.version, name), main, kind)
        y = Path(tmp) / "brand.yaml"
        y.write_text(yaml.safe_dump(out.storage_dict(), allow_unicode=True, sort_keys=False), encoding="utf-8")
        store.put_file(y, kit_path(kit.id, out.version, "brand.yaml"), main, "other")
    store.commit(main, f"marca {kit.id} v{out.version} ({by})",
                 {"brand": kit.id, "version": str(out.version), "by": by})
    return out
