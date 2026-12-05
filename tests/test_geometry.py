import random
import unittest

from blockrap.geometry import (Box, box_interior, box_parts, coalesce, cylinder_boxes, pyramid_boxes,
                                  sphere_boxes, split_box)
from tests.quickfail import QuickFailureCase


def cells(boxes):
    out = []
    for b in boxes:
        out.extend(b.cells())
    return out


class TestBoxModes(unittest.TestCase):
    def test_hollow_is_a_shell_without_overlap(self):
        b = Box(0, 0, 0, 4, 4, 4)
        shell = cells(box_parts(b, "hollow"))
        self.assertEqual(len(shell), len(set(shell)))
        self.assertEqual(len(shell), 125 - 27)
        inner = box_interior(b, "hollow")
        self.assertEqual(inner.volume(), 27)
        self.assertFalse(set(shell) & set(inner.cells()))

    def test_thin_boxes_stay_solid(self):
        for b in (Box(0, 0, 0, 1, 5, 5), Box(0, 0, 0, 5, 1, 5), Box(0, 0, 0, 5, 5, 0)):
            self.assertEqual(box_parts(b, "hollow"), [b])
            self.assertIsNone(box_interior(b, "hollow"))

    def test_walls_have_no_floor_or_ceiling(self):
        b = Box(0, 0, 0, 4, 2, 4)
        w = cells(box_parts(b, "walls"))
        self.assertEqual(len(w), len(set(w)))
        self.assertEqual(len(w), 5 * 5 * 3 - 3 * 3 * 3)
        self.assertEqual(box_interior(b, "walls").volume(), 27)

    def test_frame_counts(self):
        for box, expected in ((Box(0, 0, 0, 4, 4, 4), 44), (Box(0, 0, 0, 4, 0, 4), 16),
                              (Box(0, 0, 0, 0, 0, 4), 5), (Box(0, 0, 0, 0, 0, 0), 1)):
            cs = cells(box_parts(box, "frame"))
            self.assertEqual(len(cs), len(set(cs)))
            self.assertEqual(len(cs), expected)

    def test_unknown_mode(self):
        with self.assertRaises(ValueError):
            box_parts(Box(0, 0, 0, 1, 1, 1), "bogus")


class TestRoundShapes(unittest.TestCase):
    def test_sphere_matches_the_formula(self):
        for r in range(0, 7):
            want = {(x, y, z) for x in range(-r, r + 1) for y in range(-r, r + 1) for z in range(-r, r + 1)
                    if 4 * (x * x + y * y + z * z) <= (2 * r + 1) ** 2}
            got = cells(sphere_boxes((0, 0, 0), r, False))
            self.assertEqual(len(got), len(set(got)))
            self.assertEqual(set(got), want)

    def test_known_sphere_sizes(self):
        self.assertEqual(len(cells(sphere_boxes((0, 0, 0), 1, False))), 19)
        self.assertEqual(len(cells(sphere_boxes((0, 0, 0), 2, False))), 81)
        self.assertEqual(len(cells(sphere_boxes((0, 0, 0), 2, True))), 62)
        self.assertEqual(len(cells(sphere_boxes((0, 0, 0), 2, False, "top"))), 51)
        self.assertEqual(len(cells(sphere_boxes((0, 0, 0), 2, False, "bottom"))), 51)

    def test_hollow_sphere_is_outer_minus_inner(self):
        for r in range(1, 6):
            outer = set(cells(sphere_boxes((3, 4, 5), r, False)))
            inner = set(cells(sphere_boxes((3, 4, 5), r - 1, False)))
            self.assertEqual(set(cells(sphere_boxes((3, 4, 5), r, True))), outer - inner)

    def test_cylinder_matches_the_formula(self):
        for r in range(0, 8):
            disk = {(x, z) for x in range(-r, r + 1) for z in range(-r, r + 1) if 4 * (x * x + z * z) <= (2 * r + 1) ** 2}
            got = cells(cylinder_boxes((0, 10, 0), r, 3, False))
            self.assertEqual(len(got), len(set(got)))
            self.assertEqual({(x, z) for x, _, z in got}, disk)
            self.assertEqual({y for _, y, _ in got}, {10, 11, 12})
            self.assertEqual(len(got), 3 * len(disk))

    def test_cylinder_sizes_and_hollow(self):
        self.assertEqual(len(cells(cylinder_boxes((0, 0, 0), 2, 3, False))), 63)
        self.assertEqual(len(cells(cylinder_boxes((0, 0, 0), 2, 3, True))), 36)
        self.assertEqual(len(cells(cylinder_boxes((0, 0, 0), 0, 5, False))), 5)

    def test_pyramid(self):
        self.assertEqual(len(cells(pyramid_boxes((0, 0, 0), (4, 0, 4)))), 25 + 9 + 1)
        self.assertEqual(len(cells(pyramid_boxes((0, 0, 0), (3, 0, 3)))), 16 + 4)
        layers = pyramid_boxes((0, 7, 0), (4, 9, 4))
        self.assertEqual([b.y1 for b in layers], [7, 8, 9])

    def test_shapes_are_mirror_symmetric(self):
        got = set(cells(sphere_boxes((0, 0, 0), 5, True)))
        self.assertEqual(got, {(-x, y, z) for x, y, z in got})
        self.assertEqual(got, {(x, y, -z) for x, y, z in got})


class TestCoalesce(QuickFailureCase):
    def test_merging_keeps_exactly_the_same_blocks(self):
        rnd = random.Random(7)
        for _ in range(40):
            r = rnd.randint(1, 6)
            raw = []
            for dz in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    w = rnd.randint(0, r)
                    raw.append(Box(-w, dy, dz, w, dy, dz))
            merged = coalesce(raw)
            self.assertEqual(sorted(cells(raw)), sorted(cells(merged)))
            self.assertLessEqual(len(merged), len(raw))


class TestSplit(unittest.TestCase):
    def test_small_boxes_cover_exactly(self):
        rnd = random.Random(11)
        for _ in range(60):
            b = Box(rnd.randint(-5, 0), rnd.randint(-5, 0), rnd.randint(-5, 0),
                    rnd.randint(1, 9), rnd.randint(1, 9), rnd.randint(1, 9))
            limit = rnd.randint(1, 60)
            parts = split_box(b, limit)
            cs = cells(parts)
            self.assertEqual(len(cs), len(set(cs)))
            self.assertEqual(set(cs), set(b.cells()))
            self.assertTrue(all(p.volume() <= limit for p in parts))

    def test_big_box_uses_few_commands(self):
        b = Box(0, 0, 0, 99, 99, 99)
        parts = split_box(b, 32768)
        self.assertEqual(sum(p.volume() for p in parts), 1_000_000)
        self.assertTrue(all(p.volume() <= 32768 for p in parts))
        self.assertEqual(len(parts), 34)

    def test_huge_flat_box(self):
        b = Box(0, 0, 0, 999, 999, 999)
        parts = split_box(b, 32768)
        self.assertEqual(sum(p.volume() for p in parts), 10 ** 9)
        self.assertTrue(all(p.volume() <= 32768 for p in parts))

    def test_bad_limit(self):
        with self.assertRaises(ValueError):
            split_box(Box(0, 0, 0, 1, 1, 1), 0)


if __name__ == "__main__":
    unittest.main()
