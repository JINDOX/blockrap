import json
import re
import unittest

from blockrap.blueprint import BlueprintError, build
from blockrap.emit import (FILL_LIMIT, EmitOptions, check_options, compile_commands, edition_warnings,
                              normalize_dimension, stats)
from blockrap.examples import EXAMPLES, example_json


def bp(steps, palette=None):
    data = {"schema": "blockrap/1", "name": "t", "steps": steps}
    if palette:
        data["palette"] = palette
    return build(data)


def stone_fill(a, b, **extra):
    step = {"op": "fill", "from": a, "to": b, "block": "minecraft:stone"}
    step.update(extra)
    return step


def volume_of(fill_command):
    """Volume of a relative-coordinate fill command."""
    nums = []
    for tok in fill_command.split()[1:7]:
        nums.append(0 if tok == "~" else int(tok.lstrip("~")))
    dx, dy, dz = (abs(nums[i + 3] - nums[i]) + 1 for i in range(3))
    return dx * dy * dz


class TestCoordinates(unittest.TestCase):
    def test_relative(self):
        cmds = compile_commands(bp([stone_fill([0, 0, 0], [8, 0, 6]),
                                    {"op": "set", "at": [1, -2, 3], "block": "minecraft:stone"}]), EmitOptions())
        self.assertEqual(cmds, ["fill ~ ~ ~ ~8 ~ ~6 minecraft:stone", "setblock ~1 ~-2 ~3 minecraft:stone"])

    def test_absolute_with_origin(self):
        cmds = compile_commands(bp([stone_fill([0, 0, 0], [1, 1, 1])]),
                                EmitOptions(coords="absolute", origin=(100, 64, -20)))
        self.assertEqual(cmds, ["fill 100 64 -20 101 65 -19 minecraft:stone"])

    def test_no_command_starts_with_a_slash_or_holds_control_characters(self):
        for name, data in EXAMPLES.items():
            for target in ("java", "bedrock"):
                for cmd in compile_commands(build(data), EmitOptions(target=target)):
                    self.assertFalse(cmd.startswith("/"), (name, cmd))
                    self.assertRegex(cmd, r"^(fill|setblock) [^\x00-\x1f]+$")

    def test_replace_and_keep(self):
        pal = {"dirt": "minecraft:dirt"}
        rep = compile_commands(bp([stone_fill([0, 0, 0], [1, 1, 1], replace="dirt")], pal), EmitOptions())
        keep = compile_commands(bp([stone_fill([0, 0, 0], [1, 1, 1], keep=True)]), EmitOptions())
        self.assertTrue(rep[0].endswith("minecraft:stone replace minecraft:dirt"))
        self.assertTrue(keep[0].endswith("minecraft:stone keep"))

    def test_per_edition_palette(self):
        data = build(EXAMPLES["cottage"])
        java = " ".join(compile_commands(data, EmitOptions(target="java")))
        bedrock = " ".join(compile_commands(data, EmitOptions(target="bedrock")))
        self.assertIn("minecraft:bricks", java)
        self.assertNotIn("brick_block", java)
        self.assertIn("minecraft:brick_block", bedrock)

    def test_dimension_prefix(self):
        opts = EmitOptions(coords="absolute", origin=(0, 64, 0), dimension=normalize_dimension("nether"))
        cmds = compile_commands(bp([stone_fill([0, 0, 0], [1, 1, 1])]), opts)
        self.assertEqual(cmds, ["execute in minecraft:the_nether run fill 0 64 0 1 65 1 minecraft:stone"])


class TestLimits(unittest.TestCase):
    def test_big_fill_is_split_under_the_fill_limit(self):
        b = bp([stone_fill([0, 0, 0], [99, 99, 99])])
        cmds = compile_commands(b, EmitOptions())
        self.assertEqual(len(cmds), 34)
        self.assertTrue(all(volume_of(c) <= FILL_LIMIT for c in cmds))
        self.assertEqual(sum(volume_of(c) for c in cmds), 1_000_000)

    def test_smaller_max_volume(self):
        b = bp([stone_fill([0, 0, 0], [9, 9, 9])])
        cmds = compile_commands(b, EmitOptions(max_volume=100))
        self.assertTrue(all(volume_of(c) <= 100 for c in cmds))
        self.assertEqual(sum(volume_of(c) for c in cmds), 1000)

    def test_max_commands(self):
        b = bp([{"op": "repeat", "count": 50, "offset": [2, 0, 0],
                 "steps": [{"op": "set", "at": [0, 0, 0], "block": "minecraft:stone"}]}])
        self.assertEqual(len(compile_commands(b, EmitOptions(max_commands=50))), 50)
        with self.assertRaises(BlueprintError):
            compile_commands(b, EmitOptions(max_commands=49))

    def test_bad_options(self):
        b = bp([stone_fill([0, 0, 0], [1, 1, 1])])
        bad = [
            EmitOptions(target="console"),
            EmitOptions(coords="sideways"),
            EmitOptions(max_volume=0),
            EmitOptions(max_volume=FILL_LIMIT + 1),
            EmitOptions(max_commands=0),
            EmitOptions(dimension="minecraft:the_end"),                                   # needs absolute
            EmitOptions(target="bedrock", coords="absolute", dimension="minecraft:the_end"),
            EmitOptions(coords="absolute", origin=(30_000_001, 0, 0)),
        ]
        for opts in bad:
            with self.assertRaises(BlueprintError, msg=str(opts)):
                check_options(opts)
            with self.assertRaises(BlueprintError, msg=str(opts)):
                compile_commands(b, opts)

    def test_dimension_names(self):
        self.assertEqual(normalize_dimension("Overworld"), "minecraft:overworld")
        self.assertEqual(normalize_dimension(" nether "), "minecraft:the_nether")
        self.assertEqual(normalize_dimension("minecraft:the_end"), "minecraft:the_end")
        for bad in ("moon", "", "minecraft:overworld run kill @a", "end\nkill @a"):
            with self.assertRaises(BlueprintError, msg=repr(bad)):
                normalize_dimension(bad)


class TestEditionWarnings(unittest.TestCase):
    def warns(self, block, target):
        return edition_warnings(bp([{"op": "set", "at": [0, 0, 0], "block": block}]), target)

    def test_java_name_on_bedrock(self):
        self.assertTrue(any("brick_block" in w for w in self.warns("minecraft:bricks", "bedrock")))
        self.assertTrue(any("COBBLESTONE" in w for w in self.warns("minecraft:stone_stairs", "bedrock")))
        self.assertTrue(any("Java block-state" in w for w in self.warns("minecraft:oak_stairs[facing=east]", "bedrock")))

    def test_bedrock_name_on_java(self):
        self.assertTrue(any("'bricks'" in w for w in self.warns("minecraft:brick_block", "java")))
        self.assertTrue(any("Bedrock block-state" in w for w in self.warns('minecraft:oak_stairs ["weirdo_direction"=2]', "java")))

    def test_matching_names_are_quiet(self):
        self.assertEqual(self.warns("minecraft:brick_block", "bedrock"), [])
        self.assertEqual(self.warns("minecraft:bricks", "java"), [])
        self.assertEqual(self.warns('minecraft:oak_stairs ["weirdo_direction"=2]', "bedrock"), [])
        self.assertEqual(self.warns("minecraft:oak_stairs[facing=east]", "java"), [])

    def test_examples_have_no_warnings(self):
        for name, data in EXAMPLES.items():
            b = build(data)
            for target in ("java", "bedrock"):
                self.assertEqual(edition_warnings(b, target), [], (name, target))


class TestStats(unittest.TestCase):
    def test_counts_and_size(self):
        b = bp([stone_fill([0, 0, 0], [1, 1, 1]), {"op": "set", "at": [5, 0, 0], "block": "minecraft:glass"}])
        s = stats(b)
        self.assertEqual(s["operations"], 2)
        self.assertEqual(s["block_placements"], 9)
        self.assertEqual(s["size"], (6, 2, 2))
        self.assertEqual(s["min"], (0, 0, 0))
        self.assertEqual(s["max"], (5, 1, 1))
        self.assertEqual(s["blocks"], {"minecraft:stone": 8, "minecraft:glass": 1})

    def test_cottage_numbers_stay_stable(self):
        s = stats(build(EXAMPLES["cottage"]))
        self.assertEqual((s["operations"], s["block_placements"], s["size"]), (23, 555, (11, 10, 9)))


class TestExamples(unittest.TestCase):
    def test_examples_compile_on_both_editions(self):
        for name, data in EXAMPLES.items():
            b = build(data)
            for target in ("java", "bedrock"):
                self.assertTrue(compile_commands(b, EmitOptions(target=target)), (name, target))

    def test_example_json_roundtrips(self):
        for name, data in EXAMPLES.items():
            text = example_json(name)
            self.assertTrue(text.endswith("\n"))
            self.assertEqual(json.loads(text), data)
            self.assertNotRegex(text, r"[^\x00-\x7f]")

    def test_example_json_is_compact_and_readable(self):
        text = example_json("cottage")
        self.assertIn('"from": [0, 0, 0]', text)
        # No coordinate number sits alone on a line.
        self.assertNotRegex(text, r"(?m)^\s*-?\d+,?\s*$")
        self.assertLess(len(text.splitlines()), 120)

    def test_expected_example_set(self):
        self.assertEqual(sorted(EXAMPLES), ["cottage", "dome", "watchtower"])

    def test_command_counts_are_stable(self):
        counts = {n: len(compile_commands(build(d), EmitOptions())) for n, d in EXAMPLES.items()}
        self.assertEqual(counts, {"cottage": 23, "watchtower": 55, "dome": 285})


if __name__ == "__main__":
    unittest.main()
