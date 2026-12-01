"""Build: a fixed-size voxel grid + palette with pro-builder primitives.

Coordinates are block coordinates inside the build: x east, y up, z south, origin = (0,0,0) = north-west-bottom corner.
Blocks can be given as friendly strings ('stone_bricks'), strings with states ('oak_stairs[weirdo_direction=2]'),
Block objects from mcb.blocks helpers, a Mix (weighted random texture) or None (= void: leave the world untouched).
Use 'air' to explicitly carve/clear.
"""
import numpy as np
from .blocks import (Block, block as _block, AIR, transform_block, is_solid, is_wall, door as _door, CARD)


class Mix:
    """Weighted random texture: Mix(('stone_bricks', 6), ('cracked_stone_bricks', 2), ('mossy_stone_bricks', 2))."""

    def __init__(self, *items):
        if len(items) == 1 and isinstance(items[0], (list, tuple)) and items[0] and isinstance(items[0][0], (list, tuple)):
            items = tuple(items[0])
        self.items = [(None if b is None else _block(b), float(w)) for b, w in items]

    def sample(self, build, n):
        idx = np.array([build._idx(b) for b, _ in self.items])
        p = np.array([w for _, w in self.items])
        return build.rng.choice(idx, size=n, p=p / p.sum())


class Build:
    def __init__(self, size, name="build", seed=0):
        self.size = tuple(int(s) for s in size)
        if min(self.size) < 1:
            raise ValueError("size must be >= 1 on every axis")
        self.name = name
        self.grid = np.full(self.size, -1, dtype=np.int32)  # -1 = void (world untouched)
        self.palette = []
        self._pmap = {}
        self.rng = np.random.default_rng(seed)
        self.oob = 0  # number of operations that touched outside the grid (reported by report())
        self.block_entities = {}  # (x,y,z) -> nbt dict (advanced)
        self.crop = True  # export crops to the content bounding box; tiles() sets this False to keep offsets exact

    # ------------------------------------------------------------------ palette
    def _idx(self, spec):
        if spec is None:
            return -1
        b = _block(spec)
        i = self._pmap.get(b)
        if i is None:
            i = len(self.palette)
            self.palette.append(b)
            self._pmap[b] = i
        return i

    def _ids_of(self, specs):
        if not isinstance(specs, (list, tuple, set)):
            specs = [specs]
        return [self._pmap[b] for b in (_block(s) for s in specs) if b in self._pmap]

    # ------------------------------------------------------------------ single blocks
    def set(self, x, y, z, spec):
        x, y, z = int(x), int(y), int(z)
        sx, sy, sz = self.size
        if not (0 <= x < sx and 0 <= y < sy and 0 <= z < sz):
            self.oob += 1
            return self
        if isinstance(spec, Mix):
            self.grid[x, y, z] = spec.sample(self, 1)[0]
        else:
            self.grid[x, y, z] = self._idx(spec)
        return self

    def get(self, x, y, z):
        sx, sy, sz = self.size
        if not (0 <= x < sx and 0 <= y < sy and 0 <= z < sz):
            return None
        i = int(self.grid[x, y, z])
        return None if i < 0 else self.palette[i]

    def door(self, x, y, z, wood="oak", facing="south", hinge="left", open=False):
        lo, up = _door(wood, facing, hinge, open)
        return self.set(x, y, z, lo).set(x, y + 1, z, up)

    # ------------------------------------------------------------------ regions
    def _region(self, x1, y1, z1, x2, y2, z2, pad=0):
        """Clip the box to the grid. OOB is flagged only if the UNPADDED box leaves the grid (pad = safety margin for shapes)."""
        import math
        lo = [int(math.floor(min(a, b))) for a, b in ((x1, x2), (y1, y2), (z1, z2))]
        hi = [int(math.ceil(max(a, b))) for a, b in ((x1, x2), (y1, y2), (z1, z2))]
        pads = (pad, pad, pad) if isinstance(pad, int) else tuple(pad)
        clo = [max(l - p, 0) for l, p in zip(lo, pads)]
        chi = [min(h + p, s - 1) for h, p, s in zip(hi, pads, self.size)]
        if any(a > b for a, b in zip(clo, chi)):
            self.oob += 1
            return None
        if any(l < 0 for l in lo) or any(h > s - 1 for h, s in zip(hi, self.size)):
            self.oob += 1
        X = np.arange(clo[0], chi[0] + 1)[:, None, None]
        Y = np.arange(clo[1], chi[1] + 1)[None, :, None]
        Z = np.arange(clo[2], chi[2] + 1)[None, None, :]
        sl = (slice(clo[0], chi[0] + 1), slice(clo[1], chi[1] + 1), slice(clo[2], chi[2] + 1))
        return sl, X, Y, Z

    def _paint(self, sl, mask, spec, keep=False, only=None):
        sub = self.grid[sl]
        m = np.broadcast_to(mask, sub.shape)
        if keep:
            m = m & (sub == -1)
        if only is not None:
            ids = self._ids_of(only)
            m = m & np.isin(sub, ids) if ids else np.zeros(sub.shape, bool)
        if isinstance(spec, Mix):
            n = int(m.sum())
            if n:
                sub[m] = spec.sample(self, n)
        else:
            sub[m] = self._idx(spec)

    def fill(self, x1, y1, z1, x2, y2, z2, spec, mode="solid", t=1, inside=None, keep=False, only=None):
        """Fill a box (inclusive corners, any order).
        mode: 'solid' | 'hollow' (shell, all faces) | 'walls' (4 sides, open top/bottom) | 'frame' (edges only)
        t: shell thickness; inside: block for the interior of hollow/walls (e.g. 'air');
        keep: only replace void cells; only: only replace these existing blocks."""
        r = self._region(x1, y1, z1, x2, y2, z2)
        if not r:
            return self
        sl, X, Y, Z = r
        xa, xb = sorted((int(x1), int(x2)))
        ya, yb = sorted((int(y1), int(y2)))
        za, zb = sorted((int(z1), int(z2)))
        ix = (X >= xa + t) & (X <= xb - t)
        iy = (Y >= ya + t) & (Y <= yb - t)
        iz = (Z >= za + t) & (Z <= zb - t)
        inner = None
        if mode == "solid":
            mask = np.ones(1, bool)
        elif mode == "hollow":
            inner = ix & iy & iz
            mask = ~inner
        elif mode == "walls":
            inner = ix & iz & np.ones_like(iy)
            mask = ~inner
        elif mode == "frame":
            ex = (X == xa) | (X == xb)
            ey = (Y == ya) | (Y == yb)
            ez = (Z == za) | (Z == zb)
            mask = (ex.astype(np.int8) + ey + ez) >= 2
        else:
            raise ValueError(f"unknown fill mode {mode!r}")
        self._paint(sl, mask, spec, keep, only)
        if inside is not None and inner is not None:
            self._paint(sl, inner, inside)
        return self

    def clear(self, x1, y1, z1, x2, y2, z2):
        return self.fill(x1, y1, z1, x2, y2, z2, "air")

    def erase(self, x1, y1, z1, x2, y2, z2):
        """Set cells back to void (world untouched)."""
        return self.fill(x1, y1, z1, x2, y2, z2, None)

    def replace(self, old, new, box=None):
        ids = self._ids_of(old)
        if not ids:
            return self
        sl = tuple(slice(None) for _ in range(3)) if box is None else (
            slice(box[0], box[3] + 1), slice(box[1], box[4] + 1), slice(box[2], box[5] + 1))
        self._paint(sl, np.isin(self.grid[sl], ids), new)
        return self

    # ------------------------------------------------------------------ curved shapes
    def ellipsoid(self, cx, cy, cz, rx, ry, rz, spec, hollow=False, t=1, half=None, keep=False, inside=None, only=None):
        """Ellipsoid centred on block (cx,cy,cz). half: 'top' | 'bottom' | None (dome = half 'top')."""
        y_lo = cy if half == "top" else cy - ry
        y_hi = cy if half == "bottom" else cy + ry
        r = self._region(cx - rx, y_lo, cz - rz, cx + rx, y_hi, cz + rz, pad=1)
        if not r:
            return self
        sl, X, Y, Z = r
        ax, ay, az = rx + 0.5, ry + 0.5, rz + 0.5
        d = ((X - cx) / ax) ** 2 + ((Y - cy) / ay) ** 2 + ((Z - cz) / az) ** 2
        outer = d <= 1.0
        if half == "top":
            outer = outer & (Y >= cy)
        elif half == "bottom":
            outer = outer & (Y <= cy)
        inner = None
        mask = outer
        if hollow and min(ax, ay, az) - t > 0:
            inner = (((X - cx) / (ax - t)) ** 2 + ((Y - cy) / (ay - t)) ** 2 + ((Z - cz) / (az - t)) ** 2) <= 1.0
            if half == "top":
                inner = inner & (Y >= cy)
            elif half == "bottom":
                inner = inner & (Y <= cy)
            mask = outer & ~inner
        self._paint(sl, mask, spec, keep, only)
        if inside is not None and inner is not None:
            self._paint(sl, inner, inside)
        return self

    def sphere(self, cx, cy, cz, r, spec, **kw):
        return self.ellipsoid(cx, cy, cz, r, r, r, spec, **kw)

    def dome(self, cx, cy, cz, r, spec, hollow=True, t=1, **kw):
        """Half sphere sitting on y=cy (open at the bottom when hollow)."""
        return self.ellipsoid(cx, cy, cz, r, r, r, spec, hollow=hollow, t=t, half="top", **kw)

    def cylinder(self, x, y, z, r, h, spec, axis="y", hollow=False, t=1, caps=False, keep=False, inside=None):
        """Cylinder whose base-circle centre is (x,y,z), extruded h blocks along +axis ('x'|'y'|'z')."""
        ax = "xyz".index(axis)
        c = [x, y, z]
        lo = [c[0] - r, c[1] - r, c[2] - r]
        hi = [c[0] + r, c[1] + r, c[2] + r]
        lo[ax], hi[ax] = c[ax], c[ax] + h - 1
        pads = [1, 1, 1]
        pads[ax] = 0                                  # never pad along the extrusion axis (it defines the length)
        reg = self._region(*lo, *hi, pad=pads)
        if not reg:
            return self
        sl, X, Y, Z = reg
        G = [X, Y, Z]
        o = [i for i in range(3) if i != ax]
        d = np.sqrt((G[o[0]] - c[o[0]]) ** 2 + (G[o[1]] - c[o[1]]) ** 2)
        outer = d <= r + 0.5
        inner = None
        mask = outer
        if hollow and r + 0.5 - t > 0:
            inner = d <= r + 0.5 - t
            if caps:
                coord = G[ax]
                inner = inner & (coord > c[ax]) & (coord < c[ax] + h - 1)
            mask = outer & ~inner
        self._paint(sl, mask, spec, keep)
        if inside is not None and inner is not None:
            self._paint(sl, inner, inside)
        return self

    def cone(self, x, y, z, r, h, spec, hollow=False, t=1, keep=False):
        """Cone / spire pointing up; base circle at y with radius r, h layers tall."""
        for i in range(int(h)):
            ri = r * (1 - i / h)
            self.cylinder(x, y + i, z, ri, 1, spec, hollow=hollow, t=t, keep=keep)
        return self

    def line(self, p1, p2, spec, r=0):
        """3D line of blocks (optionally thick: r = radius)."""
        p1 = np.asarray(p1, float)
        p2 = np.asarray(p2, float)
        n = int(max(abs(p2 - p1)))
        pts = np.rint(np.linspace(p1, p2, n + 1)).astype(int)
        pts = np.unique(pts, axis=0)
        if r > 0:
            for p in pts:
                self.sphere(*p, r, spec)
            return self
        sx, sy, sz = self.size
        ok = (pts[:, 0] >= 0) & (pts[:, 0] < sx) & (pts[:, 1] >= 0) & (pts[:, 1] < sy) & (pts[:, 2] >= 0) & (pts[:, 2] < sz)
        if not ok.all():
            self.oob += 1
        pts = pts[ok]
        if isinstance(spec, Mix):
            self.grid[pts[:, 0], pts[:, 1], pts[:, 2]] = spec.sample(self, len(pts))
        else:
            self.grid[pts[:, 0], pts[:, 1], pts[:, 2]] = self._idx(spec)
        return self

    def bezier(self, pts, spec, r=0, steps=None):
        """Bezier curve through control points (2-4 points) - dragons' necks, vines, bridges, arches."""
        P = np.asarray(pts, float)
        n = len(P) - 1
        if steps is None:
            steps = int(sum(np.linalg.norm(P[i + 1] - P[i]) for i in range(n)) * 2) + 2
        ts = np.linspace(0, 1, steps)
        from math import comb
        curve = sum(comb(n, i) * ((1 - ts) ** (n - i) * ts ** i)[:, None] * P[i] for i in range(n + 1))
        prev = None
        for p in np.rint(curve).astype(int):
            tp = tuple(p)
            if tp == prev:
                continue
            if r > 0:
                self.sphere(*tp, r, spec)
            else:
                self.set(*tp, spec)
            prev = tp
        return self

    def arch(self, x, y, z, w, h, depth, spec="air", axis="z", grow=0, keep=False):
        """Round-topped opening (or border if grow>0 and you pass the trim block, then carve 'air' separately).
        axis 'z': opening faces north/south, width along x: spans x..x+w-1, y..y+h-1, z..z+depth-1.
        axis 'x': opening faces east/west, width along z: spans z..z+w-1, x..x+depth-1."""
        R = w / 2.0 + grow
        halfw = (w - 1) / 2.0 + grow
        if axis == "z":
            reg = self._region(x - grow, y - grow, z, x + w - 1 + grow, y + h - 1 + grow, z + depth - 1)
        else:
            reg = self._region(x, y - grow, z - grow, x + depth - 1, y + h - 1 + grow, z + w - 1 + grow)
        if not reg:
            return self
        sl, X, Y, Z = reg
        U = (X - (x + (w - 1) / 2.0)) if axis == "z" else (Z - (z + (w - 1) / 2.0))
        V = Y - y
        vc = h - 0.5 - w / 2.0
        rect = (np.abs(U) <= halfw) & (V <= vc) & (V >= -grow)
        arc = (U ** 2 + (V - vc) ** 2 <= R ** 2) & (V > vc)
        self._paint(sl, rect | arc, spec, keep)
        return self

    # ------------------------------------------------------------------ ascii blueprint layers
    def layer(self, y, rows, legend, x=0, z=0):
        """Paint one horizontal layer from ASCII rows. rows[0] is the northern-most row (z), chars go west->east (x).
        legend maps char -> block spec (None = void). Characters not in legend (e.g. ' ') are skipped."""
        for dz, row in enumerate(rows):
            for dx, ch in enumerate(row):
                if ch in legend:
                    self.set(x + dx, y, z + dz, legend[ch])
        return self

    # ------------------------------------------------------------------ compose
    def paste(self, other, x=0, y=0, z=0, rot=0, mirror=None, include_void=False):
        """Paste another Build. rot = 90-degree clockwise turns (viewed from above), mirror = 'x' | 'z'.
        Orientation states (stairs, doors, logs, ...) are transformed too."""
        g = other.grid
        if mirror == "x":
            g = g[::-1, :, :]
        elif mirror == "z":
            g = g[:, :, ::-1]
        if rot % 4:
            g = np.rot90(g, k=rot % 4, axes=(0, 2))
        remap = np.array([self._idx(transform_block(b, rot, mirror)) for b in other.palette] + [-1], dtype=np.int32)
        new = remap[g]
        sx, sy, sz = self.size
        gx, gy, gz = new.shape
        x0, y0, z0 = int(x), int(y), int(z)
        dx1, dy1, dz1 = max(x0, 0), max(y0, 0), max(z0, 0)
        dx2, dy2, dz2 = min(x0 + gx, sx), min(y0 + gy, sy), min(z0 + gz, sz)
        if dx1 >= dx2 or dy1 >= dy2 or dz1 >= dz2:
            self.oob += 1
            return self
        src = new[dx1 - x0:dx2 - x0, dy1 - y0:dy2 - y0, dz1 - z0:dz2 - z0]
        if int((src != -1).sum()) != int((new != -1).sum()):   # flag only if real (non-void) blocks were cut off
            self.oob += 1
        dst = self.grid[dx1:dx2, dy1:dy2, dz1:dz2]
        if include_void:
            dst[...] = src
        else:
            m = src != -1
            dst[m] = src[m]
        return self

    def rotated(self, k=1):
        nb = Build((self.size[2], self.size[1], self.size[0]) if k % 2 else self.size, self.name)
        nb.paste(self, 0, 0, 0, rot=k, include_void=True)
        return nb

    def mirrored(self, axis="x"):
        nb = Build(self.size, self.name)
        nb.paste(self, 0, 0, 0, mirror=axis, include_void=True)
        return nb

    # ------------------------------------------------------------------ info
    def bbox(self):
        idx = np.argwhere(self.grid != -1)
        if len(idx) == 0:
            return None
        return tuple(idx.min(0)) + tuple(idx.max(0))

    def cropped(self):
        bb = self.bbox()
        if bb is None:
            raise ValueError("build is empty - nothing to export")
        x1, y1, z1, x2, y2, z2 = bb if self.crop else (0, 0, 0, self.size[0] - 1, self.size[1] - 1, self.size[2] - 1)
        nb = Build((x2 - x1 + 1, y2 - y1 + 1, z2 - z1 + 1), self.name)
        nb.palette = list(self.palette)
        nb._pmap = dict(self._pmap)
        nb.grid = self.grid[x1:x2 + 1, y1:y2 + 1, z1:z2 + 1].copy()
        nb.block_entities = {(a - x1, b - y1, c - z1): v for (a, b, c), v in self.block_entities.items()}
        nb.rng = self.rng
        return nb

    def tiles(self, tx=64, tz=64):
        """Split into tiles of at most tx x tz columns (full height) for builds too big for one structure.
        Returns [(name, Build, (dx, dy, dz))]; load tile i with  /structure load <ns>:<name> ~dx ~dy ~dz  from the same
        standing point (offsets are relative to this build's content corner)."""
        c = self.cropped()
        sx, sy, sz = c.size
        out = []
        for ix, x0 in enumerate(range(0, sx, tx)):
            for iz, z0 in enumerate(range(0, sz, tz)):
                x1, z1 = min(x0 + tx, sx), min(z0 + tz, sz)
                t = Build((x1 - x0, sy, z1 - z0), f"{self.name}_{ix}_{iz}")
                t.palette, t._pmap = list(c.palette), dict(c._pmap)
                t.grid = c.grid[x0:x1, :, z0:z1].copy()
                t.crop = False
                if (t.grid != -1).any():
                    out.append((t.name, t, (x0, 0, z0)))
        return out

    def materials(self, include_air=False):
        """[(block_name, count)] sorted by count desc (states merged)."""
        counts = {}
        flat = self.grid[self.grid >= 0]
        for i, n in zip(*np.unique(flat, return_counts=True)):
            b = self.palette[int(i)]
            if b.short == "air" and not include_air:
                continue
            counts[b.short] = counts.get(b.short, 0) + int(n)
        return sorted(counts.items(), key=lambda kv: -kv[1])

    def report(self):
        bb = self.bbox()
        sz = None if bb is None else tuple(int(bb[i + 3] - bb[i] + 1) for i in range(3))
        solid = sum(c for _, c in self.materials())
        msg = f"{self.name}: grid {self.size}, content {sz}, {solid} blocks, {len(self.palette)} palette entries"
        if self.oob:
            msg += f"  | WARNING: {self.oob} operation(s) reached outside the grid and were clipped - enlarge size?"
        return msg

    # ------------------------------------------------------------------ finalize / export
    def finalize(self, connect_states=False):
        """Compute states that depend on neighbours: wall connections (+ optional fence/pane/bars connection states).
        Called automatically by save(); idempotent."""
        names = [b.short for b in self.palette]
        fence_like = [i for i, n in enumerate(names) if connect_states and (n.endswith("fence") or n.endswith("glass_pane") or n == "iron_bars")]
        wall_ids = [i for i, b in enumerate(self.palette) if is_wall(b)]
        targets = wall_ids + fence_like
        if not targets:
            return self
        offs = {"north": (0, 0, -1), "east": (1, 0, 0), "south": (0, 0, 1), "west": (-1, 0, 0)}
        for x, y, z in np.argwhere(np.isin(self.grid, targets)):
            b = self.palette[int(self.grid[x, y, z])]
            conn = {}
            for d, (ox, oy, oz) in offs.items():
                nb = self.get(x + ox, y + oy, z + oz)
                if nb is None:
                    conn[d] = False
                elif is_wall(b):
                    conn[d] = is_wall(nb) or is_solid(nb) or nb.short.endswith("glass_pane") or nb.short == "iron_bars"
                elif b.short.endswith("fence"):
                    conn[d] = nb.short.endswith("fence") or nb.short.endswith("fence_gate") or is_solid(nb)
                else:
                    conn[d] = is_solid(nb) or nb.short.endswith("glass_pane") or nb.short == "iron_bars"
            if is_wall(b):
                above = self.get(x, y + 1, z)
                tall = above is not None and (is_wall(above) or is_solid(above))
                n = sum(conn.values())
                straight = n == 2 and ((conn["north"] and conn["south"]) or (conn["east"] and conn["west"]))
                states = {f"wall_connection_type_{d}": ("tall" if tall else "short") if v else "none" for d, v in conn.items()}
                states["wall_post_bit"] = (not straight) or (above is not None and above.short != "air")
            else:
                states = {f"minecraft:connection_{d}": v for d, v in conn.items()}
            self.grid[x, y, z] = self._idx(b.with_states(**states))
        return self

    def save(self, path, air="clear", **kw):
        from .export import write_mcstructure
        return write_mcstructure(self, path, air=air, **kw)
