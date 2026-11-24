"""Vendoriza el subconjunto de pixel-agents que necesita la oficina de Agentes (sin ejecutar nada del paquete).

Uso: python3 -I scripts/vendor_pixel_agents.py <tarball-extraído> web
Ver web/src/vendor/pixel-agents/README.md (cambios manuales que hay que volver a aplicar).
"""
import json
import os
import re
import shutil
import sys
import tempfile

src, web = sys.argv[1], sys.argv[2]
COMMIT = "4dd14d612fd3"
base = os.path.join(src, "webview-ui/src")
seeds = ["office/engine/officeState.ts", "office/engine/renderer.ts", "office/engine/gameLoop.ts",
         "characters/officeSprites.ts", "characters/loadWardrobe.ts", "characters/renderer.ts",
         "../../core/src/assets/manifestUtils.ts", "../../core/src/assets/types.ts",
         "../../core/src/assets/colorUtils.ts", "../../core/src/assets/constants.ts"]
seen, stack = set(), [os.path.normpath(os.path.join(base, s)) for s in seeds]
while stack:
    f = stack.pop()
    if f in seen or not os.path.isfile(f):
        continue
    seen.add(f)
    if not f.endswith((".ts", ".tsx")):
        continue
    t = open(f, encoding="utf-8").read()
    for m in re.finditer(r"""(?:import|export)[^'";]*?from\s+['"]([^'"]+)['"]""", t):
        spec = m.group(1)
        if not spec.startswith("."):
            continue
        p = re.sub(r"\.(js|ts)$", "", os.path.normpath(os.path.join(os.path.dirname(f), spec)))
        for c in (p + ".ts", p + ".tsx", p + ".json", p + "/index.ts", p):
            if os.path.isfile(c):
                stack.append(c)
                break
out = os.path.join(web, "src/vendor/pixel-agents")
keep = {}   # ficheros nuestros dentro del vendor que no vienen del original (se apartan y se reponen)
stash = tempfile.mkdtemp(prefix="pa-keep-")
for extra in ("studio", "README.md"):
    p_ = os.path.join(out, extra)
    if os.path.exists(p_):
        keep[extra] = os.path.join(stash, extra)
        shutil.move(p_, keep[extra])
if os.path.isdir(out):
    shutil.rmtree(out)
n = 0
for f in sorted(seen):
    rel = os.path.relpath(f, src)
    dst = os.path.join(out, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if f.endswith((".ts", ".tsx")):
        body = open(f, encoding="utf-8").read()
        # Turbopack no traduce los imports .js -> .ts del original: se quitan las extensiones
        stripped = re.sub(r"""((?:import|export)[^'";]*?from\s+['"])(\.{1,2}/[^'"]+?)\.(?:js|ts)(['"])""",
                          r"\1\2\3", body)
        note = ("// Cambio (studio-agents): imports relativos sin extensión (Turbopack no traduce .js -> .ts).\n"
                if stripped != body else "")
        body = stripped
        head = (f"// SPDX-License-Identifier: MIT\n// Vendorizado de pixel-agents-hq/pixel-agents@{COMMIT} ({rel}).\n"
                + note + "// Copyright (c) 2026 Pablo De Lucca. "
                "Ver web/src/vendor/pixel-agents/LICENSE y THIRD_PARTY_NOTICES.md.\n")
        open(dst, "w", encoding="utf-8").write(head + body)
    else:
        shutil.copy2(f, dst)
    n += 1
shutil.copy2(os.path.join(src, "LICENSE"), os.path.join(out, "LICENSE"))
# Arte y assets estáticos -> public (mismo origen: el canvas puede leer los píxeles)
pub = os.path.join(web, "public/vendor/pixel-agents")
if os.path.isdir(pub):
    shutil.rmtree(pub)
shutil.copytree(os.path.join(base, "characters/art"), os.path.join(pub, "art"),
                ignore=shutil.ignore_patterns("*.json", "*.ts"))
shutil.copytree(os.path.join(src, "webview-ui/public/assets"), os.path.join(pub, "assets"),
                ignore=shutil.ignore_patterns("pets"))
# Lista de ficheros (sustituye a import.meta.glob de Vite y a asset-index/furniture-catalog del build)
def lst(d, pat):
    full = os.path.join(pub, "assets", d)
    fs_ = [x for x in os.listdir(full) if re.match(pat, x)] if os.path.isdir(full) else []
    return sorted(fs_, key=lambda a: int(re.search(r"(\d+)", a).group(1)))
art = sorted(os.path.relpath(os.path.join(r, x), os.path.join(pub, "art")).replace(os.sep, "/")[:-4]
             for r, _, xs in os.walk(os.path.join(pub, "art")) for x in xs if x.endswith(".png"))
furniture = sorted(d for d in os.listdir(os.path.join(pub, "assets/furniture"))
                   if os.path.isfile(os.path.join(pub, "assets/furniture", d, "manifest.json")))
layouts = sorted((x for x in os.listdir(os.path.join(pub, "assets")) if re.match(r"default-layout-\d+\.json$", x)),
                 key=lambda a: int(re.search(r"(\d+)", a).group(1)))
manifest = {"floors": lst("floors", r"floor_\d+\.png$"), "walls": lst("walls", r"wall_\d+\.png$"),
            "carpets": lst("carpets", r"carpet_\d+\.png$"), "furniture": furniture,
            "defaultLayout": layouts[-1] if layouts else None, "art": art}
open(os.path.join(out, "assetManifest.ts"), "w", encoding="utf-8").write(
    "// Generado al vendorizar pixel-agents (lista de ficheros en public/vendor/pixel-agents). No editar a mano.\n"
    f"export const ASSET_MANIFEST = {json.dumps(manifest, indent=2)} as const;\n")
for extra, tmp in keep.items():
    shutil.move(tmp, os.path.join(out, extra))
print(n, "ficheros de código;", len(art), "piezas de vestuario;", len(furniture), "muebles")
