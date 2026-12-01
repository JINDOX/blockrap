"""The written documentation must match the real code.

These tests read the Markdown files and check what they claim:

  * every json block tagged blockrap-steps, blockrap-palette or holding a full blueprint is
    accepted by the real loader and compiles for Java and Bedrock,
  * every `blockrap ...` command uses a real sub-command and real options, and parses
    completely when it is written out in full,
  * every `test_name` that a document points to exists in tests/,
  * numbers in the format reference equal the constants in the code,
  * relative links and repository paths written in the documents exist,
  * the files in examples/ are exactly what `blockrap example` prints.

The seven skills that came from the project owner's older work are not checked here; they have
their own structure test in tests/test_tools.py.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import shlex
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

from blockrap import blueprint as bp_mod
from blockrap import cli
from blockrap.audit.__main__ import build_parser as audit_parser
from blockrap.blueprint import BlueprintError, build, parse
from blockrap.emit import FILL_LIMIT, EmitOptions, compile_commands
from blockrap.examples import EXAMPLES, example_json
from blockrap.packs import BEDROCK_FILE_LIMIT, CHAIN_LIMIT, CHAIN_MARGIN
from tools import check_skills

ROOT = Path(__file__).resolve().parent.parent
OWNER_SKILLS = {
    "bedrock-addon-merge-fps", "bedrock-commandblocks-to-functions", "bedrock-organized-city-generator",
    "bedrock-world-leveldb", "java-structures-to-bedrock", "mc-master-builder", "minecraft-bedrock-addon",
}
SHELL_LANGS = {"bash", "sh", "shell", "console", "zsh"}
PLACEHOLDER_PALETTE = {
    "wall": "minecraft:stone", "trim": "minecraft:oak_log", "roof": "minecraft:spruce_planks",
    "floor": "minecraft:oak_planks", "glass": "minecraft:glass", "light": "minecraft:glowstone",
}
FORMAT_DOC = "skills/blockrap-build/references/blueprint-format.md"
EDITIONS_DOC = "skills/blockrap-build/references/editions.md"


def doc_files() -> List[Path]:
    """Markdown files that these tests are responsible for."""
    out = []
    for p in sorted(ROOT.rglob("*.md")):
        parts = p.relative_to(ROOT).parts
        if "__pycache__" in parts or any(x.startswith(".") and x != ".github" for x in parts):
            continue
        if len(parts) > 1 and parts[0] == "skills" and parts[1] in OWNER_SKILLS:
            continue
        out.append(p)
    return out


@dataclass
class Fence:
    path: Path
    line: int
    info: str
    body: str

    @property
    def lang(self) -> str:
        return self.info.split()[0].lower() if self.info.split() else ""

    @property
    def tags(self) -> List[str]:
        return [w.lower() for w in self.info.split()[1:]]

    def where(self) -> str:
        return "%s:%d" % (self.path.relative_to(ROOT).as_posix(), self.line)


def fences(path: Path) -> List[Fence]:
    lines = path.read_text(encoding="utf-8").split("\n")
    out: List[Fence] = []
    i = 0
    while i < len(lines):
        m = re.match(r"^\s*(`{3,}|~{3,})\s*(.*)$", lines[i])
        if not m:
            i += 1
            continue
        marker, info = m.group(1), m.group(2).strip()
        j, body = i + 1, []
        while j < len(lines) and not re.match(r"^\s*%s\s*$" % re.escape(marker), lines[j]):
            body.append(lines[j])
            j += 1
        out.append(Fence(path, i + 1, info, "\n".join(body)))
        i = j + 1
    return out


def all_fences() -> Iterator[Fence]:
    for p in doc_files():
        yield from fences(p)


def documented_commands(path: Path) -> Iterator[Tuple[int, str, bool]]:
    """(line, command, written_in_a_code_block) for each blockrap command in a document."""
    lines = path.read_text(encoding="utf-8").split("\n")
    in_fence, lang, pending = False, "", ""
    for n, line in enumerate(lines, 1):
        m = re.match(r"^\s*(`{3,}|~{3,})\s*(\S*)", line)
        if m:
            in_fence = not in_fence
            lang = m.group(2).lower() if in_fence else ""
            pending = ""
            continue
        if in_fence:
            if lang not in SHELL_LANGS:
                continue
            s = re.sub(r"^\$\s+", "", line.strip())
            if pending:
                s = pending + " " + s
                pending = ""
            if s.endswith("\\"):
                pending = s[:-1].strip()
                continue
            if s.startswith("blockrap "):
                yield n, s, True
        else:
            for c in re.finditer(r"`(blockrap(?: [^`]*)?)`", line):
                yield n, c.group(1).strip(), False


def defined_tests() -> set:
    names = set()
    for p in (ROOT / "tests").glob("test_*.py"):
        names |= set(re.findall(r"def (test_[A-Za-z0-9_]+)\(", p.read_text(encoding="utf-8")))
    return names


def sub_parsers() -> dict:
    parser = cli.build_parser()
    for action in parser._actions:  # noqa: SLF001 - argparse has no public way to list sub-commands
        if isinstance(action, argparse._SubParsersAction):  # noqa: SLF001
            return dict(action.choices)
    raise AssertionError("no sub-commands found")


def is_placeholder(token: str) -> bool:
    return bool(re.fullmatch(r"[A-Z][A-Z0-9_]*", token)) or any(c in token for c in "<>[]{}|") or token == "..."


def run_parser(parser: argparse.ArgumentParser, args: List[str]) -> Optional[str]:
    """None if the arguments parse, otherwise argparse's error message."""
    err, out = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            parser.parse_args(args)
    except SystemExit as exc:
        return None if exc.code in (0, None) else err.getvalue().strip().splitlines()[-1]
    return None


def steps_blueprint(steps: list) -> dict:
    return {"schema": bp_mod.SCHEMA, "name": "Doc snippet", "palette": dict(PLACEHOLDER_PALETTE), "steps": steps}


def compiles_everywhere(testcase: unittest.TestCase, blueprint, label: str) -> None:
    for target in ("java", "bedrock"):
        cmds = compile_commands(blueprint, EmitOptions(target=target))
        testcase.assertTrue(cmds, "%s: nothing to build for %s" % (label, target))


class JsonBlockTests(unittest.TestCase):
    def test_there_are_snippets_to_check(self):
        kinds = [f.tags for f in all_fences() if f.lang == "json"]
        self.assertGreaterEqual(sum("blockrap-steps" in k for k in kinds), 10)
        self.assertGreaterEqual(sum("blockrap-palette" in k for k in kinds), 1)

    def test_steps_snippets_build_and_compile(self):
        for f in all_fences():
            if f.lang == "json" and "blockrap-steps" in f.tags:
                with self.subTest(f.where()):
                    steps = json.loads(f.body)
                    self.assertIsInstance(steps, list)
                    try:
                        blueprint = build(steps_blueprint(steps))
                    except BlueprintError as exc:
                        self.fail("%s: %s" % (f.where(), "; ".join(exc.errors)))
                    compiles_everywhere(self, blueprint, f.where())

    def test_palette_snippets_are_valid(self):
        for f in all_fences():
            if f.lang == "json" and "blockrap-palette" in f.tags:
                with self.subTest(f.where()):
                    data = json.loads("{" + f.body + "}")
                    self.assertEqual(list(data), ["palette"])
                    keys = list(data["palette"])
                    probe = {"schema": bp_mod.SCHEMA, "palette": data["palette"],
                             "steps": [{"op": "set", "at": [i, 0, 0], "block": k} for i, k in enumerate(keys)]}
                    try:
                        build(probe)
                    except BlueprintError as exc:
                        self.fail("%s: %s" % (f.where(), "; ".join(exc.errors)))

    def test_full_blueprints_build_and_compile(self):
        found = 0
        for f in all_fences():
            if f.lang != "json" or f.tags:
                continue
            if '"schema"' not in f.body:
                continue
            found += 1
            with self.subTest(f.where()):
                try:
                    blueprint = parse(f.body)
                except BlueprintError as exc:
                    self.fail("%s: %s" % (f.where(), "; ".join(exc.errors)))
                compiles_everywhere(self, blueprint, f.where())
        self.assertGreaterEqual(found, 1)

    def test_every_json_block_is_tagged_or_valid_json(self):
        for f in all_fences():
            if f.lang != "json" or f.tags:
                continue
            with self.subTest(f.where()):
                try:
                    json.loads(f.body)
                except ValueError as exc:
                    self.fail("%s: untagged json block is not valid JSON (%s). Tag it blockrap-steps or "
                              "blockrap-palette, or fix it." % (f.where(), exc))


class CommandTests(unittest.TestCase):
    def test_there_are_commands_to_check(self):
        total = sum(1 for p in doc_files() for _ in documented_commands(p))
        self.assertGreaterEqual(total, 20)

    def test_documented_commands_match_the_real_parser(self):
        subs = sub_parsers()
        audit = audit_parser()
        for p in doc_files():
            for line, cmd, in_block in documented_commands(p):
                where = "%s:%d" % (p.relative_to(ROOT).as_posix(), line)
                with self.subTest(where + " " + cmd):
                    try:
                        tokens = shlex.split(cmd)
                    except ValueError as exc:
                        self.fail("%s: cannot split %r (%s)" % (where, cmd, exc))
                    if len(tokens) < 2:
                        continue
                    name = tokens[1]
                    if name in ("-h", "--help", "--version"):
                        continue
                    self.assertIn(name, subs, "%s: unknown sub-command %r" % (where, name))
                    parser = audit if name == "audit" else subs[name]
                    known = set(parser._option_string_actions)  # noqa: SLF001
                    rest = tokens[2:]
                    for tok in rest:
                        if tok.startswith("-") and not re.fullmatch(r"-\d+", tok):
                            self.assertIn(tok.split("=", 1)[0], known, "%s: %r is not an option of '%s'" % (where, tok, name))
                    if any(is_placeholder(t) for t in rest):
                        continue
                    problem = run_parser(parser, rest)
                    if problem is None:
                        continue
                    if not in_block and "arguments are required" in problem:
                        continue  # an inline fragment such as `blockrap send --dimension nether`
                    self.fail("%s: %s -> %s" % (where, cmd, problem))

    def test_the_checker_itself_catches_a_bad_option(self):
        subs = sub_parsers()
        self.assertNotIn("--nonsense", set(subs["send"]._option_string_actions))  # noqa: SLF001
        self.assertIsNotNone(run_parser(subs["send"], ["plan.json", "--origin", "a", "b", "c"]))
        self.assertIsNotNone(run_parser(subs["compile"], ["plan.json", "--target", "ps5", "-o", "out"]))
        self.assertIsNone(run_parser(subs["compile"], ["plan.json", "--target", "java", "-o", "out", "--zip"]))


class ReferenceTests(unittest.TestCase):
    def test_test_names_in_docs_exist(self):
        defined = defined_tests()
        mentioned = 0
        for p in doc_files():
            for m in re.finditer(r"`(test_[A-Za-z0-9_]+)`", p.read_text(encoding="utf-8")):
                mentioned += 1
                with self.subTest("%s %s" % (p.relative_to(ROOT).as_posix(), m.group(1))):
                    self.assertIn(m.group(1), defined)
        self.assertGreaterEqual(mentioned, 10)

    def test_relative_links_resolve(self):
        for p in doc_files():
            with self.subTest(p.relative_to(ROOT).as_posix()):
                self.assertEqual(check_skills.check_links(p, p.read_text(encoding="utf-8")), [])

    def test_repository_paths_in_docs_exist(self):
        for p in doc_files():
            with self.subTest(p.relative_to(ROOT).as_posix()):
                skill_dir = p
                while skill_dir != ROOT and skill_dir.parent != ROOT / "skills" and skill_dir.parent != ROOT:
                    skill_dir = skill_dir.parent
                if skill_dir == p or skill_dir.parent != ROOT / "skills":
                    skill_dir = ROOT
                self.assertEqual(check_skills.check_paths(p, p.read_text(encoding="utf-8"), skill_dir, ROOT), [])


class NumberTests(unittest.TestCase):
    """Limits written in prose must equal the constants in the code."""

    def number_in(self, relpath: str, pattern: str) -> List[int]:
        text = (ROOT / relpath).read_text(encoding="utf-8")
        m = re.search(pattern, text)
        self.assertIsNotNone(m, "%s no longer contains text matching %r" % (relpath, pattern))
        return [int(g.replace(",", "")) for g in m.groups()]  # type: ignore[union-attr]

    def test_format_reference_limits(self):
        cases = [
            (r"at most ([\d,]+) steps", [bp_mod.MAX_STEPS]),
            (r"between -([\d,]+) and ([\d,]+)", [bp_mod.MAX_COORD, bp_mod.MAX_COORD]),
            (r"within \+/- ([\d,]+)", [bp_mod.MAX_EXTENT]),
            (r"is at most ([\d,]+) characters long", [bp_mod.MAX_ROLE_LEN]),
            (r"\(1 to ([\d,]+)\)", [bp_mod.MAX_COUNT]),
            (r"Up to ([\d,]+) levels of nesting", [bp_mod.MAX_REPEAT_DEPTH]),
            (r"File size ([\d,]+) MB", [bp_mod.MAX_FILE_BYTES // 1_000_000]),
            (r"at most ([\d,]+) placements", [bp_mod.MAX_OPS]),
            (r"larger than ([\d,]+) blocks", [FILL_LIMIT]),
            (r"\(up to ([\d,]+)\)", [bp_mod.MAX_ERRORS]),
            (r"up to ([\d,]+) characters, plain text", [bp_mod.MAX_DESCRIPTION]),
        ]
        for pattern, expected in cases:
            with self.subTest(pattern):
                self.assertEqual(self.number_in(FORMAT_DOC, pattern), expected)

    def test_edition_limits(self):
        cases = [
            (r"Blocks per `fill` \| ([\d,]+)", [FILL_LIMIT]),
            (r"about ([\d,]+) by default \(`maxCommandChainLength`\)", [CHAIN_LIMIT]),
            (r"warns above ([\d,]+) commands", [CHAIN_LIMIT - CHAIN_MARGIN]),
            (r"Commands per Bedrock function file \| about ([\d,]+)", [BEDROCK_FILE_LIMIT]),
        ]
        for pattern, expected in cases:
            with self.subTest(pattern):
                self.assertEqual(self.number_in(EDITIONS_DOC, pattern), expected)

    def test_safety_model_numbers(self):
        from blockrap import rcon
        text = (ROOT / "skills/blockrap-control/references/safety-model.md").read_text(encoding="utf-8")
        self.assertIn("{:,}".format(rcon.MAX_COMMAND_BYTES), text)
        self.assertIn("20,000", text)
        self.assertIn("{:,}".format(FILL_LIMIT), text)


class ExampleFileTests(unittest.TestCase):
    def test_example_files_match_the_command(self):
        for name in EXAMPLES:
            with self.subTest(name):
                path = ROOT / "examples" / ("%s.json" % name)
                self.assertTrue(path.is_file(), "run: blockrap example %s > examples/%s.json" % (name, name))
                self.assertEqual(path.read_text(encoding="utf-8"), example_json(name))

    def test_no_stray_example_files(self):
        names = sorted(p.name for p in (ROOT / "examples").glob("*.json"))
        self.assertEqual(names, sorted("%s.json" % n for n in EXAMPLES))

    def test_example_files_are_valid_blueprints(self):
        for p in sorted((ROOT / "examples").glob("*.json")):
            with self.subTest(p.name):
                compiles_everywhere(self, parse(p.read_text(encoding="utf-8")), p.name)


if __name__ == "__main__":
    unittest.main()
