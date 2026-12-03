#!/usr/bin/env python3
"""Image -> Bedrock build from the command line.

  python img2build.py analyze  photo.png [--k 8]
  python img2build.py pixel    logo.png  --width 96 --palette concrete --plane wall  --out out/logo   [--no-dither] [--depth 1]
  python img2build.py relief   map.png   --width 96 --max-height 28 --palette natural --out out/relief

Writes <out>.mcstructure, <out>.mcaddon (namespace 'mcbuilder', load with /structure load mcbuilder:<name> ~ ~ ~)
and <out>_preview.png. Palettes: concrete wool terracotta planks natural metals_gems colorful all.
A picture of a BUILDING is not a pixel-art job: study it and model it with shapes instead (references/image-to-build.md).
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mcb import analyze_image, pixel_art, relief, make_pack, render_iso, render_elev, materials_text  # noqa: E402
from mcb.export import slug  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["analyze", "pixel", "relief"])
    ap.add_argument("image")
    ap.add_argument("--k", type=int, default=8)
    ap.add_argument("--width", type=int, default=64)
    ap.add_argument("--height", type=int, default=None)
    ap.add_argument("--palette", default="concrete")
    ap.add_argument("--plane", default="wall", choices=["wall", "floor"])
    ap.add_argument("--depth", type=int, default=1)
    ap.add_argument("--no-dither", action="store_true")
    ap.add_argument("--max-height", type=int, default=24)
    ap.add_argument("--invert", action="store_true")
    ap.add_argument("--out", default="out/build")
    ap.add_argument("--air", default="keep", choices=["keep", "clear"], help="keep = leave surroundings untouched (default)")
    a = ap.parse_args()

    if a.mode == "analyze":
        print(json.dumps(analyze_image(a.image, a.k), indent=2))
        return
    name = slug(os.path.basename(a.out))
    if a.mode == "pixel":
        b = pixel_art(a.image, a.width, a.height, a.palette, not a.no_dither, a.plane, a.depth, name=name)
    else:
        b = relief(a.image, a.width, a.height, a.max_height, a.palette, invert=a.invert, name=name)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    print(b.report())
    info = b.save(a.out + ".mcstructure", air=a.air)
    pack = make_pack({name: b}, a.out + ".mcaddon", name.replace("_", " ").title(), namespace="mcbuilder", air=a.air)
    if a.mode == "pixel" and a.plane == "wall":
        render_elev(b, a.out + "_preview.png", "south", px=6)
    else:
        render_iso(b, a.out + "_preview.png")
    print(info)
    for s in pack["structures"]:
        print(s["load"], "   # corner at your feet;", "centered:", s["load_centered"])
    print(materials_text(b, 8))


if __name__ == "__main__":
    main()
