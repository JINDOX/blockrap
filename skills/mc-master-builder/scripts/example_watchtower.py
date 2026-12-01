#!/usr/bin/env python3
"""Worked example (and smoke test): a medieval watchtower on a rocky hill.

    python example_watchtower.py [out_dir]

Shows the standard recipe: textured materials (Mix), massing with primitives, carving (arch, slits), a spiral stair,
overhanging balcony + battlements, conical roof, landscaping, then save -> validate -> preview -> pack.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mcb import *  # noqa: E402,F401,F403


def build_watchtower(seed=5):
    W, HGT = 45, 52
    b = Build((W, HGT, W), "watchtower", seed=seed)
    cx = cz = W // 2
    stone = Mix(("stone_bricks", 6), ("mossy_stone_bricks", 2), ("cracked_stone_bricks", 2), ("cobblestone", 1))
    rock = Mix(("stone", 6), ("andesite", 3), ("cobblestone", 3), ("mossy_cobblestone", 2))
    roof = Mix(("dark_oak_planks", 5), ("spruce_planks", 3), ("blackstone", 1))

    # --- ground + rocky hill ------------------------------------------------------------------
    b.fill(0, 0, 0, W - 1, 0, W - 1, Mix(("grass_block", 10), ("dirt", 1), ("coarse_dirt", 1), ("gravel", 1)))
    b.ellipsoid(cx, 1, cz, 14, 5, 14, rock, half="top")           # hill
    y0, H = 6, 18                                                  # tower base y, shaft height

    # --- shaft ----------------------------------------------------------------------------------
    b.cylinder(cx, y0 - 3, cz, 8, 3, rock)                         # plinth, no floating blocks
    b.cylinder(cx, y0, cz, 6, H, stone, hollow=True, inside="air")
    b.cylinder(cx, y0, cz, 6, 1, "stone_bricks", hollow=False)     # floor (re-solid)
    for k in range(4):                                             # buttress pilasters at the cardinal points
        dx, dz = [(0, -1), (1, 0), (0, 1), (-1, 0)][k]
        b.fill(cx + dx * 7 - (dz != 0), y0, cz + dz * 7 - (dx != 0), cx + dx * 7 + (dz != 0), y0 + 8, cz + dz * 7 + (dx != 0), stone)
    # arrow slits at two heights, 4 directions
    for yy in (y0 + 5, y0 + 12):
        for (dx, dz) in ((0, -6), (6, 0), (0, 6), (-6, 0)):
            if yy == y0 + 5 and (dx, dz) == (0, 6):
                continue                                           # the door side
            b.fill(cx + dx, yy, cz + dz, cx + dx, yy + 2, cz + dz, "air")
    # entrance: round-topped arch on the south side + approach steps down the hill
    b.arch(cx - 1, y0 + 1, cz + 6, 3, 4, 1)
    b.fill(cx - 1, y0, cz + 6, cx + 1, y0, cz + 6, "stone_bricks")
    for i in range(6):
        b.fill(cx - 1, y0 - 1 - i, cz + 7 + i, cx + 1, y0 - 1 - i, cz + 7 + i, "stone_bricks")
        b.fill(cx - 1, y0 - i, cz + 7 + i, cx + 1, y0 + 4, cz + 7 + i, "air")
    b.fill(cx - 2, y0 - 5, cz + 7, cx - 2, y0 - 1, cz + 12, "stone_brick_wall")
    # --- spiral stair + central pillar ---------------------------------------------------------
    spiral_stairs(b, cx, y0 + 1, cz, 5, H - 2, "spruce_planks", core=log("spruce"))
    # top floor with a gap where the stair arrives
    top = y0 + H - 1
    b.cylinder(cx, top, cz, 5, 1, "spruce_planks")
    per = max(8, int(2 * math.pi * 5))
    a_end = 2 * math.pi * (H - 3) / per
    for x in range(cx - 5, cx + 6):
        for z in range(cz - 5, cz + 6):
            d = math.hypot(x - cx, z - cz)
            if 1.5 <= d <= 5.5:
                da = (math.atan2(z - cz, x - cx) - a_end + math.pi) % (2 * math.pi) - math.pi
                if -0.95 <= da <= 0.35:
                    b.set(x, top, z, "air")
    # --- balcony, battlements, watch room, roof ----------------------------------------------
    by = y0 + H
    b.cylinder(cx, by, cz, 8, 2, stone)                            # overhanging balcony
    b.cylinder(cx, by, cz, 5, 2, "air")                            # open down to the stair
    b.cylinder(cx, by - 1, cz, 7, 1, slab("stone_brick", "top"), keep=True)   # corbel ring underneath
    round_battlements(b, cx, cz, 8, by + 2, stone)
    for k in range(8):                                             # hanging lanterns around the corbel
        a = 2 * math.pi * k / 8
        b.set(cx + round(8 * math.cos(a)), by - 1, cz + round(8 * math.sin(a)), lantern(hanging=True))
    b.cylinder(cx, by + 2, cz, 5, 6, Mix(("stone_bricks", 6), ("mossy_stone_bricks", 2)), hollow=True, inside="air")
    for k in range(4):                                             # big glazed windows in the watch room
        dx, dz = [(0, -5), (5, 0), (0, 5), (-5, 0)][k]
        w = (1, 0) if dz else (0, 1)
        b.fill(cx + dx - w[0], by + 4, cz + dz - w[1], cx + dx + w[0], by + 6, cz + dz + w[1], "glass_pane")
    b.cylinder(cx, by + 2, cz, 5, 1, "spruce_planks")
    b.cone(cx, by + 8, cz, 7, 13, roof)
    b.cylinder(cx, by + 8, cz, 7, 1, slab("dark_oak", "top"), keep=True)
    b.fill(cx, by + 21, cz, cx, by + 27, cz, fence("oak"))        # flag pole
    b.fill(cx + 1, by + 24, cz, cx + 4, by + 26, cz, wool("red"))
    b.set(cx + 4, by + 25, cz, "air")
    b.set(cx, by + 7, cz, lantern(hanging=True))   # hangs from the roof disc above
    # --- landscaping --------------------------------------------------------------------------
    for (x, z, kind) in ((7, 9, "oak"), (37, 8, "birch"), (8, 37, "spruce"), (37, 36, "cherry"), (22, 7, "dark_oak"), (7, 22, "oak")):
        tree(b, x, 1, z, kind)
    return b


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "out"
    os.makedirs(out, exist_ok=True)
    b = build_watchtower()
    print(b.report())
    print(b.save(f"{out}/watchtower.mcstructure"))
    print(make_pack({"watchtower": b}, f"{out}/watchtower.mcaddon", "Watchtower Demo", namespace="mcbuilder", ground=1))
    render_sheet(b, f"{out}/watchtower_preview.png")
    print(materials_text(b, 12))
