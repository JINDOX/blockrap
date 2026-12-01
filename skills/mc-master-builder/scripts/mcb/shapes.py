"""Higher-level generators that sit on top of Build: roofs, battlements, spiral stairs, trees, terrain.

Roof rule (Bedrock): stairs ASCEND toward the ridge/peak; the low edge is the outside.
"""
import math
import numpy as np
from . import blocks as B
from .build import Build, Mix

# ------------------------------------------------------------------------------------------ roofs
def gable_roof(b, x1, z1, x2, z2, y, mat="oak", ridge="x", overhang=1, gable=None, cap=True):
    """Gable roof over the footprint (x1,z1)-(x2,z2); `y` = y of the first stair row (wall top + 1).
    ridge: 'x' (ridge runs east-west, slopes face north/south) or 'z'.
    gable: block to close the triangular end walls (inside the footprint), e.g. 'stone_bricks' or Mix.
    cap: odd widths end in a slab ridge. Returns the roof height in layers."""
    xa, xb = sorted((x1, x2))
    za, zb = sorted((z1, z2))
    o = overhang
    if ridge == "x":
        lo, hi, u0, u1 = za - o, zb + o, xa - o, xb + o
        lo_dir, hi_dir = "south", "north"       # stairs on the north edge ascend south, and vice versa
    else:
        lo, hi, u0, u1 = xa - o, xb + o, za - o, zb + o
        lo_dir, hi_dir = "east", "west"
    n = (hi - lo) // 2 + 1
    for i in range(n):
        l, h, yy = lo + i, hi - i, y + i
        if l > h:
            break
        if l == h:
            blk = B.slab(mat) if cap else B.stairs(mat, hi_dir)
            _line(b, ridge, l, l, u0, u1, yy, blk)
        else:
            _line(b, ridge, l, l, u0, u1, yy, B.stairs(mat, lo_dir))
            _line(b, ridge, h, h, u0, u1, yy, B.stairs(mat, hi_dir))
            if gable is not None and l + 1 <= h - 1:
                for u in ((xa, xb) if ridge == "x" else (za, zb)):
                    _line(b, ridge, l + 1, h - 1, u, u, yy, gable)
    return n


def _line(b, ridge, c0, c1, u0, u1, y, spec):
    """Fill across-range c0..c1 and along-range u0..u1 at height y (ridge 'x': across=z, along=x)."""
    if ridge == "x":
        b.fill(u0, y, c0, u1, y, c1, spec)
    else:
        b.fill(c0, y, u0, c1, y, u1, spec)


def hip_roof(b, x1, z1, x2, z2, y, mat="oak", overhang=1, max_layers=None):
    """Hip roof (four slopes). Corners rely on the game's automatic stair corner shaping.
    max_layers: stop after N rings and cap the rest with a slab deck (shallow pagoda/eave roofs)."""
    xa, xb = sorted((x1, x2))
    za, zb = sorted((z1, z2))
    l, r, n, s = xa - overhang, xb + overhang, za - overhang, zb + overhang
    i = 0
    while r - l + 1 > 2 and s - n + 1 > 2 and (max_layers is None or i < max_layers):
        yy = y + i
        b.fill(l, yy, n, r, yy, n, B.stairs(mat, "south"))
        b.fill(l, yy, s, r, yy, s, B.stairs(mat, "north"))
        b.fill(l, yy, n + 1, l, yy, s - 1, B.stairs(mat, "east"))
        b.fill(r, yy, n + 1, r, yy, s - 1, B.stairs(mat, "west"))
        l, r, n, s, i = l + 1, r - 1, n + 1, s - 1, i + 1
    if r >= l and s >= n:
        b.fill(l, y + i, n, r, y + i, s, B.slab(mat))
    return i + 1


def cone_roof(b, cx, y, cz, r, h, mat="stone_bricks", trim=None):
    """Round tower roof: stacked shrinking discs (pass a slab-friendly look by adding trim at the eaves)."""
    b.cone(cx, y, cz, r, h, mat)
    if trim is not None:
        b.cylinder(cx, y, cz, r, 1, trim, hollow=True)
    return b


def battlements(b, x1, z1, x2, z2, y, mat="stone_bricks"):
    """Crenellations (every other block) around a rectangular wall top at height y."""
    xa, xb = sorted((x1, x2))
    za, zb = sorted((z1, z2))
    pts = [(x, za) for x in range(xa, xb + 1)] + [(xb, z) for z in range(za + 1, zb + 1)]
    pts += [(x, zb) for x in range(xb - 1, xa - 1, -1)] + [(xa, z) for z in range(zb - 1, za, -1)]
    for i, (x, z) in enumerate(pts):
        if i % 2 == 0:
            b.set(x, y, z, mat)
    return b


def round_battlements(b, cx, cz, r, y, mat="stone_bricks"):
    """Crenellations on a circular tower top (ring of radius r around cx,cz)."""
    ring = []
    for x in range(int(cx - r - 1), int(cx + r + 2)):
        for z in range(int(cz - r - 1), int(cz + r + 2)):
            d = math.hypot(x - cx, z - cz)
            if r - 0.5 < d <= r + 0.5:
                ring.append((math.atan2(z - cz, x - cx), x, z))
    ring.sort()
    for i, (_, x, z) in enumerate(ring):
        if i % 2 == 0:
            b.set(x, y, z, mat)
    return b


def spiral_stairs(b, cx, y, cz, r, h, mat="stone_bricks", core=None):
    """Wedge-step spiral staircase for a round shaft of inner radius r (1 block rise per step; each step is a
    continuous ray from the centre to the rim, so nothing floats). core = block for a central pillar."""
    per_turn = max(8, int(2 * math.pi * max(r, 1)))
    if core is not None:
        b.cylinder(cx, y, cz, 0, h, core)
    for i in range(int(h)):
        a = 2 * math.pi * i / per_turn
        b.line((cx, y + i, cz), (cx + round(r * math.cos(a)), y + i, cz + round(r * math.sin(a))), mat)
    return b


# ------------------------------------------------------------------------------------------ trees
def tree(b, x, y, z, kind="oak", height=None, seed=None):
    """Plant a tree with its trunk base at (x,y,z). kind: oak|birch|spruce|cherry|dark_oak|palm."""
    rng = np.random.default_rng(seed if seed is not None else int(b.rng.integers(1 << 30)))
    leaves = B.leaves("oak" if kind == "palm" else kind)
    if kind == "oak":
        h = height or int(rng.integers(5, 8))
        b.fill(x, y, z, x, y + h - 1, z, B.log("oak"))
        b.ellipsoid(x, y + h, z, 3, 2.5, 3, Mix((leaves, 8), (None, 1)), keep=True)
    elif kind == "birch":
        h = height or int(rng.integers(7, 10))
        b.fill(x, y, z, x, y + h - 1, z, B.log("birch"))
        b.ellipsoid(x, y + h - 1, z, 2.2, 3, 2.2, Mix((leaves, 9), (None, 1)), keep=True)
    elif kind == "spruce":
        h = height or int(rng.integers(9, 13))
        b.fill(x, y, z, x, y + h - 1, z, B.log("spruce"))
        top = y + h + 1
        for k, yy in enumerate(range(top, y + 2, -1)):      # from the tip down; radius grows, every 2nd layer tucked in
            rr = min(0.6 + 0.55 * k, 4.2)
            b.cylinder(x, yy, z, rr if k % 2 == 0 else max(0.5, rr - 1.1), 1, leaves, keep=True)
        b.set(x, top + 1, z, leaves)
    elif kind == "cherry":
        h = height or int(rng.integers(5, 7))
        b.fill(x, y, z, x, y + h - 1, z, B.log("cherry"))
        b.ellipsoid(x, y + h, z, 4, 2.2, 4, Mix((leaves, 8), (None, 1)), keep=True)
        b.ellipsoid(x + int(rng.integers(-2, 3)), y + h + 1, z + int(rng.integers(-2, 3)), 2.5, 1.5, 2.5, leaves, keep=True)
    elif kind == "dark_oak":
        h = height or int(rng.integers(6, 9))
        b.fill(x, y, z, x + 1, y + h - 1, z + 1, B.log("dark_oak"))
        b.ellipsoid(x + 0.5, y + h, z + 0.5, 4.5, 2.5, 4.5, Mix((leaves, 8), (None, 1)), keep=True)
    elif kind == "palm":
        h = height or int(rng.integers(7, 11))
        lean = rng.choice([-1, 1], size=2) * rng.integers(1, 3, size=2)
        top = (x + int(lean[0]), y + h, z + int(lean[1]))
        b.bezier([(x, y, z), (x, y + h * 0.6, z), top], B.log("jungle"))
        pl = B.leaves("jungle")
        for k in range(8):
            ang = 2 * math.pi * k / 8
            tip = (top[0] + round(4.5 * math.cos(ang)), top[1] - 2, top[2] + round(4.5 * math.sin(ang)))
            mid = (top[0] + round(2.5 * math.cos(ang)), top[1] + 1, top[2] + round(2.5 * math.sin(ang)))
            b.bezier([top, mid, tip], pl)
        b.set(*top, pl)
    else:
        raise ValueError("kind must be oak|birch|spruce|cherry|dark_oak|palm")
    return b


# ------------------------------------------------------------------------------------------ terrain
def _value_noise(shape, scale, rng):
    sx, sz = shape
    gx, gz = int(math.ceil(sx / scale)) + 2, int(math.ceil(sz / scale)) + 2
    lat = rng.random((gx, gz))
    xs, zs = np.arange(sx) / scale, np.arange(sz) / scale
    x0, z0 = np.floor(xs).astype(int), np.floor(zs).astype(int)
    fx, fz = xs - x0, zs - z0
    fx, fz = fx * fx * (3 - 2 * fx), fz * fz * (3 - 2 * fz)
    v00, v10 = lat[x0][:, z0], lat[x0 + 1][:, z0]
    v01, v11 = lat[x0][:, z0 + 1], lat[x0 + 1][:, z0 + 1]
    fx, fz = fx[:, None], fz[None, :]
    return v00 * (1 - fx) * (1 - fz) + v10 * fx * (1 - fz) + v01 * (1 - fx) * fz + v11 * fx * fz


def fbm(shape, scale=24.0, octaves=4, persistence=0.5, seed=0):
    """2D fractal noise in [0,1] with shape (sx, sz)."""
    rng = np.random.default_rng(seed)
    total, amp, norm = np.zeros(shape), 1.0, 0.0
    for o in range(octaves):
        total += amp * _value_noise(shape, max(1.0, scale / (2 ** o)), rng)
        norm += amp
        amp *= persistence
    return total / norm


def mountain_heightmap(size_xz, peaks, base=0.0, noise=3.0, scale=18.0, seed=0, power=1.4):
    """peaks: [(cx, cz, height, radius), ...] -> float heightmap (sx, sz). Terrain = max of peaks + noise."""
    sx, sz = size_xz
    X, Z = np.meshgrid(np.arange(sx), np.arange(sz), indexing="ij")
    hm = np.full((sx, sz), float(base))
    for cx, cz, h, r in peaks:
        d = np.hypot(X - cx, Z - cz) / r
        hm = np.maximum(hm, base + h * np.clip(1 - d, 0, 1) ** power)
    return hm + (fbm((sx, sz), scale, 4, 0.5, seed) - 0.5) * 2 * noise


def apply_heightmap(b, hm, surface="grass_block", sub="dirt", sub_depth=3, deep=None, base_y=0, rock=None,
                    cliff_slope=2, snow_above=None, water_level=None, sand="sand"):
    """Turn a heightmap (sx, sz) into terrain columns: surface / sub / deep layers, rocky steep slopes,
    optional snow caps and a water table. y of the top block = int(hm) + base_y."""
    sx, sy, sz = b.size
    hm = np.asarray(hm)
    H = np.clip(np.rint(hm).astype(int) + base_y, -1, sy - 1)
    deep = deep or Mix(("stone", 10), ("andesite", 2), ("cobblestone", 2), ("gravel", 1))
    rock = rock or Mix(("stone", 6), ("andesite", 3), ("cobblestone", 2), ("mossy_cobblestone", 1))
    pad = np.pad(H, 1, mode="edge")
    slope = np.maximum.reduce([np.abs(H - pad[:-2, 1:-1]), np.abs(H - pad[2:, 1:-1]),
                               np.abs(H - pad[1:-1, :-2]), np.abs(H - pad[1:-1, 2:])])
    steep = slope >= cliff_slope
    for yy in range(sy):
        sl = (slice(None), slice(yy, yy + 1), slice(None))
        top = (yy == H)
        below = yy < H
        sub_m = below & (yy >= H - sub_depth)
        deep_m = yy < (H - sub_depth)
        beach = np.zeros_like(top)
        if water_level is not None:
            beach = top & (H <= water_level + 1)
        if snow_above is not None:
            snowy = top & (yy >= snow_above)
            b._paint(sl, snowy[:, None, :], "snow")
            top = top & ~snowy
        b._paint(sl, (top & ~steep & ~beach)[:, None, :], surface)
        if water_level is not None:
            b._paint(sl, beach[:, None, :], sand)
        b._paint(sl, (top & steep & ~beach)[:, None, :], rock)
        b._paint(sl, (sub_m & ~steep)[:, None, :], sub)
        b._paint(sl, (sub_m & steep)[:, None, :], rock)
        b._paint(sl, deep_m[:, None, :], deep)
        if water_level is not None and yy <= water_level:
            b._paint(sl, (yy > H)[:, None, :], B.water())
    return b
