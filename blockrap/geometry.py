"""Shape generators.

Every function returns inclusive integer boxes in blueprint space. A box is a region
that one `fill` command can paint. Shapes never overlap themselves, so the order of the
boxes inside one shape does not matter.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isqrt
from typing import Dict, Iterator, List, Optional, Tuple

Vec = Tuple[int, int, int]


@dataclass(frozen=True)
class Box:
    x1: int
    y1: int
    z1: int
    x2: int
    y2: int
    z2: int

    @staticmethod
    def of(a: Vec, b: Vec) -> "Box":
        return Box(min(a[0], b[0]), min(a[1], b[1]), min(a[2], b[2]),
                   max(a[0], b[0]), max(a[1], b[1]), max(a[2], b[2]))

    @property
    def size(self) -> Vec:
        return (self.x2 - self.x1 + 1, self.y2 - self.y1 + 1, self.z2 - self.z1 + 1)

    def volume(self) -> int:
        sx, sy, sz = self.size
        return sx * sy * sz

    def cells(self) -> Iterator[Vec]:
        for x in range(self.x1, self.x2 + 1):
            for y in range(self.y1, self.y2 + 1):
                for z in range(self.z1, self.z2 + 1):
                    yield (x, y, z)


def _mk(x1: int, y1: int, z1: int, x2: int, y2: int, z2: int) -> List[Box]:
    """A one-box list, or an empty list when a range is empty (thin shapes have no interior)."""
    if x1 > x2 or y1 > y2 or z1 > z2:
        return []
    return [Box(x1, y1, z1, x2, y2, z2)]


# ---------------------------------------------------------------------------------------
# boxes
# ---------------------------------------------------------------------------------------
BOX_MODES = ("solid", "hollow", "walls", "frame")


def box_parts(box: Box, mode: str) -> List[Box]:
    """Split a cuboid into the pieces that make up `mode`. The pieces never overlap."""
    x1, y1, z1, x2, y2, z2 = box.x1, box.y1, box.z1, box.x2, box.y2, box.z2
    sx, sy, sz = box.size
    if mode == "solid":
        return [box]
    if mode == "hollow":
        if min(sx, sy, sz) <= 2:
            return [box]
        out: List[Box] = []
        out += _mk(x1, y1, z1, x2, y1, z2)                      # floor
        out += _mk(x1, y2, z1, x2, y2, z2)                      # ceiling
        out += _mk(x1, y1 + 1, z1, x1, y2 - 1, z2)              # west face
        out += _mk(x2, y1 + 1, z1, x2, y2 - 1, z2)              # east face
        out += _mk(x1 + 1, y1 + 1, z1, x2 - 1, y2 - 1, z1)      # north face
        out += _mk(x1 + 1, y1 + 1, z2, x2 - 1, y2 - 1, z2)      # south face
        return out
    if mode == "walls":
        if min(sx, sz) <= 2:
            return [box]
        out = []
        out += _mk(x1, y1, z1, x1, y2, z2)
        out += _mk(x2, y1, z1, x2, y2, z2)
        out += _mk(x1 + 1, y1, z1, x2 - 1, y2, z1)
        out += _mk(x1 + 1, y1, z2, x2 - 1, y2, z2)
        return out
    if mode == "frame":
        xs = sorted({x1, x2})
        ys = sorted({y1, y2})
        zs = sorted({z1, z2})
        out = []
        for y in ys:                                            # edges along x
            for z in zs:
                out += _mk(x1, y, z, x2, y, z)
        for x in xs:                                            # edges along y (corners already done)
            for z in zs:
                out += _mk(x, y1 + 1, z, x, y2 - 1, z)
        for x in xs:                                            # edges along z (corners already done)
            for y in ys:
                out += _mk(x, y, z1 + 1, x, y, z2 - 1)
        return out
    raise ValueError("unknown box mode %r" % mode)


def box_interior(box: Box, mode: str) -> Optional[Box]:
    """The empty space inside a hollow box or a walls-only box (None when there is none)."""
    if mode == "hollow":
        parts = _mk(box.x1 + 1, box.y1 + 1, box.z1 + 1, box.x2 - 1, box.y2 - 1, box.z2 - 1)
    elif mode == "walls":
        parts = _mk(box.x1 + 1, box.y1, box.z1 + 1, box.x2 - 1, box.y2, box.z2 - 1)
    else:
        parts = []
    return parts[0] if parts else None


# ---------------------------------------------------------------------------------------
# merging boxes that touch
# ---------------------------------------------------------------------------------------
def _merge_axis(boxes: List[Box], axis: int) -> List[Box]:
    groups: Dict[Tuple[Tuple[int, int], Tuple[int, int]], List[Tuple[int, int]]] = {}
    for b in boxes:
        lo = (b.x1, b.y1, b.z1)
        hi = (b.x2, b.y2, b.z2)
        others = tuple((lo[i], hi[i]) for i in range(3) if i != axis)
        groups.setdefault(others, []).append((lo[axis], hi[axis]))  # type: ignore[arg-type]
    out: List[Box] = []
    for others, spans in groups.items():
        spans.sort()
        merged: List[Tuple[int, int]] = []
        cur_lo, cur_hi = spans[0]
        for a, b2 in spans[1:]:
            if a == cur_hi + 1:
                cur_hi = b2
            else:
                merged.append((cur_lo, cur_hi))
                cur_lo, cur_hi = a, b2
        merged.append((cur_lo, cur_hi))
        for a, b2 in merged:
            lo_l = [0, 0, 0]
            hi_l = [0, 0, 0]
            it = iter(others)
            for i in range(3):
                if i == axis:
                    lo_l[i], hi_l[i] = a, b2
                else:
                    lo_l[i], hi_l[i] = next(it)
            out.append(Box(lo_l[0], lo_l[1], lo_l[2], hi_l[0], hi_l[1], hi_l[2]))
    return out


def coalesce(boxes: List[Box]) -> List[Box]:
    """Merge touching boxes of ONE shape so it needs fewer commands. Never use across shapes."""
    cur = list(boxes)
    if not cur:
        return cur
    for axis in (2, 1, 0):
        cur = _merge_axis(cur, axis)
    cur.sort(key=lambda b: (b.y1, b.x1, b.z1, b.y2, b.x2, b.z2))
    return cur


# ---------------------------------------------------------------------------------------
# round shapes (integer maths only, so results are identical on every machine)
# ---------------------------------------------------------------------------------------
def cylinder_boxes(base: Vec, radius: int, height: int, hollow: bool) -> List[Box]:
    """A vertical cylinder. `base` is the centre of the bottom layer."""
    bx, by, bz = base
    big = (2 * radius + 1) ** 2
    small = (2 * radius - 1) ** 2
    out: List[Box] = []
    for dz in range(-radius, radius + 1):
        t = big - 4 * dz * dz
        if t < 0:
            continue
        w = isqrt(t // 4)
        if hollow and radius >= 1:
            ti = small - 4 * dz * dz
            if ti >= 0:
                wi = isqrt(ti // 4)
                out += _mk(bx - w, by, bz + dz, bx - wi - 1, by + height - 1, bz + dz)
                out += _mk(bx + wi + 1, by, bz + dz, bx + w, by + height - 1, bz + dz)
                continue
        out += _mk(bx - w, by, bz + dz, bx + w, by + height - 1, bz + dz)
    return coalesce(out)


def sphere_boxes(center: Vec, radius: int, hollow: bool, half: str = "full") -> List[Box]:
    """A sphere (or its upper/lower half). A block is inside when its centre is within radius + 0.5."""
    cx, cy, cz = center
    big = (2 * radius + 1) ** 2
    small = (2 * radius - 1) ** 2
    lo, hi = -radius, radius
    if half == "top":
        lo = 0
    elif half == "bottom":
        hi = 0
    out: List[Box] = []
    for dy in range(lo, hi + 1):
        for dz in range(-radius, radius + 1):
            rest = 4 * (dy * dy + dz * dz)
            t = big - rest
            if t < 0:
                continue
            w = isqrt(t // 4)
            if hollow and radius >= 1:
                ti = small - rest
                if ti >= 0:
                    wi = isqrt(ti // 4)
                    out += _mk(cx - w, cy + dy, cz + dz, cx - wi - 1, cy + dy, cz + dz)
                    out += _mk(cx + wi + 1, cy + dy, cz + dz, cx + w, cy + dy, cz + dz)
                    continue
            out += _mk(cx - w, cy + dy, cz + dz, cx + w, cy + dy, cz + dz)
    return coalesce(out)


def pyramid_boxes(a: Vec, b: Vec) -> List[Box]:
    """Flat layers that shrink by one block per side, starting at the lower y of a and b."""
    base = Box.of(a, b)
    out: List[Box] = []
    i = 0
    while base.x1 + i <= base.x2 - i and base.z1 + i <= base.z2 - i:
        y = base.y1 + i
        out.append(Box(base.x1 + i, y, base.z1 + i, base.x2 - i, y, base.z2 - i))
        i += 1
    return out


# ---------------------------------------------------------------------------------------
# splitting for the 32,768-block command limit
# ---------------------------------------------------------------------------------------
def split_box(box: Box, limit: int) -> List[Box]:
    """Cut a box into slabs that each hold at most `limit` blocks. Slabs cover the box exactly."""
    if limit < 1:
        raise ValueError("limit must be at least 1")
    if box.volume() <= limit:
        return [box]
    sizes = box.size
    axis = max(range(3), key=lambda i: (sizes[i], -i))
    other = box.volume() // sizes[axis]
    thick = max(1, limit // other)
    lo = [box.x1, box.y1, box.z1]
    hi = [box.x2, box.y2, box.z2]
    out: List[Box] = []
    start = lo[axis]
    while start <= hi[axis]:
        end = min(start + thick - 1, hi[axis])
        l2, h2 = lo[:], hi[:]
        l2[axis], h2[axis] = start, end
        out.extend(split_box(Box(l2[0], l2[1], l2[2], h2[0], h2[1], h2[2]), limit))
        start = end + 1
    return out
