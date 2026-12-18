"""Tests for blockrap/structure.py and the `blockrap structure` command.

The files are read back with the NBT reader of the import skill (`jnbt.py`), which was written separately from the
writer, so the two check each other. The Sponge block data is decoded here by hand. When numpy is installed, every
file is also read back with the import skill's own loaders (`loadstruct.py`), cell by cell.
"""
from __future__ import annotations

import contextlib
import gzip
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Tuple
from unittest import mock

from blockrap import cli, structure
from blockrap.blueprint import Blueprint, BlueprintError, build
from blockrap.examples import EXAMPLES, example_json
from tests.quickfail import QuickFailureCase
from tests.scripthelp import no_bytecode

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "blockrap-bedrock-import" / "scripts"

try:
    import numpy  # noqa: F401 - only checked for
    HAS_NUMPY = True
except ImportError:  # the read-back tests with the import loaders are skipped
    HAS_NUMPY = False
REQUIRE_NUMPY = os.environ.get("BLOCKRAP_REQUIRE_NUMPY") == "1"
needs_numpy = unittest.skipUnless(HAS_NUMPY, "numpy is not installed")

# The import scripts import each other by plain name (`import jnbt`). setUpModule and tearDownModule put back
# whatever those names and sys.path held before.
jnbt = loadstruct = None
_saved: Dict[str, object] = {}
_LOADED = ("jnbt", "loadstruct")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, str(SCRIPTS / (name + ".py")))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    with no_bytecode():
        spec.loader.exec_module(module)
    return module


def setUpModule() -> None:
    global jnbt, loadstruct
    _saved["path"] = list(sys.path)
    _saved["modules"] = {name: sys.modules.pop(name, None) for name in _LOADED}
    jnbt = _load("jnbt")
    if HAS_NUMPY:
        loadstruct = _load("loadstruct")


def tearDownModule() -> None:
    sys.path[:] = _saved["path"]
    for name, module in _saved["modules"].items():
        if module is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = module


def bp(steps, palette=None, name="t") -> Blueprint:
    data = {"schema": "blockrap/1", "name": name, "steps": steps}
    if palette:
        data["palette"] = palette
    return build(data)


def read_nbt(data: bytes) -> Tuple[str, dict]:
    """(root name, root compound), read with the import skill's reader."""
    return jnbt.JR(gzip.decompress(data)).root()


def decode_varints(data: bytes) -> List[int]:
    out, value, shift = [], 0, 0
    for byte in data:
        value |= (byte & 0x7F) << shift
        if byte & 0x80:
            shift += 7
        else:
            out.append(value)
            value, shift = 0, 0
    return out


def nbt_cells(root: dict) -> Dict[Tuple[int, int, int], str]:
    names = []
    for entry in root["palette"]:
        props = entry.get("Properties", {})
        names.append(entry["Name"] + ("[%s]" % ",".join("%s=%s" % (k, props[k]) for k in sorted(props)) if props else ""))
    return {tuple(b["pos"]): names[b["state"]] for b in root["blocks"]}


def schem_cells(root: dict) -> Dict[Tuple[int, int, int], str]:
    names = {i: text for text, i in root["Palette"].items()}
    w, h, l = root["Width"] & 0xFFFF, root["Height"] & 0xFFFF, root["Length"] & 0xFFFF
    ids = decode_varints(root["BlockData"])
    assert len(ids) == w * h * l, "the block data does not fit the size"
    return {(x, y, z): names[ids[(y * l + z) * w + x]] for y in range(h) for z in range(l) for x in range(w)}


SMALL = [
    {"op": "fill", "from": [-1, 0, -2], "to": [1, 0, 0], "block": "stone"},
    {"op": "set", "at": [0, 0, -1], "block": "oak_stairs[facing=east, half=bottom]"},
    {"op": "clear", "from": [1, 0, 0], "to": [1, 0, 0]},
    {"op": "set", "at": [0, 2, 0], "block": "minecraft:glass"},
]


class ParseBlockTests(QuickFailureCase):
    def test_the_namespace_is_added_and_states_are_read(self):
        self.assertEqual(structure.parse_block("stone"), ("minecraft:stone", {}))
        self.assertEqual(structure.parse_block("minecraft:oak_log[axis=y]"), ("minecraft:oak_log", {"axis": "y"}))
        self.assertEqual(structure.parse_block("oak_stairs [facing=east, half=top]"),
                         ("minecraft:oak_stairs", {"facing": "east", "half": "top"}))
        self.assertEqual(structure.parse_block("mymod:lamp[]"), ("mymod:lamp", {}))

    def test_the_canonical_text_sorts_the_states(self):
        self.assertEqual(structure.state_text("minecraft:oak_stairs", {"half": "top", "facing": "east"}),
                         "minecraft:oak_stairs[facing=east,half=top]")
        self.assertEqual(structure.state_text("minecraft:stone", {}), "minecraft:stone")

    def test_bedrock_state_syntax_is_refused_with_a_hint(self):
        with self.assertRaises(BlueprintError) as caught:
            structure.parse_block('stone_stairs["weirdo_direction"=0]')
        self.assertIn("Bedrock state syntax", str(caught.exception))
        self.assertIn("'java' value", str(caught.exception))

    def test_broken_states_are_refused(self):
        for text, words in (("stone[facing]", "[name=value"), ("stone[a=b,,c=d]", "[name=value"),
                            ("stone[a=b,a=c]", "given twice"), ("stone[a=b", "closing")):
            with self.subTest(text), self.assertRaises(BlueprintError) as caught:
                structure.parse_block(text)
            self.assertIn(words, str(caught.exception))


class VoxelizeTests(QuickFailureCase):
    def cells(self, vox) -> Dict[Tuple[int, int, int], str]:
        sx, sy, sz = vox.size
        out = {}
        for y in range(sy):
            for z in range(sz):
                for x in range(sx):
                    v = vox.cells[vox.index(x, y, z)]
                    if v != structure.UNSET:
                        out[(x, y, z)] = structure.state_text(*vox.palette[v])
        return out

    def test_size_and_origin_follow_the_box_around_the_steps(self):
        vox = structure.voxelize(bp(SMALL))
        self.assertEqual(vox.size, (3, 3, 3))
        self.assertEqual(vox.origin, (-1, 0, -2))

    def test_steps_run_in_order_and_untouched_cells_stay_unset(self):
        cells = self.cells(structure.voxelize(bp(SMALL)))
        self.assertEqual(cells[(1, 0, 1)], "minecraft:oak_stairs[facing=east,half=bottom]")
        self.assertEqual(cells[(2, 0, 2)], "minecraft:air")          # cleared after the fill
        self.assertEqual(cells[(0, 0, 0)], "minecraft:stone")
        self.assertEqual(cells[(1, 2, 2)], "minecraft:glass")
        self.assertNotIn((1, 1, 1), cells)
        self.assertEqual(len(cells), 10)

    def test_keep_fills_only_air_and_untouched_cells(self):
        vox = structure.voxelize(bp([
            {"op": "set", "at": [0, 0, 0], "block": "stone"},
            {"op": "set", "at": [1, 0, 0], "block": "air"},
            {"op": "fill", "from": [0, 0, 0], "to": [2, 0, 0], "block": "dirt", "keep": True},
        ]))
        self.assertEqual([v for _, v in sorted(self.cells(vox).items())],
                         ["minecraft:stone", "minecraft:dirt", "minecraft:dirt"])

    def test_replace_matches_the_name_and_only_the_states_it_names(self):
        vox = structure.voxelize(bp([
            {"op": "set", "at": [0, 0, 0], "block": "oak_log[axis=y]"},
            {"op": "set", "at": [1, 0, 0], "block": "oak_log[axis=x]"},
            {"op": "set", "at": [2, 0, 0], "block": "stone"},
            {"op": "fill", "from": [0, 0, 0], "to": [3, 0, 0], "block": "glass", "replace": "oak_log[axis=x]"},
            {"op": "fill", "from": [0, 0, 0], "to": [3, 0, 0], "block": "dirt", "replace": "minecraft:oak_log"},
        ]))
        self.assertEqual([v for _, v in sorted(self.cells(vox).items())],
                         ["minecraft:dirt", "minecraft:glass", "minecraft:stone"])

    def test_replacing_air_also_fills_untouched_cells(self):
        vox = structure.voxelize(bp([
            {"op": "set", "at": [0, 0, 0], "block": "stone"},
            {"op": "set", "at": [2, 0, 0], "block": "stone"},
            {"op": "fill", "from": [0, 0, 0], "to": [2, 0, 0], "block": "glass", "replace": "air"},
        ]))
        self.assertEqual(self.cells(vox)[(1, 0, 0)], "minecraft:glass")

    def test_a_per_edition_palette_uses_the_java_value(self):
        vox = structure.voxelize(bp([{"op": "set", "at": [0, 0, 0], "block": "wall"}],
                                    palette={"wall": {"java": "bricks", "bedrock": "brick_block"}}))
        self.assertEqual(self.cells(vox), {(0, 0, 0): "minecraft:bricks"})
        with self.assertRaises(BlueprintError) as caught:
            structure.voxelize(bp([{"op": "set", "at": [0, 0, 0], "block": "wall"}],
                                  palette={"wall": {"bedrock": "brick_block"}}))
        self.assertIn("no 'java' value", str(caught.exception))

    def test_an_empty_blueprint_has_nothing_to_save(self):
        with self.assertRaises(BlueprintError) as caught:
            structure.voxelize(Blueprint(name="e", description="", palette={}, ops=[]))
        self.assertIn("nothing to save", str(caught.exception))

    def test_the_size_limits_are_checked_before_any_work(self):
        big = bp([{"op": "fill", "from": [0, 0, 0], "to": [9, 9, 9], "block": "stone"}])
        with mock.patch.object(structure, "MAX_CELLS", 999), self.assertRaises(BlueprintError) as caught:
            structure.voxelize(big)
        self.assertIn("10 x 10 x 10 = 1000 cells", str(caught.exception))
        twice = bp([{"op": "fill", "from": [0, 0, 0], "to": [9, 9, 9], "block": "stone"}] * 2)
        with mock.patch.object(structure, "MAX_PLACEMENTS", 1999), self.assertRaises(BlueprintError) as caught:
            structure.voxelize(twice)
        self.assertIn("2000 blocks", str(caught.exception))

    def test_the_limits_are_the_documented_numbers(self):
        self.assertEqual(structure.MAX_CELLS, 4_000_000)
        self.assertEqual(structure.MAX_PLACEMENTS, 16_000_000)
        self.assertEqual(structure.STRUCTURE_BLOCK_LIMIT, 48)
        self.assertEqual(structure.DATA_VERSION, 3953)


class VarintTests(QuickFailureCase):
    def test_known_values(self):
        for n, raw in ((0, b"\x00"), (1, b"\x01"), (127, b"\x7f"), (128, b"\x80\x01"), (300, b"\xac\x02"),
                       (16384, b"\x80\x80\x01")):
            with self.subTest(n):
                self.assertEqual(structure.varint(n), raw)
                self.assertEqual(decode_varints(raw), [n])

    def test_negative_numbers_are_refused(self):
        with self.assertRaises(ValueError):
            structure.varint(-1)


class StructureNbtTests(QuickFailureCase):
    def setUp(self) -> None:
        self.vox = structure.voxelize(bp(SMALL))
        self.data = structure.structure_nbt(self.vox)
        self.name, self.root = read_nbt(self.data)

    def test_the_layout_follows_the_vanilla_format(self):
        self.assertEqual(self.name, "")
        self.assertEqual(sorted(self.root), ["DataVersion", "blocks", "entities", "palette", "size"])
        self.assertEqual(self.root["DataVersion"], 3953)
        self.assertEqual(self.root["size"], [3, 3, 3])
        self.assertEqual(self.root["entities"], [])

    def test_the_blocks_are_the_cells_the_steps_touched(self):
        cells = nbt_cells(self.root)
        self.assertEqual(len(cells), 10)
        self.assertEqual(cells[(1, 0, 1)], "minecraft:oak_stairs[facing=east,half=bottom]")
        self.assertEqual(cells[(2, 0, 2)], "minecraft:air")
        self.assertNotIn((1, 1, 1), cells)

    def test_the_palette_holds_only_blocks_that_are_used(self):
        names = [entry["Name"] for entry in self.root["palette"]]
        self.assertEqual(sorted(names), ["minecraft:air", "minecraft:glass", "minecraft:oak_stairs", "minecraft:stone"])
        stairs = next(e for e in self.root["palette"] if e["Name"] == "minecraft:oak_stairs")
        self.assertEqual(stairs["Properties"], {"facing": "east", "half": "bottom"})
        stone = next(e for e in self.root["palette"] if e["Name"] == "minecraft:stone")
        self.assertNotIn("Properties", stone)

    def test_the_same_build_gives_the_same_bytes(self):
        self.assertEqual(structure.structure_nbt(structure.voxelize(bp(SMALL))), self.data)
        self.assertEqual(self.data[4:8], b"\x00\x00\x00\x00", "the gzip header holds a time stamp")

    def test_the_data_version_can_be_chosen_and_is_checked(self):
        self.assertEqual(read_nbt(structure.structure_nbt(self.vox, 4189))[1]["DataVersion"], 4189)
        for bad in (0, -5, 2 ** 31):
            with self.subTest(bad), self.assertRaises(BlueprintError):
                structure.structure_nbt(self.vox, bad)


class SpongeSchemTests(QuickFailureCase):
    def setUp(self) -> None:
        self.vox = structure.voxelize(bp(SMALL))
        self.name, self.root = read_nbt(structure.sponge_schem(self.vox))

    def test_the_layout_follows_sponge_version_2(self):
        self.assertEqual(self.name, "Schematic")
        self.assertEqual(self.root["Version"], 2)
        self.assertEqual(self.root["DataVersion"], 3953)
        self.assertEqual((self.root["Width"], self.root["Height"], self.root["Length"]), (3, 3, 3))
        self.assertEqual(self.root["Offset"], [0, 0, 0])
        self.assertEqual(self.root["PaletteMax"], len(self.root["Palette"]))
        self.assertEqual(sorted(self.root["Palette"].values()), list(range(len(self.root["Palette"]))))
        self.assertEqual(self.root["BlockEntities"], [])

    def test_every_cell_has_a_block_and_untouched_cells_are_air(self):
        cells = schem_cells(self.root)
        self.assertEqual(len(cells), 27)
        self.assertEqual(cells[(1, 1, 1)], "minecraft:air")
        self.assertEqual(cells[(1, 0, 1)], "minecraft:oak_stairs[facing=east,half=bottom]")
        self.assertEqual(cells[(1, 2, 2)], "minecraft:glass")

    def test_the_worldedit_offset_puts_the_blueprint_origin_where_you_stand(self):
        # WorldEdit pastes the cell at (min corner - WEOffset) where the player stands. Here that is the cell that
        # holds the blueprint point (0, 0, 0): the build lands where the pack would put it.
        meta = self.root["Metadata"]
        self.assertEqual((meta["WEOffsetX"], meta["WEOffsetY"], meta["WEOffsetZ"]), (-1, 0, -2))

    def test_more_than_127_blocks_use_two_byte_numbers(self):
        steps = [{"op": "set", "at": [x, 0, 0], "block": "minecraft:test_%d" % x} for x in range(200)]
        root = read_nbt(structure.sponge_schem(structure.voxelize(bp(steps))))[1]
        self.assertGreater(len(root["BlockData"]), 200)
        cells = schem_cells(root)
        self.assertEqual([cells[(x, 0, 0)] for x in range(200)], ["minecraft:test_%d" % x for x in range(200)])

    def test_the_same_build_gives_the_same_bytes(self):
        self.assertEqual(structure.sponge_schem(self.vox), structure.sponge_schem(structure.voxelize(bp(SMALL))))


class RenderTests(QuickFailureCase):
    def test_an_unknown_format_is_refused(self):
        with self.assertRaises(BlueprintError):
            structure.render(bp(SMALL), "mcstructure")

    def test_a_build_wider_than_a_structure_block_gets_a_warning_for_nbt_only(self):
        wide = bp([{"op": "fill", "from": [0, 0, 0], "to": [48, 0, 0], "block": "stone"}])
        self.assertTrue(any("/place template" in w for w in structure.render(wide, "nbt")[2]))
        self.assertEqual(structure.render(wide, "schem")[2], [])
        narrow = bp([{"op": "fill", "from": [0, 0, 0], "to": [47, 0, 0], "block": "stone"}])
        self.assertEqual(structure.render(narrow, "nbt")[2], [])

    def test_a_file_of_only_air_gets_a_warning(self):
        warns = structure.render(bp([{"op": "clear", "from": [0, 0, 0], "to": [1, 1, 1]}]), "nbt")[2]
        self.assertIn("the file holds only air", warns)

    def test_the_place_command_puts_the_build_where_the_pack_would(self):
        vox = structure.voxelize(bp(SMALL))
        self.assertEqual(structure.place_command(vox, "blockrap:t"), "/place template blockrap:t ~-1 ~ ~-2")

    def test_every_example_renders_in_both_formats(self):
        for name in sorted(EXAMPLES):
            for fmt in structure.FORMATS:
                with self.subTest(example=name, format=fmt):
                    data, vox, _ = structure.render(build(EXAMPLES[name]), fmt)
                    root = read_nbt(data)[1]
                    cells = nbt_cells(root) if fmt == "nbt" else schem_cells(root)
                    solid = [v for v in cells.values() if v != "minecraft:air"]
                    self.assertEqual(len(solid), vox.block_count())
                    self.assertGreater(len(solid), 0)


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class CommandTests(QuickFailureCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.cottage = self.tmp / "cottage.json"
        self.cottage.write_text(example_json("cottage"), encoding="utf-8")

    def test_nbt_is_the_default_and_the_output_names_the_next_steps(self):
        code, out, err = run_cli("structure", str(self.cottage), "-o", str(self.tmp / "out"))
        self.assertEqual(code, 0, err)
        dest = self.tmp / "out" / "cottage.nbt"
        self.assertTrue(dest.is_file())
        self.assertEqual(read_nbt(dest.read_bytes())[1]["size"], [11, 10, 9])
        self.assertIn("generated/blockrap/structures/cottage.nbt", out)
        self.assertIn("/place template blockrap:cottage ~-1 ~ ~-1", out)

    def test_schem_names_worldedit(self):
        code, out, err = run_cli("structure", str(self.cottage), "-o", str(self.tmp), "--format", "schem")
        self.assertEqual(code, 0, err)
        self.assertEqual(read_nbt((self.tmp / "cottage.schem").read_bytes())[0], "Schematic")
        self.assertIn("//schem load cottage", out)

    def test_an_existing_file_is_kept_unless_force_is_given(self):
        dest = self.tmp / "cottage.nbt"
        dest.write_bytes(b"keep me")
        code, _, err = run_cli("structure", str(self.cottage), "-o", str(self.tmp))
        self.assertEqual(code, 1)
        self.assertIn("--force", err)
        self.assertEqual(dest.read_bytes(), b"keep me")
        code, _, err = run_cli("structure", str(self.cottage), "-o", str(self.tmp), "--force")
        self.assertEqual(code, 0, err)
        self.assertNotEqual(dest.read_bytes(), b"keep me")

    def test_namespace_and_data_version_are_used_and_checked(self):
        code, out, _ = run_cli("structure", str(self.cottage), "-o", str(self.tmp), "--namespace", "town",
                               "--data-version", "4189")
        self.assertEqual(code, 0)
        self.assertIn("/place template town:cottage", out)
        self.assertEqual(read_nbt((self.tmp / "cottage.nbt").read_bytes())[1]["DataVersion"], 4189)
        for args, words in ((["--namespace", "Bad Name"], "namespace"), (["--data-version", "0"], "data version")):
            with self.subTest(args):
                code, _, err = run_cli("structure", str(self.cottage), "-o", str(self.tmp / "x"), *args)
                self.assertEqual(code, 1)
                self.assertIn(words, err)
                self.assertFalse((self.tmp / "x").exists())

    def test_bedrock_syntax_stops_with_one_error_line(self):
        plan = self.tmp / "plan.json"
        plan.write_text('{"schema": "blockrap/1", "name": "p", "steps": [{"op": "set", "at": [0, 0, 0], '
                        '"block": "stone_stairs[\\"weirdo_direction\\"=0]"}]}', encoding="utf-8")
        code, out, err = run_cli("structure", str(plan), "-o", str(self.tmp))
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("error:"), err)
        self.assertNotIn("Traceback", err)
        self.assertFalse((self.tmp / "p.nbt").exists())

    def test_edition_warnings_are_shown(self):
        plan = self.tmp / "plan.json"
        plan.write_text('{"schema": "blockrap/1", "name": "p", "steps": [{"op": "set", "at": [0, 0, 0], '
                        '"block": "brick_block"}]}', encoding="utf-8")
        code, _, err = run_cli("structure", str(plan), "-o", str(self.tmp))
        self.assertEqual(code, 0)
        self.assertIn("Bedrock name", err)


@needs_numpy
class ImportReadsWhatTheToolkitWritesTests(QuickFailureCase):
    """The import skill must read both files cell by cell as the toolkit meant them."""

    def test_every_example_round_trips_through_the_import_loaders(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in sorted(EXAMPLES):
                blueprint = build(EXAMPLES[name])
                vox = structure.voxelize(blueprint)
                for fmt in structure.FORMATS:
                    with self.subTest(example=name, format=fmt):
                        path = os.path.join(folder, "%s.%s" % (name, fmt))
                        with open(path, "wb") as handle:
                            handle.write(structure.render(blueprint, fmt)[0])
                        arr, pal, meta = loadstruct.load_any(path)
                        self.assertEqual(arr.shape, vox.size)
                        self.assertEqual(meta["dv"], structure.DATA_VERSION)
                        sx, sy, sz = vox.size
                        for x in range(sx):
                            for y in range(sy):
                                for z in range(sz):
                                    v = vox.cells[vox.index(x, y, z)]
                                    got = int(arr[x, y, z])
                                    if v == structure.UNSET:
                                        want = None if fmt == "nbt" else "minecraft:air"
                                    else:
                                        want = structure.state_text(*vox.palette[v])
                                    self.assertEqual(pal[got] if got >= 0 else None, want, (x, y, z))


class PackageAvailabilityTests(QuickFailureCase):
    def test_numpy_is_installed_when_the_job_requires_it(self):
        if REQUIRE_NUMPY:
            self.assertTrue(HAS_NUMPY, "BLOCKRAP_REQUIRE_NUMPY=1 but numpy cannot be imported")


if __name__ == "__main__":
    unittest.main()
