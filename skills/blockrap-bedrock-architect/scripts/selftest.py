#!/usr/bin/env python3
"""Self-test for the mcb toolkit (run once in a new environment, ~3 s):  python3 selftest.py
Checks: NBT roundtrip, stair/door/log orientation maths, rotation, .mcstructure + pack export + validator, mcfunction
box merging, recipes (QA clean), image tools. Prints 'ALL OK' or raises."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402
from mcb import *  # noqa: E402,F401,F403
from mcb import nbt  # noqa: E402
from mcb.blocks import transform_block  # noqa: E402
from mcb.export import boxes_from_grid, _split, build_bytes  # noqa: E402


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("ok  ", msg)


tmp = tempfile.mkdtemp()

# NBT
root = nbt.Compound({"a": nbt.Int(5), "il": nbt.IntList(np.arange(5)), "c": nbt.Compound({"b": nbt.Byte(1)})})
_, back = nbt.loads(nbt.dumps(root))
check(int(back["a"]) == 5 and list(back["il"]) == [0, 1, 2, 3, 4] and int(back["c"]["b"]) == 1, "NBT roundtrip (little-endian)")

# orientation maths
b = Build((12, 10, 12))
gable_roof(b, 3, 3, 8, 8, 0, "oak", ridge="x", overhang=0)
check(b.get(4, 0, 3).states["weirdo_direction"] == 2 and b.get(4, 0, 8).states["weirdo_direction"] == 3,
      "gable roof stairs climb toward the ridge (north edge ascends south, south edge ascends north)")
s = stairs("oak", "east")
check(transform_block(s, 1).states["weirdo_direction"] == 2 and transform_block(s, 2).states["weirdo_direction"] == 1,
      "stairs rotate clockwise (east->south->west)")
check(transform_block(log("oak", "x"), 1).states["pillar_axis"] == "z", "log axis swaps on 90 degree turn")
check(stairs("stone").name == "minecraft:normal_stone_stairs" and stairs("cobblestone").name == "minecraft:stone_stairs",
      "Bedrock stone/cobblestone stairs naming trap handled")
m = Build((3, 1, 2))
m.set(2, 0, 0, "gold_block")
check(np.argwhere(m.rotated(1).grid >= 0).tolist() == [[1, 0, 2]], "grid rotation: north-east corner -> south-east")

# primitives
t = Build((9, 9, 9))
t.cylinder(4, 2, 4, 3, 3, "stone")
check(sorted(set(np.argwhere(t.grid >= 0)[:, 1].tolist())) == [2, 3, 4], "cylinder height exact")
t = Build((10, 10, 10))
t.sphere(1, 5, 5, 4, "stone")
check(t.oob == 1, "out-of-bounds shape is reported")

# export + validator + pack
h = Build((30, 30, 30), "h", seed=1)
h.fill(0, 0, 0, 29, 0, 29, Mix(("grass_block", 5), ("dirt", 1)))
house(h, 8, 8, 1, 11, 9, 2, "stone", "west")
tree(h, 3, 1, 3, "oak", seed=1)
fragments = qa(h)["floating_fragments"]
if isinstance(fragments, str):      # scipy is optional: qa() says so in plain words instead of counting fragments
    print("skip ", "recipes produce no floating fragments (qa): " + fragments)
else:
    check(fragments == [], "recipes produce no floating fragments (qa)")
data, info = build_bytes(h)
_, rt = nbt.loads(data)
sx, sy, sz = (int(v) for v in rt["size"])
check(len(rt["structure"]["block_indices"][0]) == sx * sy * sz == len(rt["structure"]["block_indices"][1]), "block_indices length == sx*sy*sz (x2)")
pack = make_pack({"h": h}, os.path.join(tmp, "h.mcaddon"), "Self Test", namespace="selftest", ground=1)
r = subprocess.run([sys.executable, os.path.join(HERE, "validate.py"), pack["path"]], capture_output=True, text=True)
check(r.returncode == 0 and "RESULT: OK" in r.stdout, "validator accepts the generated pack")
check("selftest:h ~ ~-1 ~" in r.stdout, "pack load command carries the ground offset")

# mcfunction merge reproduces grid exactly
c = h.cropped()
g = c.grid.copy()
g[g == -1] = c._idx(AIR)
rec = np.full(g.shape, -9, dtype=np.int32)
for bx in boxes_from_grid(g):
    for (x0, x1, y0, y1, z0, z1, i) in _split(bx):
        rec[x0:x1 + 1, y0:y1 + 1, z0:z1 + 1] = i
check((rec == g).all(), "greedy fill-box merging reproduces the grid exactly")
info = to_mcfunction(h, tmp, "selftest", "h", max_cmds=300)
check(info["commands"] > 0 and os.path.exists(os.path.join(tmp, "functions", "selftest", "h.mcfunction")), "mcfunction export")

# preview + materials
render_sheet(h, os.path.join(tmp, "sheet.png"), tile=300)
check(os.path.getsize(os.path.join(tmp, "sheet.png")) > 5000 and "TOTAL" in materials_text(h), "preview sheet + materials list")

# images
from PIL import Image, ImageDraw  # noqa: E402
im = Image.new("RGBA", (64, 40), (0, 0, 0, 0))
ImageDraw.Draw(im).rectangle([0, 0, 40, 30], fill=(200, 30, 30, 255))
im.save(os.path.join(tmp, "t.png"))
pa = pixel_art(os.path.join(tmp, "t.png"), 32, palette="concrete", dither=False)
check(pa.materials()[0][0] == "red_concrete" and pa.grid[31, 0, 0] == -1, "pixel art: colour match + transparent pixels stay void")

print("ALL OK")
