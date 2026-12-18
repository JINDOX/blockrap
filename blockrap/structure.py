"""Write a validated Blueprint as a Java structure file: a vanilla `.nbt` or a Sponge `.schem`.

A structure file holds blocks, not commands. Structure blocks, the `/place template` command and
editors such as WorldEdit load it. The blueprint steps run in order on an empty area (every cell
starts as air), exactly as the commands of a pack would run on flat, empty ground.

Both formats are gzip-compressed, big-endian (Java) NBT. The output is reproducible: the same
blueprint always gives the same bytes. Only Java block ids and Java state syntax are accepted.
"""
from __future__ import annotations

import gzip
import io
import re
import struct
from array import array
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

from .blueprint import AIR, Blueprint, BlueprintError, Place, resolve

FORMATS = ("nbt", "schem")
DATA_VERSION = 3953            # Minecraft Java 1.21: newer games upgrade the file, older ones may refuse it
MAX_CELLS = 4_000_000          # the box around the build; bigger builds belong in a pack, not in one file
MAX_PLACEMENTS = 16_000_000    # blocks painted by all the steps together (overlaps count twice)
STRUCTURE_BLOCK_LIMIT = 48     # a structure block saves and loads at most 48 blocks along each side
SCHEM_VERSION = 2              # Sponge schematic version 2: read by WorldEdit 7 and most editors
UNSET = -1                     # a cell that no step touched

_STATE_RE = re.compile(r"^([a-z0-9_.-]+=[a-z0-9_.-]+)(,[a-z0-9_.-]+=[a-z0-9_.-]+)*$")


# ---------------------------------------------------------------------------------------
# block states
# ---------------------------------------------------------------------------------------
def parse_block(text: str) -> Tuple[str, Dict[str, str]]:
    """'oak_stairs[facing=east]' -> ('minecraft:oak_stairs', {'facing': 'east'}). Java syntax only."""
    head, bracket, rest = text.partition("[")
    name = head.strip()
    if ":" not in name:
        name = "minecraft:" + name
    if not bracket:
        return name, {}
    inner = rest.rstrip()
    if not inner.endswith("]"):
        raise BlueprintError(["%s: the block state has no closing ']'" % text])
    inner = inner[:-1].replace(" ", "")
    if not inner:
        return name, {}
    if '"' in inner or "'" in inner:
        raise BlueprintError(["%s: this is Bedrock state syntax. Structure files are for Java: "
                              "give the palette entry a 'java' value such as oak_stairs[facing=east]" % text])
    if not _STATE_RE.fullmatch(inner):
        raise BlueprintError(["%s: Java block states look like [name=value,name=value]" % text])
    props: Dict[str, str] = {}
    for pair in inner.split(","):
        key, value = pair.split("=")
        if key in props:
            raise BlueprintError(["%s: the state '%s' is given twice" % (text, key)])
        props[key] = value
    return name, props


def state_text(name: str, props: Dict[str, str]) -> str:
    """The canonical form used as a palette key: the name and the states in alphabetical order."""
    if not props:
        return name
    return "%s[%s]" % (name, ",".join("%s=%s" % (k, props[k]) for k in sorted(props)))


def _matches(cell: Tuple[str, Dict[str, str]], wanted: Tuple[str, Dict[str, str]]) -> bool:
    """Like `fill ... replace`: the names must be equal, and every state the filter names must agree."""
    if cell[0] != wanted[0]:
        return False
    return all(cell[1].get(k) == v for k, v in wanted[1].items())


# ---------------------------------------------------------------------------------------
# the voxel grid
# ---------------------------------------------------------------------------------------
@dataclass
class Voxels:
    """The finished build. `cells` holds one palette index per cell (UNSET for a cell no step touched).
    The index order is (y * size_z + z) * size_x + x, and (0, 0, 0) is the blueprint point `origin`."""
    size: Tuple[int, int, int]
    origin: Tuple[int, int, int]
    palette: List[Tuple[str, Dict[str, str]]]
    cells: array

    def index(self, x: int, y: int, z: int) -> int:
        sx, _, sz = self.size
        return (y * sz + z) * sx + x

    def block_count(self) -> int:
        """Cells that hold a block other than air."""
        air = {i for i, (name, _) in enumerate(self.palette) if name == AIR}
        return sum(1 for v in self.cells if v != UNSET and v not in air)


def _bounds(bp: Blueprint) -> Tuple[Tuple[int, int, int], Tuple[int, int, int], int]:
    lo = [10 ** 9] * 3
    hi = [-10 ** 9] * 3
    placements = 0
    for op in bp.ops:
        if isinstance(op, Place):
            a = b = op.at
            placements += 1
        else:
            a, b = (op.box.x1, op.box.y1, op.box.z1), (op.box.x2, op.box.y2, op.box.z2)
            placements += op.box.volume()
        for i in range(3):
            lo[i] = min(lo[i], a[i])
            hi[i] = max(hi[i], b[i])
    return (lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2]), placements


def voxelize(bp: Blueprint) -> Voxels:
    """Run the steps in order on an empty area and return the blocks that are left."""
    if not bp.ops:
        raise BlueprintError(["the blueprint places no blocks, so there is nothing to save"])
    lo, hi, placements = _bounds(bp)
    size = (hi[0] - lo[0] + 1, hi[1] - lo[1] + 1, hi[2] - lo[2] + 1)
    volume = size[0] * size[1] * size[2]
    if volume > MAX_CELLS:
        raise BlueprintError(["the build is %d x %d x %d = %d cells; a structure file here holds at most %d. "
                              "Split it into parts, or use 'blockrap compile' for a pack" % (size + (volume, MAX_CELLS))])
    if placements > MAX_PLACEMENTS:
        raise BlueprintError(["the steps paint %d blocks; a structure file here allows at most %d"
                              % (placements, MAX_PLACEMENTS)])

    palette: List[Tuple[str, Dict[str, str]]] = []
    ids: Dict[str, int] = {}

    def pal_id(text: str) -> int:
        name, props = parse_block(text)
        key = state_text(name, props)
        if key not in ids:
            ids[key] = len(palette)
            palette.append((name, props))
        return ids[key]

    air = pal_id(AIR)
    sx, _, sz = size
    cells = array("i", [UNSET]) * volume
    for op in bp.ops:
        block = pal_id(resolve(bp.palette, op.block, "java"))
        if isinstance(op, Place):
            x, y, z = (op.at[i] - lo[i] for i in range(3))
            cells[(y * sz + z) * sx + x] = block
            continue
        b = op.box
        x1, y1, z1 = b.x1 - lo[0], b.y1 - lo[1], b.z1 - lo[2]
        x2, y2, z2 = b.x2 - lo[0], b.y2 - lo[1], b.z2 - lo[2]
        if op.replace is None and not op.keep:
            row = array("i", [block]) * (x2 - x1 + 1)
            for y in range(y1, y2 + 1):
                for z in range(z1, z2 + 1):
                    start = (y * sz + z) * sx
                    cells[start + x1:start + x2 + 1] = row
            continue
        wanted = parse_block(resolve(bp.palette, op.replace, "java")) if op.replace is not None else None
        hits = [False] * len(palette)          # palette index -> does this cell match the filter?
        for i, entry in enumerate(palette):
            hits[i] = _matches(entry, wanted) if wanted is not None else entry[0] == AIR
        for y in range(y1, y2 + 1):
            for z in range(z1, z2 + 1):
                start = (y * sz + z) * sx
                for i in range(start + x1, start + x2 + 1):
                    current = cells[i]
                    if hits[air if current == UNSET else current]:   # an untouched cell is air
                        cells[i] = block
    return Voxels(size=size, origin=lo, palette=palette, cells=cells)


# ---------------------------------------------------------------------------------------
# a small big-endian NBT writer
# ---------------------------------------------------------------------------------------
END, BYTE, SHORT, INT, LONG, FLOAT, DOUBLE, BYTE_ARRAY, STRING, LIST, COMPOUND, INT_ARRAY = range(12)


def _text(value: str) -> bytes:
    raw = value.encode("utf-8")
    if len(raw) > 0xFFFF:
        raise BlueprintError(["a name in the structure file is too long"])
    return struct.pack(">H", len(raw)) + raw


def _payload(tag: int, value: object) -> bytes:
    """A compound is a list of (name, tag, value); a list is (item tag, [items])."""
    if tag == SHORT:
        return struct.pack(">h", value)
    if tag == INT:
        return struct.pack(">i", value)
    if tag == BYTE_ARRAY:
        data = bytes(value)  # type: ignore[arg-type]
        return struct.pack(">i", len(data)) + data
    if tag == STRING:
        return _text(value)  # type: ignore[arg-type]
    if tag == LIST:
        item_tag, items = value  # type: ignore[misc]
        if not items:
            item_tag = END                    # an empty list has no item type, as the game writes it
        return bytes([item_tag]) + struct.pack(">i", len(items)) + b"".join(_payload(item_tag, i) for i in items)
    if tag == COMPOUND:
        out = io.BytesIO()
        for name, child_tag, child in value:  # type: ignore[union-attr]
            out.write(bytes([child_tag]))
            out.write(_text(name))
            out.write(_payload(child_tag, child))
        out.write(b"\x00")
        return out.getvalue()
    if tag == INT_ARRAY:
        nums = list(value)  # type: ignore[call-overload]
        return struct.pack(">i", len(nums)) + struct.pack(">%di" % len(nums), *nums)
    raise ValueError("unsupported NBT tag %d" % tag)


def _document(root_name: str, compound: Sequence[Tuple[str, int, object]]) -> bytes:
    raw = bytes([COMPOUND]) + _text(root_name) + _payload(COMPOUND, compound)
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", mtime=0) as gz:   # mtime 0: the same build gives the same bytes
        gz.write(raw)
    return out.getvalue()


def _state_compound(name: str, props: Dict[str, str]) -> List[Tuple[str, int, object]]:
    entry: List[Tuple[str, int, object]] = [("Name", STRING, name)]
    if props:
        entry.append(("Properties", COMPOUND, [(k, STRING, props[k]) for k in sorted(props)]))
    return entry


def varint(n: int) -> bytes:
    """Unsigned LEB128, as Sponge schematics store block ids: 7 bits per byte, low bits first."""
    if n < 0:
        raise ValueError("a varint cannot be negative")
    out = bytearray()
    while True:
        low = n & 0x7F
        n >>= 7
        if n:
            out.append(low | 0x80)
        else:
            out.append(low)
            return bytes(out)


def _check_version(data_version: int) -> None:
    if not (1 <= data_version <= 0x7FFFFFFF):
        raise BlueprintError(["the data version must be a whole number from 1 to %d" % 0x7FFFFFFF])


# ---------------------------------------------------------------------------------------
# the two file formats
# ---------------------------------------------------------------------------------------
def structure_nbt(vox: Voxels, data_version: int = DATA_VERSION) -> bytes:
    """A vanilla structure file. Cells that no step touched are left out, so loading it keeps the
    blocks that are already there. Cells that a step set to air are written, so they are cleared."""
    _check_version(data_version)
    used = sorted({v for v in vox.cells if v != UNSET})
    remap = {old: new for new, old in enumerate(used)}
    palette = [_state_compound(*vox.palette[i]) for i in used]
    sx, sy, sz = vox.size
    blocks = []
    for y in range(sy):
        for z in range(sz):
            start = (y * sz + z) * sx
            for x in range(sx):
                v = vox.cells[start + x]
                if v != UNSET:
                    blocks.append([("pos", LIST, (INT, [x, y, z])), ("state", INT, remap[v])])
    return _document("", [
        ("DataVersion", INT, data_version),
        ("size", LIST, (INT, [sx, sy, sz])),
        ("palette", LIST, (COMPOUND, palette)),
        ("blocks", LIST, (COMPOUND, blocks)),
        ("entities", LIST, (COMPOUND, [])),
    ])


def sponge_schem(vox: Voxels, data_version: int = DATA_VERSION) -> bytes:
    """A Sponge schematic, version 2. Every cell needs a block, so an untouched cell is air.
    WorldEdit pastes with the blueprint point (0, 0, 0) where you stand, like the pack does."""
    _check_version(data_version)
    sx, sy, sz = vox.size
    if max(vox.size) > 0xFFFF:
        raise BlueprintError(["a .schem file is at most 65,535 blocks along each side"])
    air = next(i for i, (name, _) in enumerate(vox.palette) if name == AIR)
    used = sorted({air if v == UNSET else v for v in vox.cells})
    remap = {old: new for new, old in enumerate(used)}
    codes = [varint(n) for n in range(len(used))]
    data = bytearray()
    for v in vox.cells:
        data += codes[remap[air if v == UNSET else v]]
    palette = [(state_text(*vox.palette[old]), INT, new) for old, new in sorted(remap.items(), key=lambda kv: kv[1])]
    ox, oy, oz = vox.origin
    unsigned = [n - 0x10000 if n > 0x7FFF else n for n in (sx, sy, sz)]   # NBT shorts are signed; readers mask them
    return _document("Schematic", [
        ("Version", INT, SCHEM_VERSION),
        ("DataVersion", INT, data_version),
        ("Width", SHORT, unsigned[0]),
        ("Height", SHORT, unsigned[1]),
        ("Length", SHORT, unsigned[2]),
        ("Offset", INT_ARRAY, [0, 0, 0]),
        ("Metadata", COMPOUND, [("WEOffsetX", INT, ox), ("WEOffsetY", INT, oy), ("WEOffsetZ", INT, oz)]),
        ("PaletteMax", INT, len(used)),
        ("Palette", COMPOUND, palette),
        ("BlockData", BYTE_ARRAY, bytes(data)),
        ("BlockEntities", LIST, (COMPOUND, [])),
    ])


def render(bp: Blueprint, fmt: str, data_version: int = DATA_VERSION) -> Tuple[bytes, Voxels, List[str]]:
    """Return (file bytes, the voxel grid, warnings) for one format."""
    if fmt not in FORMATS:
        raise BlueprintError(["format must be one of: %s" % ", ".join(FORMATS)])
    vox = voxelize(bp)
    warns: List[str] = []
    if fmt == "nbt":
        data = structure_nbt(vox, data_version)
        if max(vox.size) > STRUCTURE_BLOCK_LIMIT:
            warns.append("the build is %d x %d x %d: a structure block loads at most %d along each side, "
                         "so load it with /place template instead" % (vox.size + (STRUCTURE_BLOCK_LIMIT,)))
    else:
        data = sponge_schem(vox, data_version)
    if vox.block_count() == 0:
        warns.append("the file holds only air")
    return data, vox, warns


def place_command(vox: Voxels, structure_id: str) -> str:
    """The /place command that puts the build where a pack would put it: relative to where you stand."""
    def rel(n: int) -> str:
        return "~" if n == 0 else "~%d" % n
    return "/place template %s %s %s %s" % (structure_id, rel(vox.origin[0]), rel(vox.origin[1]), rel(vox.origin[2]))
