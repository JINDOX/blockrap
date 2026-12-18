"""Tests for the scripts of the blockrap-bedrock-import skill.

The skill turns Java Edition build files (Litematica .litematic, Axiom .bp, Sponge .schem and vanilla .nbt structure
files) into Bedrock blocks. These tests cover the block translator (`j2b.py`), the NBT reader (`jnbt.py`), the four
file loaders (`loadstruct.py`) and the analysis report (`analyze_structure.py`). The build files are written by the
tests themselves with a small NBT writer that follows the published formats, so no real build and no game is needed. Damaged and hostile files are part of the
tests: cut-off files, wrong checksums, a gzip "bomb", impossible sizes, palette numbers that point nowhere, and block
states that are not valid Java. Each of them has to stop with a clear message, not with a crash or an endless job.

The translator and the NBT reader use only the standard library. The loaders and the report use numpy (the PNG sheet
also uses Pillow); their tests are skipped when the package is missing. Set BLOCKRAP_REQUIRE_NUMPY=1 and
BLOCKRAP_REQUIRE_PILLOW=1 to make a missing package a failure instead (the CI job that installs them does this).

`references/translator-table.md` is read by the tests and checked row by row against the translator.
"""
from __future__ import annotations

import contextlib
import gzip
import importlib.util
import io
import math
import os
import random
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List
from unittest import mock

from tests.quickfail import QuickFailureCase
from tests.scripthelp import no_bytecode

ROOT = Path(__file__).resolve().parent.parent
IMPORT_SKILL = ROOT / "skills" / "blockrap-bedrock-import"
SCRIPTS = IMPORT_SKILL / "scripts"
CACHE_FOLDER = SCRIPTS / "__pycache__"
CACHE_EXISTED = CACHE_FOLDER.exists()      # looked at once, before any test has run
TABLE = IMPORT_SKILL / "references" / "translator-table.md"
SKILL_MD = IMPORT_SKILL / "SKILL.md"

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:  # the tests that need numpy are skipped
    np = None
    HAS_NUMPY = False
try:
    from PIL import Image
    HAS_PILLOW = True
except ImportError:  # the PNG tests are skipped
    Image = None
    HAS_PILLOW = False
REQUIRE_NUMPY = os.environ.get("BLOCKRAP_REQUIRE_NUMPY") == "1"
REQUIRE_PILLOW = os.environ.get("BLOCKRAP_REQUIRE_PILLOW") == "1"

needs_numpy = unittest.skipUnless(HAS_NUMPY, "numpy is not installed")
needs_pillow = unittest.skipUnless(HAS_NUMPY and HAS_PILLOW, "numpy or Pillow is not installed")

# The scripts import each other by plain name (`import jnbt`). While these tests run, the skill's modules take those
# names; setUpModule and tearDownModule put everything back.
jnbt = j2b = loadstruct = analyze_structure = None
_saved: Dict[str, object] = {}
_LOADED = ("jnbt", "j2b", "loadstruct", "analyze_structure")


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, str(SCRIPTS / (name + ".py")))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    with no_bytecode():
        spec.loader.exec_module(module)
    return module


def setUpModule() -> None:
    global jnbt, j2b, loadstruct, analyze_structure
    _saved["path"] = list(sys.path)
    _saved["modules"] = {name: sys.modules.pop(name, None) for name in _LOADED}
    jnbt = load_script("jnbt")
    j2b = load_script("j2b")
    if HAS_NUMPY:
        loadstruct = load_script("loadstruct")
        analyze_structure = load_script("analyze_structure")


def tearDownModule() -> None:
    sys.path[:] = _saved["path"]
    for name, module in _saved["modules"].items():
        if module is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = module


# ----------------------------------------------------------------------------------------------- NBT writer
BYTE, SHORT, INT, LONG, FLOAT, DOUBLE, BYTE_ARRAY, STRING, LIST, COMPOUND, INT_ARRAY, LONG_ARRAY = range(1, 13)


def _text(value: str) -> bytes:
    raw = value.encode("utf-8")
    return struct.pack(">H", len(raw)) + raw


def nbt_payload(tag: int, value) -> bytes:
    """Java NBT is big-endian. A compound is {name: (tag, value)}; a list is (item_tag, [items])."""
    if tag == BYTE:
        return struct.pack(">b", value)
    if tag == SHORT:
        return struct.pack(">h", value)
    if tag == INT:
        return struct.pack(">i", value)
    if tag == LONG:
        return struct.pack(">q", value)
    if tag == FLOAT:
        return struct.pack(">f", value)
    if tag == DOUBLE:
        return struct.pack(">d", value)
    if tag == BYTE_ARRAY:
        return struct.pack(">i", len(value)) + bytes(value)
    if tag == STRING:
        return _text(value)
    if tag == LIST:
        item_tag, items = value
        return bytes([item_tag]) + struct.pack(">i", len(items)) + b"".join(nbt_payload(item_tag, i) for i in items)
    if tag == COMPOUND:
        out = b""
        for name, (child_tag, child) in value.items():
            out += bytes([child_tag]) + _text(name) + nbt_payload(child_tag, child)
        return out + b"\x00"
    if tag == INT_ARRAY:
        return struct.pack(">i", len(value)) + struct.pack(">%di" % len(value), *value)
    if tag == LONG_ARRAY:
        return struct.pack(">i", len(value)) + struct.pack(">%dq" % len(value), *value)
    raise ValueError(tag)


def nbt_document(compound: dict) -> bytes:
    return bytes([COMPOUND]) + _text("") + nbt_payload(COMPOUND, compound)


def to_signed(word: int) -> int:
    return word - (1 << 64) if word >= (1 << 63) else word


def pack_spanning(values: List[int], bits: int) -> List[int]:
    """Litematica: the entries form one bit stream that runs across the 64-bit longs."""
    stream = 0
    for i, value in enumerate(values):
        stream |= value << (i * bits)
    longs = (len(values) * bits + 63) // 64
    return [to_signed((stream >> (64 * k)) & ((1 << 64) - 1)) for k in range(longs)]


def pack_padded(values: List[int], bits: int) -> List[int]:
    """Vanilla paletted container (Axiom .bp): whole entries only, the spare high bits of each long stay empty."""
    per = 64 // bits
    return [to_signed(sum(v << (j * bits) for j, v in enumerate(values[s:s + per]))) for s in range(0, len(values), per)]


def block(name: str, **props: str) -> dict:
    entry = {"Name": (STRING, name)}
    if props:
        entry["Properties"] = (COMPOUND, {k: (STRING, v) for k, v in props.items()})
    return entry


def litematic_bits(entries: int) -> int:
    """The documented width, worked out differently from the loader: at least 2 bits, otherwise ceil(log2 n)."""
    return max(2, math.ceil(math.log2(entries))) if entries > 1 else 2


def litematic_region(size, palette, cells=None, negative=False, drop_longs=0, bits=None) -> dict:
    """cells: {(x, y, z): palette index}; every other cell has index 0. The index order is (y*sz + z)*sx + x."""
    cells = cells or {}
    sx, sy, sz = size
    values = [cells.get((x, y, z), 0) for y in range(sy) for z in range(sz) for x in range(sx)]
    longs = pack_spanning(values, bits or litematic_bits(len(palette)))
    if drop_longs:
        longs = longs[:-drop_longs]
    sign = -1 if negative else 1
    return {
        "Size": (COMPOUND, {"x": (INT, sign * sx), "y": (INT, sign * sy), "z": (INT, sign * sz)}),
        "Position": (COMPOUND, {"x": (INT, 0), "y": (INT, 0), "z": (INT, 0)}),
        "BlockStatePalette": (LIST, (COMPOUND, palette)),
        "BlockStates": (LONG_ARRAY, longs),
        "TileEntities": (LIST, (COMPOUND, [])),
        "Entities": (LIST, (COMPOUND, [])),
    }


def litematic_bytes(regions: Dict[str, dict], data_version: int = 3955) -> bytes:
    root = {
        "Version": (INT, 6),
        "MinecraftDataVersion": (INT, data_version),
        "Metadata": (COMPOUND, {"Name": (STRING, "test")}),
        "Regions": (COMPOUND, {name: (COMPOUND, region) for name, region in regions.items()}),
    }
    return gzip.compress(nbt_document(root))


def bp_section(sx: int, sy: int, sz: int, palette, cells=None) -> dict:
    """One 16x16x16 section of an Axiom blueprint; cells: {(x, y, z): palette index}; the data order is y, z, x."""
    cells = cells or {}
    state = {"palette": (LIST, (COMPOUND, palette))}
    if len(palette) > 1:
        bits = max(4, math.ceil(math.log2(len(palette))))
        values = [cells.get((x, y, z), 0) for y in range(16) for z in range(16) for x in range(16)]
        state["data"] = (LONG_ARRAY, pack_padded(values, bits))
    return {"X": (INT, sx), "Y": (INT, sy), "Z": (INT, sz), "BlockStates": (COMPOUND, state)}


def bp_bytes(sections: List[dict], name: str = "Test build", thumbnail: bytes = b"\x89PNG\r\n\x1a\nthumbnail") -> bytes:
    header = nbt_document({"Name": (STRING, name), "BlockCount": (INT, 7), "ThumbnailYaw": (FLOAT, 0.5)})
    body = gzip.compress(nbt_document({
        "DataVersion": (INT, 3955),
        "BlockRegion": (LIST, (COMPOUND, sections)),
        "BlockEntities": (LIST, (COMPOUND, [])),
        "Entities": (LIST, (COMPOUND, [])),
    }))
    return (bytes.fromhex("0ae5bb36") + struct.pack(">I", len(header)) + header
            + struct.pack(">I", len(thumbnail)) + thumbnail + struct.pack(">I", len(body)) + body)


class FileTestCase(QuickFailureCase):
    """Gives each test a private folder for its files."""

    def setUp(self) -> None:
        self._folder = tempfile.TemporaryDirectory()
        self.addCleanup(self._folder.cleanup)
        self.dir = Path(self._folder.name)

    def write(self, name: str, data) -> str:
        path = self.dir / name
        if isinstance(data, str):
            path.write_text(data, encoding="utf-8")
        else:
            path.write_bytes(data)
        return str(path)

    def listing(self) -> List[str]:
        return sorted(p.name for p in self.dir.iterdir())


# ------------------------------------------------------------------------------------- the translator
F4 = ["north", "east", "south", "west"]
TRUE_FALSE = ["true", "false"]
# Written out here on purpose, from references/verified-semantics.md and the skill page, not read from the script.
DIR4 = {"east": 0, "west": 1, "south": 2, "north": 3}
FACE6 = {"down": 0, "up": 1, "north": 2, "south": 3, "west": 4, "east": 5}
COLOURS = ["white", "orange", "magenta", "light_blue", "yellow", "lime", "pink", "gray", "light_gray", "cyan", "purple",
           "blue", "brown", "green", "red", "black"]
WOODS = ["oak", "spruce", "birch", "jungle", "acacia", "dark_oak", "mangrove", "cherry", "pale_oak", "bamboo",
         "crimson", "warped"]


def state(name: str, **props: str) -> str:
    inner = ",".join("%s=%s" % (k, v) for k, v in props.items())
    return "minecraft:" + name + ("[" + inner + "]" if inner else "")


class ParseAndRotateTests(QuickFailureCase):
    def test_parse_splits_name_and_properties(self):
        self.assertEqual(j2b.parse("minecraft:oak_stairs[facing=east,half=top]"),
                         ("oak_stairs", {"facing": "east", "half": "top"}))
        self.assertEqual(j2b.parse("stone"), ("stone", {}))
        self.assertEqual(j2b.parse("minecraft:stone"), ("stone", {}))
        self.assertEqual(j2b.parse("minecraft:stone[]"), ("stone", {}))

    def test_parse_cuts_only_the_leading_namespace(self):
        self.assertEqual(j2b.parse("create:brass_casing"), ("create:brass_casing", {}))
        self.assertEqual(j2b.parse("minecraft:oak_log[axis=y]"), ("oak_log", {"axis": "y"}))

    def test_parse_refuses_damaged_state_strings(self):
        for text in ("minecraft:stone[", "minecraft:oak_stairs[facing]", "minecraft:oak_stairs[=east]",
                     "minecraft:oak_stairs[facing=east=west]", "minecraft:oak_stairs[facing=east,]",
                     "minecraft:oak_stairs[facing=east"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                j2b.parse(text)

    def test_fmt_sorts_properties_and_adds_the_namespace(self):
        self.assertEqual(j2b.fmt("oak_stairs", {"half": "top", "facing": "east"}),
                         "minecraft:oak_stairs[facing=east,half=top]")
        self.assertEqual(j2b.fmt("stone", {}), "minecraft:stone")
        self.assertEqual(j2b.fmt("create:brass_casing", {}), "create:brass_casing")

    def test_a_quarter_turn_moves_every_direction_clockwise(self):
        turn = {"north": "east", "east": "south", "south": "west", "west": "north"}
        for before, after in turn.items():
            with self.subTest(facing=before):
                self.assertEqual(j2b.rotate(state("oak_stairs", facing=before, half="bottom"), 1),
                                 "minecraft:oak_stairs[facing=%s,half=bottom]" % after)

    def test_up_and_down_do_not_turn(self):
        self.assertEqual(j2b.rotate(state("lever", face="wall", facing="up"), 1), "minecraft:lever[face=wall,facing=up]")
        self.assertEqual(j2b.rotate(state("end_rod", facing="down"), 3), "minecraft:end_rod[facing=down]")

    def test_connections_axes_and_sign_rotation_turn_too(self):
        self.assertEqual(
            j2b.rotate(state("oak_fence", east="true", north="false", south="false", west="false"), 1),
            "minecraft:oak_fence[east=false,north=false,south=true,west=false]")
        self.assertEqual(j2b.rotate(state("oak_log", axis="x"), 1), "minecraft:oak_log[axis=z]")
        self.assertEqual(j2b.rotate(state("oak_log", axis="y"), 1), "minecraft:oak_log[axis=y]")
        self.assertEqual(j2b.rotate(state("oak_sign", rotation="0"), 1), "minecraft:oak_sign[rotation=4]")
        self.assertEqual(j2b.rotate(state("oak_sign", rotation="0"), -1), "minecraft:oak_sign[rotation=12]")
        self.assertEqual(j2b.rotate(state("glass_pane", north="true", east="false", south="false", west="false"), 2),
                         "minecraft:glass_pane[east=false,north=false,south=true,west=false]")

    def test_a_turn_by_a_multiple_of_four_changes_nothing(self):
        text = "minecraft:oak_stairs[half=bottom,facing=east]"
        self.assertEqual(j2b.rotate(text, 0), text)
        self.assertEqual(j2b.rotate(text, 4), text)
        self.assertEqual(j2b.rotate(text, -4), text)

    def test_four_quarter_turns_come_back_to_the_start(self):
        samples = [state("oak_stairs", facing="west", half="top", shape="inner_left"),
                   state("oak_fence", north="true", east="false", south="true", west="false"),
                   state("oak_log", axis="x"), state("oak_sign", rotation="5"), state("stone"),
                   state("lever", face="floor", facing="south", powered="true")]
        for text in samples:
            with self.subTest(text=text):
                turned = text
                for _ in range(4):
                    turned = j2b.rotate(turned, 1)
                self.assertEqual(turned, j2b.fmt(*j2b.parse(text)))
                self.assertEqual(j2b.rotate(j2b.rotate(text, 1), 3), j2b.fmt(*j2b.parse(text)))

    def test_a_damaged_state_is_left_alone(self):
        self.assertEqual(j2b.rotate("minecraft:oak_stairs[facing", 1), "minecraft:oak_stairs[facing")
        self.assertEqual(j2b.rotate(state("oak_log", axis="banana"), 1), state("oak_log", axis="banana"))
        self.assertEqual(j2b.rotate(state("oak_sign", rotation="x"), 1), state("oak_sign", rotation="x"))

    def test_rotation_keeps_another_namespace(self):
        self.assertEqual(j2b.rotate("create:gearbox[facing=north]", 1), "create:gearbox[facing=east]")


class TranslateTests(QuickFailureCase):
    def test_stairs_cover_every_valid_state(self):
        shapes = ["straight", "inner_left", "inner_right", "outer_left", "outer_right"]
        for facing in F4:
            for half in ("top", "bottom"):
                for shape in shapes:
                    for wet in TRUE_FALSE:
                        with self.subTest(facing=facing, half=half, shape=shape):
                            result = j2b.translate(state("oak_stairs", facing=facing, half=half, shape=shape,
                                                         waterlogged=wet))
                            self.assertEqual(result, ("oak_stairs", {
                                "weirdo_direction": DIR4[facing],
                                "upside_down_bit": 1 if half == "top" else 0,
                                "minecraft:corner": "none" if shape == "straight" else shape}))

    def test_stairs_without_properties_use_the_defaults(self):
        self.assertEqual(j2b.translate("minecraft:oak_stairs"),
                         ("oak_stairs", {"minecraft:corner": "none", "upside_down_bit": 0, "weirdo_direction": 0}))

    def test_stair_names_that_differ_in_bedrock(self):
        names = {"cobblestone_stairs": "stone_stairs", "stone_stairs": "normal_stone_stairs",
                 "end_stone_brick_stairs": "end_brick_stairs", "prismarine_brick_stairs": "prismarine_bricks_stairs",
                 "spruce_stairs": "spruce_stairs", "deepslate_tile_stairs": "deepslate_tile_stairs"}
        for java, bedrock in names.items():
            with self.subTest(java=java):
                self.assertEqual(j2b.translate(state(java, facing="east"))[0], bedrock)

    def test_slabs_keep_their_half(self):
        self.assertEqual(j2b.translate(state("oak_slab", type="top")), ("oak_slab", {"minecraft:vertical_half": "top"}))
        self.assertEqual(j2b.translate(state("oak_slab", type="bottom")),
                         ("oak_slab", {"minecraft:vertical_half": "bottom"}))
        self.assertEqual(j2b.translate(state("stone_slab", type="bottom")),
                         ("normal_stone_slab", {"minecraft:vertical_half": "bottom"}))
        self.assertEqual(j2b.translate(state("smooth_stone_slab", type="top"))[0], "smooth_stone_slab")

    def test_a_double_slab_becomes_the_full_block(self):
        expected = {"stone": "stone", "smooth_stone": "smooth_stone", "stone_brick": "stone_bricks",
                    "mud_brick": "mud_bricks", "quartz": "quartz_block", "brick": "brick_block",
                    "end_stone_brick": "end_bricks", "purpur": "purpur_block", "nether_brick": "nether_brick",
                    "cut_copper": "cut_copper", "waxed_cut_copper": "waxed_cut_copper", "sandstone": "sandstone",
                    "deepslate_tile": "deepslate_tiles", "polished_blackstone_brick": "polished_blackstone_bricks"}
        for wood in WOODS:
            expected[wood] = wood + "_planks"
        for material, full in expected.items():
            with self.subTest(material=material):
                self.assertEqual(j2b.translate(state(material + "_slab", type="double")), (full, {}))

    def test_a_double_slab_of_an_unknown_material_is_skipped_not_guessed(self):
        self.assertIsNone(j2b.translate(state("made_up_slab", type="double")))

    def test_walls_translate_every_connection(self):
        short = {"none": "none", "low": "short", "tall": "tall"}
        for north in short:
            for east in short:
                for up in TRUE_FALSE:
                    with self.subTest(north=north, east=east, up=up):
                        result = j2b.translate(state("cobblestone_wall", north=north, east=east, south="none",
                                                     west="low", up=up))
                        self.assertEqual(result, ("cobblestone_wall", {
                            "wall_post_bit": 1 if up == "true" else 0,
                            "wall_connection_type_north": short[north], "wall_connection_type_east": short[east],
                            "wall_connection_type_south": "none", "wall_connection_type_west": "short"}))

    def test_fences_panes_and_bars_copy_their_connections(self):
        for name in ("oak_fence", "spruce_fence", "glass_pane", "red_stained_glass_pane", "iron_bars"):
            for north in TRUE_FALSE:
                for east in TRUE_FALSE:
                    for south in TRUE_FALSE:
                        for west in TRUE_FALSE:
                            with self.subTest(name=name, n=north, e=east, s=south, w=west):
                                result = j2b.translate(state(name, north=north, east=east, south=south, west=west))
                                self.assertEqual(result, (name, {
                                    "minecraft:connection_north": int(north == "true"),
                                    "minecraft:connection_east": int(east == "true"),
                                    "minecraft:connection_south": int(south == "true"),
                                    "minecraft:connection_west": int(west == "true")}))

    def test_the_nether_brick_fence_has_no_states(self):
        self.assertEqual(j2b.translate(state("nether_brick_fence", east="true")), ("nether_brick_fence", {}))

    def test_fence_gates(self):
        for facing in F4:
            for opened in TRUE_FALSE:
                for in_wall in TRUE_FALSE:
                    with self.subTest(facing=facing, open=opened, in_wall=in_wall):
                        self.assertEqual(
                            j2b.translate(state("oak_fence_gate", facing=facing, open=opened, in_wall=in_wall,
                                                powered="false")),
                            ("fence_gate", {"minecraft:cardinal_direction": facing, "open_bit": int(opened == "true"),
                                            "in_wall_bit": int(in_wall == "true")}))
        self.assertEqual(j2b.translate(state("spruce_fence_gate", facing="east"))[0], "spruce_fence_gate")

    def test_trapdoors(self):
        for name, bedrock in (("oak_trapdoor", "trapdoor"), ("spruce_trapdoor", "spruce_trapdoor"),
                              ("iron_trapdoor", "iron_trapdoor")):
            for facing in F4:
                for half in ("top", "bottom"):
                    for opened in TRUE_FALSE:
                        with self.subTest(name=name, facing=facing, half=half, open=opened):
                            self.assertEqual(
                                j2b.translate(state(name, facing=facing, half=half, open=opened)),
                                (bedrock, {"direction": DIR4[facing], "open_bit": int(opened == "true"),
                                           "upside_down_bit": int(half == "top")}))

    def test_buttons(self):
        for name, bedrock in (("oak_button", "wooden_button"), ("stone_button", "stone_button")):
            for face, fixed in (("floor", 1), ("ceiling", 0), ("wall", None)):
                for facing in F4:
                    for powered in TRUE_FALSE:
                        with self.subTest(name=name, face=face, facing=facing, powered=powered):
                            wanted = FACE6[facing] if fixed is None else fixed
                            self.assertEqual(
                                j2b.translate(state(name, face=face, facing=facing, powered=powered)),
                                (bedrock, {"facing_direction": wanted, "button_pressed_bit": int(powered == "true")}))

    def test_pressure_plates(self):
        self.assertEqual(j2b.translate(state("oak_pressure_plate", powered="true")),
                         ("wooden_pressure_plate", {"redstone_signal": 0}))
        self.assertEqual(j2b.translate(state("stone_pressure_plate")), ("stone_pressure_plate", {"redstone_signal": 0}))

    def test_levers(self):
        for face in ("wall", "floor", "ceiling"):
            for facing in F4:
                for powered in TRUE_FALSE:
                    with self.subTest(face=face, facing=facing, powered=powered):
                        if face == "wall":
                            direction = facing
                        else:
                            axis = "north_south" if facing in ("north", "south") else "east_west"
                            direction = ("up_" if face == "floor" else "down_") + axis
                        self.assertEqual(j2b.translate(state("lever", face=face, facing=facing, powered=powered)),
                                         ("lever", {"lever_direction": direction, "open_bit": int(powered == "true")}))

    def test_lanterns_candles_and_leaves(self):
        self.assertEqual(j2b.translate(state("lantern", hanging="true")), ("lantern", {"hanging": 1}))
        self.assertEqual(j2b.translate("minecraft:soul_lantern"), ("soul_lantern", {"hanging": 0}))
        for count in range(1, 5):
            for lit in TRUE_FALSE:
                with self.subTest(count=count, lit=lit):
                    self.assertEqual(j2b.translate(state("red_candle", candles=str(count), lit=lit)),
                                     ("red_candle", {"candles": count - 1, "lit": int(lit == "true")}))
        self.assertEqual(j2b.translate(state("candle")), ("candle", {"candles": 0, "lit": 0}))
        for persistent in TRUE_FALSE:
            self.assertEqual(j2b.translate(state("oak_leaves", distance="3", persistent=persistent)),
                             ("oak_leaves", {"persistent_bit": 1, "update_bit": 0}))
        self.assertEqual(j2b.translate("minecraft:flowering_azalea_leaves")[0], "azalea_leaves_flowered")

    def test_blocks_with_an_axis(self):
        for axis in ("x", "y", "z"):
            with self.subTest(axis=axis):
                self.assertEqual(j2b.translate(state("oak_log", axis=axis)), ("oak_log", {"pillar_axis": axis}))
                self.assertEqual(j2b.translate(state("basalt", axis=axis)), ("basalt", {"pillar_axis": axis}))
                self.assertEqual(j2b.translate(state("chain", axis=axis)), ("iron_chain", {"pillar_axis": axis}))

    def test_light_blocks_keep_their_level(self):
        for level in range(16):
            self.assertEqual(j2b.translate(state("light", level=str(level), waterlogged="false")),
                             ("light_block_%d" % level, {}))
        self.assertEqual(j2b.translate("minecraft:light"), ("light_block_15", {}))

    def test_wall_signs(self):
        for facing in F4:
            self.assertEqual(j2b.translate(state("oak_wall_sign", facing=facing)),
                             ("wall_sign", {"facing_direction": FACE6[facing]}))
            self.assertEqual(j2b.translate(state("spruce_wall_sign", facing=facing)),
                             ("spruce_wall_sign", {"facing_direction": FACE6[facing]}))

    def test_other_directional_blocks(self):
        for facing in F4 + ["up", "down"]:
            with self.subTest(facing=facing):
                self.assertEqual(j2b.translate(state("end_rod", facing=facing)),
                                 ("end_rod", {"facing_direction": FACE6[facing]}))
                self.assertEqual(j2b.translate(state("observer", facing=facing, powered="true")),
                                 ("observer", {"facing_direction": FACE6[facing], "powered_bit": 0}))
                self.assertEqual(j2b.translate(state("barrel", facing=facing, open="true")),
                                 ("barrel", {"facing_direction": FACE6[facing], "open_bit": 0}))
                self.assertEqual(j2b.translate(state("lightning_rod", facing=facing)),
                                 ("lightning_rod", {"facing_direction": FACE6[facing], "powered_bit": 0}))
        for facing in F4:
            self.assertEqual(j2b.translate(state("red_glazed_terracotta", facing=facing)),
                             ("red_glazed_terracotta", {"facing_direction": FACE6[facing]}))

    def test_pointed_dripstone(self):
        self.assertEqual(j2b.translate(state("pointed_dripstone", thickness="tip_merge", vertical_direction="down")),
                         ("pointed_dripstone", {"dripstone_thickness": "merge", "hanging": 1}))
        self.assertEqual(j2b.translate(state("pointed_dripstone", thickness="base", vertical_direction="up")),
                         ("pointed_dripstone", {"dripstone_thickness": "base", "hanging": 0}))

    def test_huge_mushroom_blocks(self):
        self.assertEqual(j2b.translate("minecraft:red_mushroom_block"), ("red_mushroom_block", {"huge_mushroom_bits": 15}))
        self.assertEqual(j2b.translate("minecraft:brown_mushroom_block"),
                         ("brown_mushroom_block", {"huge_mushroom_bits": 15}))

    def test_names_that_differ_in_bedrock(self):
        names = {"bricks": "brick_block", "end_stone_bricks": "end_bricks", "snow_block": "snow",
                 "slime_block": "slime", "dirt_path": "grass_path", "rooted_dirt": "dirt_with_roots",
                 "jack_o_lantern": "lit_pumpkin", "melon": "melon_block", "waxed_copper_block": "waxed_copper",
                 "infested_stone": "stone", "red_nether_bricks": "red_nether_brick", "nether_bricks": "nether_brick"}
        for java, bedrock in names.items():
            with self.subTest(java=java):
                self.assertEqual(j2b.translate("minecraft:" + java), (bedrock, {}))

    def test_plain_blocks_pass_through(self):
        for name in ("stone", "oak_planks", "glowstone", "copper_block", "tuff_bricks", "mud_bricks", "stone_bricks",
                     "white_concrete", "red_wool"):
            with self.subTest(name=name):
                self.assertEqual(j2b.translate("minecraft:" + name), (name, {}))

    def test_air_is_no_block(self):
        for name in ("air", "cave_air", "void_air", "structure_void"):
            self.assertIsNone(j2b.translate("minecraft:" + name))

    def test_the_namespace_is_optional(self):
        self.assertEqual(j2b.translate("stone"), ("stone", {}))
        self.assertEqual(j2b.translate("oak_log[axis=x]"), ("oak_log", {"pillar_axis": "x"}))

    def test_the_translator_has_no_hidden_state(self):
        text = state("oak_stairs", facing="north", half="top", shape="straight")
        self.assertEqual(j2b.translate(text), j2b.translate(text))
        first = j2b.translate(text)
        first[1]["upside_down_bit"] = 99
        self.assertEqual(j2b.translate(text)[1]["upside_down_bit"], 1)


class ReplacedBlocksTests(QuickFailureCase):
    def test_gravity_blocks_become_solid_blocks(self):
        self.assertEqual(j2b.translate("minecraft:sand"), ("sandstone", {}))
        self.assertEqual(j2b.translate("minecraft:gravel"), ("cobblestone", {}))
        for colour in COLOURS:
            with self.subTest(colour=colour):
                self.assertEqual(j2b.translate("minecraft:%s_concrete_powder" % colour), (colour + "_concrete", {}))

    def test_look_alikes(self):
        self.assertEqual(j2b.translate("minecraft:torch"), ("sea_lantern", {}))
        self.assertEqual(j2b.translate(state("wall_torch", facing="east")), ("sea_lantern", {}))
        self.assertEqual(j2b.translate("minecraft:soul_torch"), ("verdant_froglight", {}))
        self.assertEqual(j2b.translate("minecraft:soul_wall_torch"), ("verdant_froglight", {}))
        self.assertEqual(j2b.translate(state("hopper", facing="down")),
                         ("iron_trapdoor", {"direction": 0, "open_bit": 0, "upside_down_bit": 1}))
        self.assertEqual(j2b.translate("minecraft:scaffolding"),
                         ("spruce_trapdoor", {"direction": 3, "open_bit": 1, "upside_down_bit": 0}))
        self.assertEqual(j2b.translate("minecraft:water_cauldron"),
                         ("cauldron", {"cauldron_liquid": "water", "fill_level": 0}))

    def test_replaced_is_true_only_for_look_alikes(self):
        for text in ("minecraft:torch", "minecraft:sand", "minecraft:gravel", "minecraft:blue_concrete_powder",
                     state("furnace", facing="north", lit="false"), "minecraft:bell", "minecraft:mushroom_stem",
                     "minecraft:chiseled_bookshelf", "minecraft:beehive", "minecraft:bee_nest"):
            with self.subTest(text=text):
                self.assertTrue(j2b.replaced(text))

    def test_exact_blocks_are_not_replaced(self):
        for text in ("minecraft:stone", state("oak_stairs", facing="east"), state("oak_slab", type="double"),
                     "minecraft:red_mushroom_block", "minecraft:blue_concrete", "stone"):
            with self.subTest(text=text):
                self.assertFalse(j2b.replaced(text))

    def test_a_skipped_block_is_not_counted_as_replaced(self):
        for text in ("minecraft:oak_door", "minecraft:chest", "minecraft:air", "minecraft:water", "minecraft:sandy"):
            with self.subTest(text=text):
                self.assertFalse(j2b.replaced(text))

    def test_a_damaged_look_alike_is_not_counted_as_replaced(self):
        # The name belongs to a look-alike family, but the state text is damaged, so nothing is translated at all.
        for text in ("minecraft:torch[broken]", "minecraft:sand[", "minecraft:hopper[facing=down,",
                     "minecraft:bell[attachment]", "minecraft:furnace[lit=true"):
            with self.subTest(text=text):
                self.assertIsNone(j2b.translate(text))
                self.assertFalse(j2b.replaced(text))

    def test_replaced_agrees_with_translate_for_every_family_in_the_code(self):
        for family in self.families_in_the_code():
            with self.subTest(family=family):
                self.assertIsNotNone(j2b.translate("minecraft:" + family))
                self.assertTrue(j2b.replaced("minecraft:" + family))

    @staticmethod
    def families_in_the_code() -> List[str]:
        pattern = j2b.REPLACED.pattern
        assert pattern.startswith("^(") and pattern.endswith(")$"), pattern
        return [part.replace(r"\w+_concrete_powder", "red_concrete_powder") for part in pattern[2:-2].split("|")]


def table_rows(heading: str) -> List[List[str]]:
    """The body rows of the table under `## heading` in references/translator-table.md, as lists of cells."""
    text = TABLE.read_text(encoding="utf-8")
    section = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.S | re.M)
    assert section, "no section %r in %s" % (heading, TABLE.name)
    lines = [line for line in section.group(1).splitlines() if line.startswith("|")]
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]
    return rows[2:]  # the header row and the separator row come first


def code_words(cell: str) -> List[str]:
    return re.findall(r"`([a-z0-9_]+)`", cell)


class TranslatorTableTests(QuickFailureCase):
    """The page references/translator-table.md tells the user what the translator does. It must not drift."""

    def test_the_page_has_both_tables_and_they_are_not_empty(self):
        self.assertGreaterEqual(len(table_rows("Replaced by a look-alike")), 12)
        self.assertGreaterEqual(len(table_rows("Not copied")), 6)

    def test_every_replaced_row_matches_what_the_code_does(self):
        for java_cell, bedrock_cell in table_rows("Replaced by a look-alike"):
            target = code_words(bedrock_cell)[0]
            every_colour = "every colour" in java_cell
            for java in code_words(java_cell):
                variants = [(java.replace("red", c), target.replace("red", c)) for c in COLOURS] if every_colour \
                    else [(java, target)]
                for source, wanted in variants:
                    with self.subTest(java=source):
                        result = j2b.translate("minecraft:" + source)
                        self.assertIsNotNone(result, "the page lists %s, the translator skips it" % source)
                        self.assertEqual(result[0], wanted)
                        self.assertTrue(j2b.replaced("minecraft:" + source))
                        notes = bedrock_cell.lower()
                        if "upside down" in notes:
                            self.assertEqual(result[1].get("upside_down_bit"), 1)
                        if "bottom half" in notes:
                            self.assertEqual(result[1].get("minecraft:vertical_half"), "bottom")
                        if "open" in notes:
                            self.assertEqual(result[1].get("open_bit"), 1)
                        if "empty" in notes:
                            self.assertEqual(result[1].get("fill_level"), 0)

    def test_the_replaced_table_lists_every_family_the_code_replaces(self):
        listed = {name for java_cell, _ in table_rows("Replaced by a look-alike") for name in code_words(java_cell)}
        in_code = set(ReplacedBlocksTests.families_in_the_code())
        self.assertEqual(listed, in_code, "the page and j2b.REPLACED must list the same blocks")

    def test_every_block_in_the_not_copied_table_is_skipped(self):
        examples = [name for _, cell in table_rows("Not copied") for name in code_words(cell)]
        self.assertGreaterEqual(len(examples), 20)
        for name in examples:
            with self.subTest(name=name):
                self.assertIsNone(j2b.translate("minecraft:" + name), "the page says %s is not copied" % name)
                self.assertFalse(j2b.replaced("minecraft:" + name))

    def test_the_skill_page_points_to_the_table(self):
        self.assertIn("references/translator-table.md", SKILL_MD.read_text(encoding="utf-8"))


class KnownNamesTests(QuickFailureCase):
    def setUp(self) -> None:
        saved = set(j2b.KNOWN)
        self.addCleanup(lambda: (j2b.KNOWN.clear(), j2b.KNOWN.update(saved)))

    def test_names_from_the_world_are_accepted(self):
        self.assertFalse(j2b.name_ok("zzz_made_up"))
        j2b.set_known(["minecraft:zzz_made_up", "zzz_other"])
        self.assertTrue(j2b.name_ok("zzz_made_up"))
        self.assertTrue(j2b.name_ok("zzz_other"))

    def test_light_blocks_are_always_accepted(self):
        self.assertTrue(j2b.name_ok("light_block_7"))

    def test_a_short_list_of_names_that_exist_in_every_world_is_built_in(self):
        for name in ("tuff", "cut_copper", "prismarine", "brick_block", "end_bricks"):
            self.assertTrue(j2b.name_ok(name), name)


class DamagedStateTests(QuickFailureCase):
    """Block states that are not valid Java must be skipped, not crash the import."""

    def test_impossible_property_values_are_skipped(self):
        bad = [state("oak_stairs", facing="banana"), state("oak_stairs", facing="up"),
               state("oak_trapdoor", facing="down"), state("oak_button", face="sideways", facing="north"),
               state("lever", face="roof", facing="north"),
               state("lever", face="wall", facing="sideways"), state("oak_fence_gate", facing="up"),
               state("end_rod", facing="north-east"), state("observer", facing=""),
               state("light", level="16"), state("light", level="-1"), state("light", level="x"),
               state("candle", candles="0"), state("candle", candles="5"), state("candle", candles="many")]
        for text in bad:
            with self.subTest(text=text):
                self.assertIsNone(j2b.translate(text))

    def test_damaged_strings_are_skipped(self):
        for text in ("minecraft:stone[", "minecraft:oak_stairs[facing]", "minecraft:oak_stairs[facing=east=west]",
                     "minecraft:oak_stairs[=east]", "[facing=east]", "", "minecraft:", "[]"):
            with self.subTest(text=text):
                self.assertIsNone(j2b.translate(text))

    def test_modded_blocks_are_skipped_because_bedrock_has_no_twin(self):
        for text in ("create:brass_casing", "create:gearbox[facing=north]", "mymod:stone", "minecraft:mymod:stone"):
            with self.subTest(text=text):
                self.assertIsNone(j2b.translate(text))

    def test_names_that_are_not_java_block_names_are_skipped(self):
        for text in ("Stone", "minecraft:Stone", "minecraft:oak planks", "minecraft:oak-planks", "minecraft:stone;rm",
                     "minecraft:" + "a" * 5000 + "/", "../../etc/passwd", "minecraft:stone\n"):
            with self.subTest(text=text[:40]):
                self.assertIsNone(j2b.translate(text))

    def test_a_very_long_valid_name_is_still_handled(self):
        name = "minecraft:" + "a" * 5000
        self.assertEqual(j2b.translate(name), ("a" * 5000, {}))

    def test_random_states_never_raise_and_always_give_a_safe_answer(self):
        rng = random.Random(20261204)
        names = ["oak_stairs", "stone_slab", "cobblestone_wall", "oak_fence", "glass_pane", "oak_trapdoor", "oak_button",
                 "lever", "lantern", "candle", "oak_leaves", "oak_log", "light", "oak_wall_sign", "end_rod", "barrel",
                 "torch", "sand", "red_concrete_powder", "oak_door", "water", "chest", "stone", "air", "Stone", "",
                 "create:gear", "x" * 40, "oak_fence_gate", "pointed_dripstone", "mushroom_stem", "bricks"]
        keys = ["facing", "half", "shape", "type", "open", "powered", "axis", "level", "candles", "face", "hanging",
                "lit", "up", "north", "east", "south", "west", "waterlogged", "rotation", "thickness",
                "vertical_direction", "in_wall", "distance", "persistent", "x", ""]
        values = ["true", "false", "north", "east", "south", "west", "up", "down", "top", "bottom", "double", "low",
                  "tall", "none", "x", "y", "z", "0", "1", "4", "15", "16", "-1", "banana", "", "tip_merge", "=", "[", "]"]
        for _ in range(6000):
            props = ",".join("%s=%s" % (rng.choice(keys), rng.choice(values)) for _ in range(rng.randint(0, 4)))
            text = rng.choice(["minecraft:", "", "minecraft:"]) + rng.choice(names)
            roll = rng.random()
            if roll < 0.8:
                text += "[" + props + "]" if props else ""
            elif roll < 0.9:
                text += "[" + props                      # the closing bracket is missing
            else:
                text += props                            # no brackets at all
            result = j2b.translate(text)
            self.assertIsInstance(j2b.rotate(text, rng.randint(-5, 5)), str, text)
            self.assertIsInstance(j2b.replaced(text), bool, text)
            if result is None:
                continue
            name, states = result
            self.assertRegex(name, r"^[a-z0-9_]+$", text)
            self.assertIsInstance(states, dict, text)
            for key, value in states.items():
                self.assertIsInstance(key, str, text)
                self.assertIsInstance(value, (int, str), text)


# ------------------------------------------------------------------------------------------ the NBT reader
class JnbtTests(FileTestCase):
    def sample(self) -> dict:
        return {
            "byte": (BYTE, -5), "short": (SHORT, -300), "int": (INT, 70000), "long": (LONG, -(1 << 40)),
            "float": (FLOAT, 1.5), "double": (DOUBLE, -0.25), "bytes": (BYTE_ARRAY, b"\x00\x01\xff"),
            "text": (STRING, "blöck ✓"), "ints": (INT_ARRAY, [1, -2, 3]),
            "longs": (LONG_ARRAY, [1, -(1 << 63), (1 << 63) - 1]), "list": (LIST, (INT, [1, 2, 3])),
            "nested": (COMPOUND, {"inner": (STRING, "x"),
                                  "compounds": (LIST, (COMPOUND, [{"a": (INT, 1)}, {"b": (INT, 2)}]))}),
            "empty": (LIST, (BYTE, [])),
        }

    def test_every_tag_type_reads_back(self):
        name, value = jnbt.JR(nbt_document(self.sample())).root()
        self.assertEqual(name, "")
        self.assertEqual(value, {
            "byte": -5, "short": -300, "int": 70000, "long": -(1 << 40), "float": 1.5, "double": -0.25,
            "bytes": b"\x00\x01\xff", "text": "blöck ✓", "ints": [1, -2, 3],
            "longs": [1, -(1 << 63), (1 << 63) - 1], "list": [1, 2, 3],
            "nested": {"inner": "x", "compounds": [{"a": 1}, {"b": 2}]}, "empty": []})

    def test_gzip_and_plain_files_both_load(self):
        data = nbt_document({"answer": (INT, 42)})
        self.assertEqual(jnbt.load_gz_nbt(self.write("a.nbt", gzip.compress(data))), {"answer": 42})
        self.assertEqual(jnbt.load_gz_nbt(self.write("b.nbt", data)), {"answer": 42})

    def test_every_cut_off_copy_of_a_document_is_refused_with_nbt_error(self):
        data = nbt_document(self.sample())
        for length in range(len(data)):
            with self.subTest(length=length), self.assertRaises(jnbt.NbtError):
                jnbt.JR(data[:length]).root()

    def test_nbt_error_is_a_value_error(self):
        self.assertTrue(issubclass(jnbt.NbtError, ValueError))

    def test_an_unknown_tag_is_refused(self):
        with self.assertRaises(jnbt.NbtError) as caught:
            jnbt.JR(b"\x0d\x00\x00").root()
        self.assertIn("bad NBT tag 13", str(caught.exception))

    def test_a_byte_array_longer_than_the_file_is_refused(self):
        data = bytes([BYTE_ARRAY]) + _text("") + struct.pack(">i", 1 << 30) + b"abc"
        with self.assertRaises(jnbt.NbtError):
            jnbt.JR(data).root()

    def test_a_negative_byte_array_length_is_refused(self):
        data = bytes([BYTE_ARRAY]) + _text("") + struct.pack(">i", -5)
        with self.assertRaises(jnbt.NbtError):
            jnbt.JR(data).root()

    def test_a_list_that_claims_billions_of_items_stops_at_the_end_of_the_data(self):
        data = bytes([LIST]) + _text("") + bytes([BYTE]) + struct.pack(">i", (1 << 31) - 1) + b"\x01\x02\x03"
        with self.assertRaises(jnbt.NbtError):
            jnbt.JR(data).root()

    def test_an_array_that_claims_billions_of_items_is_refused(self):
        for tag in (INT_ARRAY, LONG_ARRAY):
            with self.subTest(tag=tag):
                data = bytes([tag]) + _text("") + struct.pack(">i", (1 << 31) - 1) + b"\x00" * 16
                with self.assertRaises(jnbt.NbtError):
                    jnbt.JR(data).root()

    def test_very_deep_nesting_is_refused_without_crashing(self):
        depth = 5000
        data = bytes([LIST]) + _text("") + (bytes([LIST]) + struct.pack(">i", 1)) * depth + bytes([BYTE]) \
            + struct.pack(">i", 0)
        with self.assertRaises(jnbt.NbtError):
            jnbt.JR(data).root()
        self.assertEqual(jnbt.JR(nbt_document({"still": (INT, 1)})).root()[1], {"still": 1})

    def test_an_empty_file_and_random_bytes_are_refused(self):
        for name, data in (("empty.nbt", b""), ("noise.nbt", bytes(range(256))), ("zeros.nbt", b"\x00" * 64)):
            with self.subTest(name=name), self.assertRaises(jnbt.NbtError):
                jnbt.load_gz_nbt(self.write(name, data))

    def test_a_cut_off_gzip_file_is_refused(self):
        packed = gzip.compress(nbt_document(self.sample()))
        for length in (3, 10, len(packed) // 2, len(packed) - 1):
            with self.subTest(length=length), self.assertRaises(jnbt.NbtError):
                jnbt.load_gz_nbt(self.write("cut.nbt", packed[:length]))

    def test_a_gzip_file_with_a_wrong_checksum_is_refused(self):
        packed = bytearray(gzip.compress(nbt_document(self.sample())))
        packed[len(packed) // 2] ^= 0xFF
        with self.assertRaises(jnbt.NbtError):
            jnbt.load_gz_nbt(self.write("flipped.nbt", bytes(packed)))

    def test_gunzip_refuses_a_zip_bomb(self):
        bomb = gzip.compress(b"\x00" * 200_000)
        self.assertLess(len(bomb), 1000)
        with mock.patch.object(jnbt, "MAX_UNPACKED", 50_000):
            with self.assertRaises(jnbt.NbtError) as caught:
                jnbt.gunzip(bomb)
        self.assertIn("refusing", str(caught.exception))
        self.assertEqual(jnbt.gunzip(bomb), b"\x00" * 200_000)    # with the normal limit it is only a big file

    def test_gunzip_refuses_data_that_is_cut_short(self):
        packed = gzip.compress(b"abc" * 1000)
        for length in (5, 12, len(packed) // 2, len(packed) - 1):
            with self.subTest(length=length), self.assertRaises(jnbt.NbtError) as caught:
                jnbt.gunzip(packed[:length])
            self.assertIn("cut short", str(caught.exception))

    def test_gunzip_joins_members_and_ignores_padding(self):
        self.assertEqual(jnbt.gunzip(gzip.compress(b"abc") + gzip.compress(b"def")), b"abcdef")
        self.assertEqual(jnbt.gunzip(gzip.compress(b"abc") + b"\x00\x00\x00\x00"), b"abc")
        self.assertEqual(jnbt.gunzip(b""), b"")

    def test_gunzip_refuses_garbage_after_the_data(self):
        with self.assertRaises(jnbt.NbtError):
            jnbt.gunzip(gzip.compress(b"abc") + b"garbage that is not gzip")

    def test_the_limit_is_one_gibibyte(self):
        self.assertEqual(jnbt.MAX_UNPACKED, 1 << 30)

    def test_bp_container_reads_back_header_thumbnail_and_body(self):
        data = bp_bytes([bp_section(0, 0, 0, [block("minecraft:stone")])], name="My tower", thumbnail=b"PNGDATA")
        header, png, body = jnbt.load_bp(self.write("tower.bp", data))
        self.assertEqual(header["Name"], "My tower")
        self.assertEqual(header["BlockCount"], 7)
        self.assertEqual(png, b"PNGDATA")
        self.assertEqual(jnbt.JR(body).root()[1]["DataVersion"], 3955)

    def test_bp_with_the_wrong_first_bytes_is_refused(self):
        data = bytearray(bp_bytes([bp_section(0, 0, 0, [block("minecraft:stone")])]))
        data[0] ^= 0xFF
        with self.assertRaises(jnbt.NbtError) as caught:
            jnbt.load_bp(self.write("wrong.bp", bytes(data)))
        self.assertIn("not an Axiom .bp file", str(caught.exception))

    def test_every_cut_off_copy_of_a_bp_file_is_refused(self):
        data = bp_bytes([bp_section(0, 0, 0, [block("minecraft:stone")])])
        for length in range(len(data)):
            with self.subTest(length=length), self.assertRaises(jnbt.NbtError):
                jnbt.load_bp(self.write("cut.bp", data[:length]))

    def test_bp_lengths_that_point_past_the_file_are_refused(self):
        good = bp_bytes([bp_section(0, 0, 0, [block("minecraft:stone")])], thumbnail=b"PNG")
        header_length = struct.unpack(">I", good[4:8])[0]
        thumbnail_at = 8 + header_length
        body_at = thumbnail_at + 4 + 3
        # Each message names the part that is cut short, so a person can tell which part of the file is damaged.
        for name, offset, words in (("header", 4, "cut short"), ("thumbnail", thumbnail_at, "the thumbnail"),
                                    ("body", body_at, "the block data")):
            damaged = bytearray(good)
            damaged[offset:offset + 4] = struct.pack(">I", 0x7FFFFFFF)
            with self.subTest(length=name), self.assertRaises(jnbt.NbtError) as caught:
                jnbt.load_bp(self.write("long.bp", bytes(damaged)))
            self.assertIn(words, str(caught.exception))

    def test_the_scripts_do_not_leave_open_files_behind(self):
        path = self.write("a.nbt", gzip.compress(nbt_document({"answer": (INT, 1)})))
        with mock.patch("builtins.open", wraps=open) as spy:
            jnbt.load_gz_nbt(path)
        self.assertEqual(spy.call_count, 1)


# ------------------------------------------------------------------------------------------ the loaders
@needs_numpy
class UnpackTests(QuickFailureCase):
    def test_known_answers_written_by_hand(self):
        # Two bits each: 1 | 2<<2 | 0<<4 | 1<<6 = 73.
        self.assertEqual(loadstruct.unpack_spanning([73], 2, 4).tolist(), [1, 2, 0, 1])
        # Thirteen entries of five bits fill 65 bits: the 13th entry runs over into the second long. A reader that
        # does not let entries span would read 1 here instead of 31.
        self.assertEqual(loadstruct.unpack_spanning([-1, 1], 5, 13).tolist(), [31] * 13)
        self.assertEqual(loadstruct.unpack_spanning([-1, 0], 5, 13).tolist(), [31] * 12 + [15])

    def test_every_bit_width_matches_a_reference_packer(self):
        rng = random.Random(7)
        for bits in range(2, 13):
            for count in (1, 2, 12, 13, 31, 63, 64, 65, 100, 1000):
                values = [rng.randrange(1 << bits) for _ in range(count)]
                with self.subTest(bits=bits, count=count):
                    self.assertEqual(loadstruct.unpack_spanning(pack_spanning(values, bits), bits, count).tolist(),
                                     values)

    def test_chunked_unpacking_gives_the_same_answer(self):
        rng = random.Random(8)
        for bits in (2, 5, 7, 12):
            values = [rng.randrange(1 << bits) for _ in range(1000)]
            for chunk in (1, 7, 64, 999, 1000, 5000):
                with self.subTest(bits=bits, chunk=chunk), mock.patch.object(loadstruct, "CHUNK", chunk):
                    self.assertEqual(loadstruct.unpack_spanning(pack_spanning(values, bits), bits, 1000).tolist(),
                                     values)

    def test_nothing_to_unpack(self):
        self.assertEqual(len(loadstruct.unpack_spanning([], 2, 0)), 0)

    def test_state_strings_sort_their_properties(self):
        self.assertEqual(loadstruct.state_str({"Name": "minecraft:stone"}), "minecraft:stone")
        self.assertEqual(loadstruct.state_str({"Name": "minecraft:stone", "Properties": {}}), "minecraft:stone")
        self.assertEqual(loadstruct.state_str({"Name": "minecraft:oak_stairs",
                                               "Properties": {"half": "bottom", "facing": "east"}}),
                         "minecraft:oak_stairs[facing=east,half=bottom]")


@needs_numpy
class LitematicTests(FileTestCase):
    def test_every_block_lands_at_its_own_position(self):
        palette = [block("minecraft:air"), block("minecraft:stone"), block("minecraft:oak_stairs", facing="east", half="bottom")]
        cells = {(4, 1, 2): 1, (0, 0, 0): 2, (1, 0, 2): 2, (4, 1, 0): 1}
        path = self.write("a.litematic", litematic_bytes({"Main": litematic_region((5, 2, 3), palette, cells)}))
        arr, pal, meta = loadstruct.load_litematic(path)
        self.assertEqual(arr.shape, (5, 2, 3))                       # [x][y][z]
        self.assertEqual(pal, ["minecraft:air", "minecraft:stone", "minecraft:oak_stairs[facing=east,half=bottom]"])
        for x in range(5):
            for y in range(2):
                for z in range(3):
                    self.assertEqual(int(arr[x][y][z]), cells.get((x, y, z), 0), (x, y, z))
        self.assertEqual(meta["size"], (5, 2, 3))
        self.assertEqual(meta["dv"], 3955)
        self.assertEqual(meta["tiles"], [])

    def test_the_bit_width_follows_the_palette_size(self):
        for entries in (1, 2, 3, 4, 5, 8, 9, 16, 17, 33, 129):
            with self.subTest(entries=entries):
                palette = [block("minecraft:air")] + [block("minecraft:block_%d" % i) for i in range(1, entries)]
                cells = {(x, y, z): (x * 7 + y * 5 + z * 3) % entries
                         for x in range(6) for y in range(6) for z in range(4)}
                path = self.write("w.litematic", litematic_bytes({"Main": litematic_region((6, 6, 4), palette, cells)}))
                arr, pal, _ = loadstruct.load_litematic(path)
                self.assertEqual(len(pal), entries)
                for (x, y, z), index in cells.items():
                    self.assertEqual(int(arr[x][y][z]), index, (entries, x, y, z))

    def test_a_negative_region_size_reads_the_same_as_a_positive_one(self):
        palette = [block("minecraft:air"), block("minecraft:stone")]
        cells = {(0, 0, 0): 1, (2, 1, 3): 1}
        plain = loadstruct.load_litematic(self.write("p.litematic", litematic_bytes(
            {"Main": litematic_region((3, 2, 4), palette, cells)})))
        negative = loadstruct.load_litematic(self.write("n.litematic", litematic_bytes(
            {"Main": litematic_region((3, 2, 4), palette, cells, negative=True)})))
        self.assertEqual(negative[0].shape, (3, 2, 4))
        self.assertTrue((plain[0] == negative[0]).all())
        self.assertEqual(negative[2]["size"], (3, 2, 4))

    def test_tile_entities_are_passed_on(self):
        region = litematic_region((1, 1, 1), [block("minecraft:air")])
        region["TileEntities"] = (LIST, (COMPOUND, [{"id": (STRING, "minecraft:chest")}]))
        meta = loadstruct.load_litematic(self.write("t.litematic", litematic_bytes({"Main": region})))[2]
        self.assertEqual(meta["tiles"], [{"id": "minecraft:chest"}])

    def test_an_empty_region_loads_as_an_empty_array(self):
        arr, pal, _ = loadstruct.load_litematic(self.write("e.litematic", litematic_bytes(
            {"Main": litematic_region((0, 5, 5), [block("minecraft:air")])})))
        self.assertEqual(arr.shape, (0, 5, 5))

    def test_a_file_with_two_regions_is_refused_with_a_clear_message(self):
        region = litematic_region((2, 2, 2), [block("minecraft:air"), block("minecraft:stone")], {(0, 0, 0): 1})
        path = self.write("two.litematic", litematic_bytes({"A": region, "B": region}))
        with self.assertRaises(ValueError) as caught:
            loadstruct.load_litematic(path)
        self.assertIn("2 regions", str(caught.exception))
        self.assertIn("single-region", str(caught.exception))

    def test_a_file_without_regions_is_refused(self):
        root = {"Version": (INT, 6), "Metadata": (COMPOUND, {})}
        with self.assertRaises(ValueError) as caught:
            loadstruct.load_litematic(self.write("none.litematic", gzip.compress(nbt_document(root))))
        self.assertIn("valid .litematic", str(caught.exception))

    def test_a_region_with_missing_parts_is_refused(self):
        full = litematic_region((2, 2, 2), [block("minecraft:air"), block("minecraft:stone")])
        for missing in ("Size", "BlockStatePalette", "BlockStates"):
            damaged = {k: v for k, v in full.items() if k != missing}
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                loadstruct.load_litematic(self.write("m.litematic", litematic_bytes({"Main": damaged})))

    def test_a_palette_entry_without_a_name_is_refused(self):
        palette = [block("minecraft:air"), {"Properties": (COMPOUND, {"facing": (STRING, "east")})}]
        with self.assertRaises(ValueError):
            loadstruct.load_litematic(self.write("n.litematic", litematic_bytes(
                {"Main": litematic_region((2, 2, 2), palette)})))

    def test_an_empty_palette_is_refused(self):
        region = litematic_region((2, 2, 2), [block("minecraft:air")])
        region["BlockStatePalette"] = (LIST, (COMPOUND, []))
        with self.assertRaises(ValueError) as caught:
            loadstruct.load_litematic(self.write("p.litematic", litematic_bytes({"Main": region})))
        self.assertIn("palette is empty", str(caught.exception))

    def test_block_data_that_is_too_short_is_refused(self):
        region = litematic_region((4, 4, 4), [block("minecraft:air"), block("minecraft:stone")], {(1, 1, 1): 1},
                                  drop_longs=1)
        with self.assertRaises(ValueError) as caught:
            loadstruct.load_litematic(self.write("s.litematic", litematic_bytes({"Main": region})))
        self.assertIn("shorter", str(caught.exception))

    def test_a_palette_number_that_points_nowhere_is_refused(self):
        # Three entries need two bits, and two bits can hold the number 3, which is not in the palette.
        palette = [block("minecraft:air"), block("minecraft:stone"), block("minecraft:dirt")]
        region = litematic_region((2, 2, 2), palette, {(1, 1, 1): 3})
        with self.assertRaises(ValueError) as caught:
            loadstruct.load_litematic(self.write("o.litematic", litematic_bytes({"Main": region})))
        self.assertIn("does not exist", str(caught.exception))

    def test_a_region_that_claims_an_impossible_size_is_refused_before_anything_is_allocated(self):
        palette = [block("minecraft:air"), block("minecraft:stone")]
        for size in ((10_000, 10_000, 10_000), (2_000_000_000, 2_000_000_000, 2_000_000_000), (1000, 1000, 100)):
            region = litematic_region((1, 1, 1), palette)
            region["Size"] = (COMPOUND, {"x": (INT, size[0]), "y": (INT, size[1]), "z": (INT, size[2])})
            with self.subTest(size=size), self.assertRaises(ValueError):
                loadstruct.load_litematic(self.write("big.litematic", litematic_bytes({"Main": region})))

    def test_the_cell_limit_can_be_checked_against_a_small_value(self):
        region = litematic_region((4, 4, 4), [block("minecraft:air"), block("minecraft:stone")])
        path = self.write("limit.litematic", litematic_bytes({"Main": region}))
        with mock.patch.object(loadstruct, "MAX_CELLS", 63):
            with self.assertRaises(ValueError) as caught:
                loadstruct.load_litematic(path)
        self.assertIn("64 blocks", str(caught.exception))
        with mock.patch.object(loadstruct, "MAX_CELLS", 64):
            self.assertEqual(loadstruct.load_litematic(path)[0].shape, (4, 4, 4))

    def test_every_cut_off_copy_of_a_litematic_is_refused_and_nothing_is_written(self):
        data = litematic_bytes({"Main": litematic_region((2, 2, 2), [block("minecraft:air"), block("minecraft:stone")],
                                                         {(1, 1, 1): 1})})
        for length in range(len(data)):
            path = self.write("cut.litematic", data[:length])
            with self.subTest(length=length), self.assertRaises(ValueError):
                loadstruct.load_litematic(path)
        self.assertEqual(self.listing(), ["cut.litematic"])

    def test_a_damaged_litematic_never_leaks_a_low_level_exception(self):
        rng = random.Random(99)
        data = litematic_bytes({"Main": litematic_region((3, 3, 3), [block("minecraft:air"), block("minecraft:stone")],
                                                         {(1, 1, 1): 1})})
        for _ in range(300):
            damaged = bytearray(data)
            for _ in range(rng.randint(1, 4)):
                damaged[rng.randrange(len(damaged))] = rng.randrange(256)
            path = self.write("fuzz.litematic", bytes(damaged))
            try:
                loadstruct.load_litematic(path)
            except ValueError:
                pass                                     # a clear refusal is fine; so is a file that still reads


@needs_numpy
class BlueprintTests(FileTestCase):
    def test_sections_land_in_the_right_place_with_one_shared_palette(self):
        stone, oak = block("minecraft:stone"), block("minecraft:oak_planks")
        first = bp_section(0, 0, 0, [block("minecraft:air"), stone], {(3, 2, 1): 1, (15, 15, 15): 1})
        second = bp_section(1, 0, 0, [stone, oak, block("minecraft:air")], {(0, 0, 0): 1, (1, 0, 0): 0})
        arr, pal, meta = loadstruct.load_bp(self.write("a.bp", bp_bytes([first, second], name="Pair")))
        self.assertEqual(arr.shape, (32, 16, 16))
        self.assertEqual(sorted(pal), ["minecraft:air", "minecraft:oak_planks", "minecraft:stone"])
        self.assertEqual(len(set(pal)), 3)                           # a block state that two sections share has one id
        self.assertEqual(pal[int(arr[3][2][1])], "minecraft:stone")
        self.assertEqual(pal[int(arr[15][15][15])], "minecraft:stone")
        self.assertEqual(pal[int(arr[16][0][0])], "minecraft:oak_planks")
        self.assertEqual(pal[int(arr[17][0][0])], "minecraft:stone")
        self.assertEqual(pal[int(arr[0][0][0])], "minecraft:air")
        self.assertEqual(meta["name"], "Pair")
        self.assertEqual(meta["blocks"], 7)
        self.assertEqual(meta["dv"], 3955)
        self.assertEqual(meta["be"], [])

    def test_a_section_with_one_palette_entry_has_no_data(self):
        arr, pal, _ = loadstruct.load_bp(self.write("u.bp", bp_bytes([bp_section(0, 0, 0, [block("minecraft:stone")])])))
        self.assertEqual(pal, ["minecraft:stone"])
        self.assertTrue((arr == 0).all())

    def test_the_data_order_is_y_then_z_then_x(self):
        palette = [block("minecraft:air"), block("minecraft:stone")]
        arr = loadstruct.load_bp(self.write("o.bp", bp_bytes([bp_section(0, 0, 0, palette, {(5, 9, 2): 1})])))[0]
        self.assertEqual(int(arr.sum() - arr.size * arr.min()), 1)
        self.assertEqual(int(arr[5][9][2]), 1)

    def test_entries_do_not_span_two_longs(self):
        # 17 entries need 5 bits. A long holds 12 of them and the top 4 bits stay empty. Every cell here is entry 16
        # (binary 10000), so each long is written by hand and a reader that lets entries span reads other numbers.
        palette = [block("minecraft:block_%d" % i) for i in range(17)]
        longs = [to_signed(sum(16 << (5 * k) for k in range(12)))] * 342
        section = bp_section(0, 0, 0, palette)
        section["BlockStates"] = (COMPOUND, {"palette": (LIST, (COMPOUND, palette)), "data": (LONG_ARRAY, longs)})
        arr, pal, _ = loadstruct.load_bp(self.write("p.bp", bp_bytes([section])))
        self.assertEqual({pal[int(i)] for i in arr.ravel()}, {"minecraft:block_16"})

    def test_the_bit_width_is_at_least_four_and_follows_the_palette(self):
        for entries in (2, 3, 16, 17, 33):
            with self.subTest(entries=entries):
                palette = [block("minecraft:block_%d" % i) for i in range(entries)]
                cells = {(x, y, z): (x + y * 3 + z * 5) % entries for x in range(16) for y in range(16) for z in range(16)}
                arr, pal, _ = loadstruct.load_bp(self.write("w.bp", bp_bytes([bp_section(0, 0, 0, palette, cells)])))
                for x, y, z in ((0, 0, 0), (3, 4, 5), (15, 15, 15), (8, 1, 14)):
                    self.assertEqual(pal[int(arr[x][y][z])], "minecraft:block_%d" % cells[(x, y, z)], (entries, x, y, z))

    def test_negative_section_positions_and_gaps(self):
        palette = [block("minecraft:air"), block("minecraft:stone")]
        low = bp_section(-2, -1, 3, palette, {(0, 0, 0): 1})
        high = bp_section(-1, 1, 3, palette, {(15, 15, 15): 1})
        arr, pal, _ = loadstruct.load_bp(self.write("g.bp", bp_bytes([low, high])))
        self.assertEqual(arr.shape, (32, 48, 16))
        self.assertEqual(pal[int(arr[0][0][0])], "minecraft:stone")
        self.assertEqual(pal[int(arr[31][47][15])], "minecraft:stone")
        self.assertTrue((arr[16:32, 0:16] == -1).all())              # a section that is not in the file stays -1

    def test_structure_void_is_in_the_palette_as_any_other_block(self):
        palette = [block("minecraft:structure_void"), block("minecraft:stone")]
        arr, pal, _ = loadstruct.load_bp(self.write("v.bp", bp_bytes([bp_section(0, 0, 0, palette, {(1, 1, 1): 1})])))
        self.assertEqual(pal[int(arr[0][0][0])], "minecraft:structure_void")

    def test_a_blueprint_without_sections_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            loadstruct.load_bp(self.write("n.bp", bp_bytes([])))
        self.assertIn("no block sections", str(caught.exception))

    def test_a_section_with_an_empty_palette_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            loadstruct.load_bp(self.write("e.bp", bp_bytes([bp_section(0, 0, 0, [])])))
        self.assertIn("empty palette", str(caught.exception))

    def test_a_section_with_too_little_data_is_refused(self):
        section = bp_section(0, 0, 0, [block("minecraft:air"), block("minecraft:stone")])
        data = section["BlockStates"][1]["data"][1]
        section["BlockStates"][1]["data"] = (LONG_ARRAY, data[:-1])
        with self.assertRaises(ValueError) as caught:
            loadstruct.load_bp(self.write("s.bp", bp_bytes([section])))
        self.assertIn("too little block data", str(caught.exception))

    def test_a_palette_number_that_points_nowhere_is_refused(self):
        palette = [block("minecraft:block_%d" % i) for i in range(3)]       # four bits can hold numbers up to 15
        with self.assertRaises(ValueError) as caught:
            loadstruct.load_bp(self.write("o.bp", bp_bytes([bp_section(0, 0, 0, palette, {(2, 2, 2): 9})])))
        self.assertIn("does not exist", str(caught.exception))

    def test_two_sections_far_apart_do_not_allocate_a_huge_array(self):
        palette = [block("minecraft:air"), block("minecraft:stone")]
        sections = [bp_section(0, 0, 0, palette), bp_section(100_000, 0, 0, palette)]
        with self.assertRaises(ValueError) as caught:
            loadstruct.load_bp(self.write("far.bp", bp_bytes(sections)))
        self.assertIn("more than", str(caught.exception))

    def test_the_cell_limit_also_protects_blueprints(self):
        path = self.write("limit.bp", bp_bytes([bp_section(0, 0, 0, [block("minecraft:stone")])]))
        with mock.patch.object(loadstruct, "MAX_CELLS", 4095):
            with self.assertRaises(ValueError) as caught:
                loadstruct.load_bp(path)
        self.assertIn("more than", str(caught.exception))
        with mock.patch.object(loadstruct, "MAX_CELLS", 4096):
            self.assertEqual(loadstruct.load_bp(path)[0].shape, (16, 16, 16))

    def test_a_section_with_a_missing_part_is_refused(self):
        for missing in ("X", "BlockStates"):
            section = bp_section(0, 0, 0, [block("minecraft:air"), block("minecraft:stone")])
            del section[missing]
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                loadstruct.load_bp(self.write("m.bp", bp_bytes([section])))

    def test_a_blueprint_with_the_wrong_magic_is_refused_as_a_value_error(self):
        data = bytearray(bp_bytes([bp_section(0, 0, 0, [block("minecraft:stone")])]))
        data[1] ^= 0x01
        with self.assertRaises(ValueError):
            loadstruct.load_bp(self.write("w.bp", bytes(data)))

    def test_every_cut_off_copy_of_a_blueprint_is_refused_and_nothing_is_written(self):
        data = bp_bytes([bp_section(0, 0, 0, [block("minecraft:stone")])])
        for length in range(len(data)):
            path = self.write("cut.bp", data[:length])
            with self.subTest(length=length), self.assertRaises(ValueError):
                loadstruct.load_bp(path)
        self.assertEqual(self.listing(), ["cut.bp"])

    def test_a_damaged_blueprint_never_leaks_a_low_level_exception(self):
        rng = random.Random(100)
        palette = [block("minecraft:air"), block("minecraft:stone")]
        data = bp_bytes([bp_section(0, 0, 0, palette, {(1, 1, 1): 1})])
        for _ in range(300):
            damaged = bytearray(data)
            for _ in range(rng.randint(1, 4)):
                damaged[rng.randrange(len(damaged))] = rng.randrange(256)
            path = self.write("fuzz.bp", bytes(damaged))
            try:
                loadstruct.load_bp(path)
            except ValueError:
                pass


def varint_bytes(values: List[int]) -> bytes:
    """Sponge block data, written here without the loader's help: 7 bits per byte, low bits first."""
    out = bytearray()
    for value in values:
        while value >= 0x80:
            out.append((value & 0x7F) | 0x80)
            value >>= 7
        out.append(value)
    return bytes(out)


def schem_bytes(size, palette: List[str], cells=None, version: int = 2, data=None, drop_cells: int = 0) -> bytes:
    """A Sponge schematic. palette: block-state strings, numbered in order; cells: {(x, y, z): palette number}.
    The data order is (y*Length + z)*Width + x. Version 3 nests the blocks under "Blocks" and the whole file under
    "Schematic"; version 1 has no DataVersion."""
    cells = cells or {}
    sx, sy, sz = size
    values = [cells.get((x, y, z), 0) for y in range(sy) for z in range(sz) for x in range(sx)]
    if drop_cells:
        values = values[:-drop_cells]
    block_data = varint_bytes(values) if data is None else data
    pal = {text: (INT, i) for i, text in enumerate(palette)}
    signed = [n - 0x10000 if n > 0x7FFF else n for n in size]
    body = {"Version": (INT, version), "Width": (SHORT, signed[0]), "Height": (SHORT, signed[1]),
            "Length": (SHORT, signed[2]), "Offset": (INT_ARRAY, [0, 0, 0])}
    if version >= 2:
        body["DataVersion"] = (INT, 3955)
    if version == 3:
        body["Blocks"] = (COMPOUND, {"Palette": (COMPOUND, pal), "Data": (BYTE_ARRAY, block_data),
                                     "BlockEntities": (LIST, (COMPOUND, []))})
        return gzip.compress(nbt_document({"Schematic": (COMPOUND, body)}))
    body.update({"PaletteMax": (INT, len(palette)), "Palette": (COMPOUND, pal), "BlockData": (BYTE_ARRAY, block_data),
                 "BlockEntities": (LIST, (COMPOUND, []))})
    return gzip.compress(bytes([COMPOUND]) + _text("Schematic") + nbt_payload(COMPOUND, body))


def structure_bytes(size, palette, blocks, variants: int = 0) -> bytes:
    """A vanilla structure file. blocks: [((x, y, z), palette number)] or ready block compounds."""
    entries = []
    for item in blocks:
        if isinstance(item, dict):
            entries.append(item)
        else:
            (x, y, z), number = item
            entries.append({"pos": (LIST, (INT, [x, y, z])), "state": (INT, number)})
    root = {"DataVersion": (INT, 3955), "size": (LIST, (INT, list(size))),
            "blocks": (LIST, (COMPOUND, entries)), "entities": (LIST, (COMPOUND, []))}
    if variants:
        root["palettes"] = (LIST, (LIST, [(COMPOUND, palette)] * variants))
    else:
        root["palette"] = (LIST, (COMPOUND, palette))
    return gzip.compress(nbt_document(root))


@needs_numpy
class SchemTests(FileTestCase):
    def test_a_version_2_file_is_read_cell_by_cell(self):
        cells = {(0, 0, 0): 1, (2, 1, 3): 2, (1, 0, 3): 1}
        path = self.write("a.schem", schem_bytes((3, 2, 4), ["minecraft:air", "minecraft:stone",
                                                             "minecraft:oak_stairs[half=bottom,facing=east]"], cells))
        arr, pal, meta = loadstruct.load_schem(path)
        self.assertEqual(arr.shape, (3, 2, 4))
        self.assertEqual(pal, ["minecraft:air", "minecraft:stone", "minecraft:oak_stairs[facing=east,half=bottom]"])
        for x in range(3):
            for y in range(2):
                for z in range(4):
                    self.assertEqual(int(arr[x, y, z]), cells.get((x, y, z), 0), (x, y, z))
        self.assertEqual(meta["size"], (3, 2, 4))
        self.assertEqual(meta["dv"], 3955)
        self.assertEqual(meta["version"], 2)

    def test_versions_1_and_3_are_read_too(self):
        for version in (1, 3):
            with self.subTest(version=version):
                path = self.write("v%d.schem" % version, schem_bytes((2, 1, 1), ["minecraft:air", "stone"], {(1, 0, 0): 1},
                                                                       version=version))
                arr, pal, meta = loadstruct.load_schem(path)
                self.assertEqual(pal, ["minecraft:air", "minecraft:stone"])
                self.assertEqual(arr[:, 0, 0].tolist(), [0, 1])
                self.assertEqual(meta["version"], version)

    def test_palette_numbers_above_127_take_two_bytes(self):
        palette = ["minecraft:air"] + ["minecraft:test_%d" % i for i in range(1, 300)]
        cells = {(x, 0, 0): x for x in range(300)}
        arr, pal, _ = loadstruct.load_schem(self.write("big.schem", schem_bytes((300, 1, 1), palette, cells)))
        self.assertEqual(arr[:, 0, 0].tolist(), list(range(300)))
        self.assertEqual(pal[299], "minecraft:test_299")

    def test_a_side_longer_than_32767_is_read_as_unsigned(self):
        arr, _, meta = loadstruct.load_schem(self.write("long.schem", schem_bytes((40000, 1, 1), ["minecraft:stone"])))
        self.assertEqual(meta["size"], (40000, 1, 1))
        self.assertEqual(arr.shape, (40000, 1, 1))

    def test_damaged_block_data_is_refused_with_a_reason(self):
        cases = (
            ("short", schem_bytes((2, 2, 2), ["minecraft:air", "minecraft:stone"], drop_cells=1), "needs 8"),
            ("long", schem_bytes((1, 1, 1), ["minecraft:air"], data=b"\x00\x00"), "needs 1"),
            ("cut", schem_bytes((1, 1, 1), ["minecraft:air"], data=b"\x80"), "cut short"),
            ("huge", schem_bytes((1, 1, 1), ["minecraft:air"], data=b"\xff\xff\xff\xff\xff\x01"), "too large"),
            ("nowhere", schem_bytes((1, 1, 1), ["minecraft:air"], data=b"\x05"), "does not exist"),
            ("many", schem_bytes((1, 1, 1), ["minecraft:air"], data=b"\x80\x01\x00"), "more entries"),
        )
        for name, data, words in cases:
            with self.subTest(name), self.assertRaises(ValueError) as caught:
                loadstruct.load_schem(self.write(name + ".schem", data))
            self.assertIn(words, str(caught.exception))

    def test_a_broken_palette_is_refused(self):
        twice = {"Version": (INT, 2), "Width": (SHORT, 1), "Height": (SHORT, 1), "Length": (SHORT, 1),
                 "Palette": (COMPOUND, {"minecraft:air": (INT, 0), "minecraft:stone": (INT, 0)}),
                 "BlockData": (BYTE_ARRAY, b"\x00")}
        for name, data, words in (
                ("twice", gzip.compress(nbt_document(twice)), "each used once"),
                ("empty", schem_bytes((1, 1, 1), [], data=b""), "palette is empty"),
                ("bad state", schem_bytes((1, 1, 1), ["minecraft:stone[facing"]), "not a valid block state"),
                ("version", schem_bytes((1, 1, 1), ["minecraft:air"], version=4), "versions 1, 2 and 3")):
            with self.subTest(name), self.assertRaises(ValueError) as caught:
                loadstruct.load_schem(self.write("p.schem", data))
            self.assertIn(words, str(caught.exception))

    def test_a_file_without_blocks_is_a_plain_error(self):
        with self.assertRaises(ValueError) as caught:
            loadstruct.load_schem(self.write("x.schem", gzip.compress(nbt_document({"Version": (INT, 2)}))))
        self.assertIn("valid .schem", str(caught.exception))

    def test_a_size_beyond_the_limit_is_refused_before_reading_the_data(self):
        data = schem_bytes((1, 1, 1), ["minecraft:air"])
        with mock.patch.object(loadstruct, "MAX_CELLS", 0), self.assertRaises(ValueError) as caught:
            loadstruct.load_schem(self.write("big.schem", data))
        self.assertIn("more than", str(caught.exception))

    def test_random_damage_never_leaks_a_low_level_exception(self):
        rng = random.Random(7)
        data = gzip.decompress(schem_bytes((3, 2, 2), ["minecraft:air", "minecraft:stone"], {(1, 1, 1): 1}))
        for _ in range(300):
            damaged = bytearray(data)
            for _ in range(rng.randint(1, 4)):
                damaged[rng.randrange(len(damaged))] = rng.randrange(256)
            try:
                loadstruct.load_schem(self.write("fuzz.schem", bytes(damaged)))
            except ValueError:
                pass


@needs_numpy
class StructureNbtTests(FileTestCase):
    def test_listed_blocks_are_read_and_the_rest_is_no_block(self):
        palette = [block("minecraft:air"), block("minecraft:stone"), block("minecraft:oak_log", axis="y")]
        path = self.write("s.nbt", structure_bytes((2, 3, 2), palette, [((0, 0, 0), 1), ((1, 2, 1), 2), ((1, 0, 0), 0)]))
        arr, pal, meta = loadstruct.load_nbt(path)
        self.assertEqual(pal, ["minecraft:air", "minecraft:stone", "minecraft:oak_log[axis=y]"])
        self.assertEqual(arr.shape, (2, 3, 2))
        self.assertEqual(int(arr[0, 0, 0]), 1)
        self.assertEqual(int(arr[1, 2, 1]), 2)
        self.assertEqual(int(arr[1, 0, 0]), 0)
        self.assertEqual(int((arr == -1).sum()), 9)
        self.assertEqual(meta["dv"], 3955)
        self.assertEqual(meta["palettes"], 1)

    def test_a_structure_with_variants_reads_the_first_palette(self):
        path = self.write("v.nbt", structure_bytes((1, 1, 1), [block("minecraft:stone")], [((0, 0, 0), 0)], variants=3))
        arr, pal, meta = loadstruct.load_nbt(path)
        self.assertEqual(pal, ["minecraft:stone"])
        self.assertEqual(meta["palettes"], 3)

    def test_block_entities_are_kept_in_the_report(self):
        chest = {"pos": (LIST, (INT, [0, 0, 0])), "state": (INT, 0), "nbt": (COMPOUND, {"id": (STRING, "minecraft:chest")})}
        _, _, meta = loadstruct.load_nbt(self.write("c.nbt", structure_bytes((1, 1, 1), [block("minecraft:chest")], [chest])))
        self.assertEqual(len(meta["tiles"]), 1)

    def test_damaged_files_are_refused_with_a_reason(self):
        stone = [block("minecraft:stone")]
        bad_pos = {"pos": (LIST, (INT, [0, 0])), "state": (INT, 0)}
        cases = (
            ("outside", structure_bytes((1, 1, 1), stone, [((1, 0, 0), 0)]), "outside the structure"),
            ("nowhere", structure_bytes((1, 1, 1), stone, [((0, 0, 0), 4)]), "does not exist"),
            ("position", structure_bytes((1, 1, 1), stone, [bad_pos]), "three whole numbers"),
            ("no palette", structure_bytes((1, 1, 1), [], []), "palette is empty"),
            ("no palette key", gzip.compress(nbt_document({"size": (LIST, (INT, [1, 1, 1])),
                                                           "blocks": (LIST, (COMPOUND, []))})), "valid .nbt"),
            ("no variants", gzip.compress(nbt_document({"size": (LIST, (INT, [1, 1, 1])), "palettes": (LIST, (LIST, [])),
                                                        "blocks": (LIST, (COMPOUND, []))})), "no palette"),
            ("size", gzip.compress(nbt_document({"size": (LIST, (INT, [1, -1, 1])), "palette": (LIST, (COMPOUND, stone)),
                                                 "blocks": (LIST, (COMPOUND, []))})), "0 or more"),
        )
        for name, data, words in cases:
            with self.subTest(name), self.assertRaises(ValueError) as caught:
                loadstruct.load_nbt(self.write(name + ".nbt", data))
            self.assertIn(words, str(caught.exception))

    def test_random_damage_never_leaks_a_low_level_exception(self):
        rng = random.Random(8)
        data = gzip.decompress(structure_bytes((2, 2, 2), [block("minecraft:stone")], [((1, 1, 1), 0)]))
        for _ in range(300):
            damaged = bytearray(data)
            for _ in range(rng.randint(1, 4)):
                damaged[rng.randrange(len(damaged))] = rng.randrange(256)
            try:
                loadstruct.load_nbt(self.write("fuzz.nbt", bytes(damaged)))
            except ValueError:
                pass

    def test_the_report_runs_on_both_new_formats(self):
        nbt = self.write("r.nbt", structure_bytes((2, 1, 1), [block("minecraft:stone")], [((0, 0, 0), 0)]))
        schem = self.write("r.schem", schem_bytes((2, 1, 1), ["minecraft:air", "minecraft:stone"], {(0, 0, 0): 1}))
        for path in (nbt, schem):
            with self.subTest(path=os.path.basename(path)):
                self.assertIn("non-air 1", run_report(path))


@needs_numpy
class LoadAnyTests(FileTestCase):
    def good_litematic(self) -> bytes:
        return litematic_bytes({"Main": litematic_region((1, 1, 1), [block("minecraft:stone")])})

    def test_the_extension_picks_the_reader_and_ignores_case(self):
        for name in ("a.litematic", "A.LITEMATIC", "b.Litematic"):
            with self.subTest(name=name):
                self.assertEqual(loadstruct.load_any(self.write(name, self.good_litematic()))[1], ["minecraft:stone"])
        bp = bp_bytes([bp_section(0, 0, 0, [block("minecraft:stone")])])
        for name in ("a.bp", "A.BP"):
            with self.subTest(name=name):
                self.assertEqual(loadstruct.load_any(self.write(name, bp))[1], ["minecraft:stone"])
        schem = schem_bytes((1, 1, 1), ["minecraft:stone"])
        for name in ("a.schem", "A.SCHEM"):
            with self.subTest(name=name):
                self.assertEqual(loadstruct.load_any(self.write(name, schem))[1], ["minecraft:stone"])
        nbt = structure_bytes((1, 1, 1), [block("minecraft:stone")], [((0, 0, 0), 0)])
        for name in ("a.nbt", "A.Nbt"):
            with self.subTest(name=name):
                self.assertEqual(loadstruct.load_any(self.write(name, nbt))[1], ["minecraft:stone"])

    def test_other_formats_are_refused_without_touching_the_disk(self):
        for name in ("house", "house.litematic.bak", "house.mcstructure", "house.schematic", "house.nbt.gz"):
            with self.subTest(name=name), self.assertRaises(ValueError) as caught:
                loadstruct.load_any("/definitely/not/here/" + name)
            self.assertIn("only .litematic, .bp, .schem and .nbt", str(caught.exception))
            self.assertIn(name, str(caught.exception))
            self.assertNotIn("/definitely", str(caught.exception))

    def test_a_missing_file_is_a_file_error(self):
        with self.assertRaises(OSError):
            loadstruct.load_any(str(self.dir / "missing.litematic"))

    def test_a_text_file_with_a_build_extension_is_refused(self):
        for name in ("fake.litematic", "fake.bp", "fake.schem", "fake.nbt"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                loadstruct.load_any(self.write(name, "this is not a build"))


@needs_numpy
class RotationRecipeTests(QuickFailureCase):
    """The skill says: rotate the array with arr[:, :, ::-1].transpose(2, 1, 0) and the palette with j2b.rotate.
    Both have to turn the same way, or a rotated build would have its stairs facing the wrong direction."""

    @staticmethod
    def turn(arr):
        return arr[:, :, ::-1].transpose(2, 1, 0)

    def test_the_array_turns_clockwise_like_the_states(self):
        sides = {"north": (2, 0, 0), "east": (4, 0, 2), "south": (2, 0, 4), "west": (0, 0, 2)}   # the middle of a 5x1x5 side
        clockwise = {"north": "east", "east": "south", "south": "west", "west": "north"}
        for side, (x, y, z) in sides.items():
            arr = np.zeros((5, 1, 5), dtype=np.int32)
            arr[x, y, z] = 1
            turned = self.turn(arr)
            nx, ny, nz = (int(v[0]) for v in np.nonzero(turned))
            found = {(2, 0, 0): "north", (4, 0, 2): "east", (2, 0, 4): "south", (0, 0, 2): "west"}[(nx, ny, nz)]
            with self.subTest(side=side):
                self.assertEqual(found, clockwise[side])
                self.assertEqual(j2b.rotate(state("oak_stairs", facing=side), 1),
                                 "minecraft:oak_stairs[facing=%s]" % clockwise[side])

    def test_the_array_changes_shape_and_four_turns_are_the_identity(self):
        arr = np.arange(3 * 2 * 4).reshape(3, 2, 4)
        once = self.turn(arr)
        self.assertEqual(once.shape, (4, 2, 3))
        again = arr
        for _ in range(4):
            again = self.turn(again)
        self.assertTrue((again == arr).all())

    def test_a_corner_moves_with_its_sides(self):
        arr = np.zeros((3, 2, 4), dtype=np.int32)
        arr[2, 1, 0] = 1                                   # east and north
        nx, ny, nz = (int(v[0]) for v in np.nonzero(self.turn(arr)))
        self.assertEqual((nx, ny, nz), (3, 1, 2))          # east and south: north became east, east became south


# ------------------------------------------------------------------------------------------ the report
def faces_of(cells, size):
    """The six face-solidity numbers of the box that holds `cells`, worked out without numpy."""
    xs = [c[0] for c in cells]
    ys = [c[1] for c in cells]
    zs = [c[2] for c in cells]
    lo = (min(xs), min(ys), min(zs))
    hi = (max(xs), max(ys), max(zs))
    dims = [hi[i] - lo[i] + 1 for i in range(3)]

    def share(axis, value):
        others = [dims[i] for i in range(3) if i != axis]
        return sum(1 for c in cells if c[axis] == value) / (others[0] * others[1])

    return [share(0, lo[0]), share(0, hi[0]), share(2, lo[2]), share(2, hi[2]), share(1, lo[1]), share(1, hi[1])]


def run_report(path, png=None, known=None) -> str:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        analyze_structure.main(path, png, known)
    return out.getvalue()


@needs_numpy
class AnalyzeStructureTests(FileTestCase):
    def setUp(self) -> None:
        super().setUp()
        saved = set(j2b.KNOWN)
        self.addCleanup(lambda: (j2b.KNOWN.clear(), j2b.KNOWN.update(saved)))

    def house(self):
        """A 4x3x4 build: 22 stone, 2 torches, 3 oak doors and 1 double oak slab (28 blocks), the rest is air."""
        palette = [block("minecraft:air"), block("minecraft:stone"), block("minecraft:torch"),
                   block("minecraft:oak_door", half="lower"), block("minecraft:oak_slab", type="double")]
        cells = {}
        for x in range(4):
            for z in range(4):
                cells[(x, 0, z)] = 1
        for cell in ((0, 1, 0), (3, 1, 0), (0, 1, 3), (3, 1, 3), (1, 1, 1), (2, 1, 1)):
            cells[cell] = 1
        cells[(1, 1, 0)] = cells[(2, 1, 0)] = 2
        cells[(1, 1, 3)] = cells[(2, 1, 3)] = cells[(1, 2, 3)] = 3
        cells[(0, 2, 0)] = 4
        return self.write("house.litematic", litematic_bytes({"Main": litematic_region((4, 3, 4), palette, cells)})), cells

    def test_the_report_counts_exact_replaced_and_skipped_blocks(self):
        path, _ = self.house()
        out = run_report(path)
        self.assertIn("array (4, 3, 4) | content bbox (4, 3, 4) at offset (0, 0, 0) | y-range 0..2 | non-air 28", out)
        self.assertIn("translated 25 (89.29%)", out)
        self.assertIn("exact 23 (82.14%)", out)
        self.assertIn("replaced by look-alikes 2 (7.14%) {'torch': 2}", out)
        self.assertIn("skipped 3 (10.71%): {'oak_door': 3}", out)

    def test_exact_replaced_and_skipped_add_up_to_the_whole_build(self):
        path, _ = self.house()
        out = run_report(path)
        exact, replaced, skipped = (int(re.search(pattern, out).group(1)) for pattern in
                                    (r"exact (\d+)", r"look-alikes (\d+)", r"skipped (\d+)"))
        self.assertEqual(exact + replaced + skipped, 28)

    def test_face_solidity_is_the_share_of_blocks_on_each_face(self):
        path, cells = self.house()
        out = run_report(path)
        found = [float(v) for v in re.search(
            r"-x ([\d.]+) \+x ([\d.]+) -z ([\d.]+) \+z ([\d.]+) bottom ([\d.]+) top ([\d.]+)", out).groups()]
        for got, wanted in zip(found, faces_of(list(cells), (4, 3, 4))):
            self.assertAlmostEqual(got, wanted, delta=0.006)

    def test_the_box_is_measured_around_the_blocks_and_not_the_array(self):
        palette = [block("minecraft:air"), block("minecraft:stone")]
        cells = {(x, y, z): 1 for x in (1, 2) for y in (2, 3) for z in (3, 4)}
        path = self.write("cube.litematic", litematic_bytes({"Main": litematic_region((6, 6, 6), palette, cells)}))
        out = run_report(path)
        self.assertIn("array (6, 6, 6) | content bbox (2, 2, 2) at offset (1, 2, 3) | y-range 2..3 | non-air 8", out)
        self.assertNotIn("np.int", out)                     # numpy 2 would print np.int64(1) for a tuple of its numbers
        self.assertIn("-x 1.00 +x 1.00 -z 1.00 +z 1.00 bottom 1.00 top 1.00", out)

    def test_an_open_face_shows_up_as_low_solidity(self):
        palette = [block("minecraft:air"), block("minecraft:stone")]
        cells = {(x, y, z): 1 for x in range(3) for y in range(3) for z in range(3) if x > 0}
        cells.update({(0, 0, z): 1 for z in range(3)})      # the -x face keeps only its bottom row
        path = self.write("cut.litematic", litematic_bytes({"Main": litematic_region((3, 3, 3), palette, cells)}))
        out = run_report(path)
        self.assertIn("-x 0.33", out)
        self.assertIn("+x 1.00", out)

    def test_air_kinds_do_not_count_as_blocks(self):
        palette = [block("minecraft:air"), block("minecraft:cave_air"), block("minecraft:void_air"),
                   block("minecraft:structure_void"), block("minecraft:stone")]
        cells = {(0, 0, 0): 4, (1, 0, 0): 1, (0, 1, 0): 2, (1, 1, 0): 3}
        path = self.write("air.litematic", litematic_bytes({"Main": litematic_region((2, 2, 1), palette, cells)}))
        self.assertIn("non-air 1", run_report(path))

    def test_a_blueprint_with_structure_void_reports_like_a_litematic(self):
        palette = [block("minecraft:structure_void"), block("minecraft:stone"), block("minecraft:torch")]
        section = bp_section(0, 0, 0, palette, {(1, 1, 1): 1, (2, 1, 1): 1, (3, 1, 1): 2})
        out = run_report(self.write("b.bp", bp_bytes([section])))
        self.assertIn("non-air 3", out)
        self.assertIn("replaced by look-alikes 1 (33.33%) {'torch': 1}", out)

    def test_a_structure_without_blocks_is_refused_with_a_clear_message(self):
        path = self.write("air.litematic", litematic_bytes(
            {"Main": litematic_region((3, 3, 3), [block("minecraft:air")])}))
        with self.assertRaises(ValueError) as caught:
            run_report(path)
        self.assertIn("no blocks", str(caught.exception))

    def test_without_a_names_file_the_names_are_reported_as_not_checked(self):
        path, _ = self.house()
        out = run_report(path)
        self.assertIn("names outside the verified set: not checked", out)
        self.assertNotIn("'stone'", out.split("names outside")[1])

    def test_with_a_names_file_unknown_names_are_listed(self):
        path, _ = self.house()
        known = self.write("known.txt", "minecraft:stone\noak_planks\n")
        out = run_report(path, known=known)
        self.assertIn("names outside the verified set: {'sea_lantern': 2}", out)

    def test_a_names_file_that_covers_everything_leaves_the_list_empty(self):
        path, _ = self.house()
        known = self.write("known.txt", "stone sea_lantern oak_planks")
        self.assertIn("names outside the verified set: {}", run_report(path, known=known))

    def test_a_missing_names_file_is_a_file_error(self):
        path, _ = self.house()
        with self.assertRaises(OSError):
            run_report(path, known=str(self.dir / "missing.txt"))

    def test_the_colour_of_a_block_is_stable(self):
        self.assertEqual(analyze_structure.colour("gold_block"), (240, 200, 60))
        self.assertEqual(analyze_structure.colour("stone_bricks"), (120, 120, 120))
        self.assertEqual(analyze_structure.colour("some_unlisted_block"), analyze_structure.colour("some_unlisted_block"))
        for name in ("some_unlisted_block", "another_one", "x"):
            self.assertTrue(all(70 <= c < 210 for c in analyze_structure.colour(name)), name)

    @needs_pillow
    def test_the_png_sheet_has_four_elevations(self):
        path, _ = self.house()
        sheet = str(self.dir / "sheet.png")
        out = run_report(path, png=sheet)
        self.assertIn("wrote", out)
        with Image.open(sheet) as image:
            self.assertEqual(image.size, (850, 850))
            colours = image.convert("RGB").getcolors(maxcolors=100000)
        self.assertGreater(len(colours), 3)                  # more than the background and one block colour

    def test_without_pillow_the_report_still_prints_and_says_what_is_missing(self):
        path, _ = self.house()
        sheet = str(self.dir / "sheet.png")
        with mock.patch.dict(sys.modules, {"PIL": None}):
            out = run_report(path, png=sheet)
        self.assertIn("translated 25", out)
        self.assertIn("needs the Pillow package", out)
        self.assertFalse(os.path.exists(sheet))


@needs_numpy
class CommandLineTests(FileTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.good = self.write("a.litematic", litematic_bytes({"Main": litematic_region(
            (2, 2, 2), [block("minecraft:air"), block("minecraft:stone")], {(0, 0, 0): 1, (1, 1, 1): 1})}))

    def run_script(self, *args):
        return subprocess.run([sys.executable, "-I", "-B", str(SCRIPTS / "analyze_structure.py"), *args],
                              capture_output=True, text=True, timeout=120)

    def test_a_good_file_prints_the_report_and_exits_with_zero(self):
        done = self.run_script(self.good)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("translated 2", done.stdout)

    def test_a_damaged_file_gives_one_line_and_exit_code_one(self):
        bad = self.write("bad.litematic", gzip.compress(nbt_document({"x": (INT, 1)})))
        done = self.run_script(bad)
        self.assertEqual(done.returncode, 1)
        self.assertTrue(done.stderr.startswith("error:"), done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_an_unsupported_format_and_a_missing_file_give_one_line_too(self):
        for path in (str(self.dir / "house.schematic"), str(self.dir / "missing.litematic")):
            with self.subTest(path=path):
                done = self.run_script(path)
                self.assertEqual(done.returncode, 1)
                self.assertTrue(done.stderr.startswith("error:"), done.stderr)
                self.assertNotIn("Traceback", done.stderr)

    def test_no_arguments_print_the_usage(self):
        done = self.run_script()
        self.assertEqual(done.returncode, 2)
        self.assertIn("usage:", done.stderr)

    def test_cli_function_exits_with_the_error_text(self):
        with self.assertRaises(SystemExit) as caught:
            analyze_structure.cli([str(self.dir / "house.mcstructure")])
        self.assertTrue(str(caught.exception.code).startswith("error: cannot read"))

    def test_the_script_writes_nothing_next_to_the_build(self):
        before = self.listing()
        self.run_script(self.good)
        self.assertEqual(self.listing(), before)


class SkillPageTests(QuickFailureCase):
    """The skill page makes promises about the scripts. Each one is checked here."""

    def setUp(self) -> None:
        self.text = SKILL_MD.read_text(encoding="utf-8")

    def test_the_page_says_that_only_single_region_litematic_files_are_read(self):
        self.assertIn("single region", self.text)

    @needs_numpy
    def test_that_promise_is_kept(self):
        region = litematic_region((1, 1, 1), [block("minecraft:stone")])
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "two.litematic")
            with open(path, "wb") as handle:
                handle.write(litematic_bytes({"A": region, "B": region}))
            with self.assertRaises(ValueError):
                loadstruct.load_litematic(path)

    def test_the_page_names_the_packages_the_scripts_need(self):
        self.assertIn("numpy", self.text)
        self.assertIn("Pillow", self.text)

    def test_the_page_says_that_a_damaged_file_stops_with_an_error(self):
        self.assertIn("damaged", self.text)


class NoCacheFolderTests(QuickFailureCase):
    def test_loading_the_scripts_leaves_no_cache_folder_in_the_skill(self):
        # A cache folder inside skills/ fails the skill checks, and it would be published with the skill. This test
        # looks at the folder directly, so it does not depend on which test runs before the skill check.
        self.assertTrue(CACHE_EXISTED or not CACHE_FOLDER.exists(), "loading the scripts created " + str(CACHE_FOLDER))


class PackageAvailabilityTests(QuickFailureCase):
    def test_numpy_is_installed_when_the_job_requires_it(self):
        if REQUIRE_NUMPY:
            self.assertTrue(HAS_NUMPY, "BLOCKRAP_REQUIRE_NUMPY=1 but numpy cannot be imported")

    def test_pillow_is_installed_when_the_job_requires_it(self):
        if REQUIRE_PILLOW:
            self.assertTrue(HAS_PILLOW, "BLOCKRAP_REQUIRE_PILLOW=1 but Pillow cannot be imported")


if __name__ == "__main__":
    unittest.main()
