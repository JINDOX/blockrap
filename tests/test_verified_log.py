"""Tests for docs/VERIFIED.md: the table where people add what they saw in the game must stay well formed."""
from __future__ import annotations

import datetime
import re
import unittest
import unicodedata
from pathlib import Path
from typing import List, Optional

from blockrap.examples import EXAMPLES

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "docs" / "VERIFIED.md"
HEADER = ["Date", "Edition", "Game version", "Blueprint", "Result", "Notes"]
EDITIONS = {"Java", "Bedrock"}
RESULTS = {"pass", "partial", "fail"}
VERSION = re.compile(r"^\d+\.\d+(?:\.\d+)?$")
COMMUNITY_NAME = re.compile(r"^community/([a-z0-9]+(?:-[a-z0-9]+)*)$")
MAX_NOTES = 200
HIDDEN = ("Cc", "Cf", "Zl", "Zp")


def split_row(line: str) -> List[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def log_table(text: str) -> List[List[str]]:
    """Every row of the table under '## Log': the header first, then the separator, then the data rows."""
    lines = text.split("\n")
    try:
        start = lines.index("## Log")
    except ValueError:
        return []
    rows: List[List[str]] = []
    for line in lines[start + 1:]:
        if line.startswith("|"):
            rows.append(split_row(line))
        elif rows:
            break
    return rows


def blueprint_exists(name: str) -> bool:
    if name in EXAMPLES:
        return True
    m = COMMUNITY_NAME.match(name)
    return bool(m) and (ROOT / "examples" / "community" / (m.group(1) + ".json")).is_file()


def problems_in_row(cells: List[str], today: Optional[datetime.date] = None) -> List[str]:
    """What is wrong with one data row. An empty list means that the row is fine."""
    if len(cells) != len(HEADER):
        return ["a row needs %d cells, this one has %d" % (len(HEADER), len(cells))]
    date, edition, version, blueprint, result, notes = cells
    problems: List[str] = []
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):  # newer Pythons also accept other spellings; we do not
            raise ValueError(date)
        day = datetime.date.fromisoformat(date)
    except ValueError:
        problems.append("the date must look like 2026-12-31")
    else:
        if day > (today or datetime.date.today()) + datetime.timedelta(days=2):
            problems.append("the date is in the future")
    if edition not in EDITIONS:
        problems.append("the edition must be Java or Bedrock")
    if not VERSION.match(version):
        problems.append("the game version must look like 1.21.4")
    if not blueprint_exists(blueprint):
        problems.append("the blueprint must be an example name or community/NAME of a file that exists")
    if result not in RESULTS:
        problems.append("the result must be pass, partial or fail")
    if not notes or len(notes) > MAX_NOTES:
        problems.append("the notes must be 1 to %d characters" % MAX_NOTES)
    if any(unicodedata.category(c) in HIDDEN for c in "".join(cells)):
        problems.append("hidden or control characters are not allowed")
    return problems


class TestTheLog(unittest.TestCase):
    def setUp(self):
        self.text = LOG.read_text(encoding="utf-8")
        self.table = log_table(self.text)

    def test_the_table_has_the_expected_columns(self):
        self.assertGreaterEqual(len(self.table), 2, "the log needs a header row and a separator row")
        self.assertEqual(self.table[0], HEADER)
        self.assertTrue(all(re.fullmatch(r":?-{3,}:?", c) for c in self.table[1]), self.table[1])
        self.assertEqual(len(self.table[1]), len(HEADER))

    def test_every_row_is_well_formed(self):
        for number, cells in enumerate(self.table[2:], 1):
            with self.subTest("row %d" % number):
                self.assertEqual(problems_in_row(cells), [])

    def test_the_placeholder_line_goes_away_with_the_first_row(self):
        if len(self.table) > 2:
            self.assertNotIn("No reports yet", self.text)

    def test_the_guide_names_every_column_and_result(self):
        for word in HEADER + sorted(RESULTS) + sorted(EDITIONS):
            with self.subTest(word):
                self.assertIn(word, self.text)


class TestTheCheckItself(unittest.TestCase):
    """Each rule is tried on a row that breaks it, so that a check that never fails cannot pass unnoticed."""

    TODAY = datetime.date(2026, 12, 1)
    GOOD = ["2026-12-01", "Java", "1.21.4", "cottage", "pass", "Built it twice, the roof matched."]

    def check(self, **change):
        cells = list(self.GOOD)
        for key, value in change.items():
            cells[HEADER.index(key.replace("_", " ").capitalize())] = value
        return problems_in_row(cells, self.TODAY)

    def test_a_good_row(self):
        self.assertEqual(problems_in_row(self.GOOD, self.TODAY), [])
        self.assertEqual(problems_in_row(["2026-12-01", "Bedrock", "1.21", "community/stone-bridge", "partial", "x"], self.TODAY), [])

    def test_wrong_number_of_cells(self):
        self.assertTrue(problems_in_row(self.GOOD[:5], self.TODAY))
        self.assertTrue(problems_in_row(self.GOOD + ["extra"], self.TODAY))

    def test_bad_dates(self):
        for bad in ("2026-13-01", "01/12/2026", "yesterday", "", "2027-01-01", "20261201", "2026-12-1"):
            with self.subTest(bad):
                self.assertTrue(self.check(date=bad))
        self.assertEqual(self.check(date="2026-12-03"), [])  # two days of slack for time zones

    def test_bad_editions(self):
        for bad in ("java", "Console", ""):
            with self.subTest(bad):
                self.assertTrue(self.check(edition=bad))

    def test_bad_versions(self):
        for bad in ("1.21.x", "v1.21", "1", "1.21.4-pre1", ""):
            with self.subTest(bad):
                self.assertTrue(self.check(game_version=bad))

    def test_unknown_blueprints(self):
        for bad in ("castle", "community/nope", "community/../README", "community/Stone-Bridge", "", "community/"):
            with self.subTest(bad):
                self.assertTrue(self.check(blueprint=bad))

    def test_bad_results(self):
        for bad in ("Pass", "ok", ""):
            with self.subTest(bad):
                self.assertTrue(self.check(result=bad))

    def test_bad_notes(self):
        self.assertTrue(self.check(notes=""))
        self.assertTrue(self.check(notes="x" * (MAX_NOTES + 1)))
        self.assertEqual(self.check(notes="x" * MAX_NOTES), [])

    def test_hidden_characters_are_refused(self):
        self.assertTrue(self.check(notes="looks fine\u202e"))
        self.assertTrue(self.check(notes="zero\u200bwidth"))

    def test_the_table_reader_stops_at_the_end_of_the_table(self):
        text = "# T\n\n## Log\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nAfter the table | not a row\n"
        self.assertEqual(log_table(text), [["a", "b"], ["---", "---"], ["1", "2"]])
        self.assertEqual(log_table("# no log here"), [])


if __name__ == "__main__":
    unittest.main()
