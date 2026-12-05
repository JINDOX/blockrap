"""A test case that reports a failed comparison of two long lists in a moment.

unittest explains a failed assertEqual of two lists with difflib. For a long list of similar items (small numbers,
repeated byte strings) that explanation can take a minute, so one regression made a whole test run look like a hang.
This class keeps unittest's usual message for short lists. For long lists it says where they first differ, which is
what a person needs to know anyway.
"""
from __future__ import annotations

import unittest

SHORT = 40          # lists up to this long are explained line by line, as unittest usually does
SHOWN = 200         # characters of one item that are put into the message


def _item(seq, at: int) -> str:
    if at >= len(seq):
        return "<no item>"
    text = repr(seq[at])
    return text if len(text) <= SHOWN else text[:SHOWN] + "..."


class QuickFailureCase(unittest.TestCase):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.addTypeEqualityFunc(list, self.assertSequencesQuickly)
        self.addTypeEqualityFunc(tuple, self.assertSequencesQuickly)

    def assertSequencesQuickly(self, first, second, msg=None):
        if first == second:
            return
        if max(len(first), len(second)) <= SHORT:
            self.assertSequenceEqual(first, second, msg, seq_type=type(first))
            return
        at = next((i for i, (a, b) in enumerate(zip(first, second)) if a != b), min(len(first), len(second)))
        text = "sequences differ at index %d: %s != %s (lengths %d and %d)" % (
            at, _item(first, at), _item(second, at), len(first), len(second))
        self.fail(text if msg is None else "%s : %s" % (text, msg))
