"""Tested building recipes on top of the Build primitives. Use them as starting points - then customise and add detail.

house(b, x, z, y, w, d, floors, style, facing)   timber/stone/arabian/japanese/nordic house, rotated to face a street
tower(b, cx, cz, y, r, h, ...)                   round tower with slits, battlements or conical roof
wall_segment(b, x1, z1, x2, z2, y, h, t)         crenellated wall (axis-aligned) with pilasters
minaret(b, cx, cz, y, h)                         square base, round shaft, balcony, dome, spire
dome_hall(b, x, z, y, w, h)                      square hall with arched windows and a copper dome
pagoda(b, cx, cz, y, tiers)                      stacked tiers with hip roofs
bridge(b, x1, z1, x2, z2, y)                     stone arch bridge (runs along x or z)
village(b, x1, z1, x2, z2, y, seed)              street grid of houses, well, trees (needs flat ground at y-1)

Conventions: `y` is the FIRST WALKABLE layer (floor level); the ground layer is y-1.
"""
import math
import numpy as np
from . import blocks as B
from .build import Build, Mix
from .shapes import gable_roof, hip_roof, round_battlements, tree

STYLES = {
    "medieval": dict(wall=Mix(("calcite", 5), ("diorite", 3), ("white_terracotta", 1)),
                     base=Mix(("cobblestone", 6), ("mossy_cobblestone", 2), ("stone_bricks", 2)),
                     wood="dark_oak", stripped=False, floor="oak_planks", roof="dark_oak", roof_type="gable",
                     window="glass_pane", door="oak"),
    "stone": dict(wall=Mix(("stone_bricks", 6), ("mossy_stone_bricks", 2), ("cracked_stone_bricks", 2)),
                  base=Mix(("cobblestone", 5), ("stone", 2), ("andesite", 1)),
                  wood="spruce", stripped=False, floor="spruce_planks", roof="stone_brick", roof_type="gable",
                  window="glass_pane", door="spruce"),
    "nordic": dict(wall=Mix(("spruce_planks", 6), ("dark_oak_planks", 1)),
                   base=Mix(("cobblestone", 6), ("stone", 2)),
                   wood="dark_oak", stripped=True, floor="spruce_planks", roof="spruce", roof_type="gable",
                   window="glass_pane", door="spruce"),
    "arabian": dict(wall=Mix(("smooth_sandstone", 6), ("sandstone", 3), ("cut_sandstone", 1)),
                    base=Mix(("cut_sandstone", 3), ("sandstone", 2)),
                    wood="jungle", stripped=True, floor="smooth_sandstone", roof="cut_sandstone", roof_type="flat",
                    window="iron_bars", door="jungle"),
    "japanese": dict(wall=Mix(("calcite", 4), ("white_concrete", 3), ("smooth_quartz", 1)),
                     base=Mix(("stone_bricks", 4), ("cobblestone", 2)),
                     wood="dark_oak", stripped=True, floor="spruce_planks", roof="deepslate_tile", roof_type="hip",
                     window="glass_pane", door="dark_oak"),
}
FACING_ROT = {"south": 0, "west": 1, "north": 2, "east": 3}


# ------------------------------------------------------------------------------------------------ house
def house(b, x, z, y, w=9, d=8, floors=1, style="medieval", facing="south", roof=None, seed=None):
    """House with footprint (after rotation) starting at north-west corner (x, z); door on the `facing` side.
    Returns the final footprint (width_x, depth_z). Interior: rug, lantern, workbench; windows every 3 blocks."""
    st = STYLES[style]
    rot = FACING_ROT[facing]
    H, m = 4 * floors, 1
    gy = max(1, min(3, y))                                                   # foundation depth that fits the grid
    rt = roof or st["roof_type"]
    loc = Build((w + 2 * m, gy + 1 + H + (min(w, d) + 2) // 2 + 6, d + 2 * m), "house",
                seed=seed if seed is not None else int(b.rng.integers(1 << 30)))
    X0, X1, Z0, Z1 = m, m + w - 1, m, m + d - 1
    wood, stripped = st["wood"], st["stripped"]
    loc.fill(X0, 0, Z0, X1, gy - 1, Z1, st["base"])                          # foundation (no floating house)
    loc.fill(X0, gy, Z0, X1, gy, Z1, st["floor"])
    loc.fill(X0, gy + 1, Z0, X1, gy + H, Z1, st["wall"], mode="walls", inside="air")
    loc.fill(X0, gy + 1, Z0, X1, gy + 1, Z1, st["base"], mode="walls")       # stone plinth
    for f in range(1, floors + 1):                                           # floors / ceiling + beams
        yy = gy + 4 * f
        loc.fill(X0, yy, Z0, X1, yy, Z1, st["floor"])
        loc.fill(X0, yy, Z0, X1, yy, Z0, B.log(wood, "x", stripped))
        loc.fill(X0, yy, Z1, X1, yy, Z1, B.log(wood, "x", stripped))
        loc.fill(X0, yy, Z0, X0, yy, Z1, B.log(wood, "z", stripped))
        loc.fill(X1, yy, Z0, X1, yy, Z1, B.log(wood, "z", stripped))
    for cx_, cz_ in ((X0, Z0), (X1, Z0), (X0, Z1), (X1, Z1)):               # corner posts
        loc.fill(cx_, gy + 1, cz_, cx_, gy + H, cz_, B.log(wood, "y", stripped))
    dx = X0 + w // 2
    for f in range(floors):                                                  # windows
        yw = gy + 4 * f + 2
        for px in range(X0 + 2, X1 - 1, 3):
            loc.fill(px, yw, Z0, px, yw + 1, Z0, st["window"])
            if not (f == 0 and abs(px - dx) <= 1):
                loc.fill(px, yw, Z1, px, yw + 1, Z1, st["window"])
        for pz in range(Z0 + 2, Z1 - 1, 3):
            loc.fill(X0, yw, pz, X0, yw + 1, pz, st["window"])
            loc.fill(X1, yw, pz, X1, yw + 1, pz, st["window"])
    loc.fill(dx, gy + 1, Z1, dx, gy + 2, Z1, "air")                          # door
    loc.door(dx, gy + 1, Z1, st["door"], "south")
    loc.fill(dx - 1, gy, Z1 + 1, dx + 1, gy, Z1 + 1, st["base"])             # stoop
    loc.fill(dx - 2, gy + 1, Z1 + 1, dx - 2, gy + 2, Z1 + 1, B.fence("oak"))
    loc.set(dx - 2, gy + 3, Z1 + 1, B.lantern())
    top = gy + H + 1
    if rt == "gable":
        gable_roof(loc, X0, Z0, X1, Z1, top, st["roof"], "x" if w >= d else "z", 1, gable=st["wall"])
        rtop = top + (min(w, d) + 2) // 2
        loc.fill(X1 - 1, gy + 1, Z0 + 1, X1 - 1, rtop + 1, Z0 + 1, "stone_bricks")   # chimney
    elif rt == "hip":
        hip_roof(loc, X0, Z0, X1, Z1, top, st["roof"], 1)
    else:                                                                    # flat roof + parapet
        loc.fill(X0, top, Z0, X1, top, Z1, B.slab(st["roof"]), mode="walls")
        for cx_, cz_ in ((X0, Z0), (X1, Z0), (X0, Z1), (X1, Z1)):
            loc.fill(cx_, top, cz_, cx_, top + 1, cz_, st["wall"])
    for f in range(floors):                                                  # interior touches
        yy = gy + 4 * f
        loc.fill(dx - 1, yy + 1, Z0 + d // 2 - 1, dx + 1, yy + 1, Z0 + d // 2 + 1, B.carpet("red"))
        loc.set(dx, yy + 3, Z0 + d // 2, B.lantern(hanging=True))
    loc.set(X0 + 1, gy + 1, Z0 + 1, "crafting_table")
    loc.set(X0 + 2, gy + 1, Z0 + 1, "barrel")
    src = loc.rotated(rot) if rot else loc
    b.paste(src, x - m, y - gy, z - m)
    return (w, d) if rot % 2 == 0 else (d, w)


# ------------------------------------------------------------------------------------------------ tower
def tower(b, cx, cz, y, r=5, h=24, mat=None, roof="cone", roof_mat=None, slits=True):
    """Round tower (centre cx,cz; outer radius r). roof: 'cone' | 'battlements' | None."""
    mat = mat or Mix(("stone_bricks", 6), ("mossy_stone_bricks", 2), ("cracked_stone_bricks", 2), ("cobblestone", 1))
    roof_mat = roof_mat or Mix(("dark_oak_planks", 5), ("spruce_planks", 3), ("blackstone", 1))
    b.cylinder(cx, max(0, y - 2), cz, r + 1, min(3, y + 1), "cobblestone", keep=True)   # plinth
    b.cylinder(cx, y, cz, r, h, mat, hollow=True, inside="air")
    if slits:
        for yy in range(y + 4, y + h - 3, 6):
            for dx, dz in ((0, -r), (r, 0), (0, r), (-r, 0)):
                b.fill(cx + dx, yy, cz + dz, cx + dx, yy + 2, cz + dz, "air")
    if roof == "cone":
        b.cylinder(cx, y + h, cz, r + 1, 1, B.slab("stone_brick", "top"), keep=True)
        b.cone(cx, y + h, cz, r + 1, int(r * 2.2), roof_mat)
    elif roof == "battlements":
        b.cylinder(cx, y + h - 1, cz, r + 1, 1, mat)
        round_battlements(b, cx, cz, r + 1, y + h, mat)
    return b


# ------------------------------------------------------------------------------------------------ wall
def wall_segment(b, x1, z1, x2, z2, y, h=9, t=3, mat=None, pilasters=True):
    """Axis-aligned castle wall between (x1,z1) and (x2,z2) (one coordinate must match); thickness t (odd).
    Solid body to y+h-1 (top = walkway), merlons on both edges at y+h."""
    mat = mat or Mix(("stone_bricks", 6), ("mossy_stone_bricks", 2), ("cracked_stone_bricks", 2), ("cobblestone", 1))
    k = t // 2
    if z1 == z2:
        xa, xb = sorted((x1, x2))
        b.fill(xa, y, z1 - k, xb, y + h - 1, z1 + k, mat)
        for zz in (z1 - k, z1 + k):
            for xx in range(xa, xb + 1, 2):
                b.set(xx, y + h, zz, mat)
            if pilasters:
                for xx in range(xa + 4, xb - 3, 8):
                    b.fill(xx, y, zz + (1 if zz > z1 else -1), xx, y + h - 3, zz + (1 if zz > z1 else -1), mat)
    else:
        za, zb = sorted((z1, z2))
        b.fill(x1 - k, y, za, x1 + k, y + h - 1, zb, mat)
        for xx in (x1 - k, x1 + k):
            for zz in range(za, zb + 1, 2):
                b.set(xx, y + h, zz, mat)
            if pilasters:
                for zz in range(za + 4, zb - 3, 8):
                    b.fill(xx + (1 if xx > x1 else -1), y, zz, xx + (1 if xx > x1 else -1), y + h - 3, zz, mat)
    return b


# ------------------------------------------------------------------------------------------------ minaret
def minaret(b, cx, cz, y, h=36, r=2, mat=None, accent="light_blue_terracotta", dome="oxidized_copper"):
    """Slender minaret: square base, round shaft with accent bands, railing balcony, upper shaft, dome, spire."""
    mat = mat or Mix(("smooth_sandstone", 6), ("sandstone", 3), ("cut_sandstone", 1))
    s = r + 2
    b.fill(cx - s, y, cz - s, cx + s, y + 7, cz + s, mat)                    # square base
    b.fill(cx - s - 1, y + 7, cz - s - 1, cx + s + 1, y + 7, cz + s + 1, B.slab("cut_sandstone"))
    top = y + h
    b.cylinder(cx, y + 8, cz, r, top - 8 - 9, mat)                           # shaft
    for yy in range(y + 12, top - 12, 6):
        b.cylinder(cx, yy, cz, r, 1, accent)
    by = top - 9
    b.cylinder(cx, by, cz, r + 2, 1, mat)                                    # balcony floor
    b.cylinder(cx, by + 1, cz, r + 2, 1, "iron_bars", hollow=True)           # railing
    b.cylinder(cx, by - 1, cz, r + 1, 1, B.slab("cut_sandstone", "top"), keep=True)
    b.cylinder(cx, by + 1, cz, r, 7, mat)                                    # upper shaft
    b.cylinder(cx, by + 8, cz, r + 1, 1, accent)
    b.dome(cx, by + 9, cz, r + 1, dome, hollow=False)
    b.fill(cx, by + 9 + r + 2, cz, cx, by + 9 + r + 5, cz, "iron_bars")
    b.set(cx, by + 9 + r + 6, cz, "gold_block")
    return b


# ------------------------------------------------------------------------------------------------ dome hall
def dome_hall(b, x, z, y, w=21, h=10, mat=None, dome="oxidized_copper", trim="quartz_block"):
    """Square hall (w x w, odd) with arched windows on 4 sides, corner pilasters, and a hollow dome. Door on the south."""
    mat = mat or Mix(("smooth_sandstone", 6), ("sandstone", 3), ("cut_sandstone", 1))
    cx, cz = x + w // 2, z + w // 2
    b.fill(x - 1, y - 1, z - 1, x + w, y - 1, z + w, "cut_sandstone")
    b.fill(x, y, z, x + w - 1, y + h - 1, z + w - 1, mat, mode="walls", inside="air")
    b.fill(x, y - 1, z, x + w - 1, y - 1, z + w - 1, "smooth_sandstone")
    for px in (x, x + w - 1):
        for pz in (z, z + w - 1):
            b.fill(px, y, pz, px, y + h, pz, B.log("jungle", "y", True))
    for i in range(3, w - 3, 5):                                             # arched windows
        b.arch(x + i, y + 2, z, 3, 6, 1, "glass_pane")
        b.arch(x + i, y + 2, z + w - 1, 3, 6, 1, "glass_pane")
        b.arch(x, y + 2, z + i, 3, 6, 1, "glass_pane", axis="x")
        b.arch(x + w - 1, y + 2, z + i, 3, 6, 1, "glass_pane", axis="x")
    b.fill(cx - 2, y, z + w - 1, cx + 2, y + 7, z + w - 1, "air")
    b.arch(cx - 2, y, z + w - 1, 5, 8, 1)
    b.fill(x - 1, y + h, z - 1, x + w, y + h, z + w, trim, mode="walls")     # cornice ring
    b.fill(x, y + h, z, x + w - 1, y + h, z + w - 1, mat)                    # roof deck
    r = w // 2
    b.dome(cx, y + h + 1, cz, r, dome, hollow=True, inside="air")
    b.cylinder(cx, y + h, cz, r - 1, 1, "air")                               # open the dome to the hall
    b.fill(cx, y + h + r + 2, cz, cx, y + h + r + 5, cz, "iron_bars")
    b.set(cx, y + h + r + 6, cz, "gold_block")
    b.set(cx, y + h + r, cz, B.lantern(hanging=True))        # hangs from the dome crown
    return b


# ------------------------------------------------------------------------------------------------ pagoda
def pagoda(b, cx, cz, y, tiers=5, r0=9, tier_h=5):
    """Tiered pagoda: each tier a white walled box with dark frame and a wide hip roof; spire on top."""
    wall = Mix(("calcite", 4), ("white_concrete", 3), ("smooth_quartz", 1))
    yy = y
    b.fill(cx - r0 - 2, yy - 1, cz - r0 - 2, cx + r0 + 2, yy - 1, cz + r0 + 2, "stone_bricks")
    for t in range(tiers):
        r = max(2, r0 - 2 * t)
        b.fill(cx - r, yy, cz - r, cx + r, yy + tier_h - 2, cz + r, wall, mode="walls", inside="air")
        for dx in (-r, r):
            for dz in (-r, r):
                b.fill(cx + dx, yy, cz + dz, cx + dx, yy + tier_h - 2, cz + dz, B.log("dark_oak", "y", True))
        b.fill(cx - r, yy + tier_h - 2, cz - r, cx + r, yy + tier_h - 2, cz + r, B.log("dark_oak", "x", True), mode="walls")
        for k in range(-r + 2, r - 1, 3):
            for (a, c_) in ((k, -r), (k, r), (-r, k), (r, k)):
                b.fill(cx + a, yy + 1, cz + c_, cx + a, yy + 2, cz + c_, "glass_pane")
        b.fill(cx - r, yy + tier_h - 1, cz - r, cx + r, yy + tier_h, cz + r, "dark_oak_planks", mode="walls")   # hidden rafter ring: ties roof to walls
        hip_roof(b, cx - r, cz - r, cx + r, cz + r, yy + tier_h - 1, "deepslate_tile", overhang=2, max_layers=3)
        b.fill(cx - r + 1, yy + tier_h - 1, cz - r + 1, cx + r - 1, yy + tier_h - 1, cz + r - 1, "spruce_planks")
        yy += tier_h + 1
    b.fill(cx, yy - 1, cz, cx, yy + 4, cz, B.fence("dark_oak"))
    b.set(cx, yy + 5, cz, "gold_block")
    return b


# ------------------------------------------------------------------------------------------------ bridge
def bridge(b, x1, z1, x2, z2, y, width=5, arch_w=7, mat=None):
    """Stone arch bridge from (x1,z1) to (x2,z2) along ONE axis; `y` = deck walking level. Water/valley below is up to you."""
    mat = mat or Mix(("stone_bricks", 6), ("mossy_stone_bricks", 2), ("cobblestone", 1))
    along_x = z1 == z2
    a0, a1 = sorted((x1, x2) if along_x else (z1, z2))
    c = z1 if along_x else x1
    k = width // 2
    depth = max(4, arch_w // 2 + 3)
    if along_x:
        b.fill(a0, y - depth, c - k, a1, y - 1, c + k, mat)
        b.fill(a0, y, c - k, a1, y, c + k, "spruce_planks")
        for zz in (c - k, c + k):
            b.fill(a0, y + 1, zz, a1, y + 1, zz, B.wall("stone_brick"))
        for xx in range(a0 + 1, a1 - arch_w + 1, arch_w + 2):
            b.arch(xx, y - depth, c - k, arch_w, depth - 1, width, axis="z")
        for xx in range(a0, a1 + 1, 6):
            b.fill(xx, y + 1, c - k, xx, y + 2, c - k, "stone_bricks")
            b.fill(xx, y + 1, c + k, xx, y + 2, c + k, "stone_bricks")
            b.set(xx, y + 3, c - k, B.lantern())
            b.set(xx, y + 3, c + k, B.lantern())
    else:
        b.fill(c - k, y - depth, a0, c + k, y - 1, a1, mat)
        b.fill(c - k, y, a0, c + k, y, a1, "spruce_planks")
        for xx in (c - k, c + k):
            b.fill(xx, y + 1, a0, xx, y + 1, a1, B.wall("stone_brick"))
        for zz in range(a0 + 1, a1 - arch_w + 1, arch_w + 2):
            b.arch(c - k, y - depth, zz, arch_w, depth - 1, width, axis="x")
        for zz in range(a0, a1 + 1, 6):
            b.fill(c - k, y + 1, zz, c - k, y + 2, zz, "stone_bricks")
            b.fill(c + k, y + 1, zz, c + k, y + 2, zz, "stone_bricks")
            b.set(c - k, y + 3, zz, B.lantern())
            b.set(c + k, y + 3, zz, B.lantern())
    return b


# ------------------------------------------------------------------------------------------------ village
def village(b, x1, z1, x2, z2, y, seed=0, style="medieval", density=1.0):
    """Main street along x through the middle, houses on both sides facing it, a plaza with a well, trees elsewhere.
    Ground layer y-1 should already be grass/dirt. Returns the list of placed houses."""
    rng = np.random.default_rng(seed)
    xa, xb = sorted((x1, x2))
    za, zb = sorted((z1, z2))
    zc = (za + zb) // 2
    path = Mix(("grass_path", 5), ("gravel", 3), ("coarse_dirt", 1), ("cobblestone", 1))
    b.fill(xa, y - 1, zc - 2, xb, y - 1, zc + 2, path)
    placed = []
    for side in (-1, 1):                                                      # -1 north side, +1 south side
        x = xa + 2
        while x < xb - 12:
            w, d = int(rng.integers(7, 12)), int(rng.integers(7, 10))
            if rng.random() > density:
                x += 5
                continue
            floors = 1 if rng.random() < 0.6 else 2
            if side < 0:
                zz = zc - 3 - d
                fw, fd = house(b, x, zz, y, w, d, floors, style, "south", seed=int(rng.integers(1 << 30)))
            else:
                zz = zc + 4
                fw, fd = house(b, x, zz, y, w, d, floors, style, "north", seed=int(rng.integers(1 << 30)))
            b.fill(x + w // 2 - 1, y - 1, zc + side * 3, x + w // 2 + 1, y - 1, zc + side * 2, path)   # door path
            placed.append((x, zz, fw, fd))
            x += fw + int(rng.integers(3, 6))
    # plaza well in the middle of the street
    wx = (xa + xb) // 2
    b.fill(wx - 2, y - 1, zc - 2, wx + 2, y - 1, zc + 2, "cobblestone")
    b.fill(wx - 1, y, zc - 1, wx + 1, y, zc + 1, "cobblestone", mode="walls")
    b.set(wx, y - 1, zc, B.water())
    for dx, dz in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        b.fill(wx + dx, y + 1, zc + dz, wx + dx, y + 3, zc + dz, B.fence("oak"))
    b.fill(wx - 1, y + 4, zc - 1, wx + 1, y + 4, zc + 1, B.slab("spruce"))
    # trees on free grass (never on houses/street)
    sx, sy, sz = b.size
    for _ in range(int(((xb - xa) * (zb - za)) / 90 * density)):
        tx, tz = int(rng.integers(xa + 2, xb - 2)), int(rng.integers(za + 2, zb - 2))
        if abs(tz - zc) < 6 or b.get(tx, y, tz) is not None:
            continue
        g = b.get(tx, y - 1, tz)
        if g is not None and g.short in ("grass_block", "dirt", "coarse_dirt"):
            tree(b, tx, y, tz, str(rng.choice(["oak", "birch", "oak", "spruce", "cherry"])))
    return placed
