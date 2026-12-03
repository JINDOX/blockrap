"""Bedrock block model + helpers that emit *Bedrock-correct* ids and block states.

Targets Bedrock 26.x (block-state version 18168865). Coordinates: +X east, +Z south, +Y up.
Verified against Mojang/Microsoft docs and the Bedrock Wiki (Nov 2026):
  stairs : weirdo_direction 0=east 1=west 2=south 3=north = side where the FULL-BLOCK back is (= direction of ascent), upside_down_bit
  slabs  : minecraft:vertical_half = bottom | top        logs : pillar_axis = x | y | z
  leaves : persistent_bit / update_bit                   walls: wall_connection_type_<dir> = none|short|tall, wall_post_bit
Less certain (marked UNVERIFIED in docstrings): door / trapdoor / ladder / chest facing semantics.
"""
import re
from .nbt import Byte, Int, String, Compound

CARD = ["north", "east", "south", "west"]  # clockwise as seen from above
DYES = ["white", "orange", "magenta", "light_blue", "yellow", "lime", "pink", "gray", "light_gray", "cyan", "purple",
        "blue", "brown", "green", "red", "black"]
WOODS = ["oak", "spruce", "birch", "jungle", "acacia", "dark_oak", "mangrove", "cherry", "bamboo", "crimson", "warped",
         "pale_oak"]

# Java-style names that do NOT exist in Bedrock -> Bedrock ids (only unambiguous ones are auto-translated).
JAVA_TO_BEDROCK = {
    "oak_door": "wooden_door", "oak_trapdoor": "trapdoor", "oak_fence": "fence", "oak_fence_gate": "fence_gate",
    "oak_button": "wooden_button", "oak_pressure_plate": "wooden_pressure_plate", "bricks": "brick_block",
    "end_stone_bricks": "end_bricks", "dirt_path": "grass_path", "cobweb": "web", "lily_pad": "waterlily",
    "jack_o_lantern": "lit_pumpkin", "snow_block": "snow", "nether_bricks": "nether_brick",
    "red_nether_bricks": "red_nether_brick", "grass": "grass_block",
}
# Legacy/ambiguous names to warn about (not auto-translated because the meaning differs between editions).
AMBIGUOUS = {
    "stone_stairs": "In Bedrock this is COBBLESTONE stairs; Java's stone stairs = normal_stone_stairs",
    "stone_slab": "Bedrock stone slab id is normal_stone_slab (verify with the official block list)",
    "snow_layer": "snow_layer is the thin layer; 'snow' is the full snow block",
    "stonebrick": "legacy id; use stone_bricks", "planks": "legacy id; use oak_planks etc.", "log": "legacy id; use oak_log etc.",
    "wool": "legacy id; use white_wool etc.", "concrete": "legacy id; use white_concrete etc.",
    "stained_glass": "legacy id; use white_stained_glass etc.", "hardened_clay": "legacy id; use terracotta",
    "stained_hardened_clay": "legacy id; use white_terracotta etc.", "tallgrass": "legacy id; use short_grass",
}

TRANSLATED = {}  # filled at runtime: java name -> bedrock name, reported by exporters


class Block:
    """Immutable block permutation: id + states (bool->Byte, int->Int, str->String in NBT)."""
    __slots__ = ("name", "states", "_key")

    def __init__(self, name, states=None):
        name = str(name).strip()
        ns, _, short = name.rpartition(":")
        if not ns:
            ns = "minecraft"
        if ns == "minecraft" and short in JAVA_TO_BEDROCK:
            TRANSLATED[short] = JAVA_TO_BEDROCK[short]
            short = JAVA_TO_BEDROCK[short]
        self.name = f"{ns}:{short}"
        self.states = dict(states or {})
        self._key = (self.name, tuple(sorted(self.states.items())))

    def __hash__(self):
        return hash(self._key)

    def __eq__(self, o):
        return isinstance(o, Block) and self._key == o._key

    def __repr__(self):
        s = ",".join(f"{k}={v}" for k, v in sorted(self.states.items()))
        return f"{self.name}[{s}]" if s else self.name

    @property
    def short(self):
        return self.name.split(":", 1)[1]

    def with_states(self, **kw):
        st = dict(self.states)
        st.update(kw)
        return Block(self.name, st)

    def to_nbt(self, version):
        st = Compound()
        for k, v in sorted(self.states.items()):
            if isinstance(v, bool):
                st[k] = Byte(1 if v else 0)
            elif isinstance(v, int):
                st[k] = Int(v)
            else:
                st[k] = String(str(v))
        c = Compound()
        c["name"] = String(self.name)
        c["states"] = st
        c["version"] = Int(version)
        return c


AIR = Block("air")

_PAIR = re.compile(r'\s*"?([A-Za-z0-9_:]+)"?\s*=\s*("[^"]*"|[^,\]]+)')


def _coerce(v):
    v = v.strip()
    quoted = len(v) >= 2 and v[0] == '"' and v[-1] == '"'
    if quoted:
        v = v[1:-1]
    lv = v.lower()
    if lv == "true":
        return True
    if lv == "false":
        return False
    try:
        return int(v)
    except ValueError:
        return v


def block(spec, **states):
    """Make a Block from: Block | 'oak_planks' | 'oak_stairs[weirdo_direction=2,upside_down_bit=true]' |
    ('name', {states}). Extra keyword args are added as states."""
    if isinstance(spec, Block):
        b = spec
    elif isinstance(spec, (tuple, list)) and len(spec) == 2 and isinstance(spec[1], dict):
        b = Block(spec[0], spec[1])
    elif isinstance(spec, str):
        m = re.match(r"^\s*([^\[\s]+)\s*(?:\[(.*)\])?\s*$", spec)
        if not m:
            raise ValueError(f"cannot parse block spec {spec!r}")
        st = {k: _coerce(v) for k, v in _PAIR.findall(m.group(2) or "")}
        b = Block(m.group(1), st)
    else:
        raise TypeError(f"bad block spec {spec!r}")
    return b.with_states(**states) if states else b


# ---------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------
_W = {"east": 0, "west": 1, "south": 2, "north": 3}
_W_INV = {v: k for k, v in _W.items()}
_SPECIAL = {
    ("stairs", "stone"): "normal_stone_stairs",
    ("stairs", "cobblestone"): "stone_stairs",
    ("stairs", "end_stone_brick"): "end_brick_stairs",
    ("slab", "stone"): "normal_stone_slab",
}


def _kind_id(kind, mat):
    mat = mat.replace("minecraft:", "")
    return _SPECIAL.get((kind, mat), f"{mat}_{kind}")


def stairs(mat, ascend="north", upside_down=False):
    """Stairs whose full-block back is on the `ascend` side (you climb TOWARD `ascend`).
    mat: friendly name ('oak','stone','cobblestone','stone_brick','brick','sandstone','quartz','deepslate_brick',...)
    Roof rule: lower edge of a slope is the outside; stairs ascend toward the ridge."""
    return Block(_kind_id("stairs", mat), {"weirdo_direction": _W[ascend], "upside_down_bit": bool(upside_down)})


def slab(mat, half="bottom"):
    return Block(_kind_id("slab", mat), {"minecraft:vertical_half": half})


def double_slab(mat):
    return Block(_kind_id("double_slab", mat), {"minecraft:vertical_half": "bottom"})


def wall(mat):
    """Wall post; connection states are computed by Build.finalize()."""
    return Block(_kind_id("wall", mat))


def planks(w="oak"):
    return Block(f"{w}_planks")


def log(w="oak", axis="y", stripped=False):
    if w == "bamboo":
        return Block("stripped_bamboo_block" if stripped else "bamboo_block", {"pillar_axis": axis})
    base = f"{w}_stem" if w in ("crimson", "warped") else f"{w}_log"
    return Block(("stripped_" if stripped else "") + base, {"pillar_axis": axis})


def wood(w="oak", axis="y", stripped=False):
    base = f"{w}_hyphae" if w in ("crimson", "warped") else f"{w}_wood"
    return Block(("stripped_" if stripped else "") + base, {"pillar_axis": axis})


def leaves(w="oak", persistent=True):
    """persistent=True stops decay of placed leaves (essential for built trees)."""
    return Block(f"{w}_leaves", {"persistent_bit": bool(persistent), "update_bit": False})


def fence(w="oak"):
    return Block("fence" if w == "oak" else f"{w}_fence")


def fence_gate(w="oak", facing="south", open=False):
    return Block("fence_gate" if w == "oak" else f"{w}_fence_gate",
                 {"minecraft:cardinal_direction": facing, "open_bit": bool(open), "in_wall_bit": False})


def door(w="oak", facing="south", hinge="left", open=False):
    """Returns (lower, upper). UNVERIFIED: `facing` = cardinal_direction state value; test one door in-game
    (/setblock ~ ~ ~ wooden_door ["minecraft:cardinal_direction"="north"]) and flip with Build.door(..., facing=...)."""
    nid = "wooden_door" if w == "oak" else f"{w}_door"
    st = {"minecraft:cardinal_direction": facing, "door_hinge_bit": hinge == "right", "open_bit": bool(open)}
    return Block(nid, {**st, "upper_block_bit": False}), Block(nid, {**st, "upper_block_bit": True})


def trapdoor(w="oak", side="north", top=False, open=False):
    """UNVERIFIED orientation: `direction` int cycles S,W,N,E (0..3); side = wall side it is attached to."""
    nid = "trapdoor" if w == "oak" else f"{w}_trapdoor"
    d = {"south": 0, "west": 1, "north": 2, "east": 3}[side]
    return Block(nid, {"direction": d, "open_bit": bool(open), "upside_down_bit": bool(top)})


def glass(color=None):
    return Block("glass" if not color else f"{color}_stained_glass")


def pane(color=None, connect=None):
    """connect: dict like {'north':True} to store minecraft:connection_* states (needed only if panes look unconnected)."""
    b = Block("glass_pane" if not color else f"{color}_stained_glass_pane")
    return b.with_states(**{f"minecraft:connection_{d}": bool(v) for d, v in (connect or {}).items()})


def bars():
    return Block("iron_bars")


def concrete(c="white"):
    return Block(f"{c}_concrete")


def wool(c="white"):
    return Block(f"{c}_wool")


def carpet(c="white"):
    return Block(f"{c}_carpet")


def terracotta(c=None):
    return Block("terracotta" if not c else f"{c}_terracotta")


_FACE_INT = {"down": 0, "up": 1, "north": 2, "south": 3, "west": 4, "east": 5}


def glazed(c="white", facing="north"):
    return Block(f"{c}_glazed_terracotta", {"facing_direction": _FACE_INT[facing]})


def lantern(hanging=False, soul=False):
    return Block("soul_lantern" if soul else "lantern", {"hanging": bool(hanging)})


def torch(soul=False):
    """Standing torch."""
    return Block("soul_torch" if soul else "torch", {"torch_facing_direction": "top"})


def candle(n=1, lit=True, color=None):
    return Block(f"{color}_candle" if color else "candle", {"candles": max(0, min(3, n - 1)), "lit": bool(lit)})


def chest(facing="south"):
    """UNVERIFIED: `facing` = cardinal_direction value (front faces that way)."""
    return Block("chest", {"minecraft:cardinal_direction": facing})


def furnace(facing="south"):
    return Block("furnace", {"minecraft:cardinal_direction": facing})


def ladder(facing="south"):
    """UNVERIFIED: facing_direction int (2=N 3=S 4=W 5=E); ladder faces away from the wall it is attached to."""
    return Block("ladder", {"facing_direction": _FACE_INT[facing]})


def water():
    return Block("water", {"liquid_depth": 0})


def lava():
    return Block("lava", {"liquid_depth": 0})


# ---------------------------------------------------------------------------------------------
# orientation transforms (used by Build.paste / rotated / mirrored)
# ---------------------------------------------------------------------------------------------
_DIR_INT = ["south", "west", "north", "east"]  # 'direction' int state, clockwise cycle
_FACING_NAMES = {2: "north", 3: "south", 4: "west", 5: "east"}
_FACING_INT = {v: k for k, v in _FACING_NAMES.items()}


def _tr(name, rot, mirror):
    if mirror == "x":
        name = {"east": "west", "west": "east"}.get(name, name)
    elif mirror == "z":
        name = {"north": "south", "south": "north"}.get(name, name)
    return CARD[(CARD.index(name) + rot) % 4] if name in CARD else name


def transform_states(states, rot=0, mirror=None):
    rot %= 4
    out = dict(states)
    for k, v in states.items():
        if k == "weirdo_direction":
            out[k] = _W[_tr(_W_INV[v], rot, mirror)]
        elif k in ("minecraft:cardinal_direction", "torch_facing_direction", "minecraft:facing_direction"):
            out[k] = _tr(v, rot, mirror)
        elif k == "direction" and isinstance(v, int) and 0 <= v < 4:
            out[k] = _DIR_INT.index(_tr(_DIR_INT[v], rot, mirror))
        elif k == "facing_direction":
            if isinstance(v, int) and v in _FACING_NAMES:
                out[k] = _FACING_INT[_tr(_FACING_NAMES[v], rot, mirror)]
            elif isinstance(v, str):
                out[k] = _tr(v, rot, mirror)
        elif k == "pillar_axis" and rot % 2 == 1:
            out[k] = {"x": "z", "z": "x"}.get(v, v)
        elif k == "ground_sign_direction" and isinstance(v, int):
            out[k] = (v + 4 * rot) % 16
        elif k == "door_hinge_bit" and mirror:
            out[k] = not bool(v)
    for prefix in ("wall_connection_type_", "minecraft:connection_"):
        keys = {d: prefix + d for d in CARD if prefix + d in states}
        for d, key in keys.items():
            nd = _tr(d, rot, mirror)
            out[prefix + nd] = states[key]
    return out


def transform_block(b, rot=0, mirror=None):
    if not b.states or (rot % 4 == 0 and not mirror):
        return b
    return Block(b.name, transform_states(b.states, rot, mirror))


# ---------------------------------------------------------------------------------------------
# connection states for walls (and optionally fences/panes) - computed by Build.finalize()
# ---------------------------------------------------------------------------------------------
_NONSOLID = re.compile(
    r"(^|_)(air|water|lava|torch|lantern|button|sign|carpet|flower|sapling|vine|leaves|pane|bars|fence|gate|door|"
    r"trapdoor|ladder|rail|slab|stairs|chain|candle|banner|bed|fern|bush|web|waterlily|plate|rod|dandelion|poppy|"
    r"tulip|orchid|allium|cornflower|lilac|rose|peony|mushroom|roots|sprouts|kelp|seagrass|coral|fan|fire|flowers)"
    r"($|_)|^(short_grass|tall_grass|tallgrass|snow_layer|deadbush|double_plant)$")


def is_solid(b):
    if b is None:
        return False
    return not _NONSOLID.search(b.short)


def is_wall(b):
    return b is not None and b.short.endswith("_wall")
