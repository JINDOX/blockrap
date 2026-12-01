"""Tests for examples/community: every shared blueprint must be valid for both editions, and the folder stays data-only.

The checks live in problems_in(). The tests below run it on the real files, and then run it on broken copies to
prove that it really notices each kind of mistake.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import List

from blockrap import cli
from blockrap.blueprint import BlueprintError, load, slugify
from blockrap.emit import EmitOptions, compile_commands
from blockrap.examples import EXAMPLES

ROOT = Path(__file__).resolve().parent.parent
COMMUNITY = ROOT / "examples" / "community"
SEED = COMMUNITY / "stone-bridge.json"
MAX_BYTES = 100_000
FILE_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*\.json$")
STAND = re.compile(r"\bstand\b", re.IGNORECASE)


def community_files() -> List[Path]:
    return sorted(COMMUNITY.glob("*.json"))


def first_problem(exc: BlueprintError) -> str:
    return exc.errors[0] if exc.errors else "unknown problem"


def problems_in(path: Path, max_bytes: int = MAX_BYTES) -> List[str]:
    """What is wrong with one community blueprint. An empty list means that the file is fine."""
    problems: List[str] = []
    if not FILE_NAME.match(path.name):
        problems.append("the file name must be lower-case words joined by hyphens, ending in .json")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return problems + ["the file cannot be read (%s)" % exc.__class__.__name__]
    if len(raw) > max_bytes:
        problems.append("the file is larger than %d bytes" % max_bytes)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return problems + ["the file is not UTF-8 JSON"]
    description = data.get("description") if isinstance(data, dict) else None
    if not isinstance(description, str) or not STAND.search(description):
        problems.append('the description must say where to stand ("Stand at ...")')
    try:
        blueprint = load(path)
    except BlueprintError as exc:
        return problems + ["not a valid blueprint: %s" % first_problem(exc)]
    for target in ("java", "bedrock"):
        try:
            compile_commands(blueprint, EmitOptions(target=target))
        except BlueprintError as exc:
            problems.append("cannot be built for %s: %s" % (target, first_problem(exc)))
    return problems


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class TestTheFolder(unittest.TestCase):
    def test_the_guide_and_a_first_example_exist(self):
        self.assertTrue((COMMUNITY / "README.md").is_file())
        self.assertGreaterEqual(len(community_files()), 1)

    def test_the_folder_holds_only_the_guide_and_json_files(self):
        for p in sorted(COMMUNITY.iterdir()):
            with self.subTest(p.name):
                self.assertTrue(p.is_file() and not p.is_symlink(), "only plain files belong here")
                self.assertTrue(p.name == "README.md" or p.suffix == ".json", "only .json files and README.md belong here")

    def test_the_guide_states_the_size_limit_that_the_check_uses(self):
        text = (COMMUNITY / "README.md").read_text(encoding="utf-8")
        self.assertIn("%s bytes" % format(MAX_BYTES, ","), text)

    def test_two_files_never_make_the_same_pack_name(self):
        taken = {slugify(data["name"]): "the built-in example %s" % key for key, data in EXAMPLES.items()}
        for p in community_files():
            with self.subTest(p.name):
                slug = load(p).slug
                self.assertNotIn(slug, taken, "the pack name %r is already used by %s" % (slug, taken.get(slug)))
                taken[slug] = p.name


class TestEveryCommunityBlueprint(unittest.TestCase):
    def test_every_file_passes_the_checks(self):
        for p in community_files():
            with self.subTest(p.name):
                self.assertEqual(problems_in(p), [])

    def test_every_file_can_be_written_as_a_pack_for_both_editions(self):
        for p in community_files():
            for target in ("java", "bedrock"):
                with self.subTest("%s %s" % (p.name, target)):
                    out = Path(tempfile.mkdtemp(prefix="blockrap-community-out-"))
                    self.addCleanup(shutil.rmtree, str(out), True)
                    code, _, err = run_cli("compile", str(p), "-o", str(out), "--target", target)
                    self.assertEqual((code, err), (0, ""))
                    self.assertTrue(any(out.iterdir()))


class TestTheCheckItself(unittest.TestCase):
    """A check that cannot fail proves nothing, so each rule is tried on a file that breaks it."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="blockrap-community-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.good = json.loads(SEED.read_text(encoding="utf-8"))

    def write(self, name: str, data) -> Path:
        path = self.tmp / name
        if isinstance(data, bytes):
            path.write_bytes(data)
        else:
            path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    def test_a_good_file_has_no_problems(self):
        self.assertEqual(problems_in(self.write("good-one.json", self.good)), [])

    def test_bad_file_names_are_refused(self):
        for name in ("My Build.json", "Bridge.json", "a_b.json", "-a.json", "a--b.json", "a.JSON", "a.json.txt"):
            with self.subTest(name):
                self.assertTrue(any("file name" in p for p in problems_in(self.write(name, self.good))))

    def test_a_file_that_is_too_big_is_refused(self):
        path = self.write("big.json", dict(self.good, _note="x" * 300))
        self.assertTrue(any("larger than" in p for p in problems_in(path, max_bytes=200)))
        self.assertEqual(problems_in(path), [])

    def test_text_that_is_not_json_or_not_utf8_is_refused(self):
        for label, data in (("broken", "{oops"), ("latin", b"\xff\xfe\x00{}"), ("empty", "")):
            with self.subTest(label):
                self.assertIn("the file is not UTF-8 JSON", problems_in(self.write("x.json", data)))

    def test_the_description_must_say_where_to_stand(self):
        for label, description in (("missing", None), ("number", 5), ("no word", "A nice bridge."),
                                   ("part of a word", "A grandstanding bridge.")):
            with self.subTest(label):
                data = dict(self.good)
                data.pop("description", None)
                if description is not None:
                    data["description"] = description
                self.assertTrue(any("where to stand" in p for p in problems_in(self.write("x.json", data))))

    def test_an_invalid_blueprint_is_refused(self):
        for label, change in (("unknown operation", {"steps": [{"op": "teleport"}]}),
                              ("no steps", {"steps": []}),
                              ("extra command in a block id", {"palette": {"deck": "minecraft:stone; say hi"}}),
                              ("wrong schema", {"schema": "blockrap/99"})):
            with self.subTest(label):
                problems = problems_in(self.write("x.json", dict(self.good, **change)))
                self.assertTrue(any("not a valid blueprint" in p for p in problems), problems)

    def test_a_block_that_exists_on_one_edition_only_is_refused(self):
        data = dict(self.good, palette=dict(self.good["palette"], deck={"java": "minecraft:bricks"}))
        problems = problems_in(self.write("x.json", data))
        self.assertTrue(any("cannot be built for bedrock" in p for p in problems), problems)
        self.assertFalse(any("java" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
