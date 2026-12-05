"""Tests for tests/quickfail.py, the helper that keeps the report of a failed long-list comparison fast."""
from __future__ import annotations

import random
import time
import unittest

from tests.quickfail import QuickFailureCase


def probe() -> QuickFailureCase:
    """A case that can be created without a test method, so that its assertions can be called directly.

    The class is made inside this function so that the test loader does not find it and run it as a test.
    """
    class Probe(QuickFailureCase):
        def runTest(self):
            pass
    return Probe()


def failure_text(first, second, *args) -> str:
    with unittest.TestCase().assertRaises(AssertionError) as caught:
        probe().assertEqual(first, second, *args)
    return str(caught.exception)


class QuickFailureCaseTests(unittest.TestCase):
    def test_equal_lists_and_tuples_pass(self):
        case = probe()
        case.assertEqual(list(range(5000)), list(range(5000)))
        case.assertEqual(tuple(range(5000)), tuple(range(5000)))
        case.assertEqual([], [])

    def test_a_short_list_keeps_the_usual_unittest_message(self):
        text = failure_text([1, 2, 3], [1, 2, 4])
        self.assertIn("First differing element 2", text)

    def test_a_long_list_names_the_first_difference(self):
        first = [i % 4 for i in range(5000)]
        second = list(first)
        second[64] = 9
        second[1000] = 9
        text = failure_text(first, second)
        self.assertIn("differ at index 64", text)
        self.assertIn("0 != 9", text)
        self.assertIn("lengths 5000 and 5000", text)

    def test_a_long_failure_is_reported_in_a_moment(self):
        # With unittest's normal explanation, a comparison like this one took about a minute when it was measured.
        rng = random.Random(8)
        expected = [rng.randrange(4) for _ in range(1000)]
        wrong = list(expected)
        for i in range(0, 1000, 64):
            wrong[i] = (wrong[i] + 1) % 4
        started = time.monotonic()
        failure_text(wrong, expected)
        self.assertLess(time.monotonic() - started, 5)

    def test_lists_of_different_length_are_reported_at_the_end_of_the_shorter_one(self):
        text = failure_text([1] * 100, [1] * 101)
        self.assertIn("differ at index 100", text)
        self.assertIn("<no item> != 1", text)
        self.assertIn("lengths 100 and 101", text)

    def test_tuples_are_treated_the_same_way(self):
        first = tuple(range(300))
        second = first[:200] + (-1,) + first[201:]
        self.assertIn("differ at index 200", failure_text(first, second))

    def test_a_message_from_the_test_is_kept(self):
        self.assertIn("my note", failure_text(list(range(100)), list(range(1, 101)), "my note"))

    def test_a_very_long_item_is_cut_in_the_message(self):
        text = failure_text(["a" * 5000] + ["x"] * 50, ["b" * 5000] + ["x"] * 50)
        self.assertLess(len(text), 1000)
        self.assertIn("...", text)


if __name__ == "__main__":
    unittest.main()
