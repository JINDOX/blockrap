"""Blueprint loading, strict validation and expansion into placement operations.

A blueprint is plain JSON. Nothing in it is ever executed. Every field is checked against a
fixed schema and turned into integer boxes and block names. Block names must match a strict
pattern, so a hostile blueprint cannot smuggle extra commands into the generated functions.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from .geometry import (BOX_MODES, Box, Vec, box_interior, box_parts, coalesce, cylinder_boxes,
                       pyramid_boxes, sphere_boxes)

SCHEMA = "blockrap/1"
MAX_FILE_BYTES = 2_000_000
MAX_STEPS = 5_000          # steps written in the file
MAX_OPS = 200_000          # placement operations after repeat/shape expansion
MAX_REPEAT_DEPTH = 4
MAX_COUNT = 4_096
MAX_COORD = 4_096          # coordinates written in the file
MAX_EXTENT = 20_000        # coordinates after repeat offsets
MAX_RADIUS = 128
MAX_HEIGHT = 512
MAX_BLOCK_LEN = 160
MAX_ERRORS = 50
MAX_DESCRIPTION = 300     # characters
MAX_ROLE_LEN = 40          # palette role names
MAX_NAME_LEN = 64          # blueprint names
AIR = "minecraft:air"
_BAD_TEXT = ("Cc", "Cf", "Zl", "Zp")   # control, format (bidi, zero-width) and line-separator characters

# A block id is "namespace:path". Dots may only sit between letters/digits (so ".." and ".x" fail),
# and slashes may only sit between non-empty parts (so "../x", "/x" and "a//b" fail).
_SEG = r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*"
BLOCK_RE = re.compile(r"(?:%s:)?%s(?:/%s)*(?: ?\[[A-Za-z0-9_:.=,\"' -]*\])?" % (_SEG, _SEG, _SEG))
KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,%d}$" % (MAX_ROLE_LEN - 1))
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,%d}$" % (MAX_NAME_LEN - 1))
EDITIONS = ("java", "bedrock")

PaletteValue = Union[str, Dict[str, str]]


@dataclass(frozen=True)
class Fill:
    box: Box
    block: str                   # palette key or literal block id
    replace: Optional[str] = None
    keep: bool = False


@dataclass(frozen=True)
class Place:
    at: Vec
    block: str


Op = Union[Fill, Place]


class BlueprintError(ValueError):
    """Raised with a list of human-readable problems."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = list(errors)
        shown = "; ".join(self.errors[:3]) + ("; ..." if len(self.errors) > 3 else "")
        super().__init__(shown)


@dataclass
class Blueprint:
    name: str
    description: str
    palette: Dict[str, PaletteValue]
    ops: List[Op]
    warnings: List[str] = field(default_factory=list)

    @property
    def slug(self) -> str:
        return slugify(self.name)


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return s[:48] or "build"


# ---------------------------------------------------------------------------------------
# validation helpers
# ---------------------------------------------------------------------------------------
class _Ctx:
    def __init__(self) -> None:
        self.errors: List[str] = []
        self.warnings: List[str] = []
        self.steps = 0
        self.stop = False

    def err(self, path: str, msg: str) -> None:
        if len(self.errors) >= MAX_ERRORS:
            self.stop = True
            return
        self.errors.append("%s: %s" % (path, msg))

    def warn(self, path: str, msg: str) -> None:
        if len(self.warnings) < 100:
            self.warnings.append("%s: %s" % (path, msg))


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _short(v: Any) -> str:
    r = repr(v)
    return r if len(r) <= 48 else r[:45] + "...'"


def _vec(v: Any, path: str, ctx: _Ctx) -> Optional[Vec]:
    if not (isinstance(v, list) and len(v) == 3 and all(_is_int(n) for n in v)):
        ctx.err(path, "must be a list of 3 whole numbers, like [x, y, z]")
        return None
    if any(abs(n) > MAX_COORD for n in v):
        ctx.err(path, "numbers must be between -%d and %d" % (MAX_COORD, MAX_COORD))
        return None
    return (v[0], v[1], v[2])


def _int(v: Any, path: str, ctx: _Ctx, lo: int, hi: int) -> Optional[int]:
    if not _is_int(v) or v < lo or v > hi:
        ctx.err(path, "must be a whole number from %d to %d" % (lo, hi))
        return None
    return v


def _bool(v: Any, path: str, ctx: _Ctx) -> Optional[bool]:
    if not isinstance(v, bool):
        ctx.err(path, "must be true or false")
        return None
    return v


def _check_block_text(v: Any, path: str, ctx: _Ctx) -> Optional[str]:
    if not isinstance(v, str):
        ctx.err(path, "must be text (a block id)")
        return None
    if len(v) > MAX_BLOCK_LEN or not BLOCK_RE.fullmatch(v):
        ctx.err(path, "%s is not a valid block id (use a-z, 0-9, _ : . / - and an optional [state list])" % _short(v))
        return None
    return v


def _block(v: Any, path: str, ctx: _Ctx, palette: Dict[str, PaletteValue]) -> Optional[str]:
    """A step's block: a palette key, or a literal block id."""
    if isinstance(v, str) and v in palette:
        return v
    if v == "air":
        return AIR
    text = _check_block_text(v, path, ctx)
    if text is not None and ":" not in text.split("[", 1)[0]:
        ctx.warn(path, "%s is not in the palette and has no namespace; it is used as a literal block id" % _short(text))
    return text


def _shift(v: Vec, off: Vec) -> Vec:
    return (v[0] + off[0], v[1] + off[1], v[2] + off[2])


def _in_range(points: Sequence[Vec], path: str, ctx: _Ctx) -> bool:
    for p in points:
        if any(abs(n) > MAX_EXTENT for n in p):
            ctx.err(path, "this ends up outside +/-%d blocks after repeat offsets" % MAX_EXTENT)
            return False
    return True


# ---------------------------------------------------------------------------------------
# steps
# ---------------------------------------------------------------------------------------
OPS: Dict[str, Tuple[frozenset, frozenset]] = {
    "fill": (frozenset({"from", "to", "block"}), frozenset({"replace", "keep"})),
    "box": (frozenset({"from", "to", "block"}), frozenset({"mode", "inside"})),
    "set": (frozenset({"at", "block"}), frozenset()),
    "clear": (frozenset({"from", "to"}), frozenset()),
    "cylinder": (frozenset({"base", "radius", "height", "block"}), frozenset({"hollow", "inside"})),
    "sphere": (frozenset({"center", "radius", "block"}), frozenset({"hollow", "half", "inside"})),
    "pyramid": (frozenset({"from", "to", "block"}), frozenset()),
    "repeat": (frozenset({"count", "offset", "steps"}), frozenset()),
}


def _too_many(ops: List[Op], path: str, ctx: _Ctx) -> bool:
    if len(ops) > MAX_OPS:
        ctx.err(path, "this blueprint expands to more than %d placements; make it smaller" % MAX_OPS)
        ctx.stop = True
        return True
    return False


def _h_fill(step: dict, path: str, ctx: _Ctx, pal: dict, off: Vec, depth: int, ops: List[Op]) -> None:
    a = _vec(step["from"], path + ".from", ctx)
    b = _vec(step["to"], path + ".to", ctx)
    blk = _block(step["block"], path + ".block", ctx, pal)
    rep = _block(step["replace"], path + ".replace", ctx, pal) if "replace" in step else None
    keep = _bool(step["keep"], path + ".keep", ctx) if "keep" in step else False
    if "replace" in step and keep:
        ctx.err(path, "use either 'replace' or 'keep', not both")
    if a is None or b is None or blk is None or ("replace" in step and rep is None) or keep is None:
        return
    a, b = _shift(a, off), _shift(b, off)
    if _in_range([a, b], path, ctx):
        ops.append(Fill(Box.of(a, b), blk, rep, keep))


def _h_box(step: dict, path: str, ctx: _Ctx, pal: dict, off: Vec, depth: int, ops: List[Op]) -> None:
    a = _vec(step["from"], path + ".from", ctx)
    b = _vec(step["to"], path + ".to", ctx)
    blk = _block(step["block"], path + ".block", ctx, pal)
    mode = step.get("mode", "solid")
    if mode not in BOX_MODES:
        ctx.err(path + ".mode", "must be one of: %s" % ", ".join(BOX_MODES))
        return
    inside: Optional[str] = None
    if "inside" in step and step["inside"] is not None:
        if mode not in ("hollow", "walls"):
            ctx.err(path + ".inside", "only works with mode 'hollow' or 'walls'")
            return
        inside = _block(step["inside"], path + ".inside", ctx, pal)
        if inside is None:
            return
    if a is None or b is None or blk is None:
        return
    box = Box.of(_shift(a, off), _shift(b, off))
    if not _in_range([(box.x1, box.y1, box.z1), (box.x2, box.y2, box.z2)], path, ctx):
        return
    if inside is not None:
        inner = box_interior(box, mode)
        if inner is not None:
            ops.append(Fill(inner, inside))
    for part in box_parts(box, mode):
        ops.append(Fill(part, blk))


def _h_set(step: dict, path: str, ctx: _Ctx, pal: dict, off: Vec, depth: int, ops: List[Op]) -> None:
    at = _vec(step["at"], path + ".at", ctx)
    blk = _block(step["block"], path + ".block", ctx, pal)
    if at is None or blk is None:
        return
    at = _shift(at, off)
    if _in_range([at], path, ctx):
        ops.append(Place(at, blk))


def _h_clear(step: dict, path: str, ctx: _Ctx, pal: dict, off: Vec, depth: int, ops: List[Op]) -> None:
    a = _vec(step["from"], path + ".from", ctx)
    b = _vec(step["to"], path + ".to", ctx)
    if a is None or b is None:
        return
    a, b = _shift(a, off), _shift(b, off)
    if _in_range([a, b], path, ctx):
        ops.append(Fill(Box.of(a, b), AIR))


def _h_cylinder(step: dict, path: str, ctx: _Ctx, pal: dict, off: Vec, depth: int, ops: List[Op]) -> None:
    base = _vec(step["base"], path + ".base", ctx)
    r = _int(step["radius"], path + ".radius", ctx, 0, MAX_RADIUS)
    h = _int(step["height"], path + ".height", ctx, 1, MAX_HEIGHT)
    blk = _block(step["block"], path + ".block", ctx, pal)
    hollow = _bool(step["hollow"], path + ".hollow", ctx) if "hollow" in step else False
    inside: Optional[str] = None
    if "inside" in step and step["inside"] is not None:
        if hollow is not True:
            ctx.err(path + ".inside", "only works together with \"hollow\": true")
            return
        inside = _block(step["inside"], path + ".inside", ctx, pal)
    if None in (base, r, h, blk, hollow) or ("inside" in step and step["inside"] is not None and inside is None):
        return
    assert base is not None and r is not None and h is not None and blk is not None
    base = _shift(base, off)
    if not _in_range([(base[0] - r, base[1], base[2] - r), (base[0] + r, base[1] + h, base[2] + r)], path, ctx):
        return
    if inside is not None:
        if r < 1:
            ctx.err(path + ".inside", "needs radius 1 or more")
            return
        for b in cylinder_boxes(base, r - 1, h, False):
            ops.append(Fill(b, inside))
    for b in cylinder_boxes(base, r, h, bool(hollow)):
        ops.append(Fill(b, blk))
    _too_many(ops, path, ctx)


def _h_sphere(step: dict, path: str, ctx: _Ctx, pal: dict, off: Vec, depth: int, ops: List[Op]) -> None:
    c = _vec(step["center"], path + ".center", ctx)
    r = _int(step["radius"], path + ".radius", ctx, 0, MAX_RADIUS)
    blk = _block(step["block"], path + ".block", ctx, pal)
    hollow = _bool(step["hollow"], path + ".hollow", ctx) if "hollow" in step else False
    half = step.get("half", "full")
    if half not in ("full", "top", "bottom"):
        ctx.err(path + ".half", "must be 'full', 'top' or 'bottom'")
        return
    inside: Optional[str] = None
    if "inside" in step and step["inside"] is not None:
        if hollow is not True:
            ctx.err(path + ".inside", "only works together with \"hollow\": true")
            return
        inside = _block(step["inside"], path + ".inside", ctx, pal)
    if None in (c, r, blk, hollow) or ("inside" in step and step["inside"] is not None and inside is None):
        return
    assert c is not None and r is not None and blk is not None
    c = _shift(c, off)
    if not _in_range([(c[0] - r, c[1] - r, c[2] - r), (c[0] + r, c[1] + r, c[2] + r)], path, ctx):
        return
    if inside is not None:
        if r < 1:
            ctx.err(path + ".inside", "needs radius 1 or more")
            return
        for b in sphere_boxes(c, r - 1, False, half):
            ops.append(Fill(b, inside))
    for b in sphere_boxes(c, r, bool(hollow), half):
        ops.append(Fill(b, blk))
    _too_many(ops, path, ctx)


def _h_pyramid(step: dict, path: str, ctx: _Ctx, pal: dict, off: Vec, depth: int, ops: List[Op]) -> None:
    a = _vec(step["from"], path + ".from", ctx)
    b = _vec(step["to"], path + ".to", ctx)
    blk = _block(step["block"], path + ".block", ctx, pal)
    if a is None or b is None or blk is None:
        return
    a, b = _shift(a, off), _shift(b, off)
    if not _in_range([a, b], path, ctx):
        return
    for box in pyramid_boxes(a, b):
        ops.append(Fill(box, blk))
    _too_many(ops, path, ctx)


def _h_repeat(step: dict, path: str, ctx: _Ctx, pal: dict, off: Vec, depth: int, ops: List[Op]) -> None:
    count = _int(step["count"], path + ".count", ctx, 1, MAX_COUNT)
    offset = _vec(step["offset"], path + ".offset", ctx)
    inner = step["steps"]
    if not isinstance(inner, list) or not inner:
        ctx.err(path + ".steps", "must be a non-empty list of steps")
        return
    if depth >= MAX_REPEAT_DEPTH:
        ctx.err(path, "repeat is nested too deeply (limit %d)" % MAX_REPEAT_DEPTH)
        return
    if count is None or offset is None:
        return
    for k in range(count):
        before = len(ctx.errors)
        sub = (off[0] + k * offset[0], off[1] + k * offset[1], off[2] + k * offset[2])
        for i, s in enumerate(inner):
            if ctx.stop:
                return
            _step(s, "%s.steps[%d]" % (path, i), ctx, pal, sub, depth + 1, ops, count_it=(k == 0))
        if len(ctx.errors) > before or _too_many(ops, path, ctx):
            return          # the same mistake would repeat on every turn


_HANDLERS = {
    "fill": _h_fill, "box": _h_box, "set": _h_set, "clear": _h_clear, "cylinder": _h_cylinder,
    "sphere": _h_sphere, "pyramid": _h_pyramid, "repeat": _h_repeat,
}


def _step(step: Any, path: str, ctx: _Ctx, pal: dict, off: Vec, depth: int, ops: List[Op], count_it: bool = True) -> None:
    if not isinstance(step, dict):
        ctx.err(path, 'each step must be an object like {"op": "fill", ...}')
        return
    if count_it:
        ctx.steps += 1
        if ctx.steps > MAX_STEPS:
            ctx.err(path, "too many steps (limit %d)" % MAX_STEPS)
            ctx.stop = True
            return
    op = step.get("op")
    if not isinstance(op, str) or op not in OPS:
        ctx.err(path + ".op", "unknown op %s; use one of: %s" % (_short(op), ", ".join(sorted(OPS))))
        return
    required, optional = OPS[op]
    for k in step:
        if k == "op" or (isinstance(k, str) and k.startswith("_")):
            continue
        if k not in required and k not in optional:
            ctx.err("%s.%s" % (path, k), "unknown key for op '%s'" % op)
    missing = [k for k in sorted(required) if k not in step]
    if missing:
        ctx.err(path, "op '%s' needs: %s" % (op, ", ".join(missing)))
        return
    _HANDLERS[op](step, path, ctx, pal, off, depth, ops)


# ---------------------------------------------------------------------------------------
# top level
# ---------------------------------------------------------------------------------------
def _parse_palette(raw: Any, ctx: _Ctx) -> Dict[str, PaletteValue]:
    pal: Dict[str, PaletteValue] = {}
    if raw is None:
        return pal
    if not isinstance(raw, dict):
        ctx.err("$.palette", "must be an object like {\"wall\": \"minecraft:stone_bricks\"}")
        return pal
    for key, val in raw.items():
        if key.startswith("_"):
            continue
        p = "$.palette.%s" % key
        if not KEY_RE.fullmatch(key):
            ctx.err(p, "palette names start with a letter and use only letters, digits, _ and -")
            continue
        if isinstance(val, str):
            text = _check_block_text(val, p, ctx)
            if text is not None:
                pal[key] = text
        elif isinstance(val, dict):
            entry: Dict[str, str] = {}
            for ed, bv in val.items():
                if isinstance(ed, str) and ed.startswith("_"):
                    continue
                if ed not in EDITIONS:
                    ctx.err("%s.%s" % (p, ed), "editions are 'java' and 'bedrock'")
                    continue
                text = _check_block_text(bv, "%s.%s" % (p, ed), ctx)
                if text is not None:
                    entry[ed] = text
            if not entry:
                ctx.err(p, "give at least one of 'java' or 'bedrock'")
            else:
                pal[key] = entry
        else:
            ctx.err(p, "must be a block id, or an object with 'java' and/or 'bedrock'")
    return pal


def build(data: Any) -> Blueprint:
    ctx = _Ctx()
    if not isinstance(data, dict):
        raise BlueprintError(["$: a blueprint must be a JSON object"])
    allowed = {"schema", "name", "description", "palette", "steps"}
    for k in data:
        if k not in allowed and not (isinstance(k, str) and k.startswith("_")):
            ctx.err("$", "unknown key %s" % _short(k))
    if data.get("schema") != SCHEMA:
        ctx.err("$.schema", 'must be "%s"' % SCHEMA)
    name = data.get("name", "blueprint")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        ctx.err("$.name", "1-%d characters: letters, digits, space, _ . -" % MAX_NAME_LEN)
        name = "blueprint"
    desc = data.get("description", "")
    if not isinstance(desc, str) or len(desc) > MAX_DESCRIPTION or any(unicodedata.category(c) in _BAD_TEXT for c in desc):
        ctx.err("$.description", "must be plain text up to %d characters, on one line" % MAX_DESCRIPTION)
        desc = ""
    palette = _parse_palette(data.get("palette"), ctx)
    steps = data.get("steps")
    ops: List[Op] = []
    if not isinstance(steps, list) or not steps:
        ctx.err("$.steps", "must be a non-empty list of steps")
    else:
        for i, s in enumerate(steps):
            if ctx.stop:
                break
            _step(s, "$.steps[%d]" % i, ctx, palette, (0, 0, 0), 0, ops)
    if ctx.errors:
        raise BlueprintError(ctx.errors)
    return Blueprint(name, desc, palette, ops, sorted(set(ctx.warnings)))


def parse(text: str) -> Blueprint:
    if len(text) > MAX_FILE_BYTES:
        raise BlueprintError(["the file is larger than %d bytes" % MAX_FILE_BYTES])

    def no_dupes(pairs: List[Tuple[str, Any]]) -> dict:
        seen: dict = {}
        for k, v in pairs:
            if k in seen:
                raise ValueError("duplicate key %s" % _short(k))
            seen[k] = v
        return seen

    try:
        data = json.loads(text, object_pairs_hook=no_dupes)
    except RecursionError:
        raise BlueprintError(["the JSON is nested too deeply"])
    except ValueError as exc:
        raise BlueprintError(["not valid JSON: %s" % exc])
    return build(data)


def load(path: Union[str, "os.PathLike[str]"]) -> Blueprint:
    try:
        size = os.path.getsize(path)
        if size > MAX_FILE_BYTES:
            raise BlueprintError(["the file is larger than %d bytes" % MAX_FILE_BYTES])
        with open(path, "r", encoding="utf-8") as fh:
            return parse(fh.read())
    except UnicodeDecodeError:
        raise BlueprintError(["the file is not UTF-8 text"])


def resolve(palette: Dict[str, PaletteValue], ref: str, target: str) -> str:
    """Turn a palette key or literal id into the text for one edition."""
    value = palette.get(ref, ref)
    if isinstance(value, dict):
        if target not in value:
            raise BlueprintError(["palette entry %s has no '%s' value" % (_short(ref), target)])
        return value[target]
    return value
