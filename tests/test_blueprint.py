import json
import unittest

from blockrap.blueprint import BlueprintError, build, parse, resolve
from blockrap.examples import EXAMPLES
from blockrap.geometry import Box


def bp(steps, palette=None, **extra):
    data = {"schema": "blockrap/1", "name": "t", "steps": steps}
    if palette is not None:
        data["palette"] = palette
    data.update(extra)
    return data


def errors_of(data):
    with_err = None
    try:
        build(data)
    except BlueprintError as exc:
        with_err = exc.errors
    return with_err


class TestValidation(unittest.TestCase):
    def test_minimal_blueprint(self):
        b = build(bp([{"op": "set", "at": [1, 2, 3], "block": "minecraft:stone"}]))
        self.assertEqual(len(b.ops), 1)
        self.assertEqual(b.slug, "t")

    def test_schema_and_unknown_keys(self):
        self.assertTrue(any("schema" in e for e in errors_of({"schema": "x", "name": "t", "steps": [{"op": "set", "at": [0, 0, 0], "block": "stone"}]})))
        self.assertTrue(any("unknown key" in e for e in errors_of(bp([{"op": "set", "at": [0, 0, 0], "block": "stone"}], extra_key=1))))
        self.assertIsNone(errors_of(bp([{"op": "set", "at": [0, 0, 0], "block": "minecraft:stone", "_note": "ok"}], _comment="fine")))

    def test_each_step_is_checked_strictly(self):
        cases = [
            ({"op": "teleport"}, "unknown op"),
            ({"op": "fill", "from": [0, 0, 0], "to": [1, 1, 1]}, "needs: block"),
            ({"op": "fill", "from": [0, 0, 0], "to": [1, 1, 1], "block": "minecraft:stone", "oops": 1}, "unknown key"),
            ({"op": "fill", "from": [0, 0], "to": [1, 1, 1], "block": "minecraft:stone"}, "3 whole numbers"),
            ({"op": "fill", "from": [0, 0, 1.5], "to": [1, 1, 1], "block": "minecraft:stone"}, "3 whole numbers"),
            ({"op": "fill", "from": [0, 0, True], "to": [1, 1, 1], "block": "minecraft:stone"}, "3 whole numbers"),
            ({"op": "fill", "from": [0, 0, 9999], "to": [1, 1, 1], "block": "minecraft:stone"}, "between"),
            ({"op": "fill", "from": [0, 0, 0], "to": [1, 1, 1], "block": "minecraft:stone", "replace": "dirt", "keep": True}, "either"),
            ({"op": "box", "from": [0, 0, 0], "to": [4, 4, 4], "block": "minecraft:stone", "mode": "round"}, "must be one of"),
            ({"op": "box", "from": [0, 0, 0], "to": [4, 4, 4], "block": "minecraft:stone", "inside": "air"}, "only works with"),
            ({"op": "cylinder", "base": [0, 0, 0], "radius": 999, "height": 3, "block": "minecraft:stone"}, "from 0 to"),
            ({"op": "cylinder", "base": [0, 0, 0], "radius": 3, "height": 3, "block": "minecraft:stone", "inside": "air"}, "hollow"),
            ({"op": "sphere", "center": [0, 0, 0], "radius": 3, "block": "minecraft:stone", "half": "left"}, "'full'"),
            ({"op": "set", "at": [0, 0, 0], "block": 7}, "must be text"),
            (["not", "an", "object"], "must be an object"),
        ]
        for step, text in cases:
            errs = errors_of(bp([step]))
            self.assertIsNotNone(errs, step)
            self.assertTrue(any(text in e for e in errs), "%r -> %r" % (step, errs))

    def test_hostile_block_names_are_rejected(self):
        for bad in ("stone\nop Steve", "stone\n", "stone;op Steve", "stone{Tags:[]}", "stone /kill", "../x", "", "a" * 200,
                    "stone\r", "minecraft:stone\u202e", "stone\x00"):
            self.assertIsNotNone(errors_of(bp([{"op": "set", "at": [0, 0, 0], "block": bad}])), repr(bad))
            self.assertIsNotNone(errors_of(bp([{"op": "set", "at": [0, 0, 0], "block": "minecraft:stone"}], {"x": bad})), repr(bad))

    def test_state_lists_are_allowed_on_both_syntaxes(self):
        for ok in ("minecraft:oak_stairs[facing=east,half=bottom]", 'oak_stairs ["weirdo_direction"=2]',
                   'minecraft:stone ["stone_type"="granite"]'):
            self.assertIsNone(errors_of(bp([{"op": "set", "at": [0, 0, 0], "block": ok}])), ok)

    def test_names_and_descriptions(self):
        self.assertIsNotNone(errors_of(bp([{"op": "set", "at": [0, 0, 0], "block": "stone"}], name="bad\nname")))
        self.assertIsNotNone(errors_of(bp([{"op": "set", "at": [0, 0, 0], "block": "stone"}], description="two\nlines")))

    def test_palette_rules(self):
        self.assertIsNotNone(errors_of(bp([{"op": "set", "at": [0, 0, 0], "block": "w"}], {"1bad": "minecraft:stone"})))
        self.assertIsNotNone(errors_of(bp([{"op": "set", "at": [0, 0, 0], "block": "w"}], {"w": {"console": "minecraft:stone"}})))
        self.assertIsNotNone(errors_of(bp([{"op": "set", "at": [0, 0, 0], "block": "w"}], {"w": {}})))
        self.assertIsNotNone(errors_of(bp([{"op": "set", "at": [0, 0, 0], "block": "w"}], {"w": 5})))

    def test_warnings_for_bare_literals_but_not_air(self):
        b = build(bp([{"op": "set", "at": [0, 0, 0], "block": "air"}, {"op": "set", "at": [1, 0, 0], "block": "stne"}]))
        self.assertEqual(len(b.warnings), 1)
        self.assertIn("stne", b.warnings[0])

    def test_empty_and_wrong_types(self):
        self.assertIsNotNone(errors_of(bp([])))
        self.assertIsNotNone(errors_of({"schema": "blockrap/1", "name": "t"}))
        with self.assertRaises(BlueprintError):
            build([])


class TestParsing(unittest.TestCase):
    def test_invalid_json_and_duplicates(self):
        with self.assertRaises(BlueprintError):
            parse("{nope")
        with self.assertRaises(BlueprintError) as cm:
            parse('{"schema": "blockrap/1", "schema": "blockrap/1", "steps": []}')
        self.assertIn("duplicate", cm.exception.errors[0])

    def test_json_bomb_is_a_clean_error(self):
        with self.assertRaises(BlueprintError):
            parse("[" * 200_000 + "]" * 200_000)

    def test_big_file_limit(self):
        with self.assertRaises(BlueprintError):
            parse(" " * 3_000_000)

    def test_roundtrip_of_examples(self):
        for name, data in EXAMPLES.items():
            b = parse(json.dumps(data))
            self.assertTrue(b.ops, name)
            self.assertEqual(b.warnings, [], name)


class TestExpansion(unittest.TestCase):
    def test_repeat_shifts_every_copy(self):
        b = build(bp([{"op": "repeat", "count": 3, "offset": [2, 0, 1],
                       "steps": [{"op": "set", "at": [0, 5, 0], "block": "minecraft:stone"}]}]))
        self.assertEqual([op.at for op in b.ops], [(0, 5, 0), (2, 5, 1), (4, 5, 2)])

    def test_nested_repeat(self):
        b = build(bp([{"op": "repeat", "count": 2, "offset": [10, 0, 0], "steps": [
            {"op": "repeat", "count": 3, "offset": [0, 1, 0], "steps": [
                {"op": "set", "at": [0, 0, 0], "block": "minecraft:stone"}]}]}]))
        self.assertEqual(len(b.ops), 6)
        self.assertEqual(sorted(op.at for op in b.ops)[-1], (10, 2, 0))

    def test_repeat_limits(self):
        deep = {"op": "set", "at": [0, 0, 0], "block": "minecraft:stone"}
        for _ in range(6):
            deep = {"op": "repeat", "count": 1, "offset": [0, 0, 0], "steps": [deep]}
        self.assertTrue(any("nested too deeply" in e for e in errors_of(bp([deep]))))
        blow_up = {"op": "repeat", "count": 4096, "offset": [1, 0, 0],
                   "steps": [{"op": "sphere", "center": [0, 0, 0], "radius": 25, "block": "minecraft:stone"}]}
        self.assertTrue(any("more than" in e for e in errors_of(bp([blow_up]))))
        self.assertTrue(any("outside" in e for e in errors_of(bp([{"op": "repeat", "count": 4000, "offset": [900, 0, 0], "steps": [
            {"op": "set", "at": [0, 0, 0], "block": "minecraft:stone"}]}]))))

    def test_mistakes_inside_repeat_are_reported_once(self):
        errs = errors_of(bp([{"op": "repeat", "count": 500, "offset": [1, 0, 0], "steps": [{"op": "bogus"}]}]))
        self.assertEqual(len(errs), 1)

    def test_box_modes_expand(self):
        b = build(bp([{"op": "box", "from": [0, 0, 0], "to": [4, 4, 4], "block": "minecraft:stone", "mode": "hollow",
                       "inside": "air"}]))
        self.assertEqual(len(b.ops), 7)
        self.assertEqual(b.ops[0].block, "minecraft:air")
        self.assertEqual(b.ops[0].box, Box(1, 1, 1, 3, 3, 3))

    def test_clear_and_shapes(self):
        b = build(bp([{"op": "clear", "from": [3, 3, 3], "to": [0, 0, 0]},
                      {"op": "cylinder", "base": [0, 0, 0], "radius": 3, "height": 4, "block": "minecraft:stone",
                       "hollow": True, "inside": "air"},
                      {"op": "sphere", "center": [0, 9, 0], "radius": 4, "block": "minecraft:glass", "hollow": True,
                       "half": "top", "inside": "air"}]))
        self.assertEqual(b.ops[0].box, Box(0, 0, 0, 3, 3, 3))
        self.assertTrue(any(op.block == "minecraft:air" for op in b.ops[1:]))
        self.assertTrue(any(op.block == "minecraft:glass" for op in b.ops))

    def test_too_many_steps(self):
        steps = [{"op": "set", "at": [0, 0, 0], "block": "minecraft:stone"}] * 5001
        self.assertTrue(any("too many steps" in e for e in errors_of(bp(steps))))


class TestResolve(unittest.TestCase):
    def test_per_edition_palette(self):
        pal = {"wall": {"java": "minecraft:bricks", "bedrock": "minecraft:brick_block"}, "x": "minecraft:stone"}
        self.assertEqual(resolve(pal, "wall", "java"), "minecraft:bricks")
        self.assertEqual(resolve(pal, "wall", "bedrock"), "minecraft:brick_block")
        self.assertEqual(resolve(pal, "x", "bedrock"), "minecraft:stone")
        self.assertEqual(resolve(pal, "minecraft:dirt", "java"), "minecraft:dirt")
        with self.assertRaises(BlueprintError):
            resolve({"w": {"java": "minecraft:stone"}}, "w", "bedrock")


if __name__ == "__main__":
    unittest.main()
