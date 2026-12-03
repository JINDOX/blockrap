"""Tests for tools/check_skills.py. Every rule has a passing and a failing case."""
from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from typing import Dict

from tools import check_skills as cs

ROOT = Path(__file__).resolve().parent.parent

GOOD = """---
name: demo-skill
description: Does one small thing. Use it when the user asks for the small thing.
---

# Demo

Read `references/notes.md` first.
"""


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.skills = self.root / "skills"
        self.skills.mkdir()

    def make(self, name: str, files: Dict[str, str]) -> Path:
        base = self.skills / name
        for rel, text in files.items():
            p = base / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        return base

    def good(self, name: str = "demo-skill", **extra: str) -> Path:
        files = {"SKILL.md": GOOD.replace("demo-skill", name), "references/notes.md": "# Notes\n"}
        files.update(extra)
        return self.make(name, files)

    def problems(self) -> list:
        return cs.check_all(self.skills)

    def assertProblem(self, fragment: str) -> None:
        found = self.problems()
        self.assertTrue(any(fragment in p for p in found), "expected %r in %r" % (fragment, found))


class FrontmatterTests(Base):
    def test_a_good_skill_has_no_problems(self):
        self.good()
        self.assertEqual(self.problems(), [])

    def test_missing_skill_md(self):
        (self.skills / "empty-skill").mkdir()
        self.assertProblem("SKILL.md is missing")

    def test_must_start_with_marker_line(self):
        self.make("demo-skill", {"SKILL.md": "# no frontmatter\n"})
        self.assertProblem("must start with a line containing only ---")

    def test_unclosed_block(self):
        self.make("demo-skill", {"SKILL.md": "---\nname: demo-skill\ndescription: x\n"})
        self.assertProblem("not closed")

    def test_name_must_match_folder(self):
        self.make("demo-skill", {"SKILL.md": GOOD.replace("name: demo-skill", "name: other-name")})
        self.assertProblem("does not match the folder name")

    def test_name_characters(self):
        for bad in ("Demo-Skill", "demo_skill", "-demo", "demo--skill", "demo skill"):
            with self.subTest(bad=bad):
                self.assertTrue(any("lowercase" in p for p in cs.check_frontmatter(Path("x") / bad, GOOD.replace("name: demo-skill", "name: " + bad))))

    def test_name_too_long(self):
        long_name = "a" * 65
        problems = cs.check_frontmatter(Path(long_name), GOOD.replace("name: demo-skill", "name: " + long_name))
        self.assertTrue(any("longer than 64" in p for p in problems))

    def test_missing_name_and_description(self):
        problems = cs.check_frontmatter(Path("demo-skill"), "---\nlicense: MIT\n---\n")
        self.assertIn("missing `name`", problems)
        self.assertIn("missing `description`", problems)

    def test_description_limits(self):
        long_text = GOOD.replace("Does one small thing.", "x" * 1100)
        self.assertTrue(any("maximum 1024" in p for p in cs.check_frontmatter(Path("demo-skill"), long_text)))
        angle = GOOD.replace("small thing.", "a <tag> thing.")
        self.assertTrue(any("< or >" in p for p in cs.check_frontmatter(Path("demo-skill"), angle)))

    def test_unknown_and_duplicate_keys(self):
        extra = GOOD.replace("---\n\n#", "color: red\n---\n\n#", 1)
        self.assertTrue(any("unknown frontmatter key" in p for p in cs.check_frontmatter(Path("demo-skill"), extra)))
        dup = GOOD.replace("---\n\n#", "name: demo-skill\n---\n\n#", 1)
        self.assertTrue(any("appears twice" in p for p in cs.check_frontmatter(Path("demo-skill"), dup)))

    def test_quoted_and_folded_values(self):
        text = '---\nname: "demo-skill"\ndescription: first part\n  second part\n---\nbody\n'
        data, err = cs.parse_frontmatter(text)
        self.assertIsNone(err)
        self.assertEqual(data["name"], "demo-skill")
        self.assertEqual(data["description"], "first part second part")

    def test_too_many_lines(self):
        self.good()
        (self.skills / "demo-skill" / "SKILL.md").write_text(GOOD + "line\n" * 520, encoding="utf-8")
        self.assertProblem("maximum 500")


class PathAndLinkTests(Base):
    def test_missing_backticked_path(self):
        self.good()
        (self.skills / "demo-skill" / "SKILL.md").write_text(GOOD + "\nSee `references/missing.md`.\n", encoding="utf-8")
        self.assertProblem("references/missing.md")

    def test_missing_path_inside_code_block_and_command(self):
        self.good()
        body = GOOD + "\n```bash\npython3 scripts/run.py input.json\n```\n"
        (self.skills / "demo-skill" / "SKILL.md").write_text(body, encoding="utf-8")
        self.assertProblem("scripts/run.py")

    def test_existing_paths_pass(self):
        self.good(**{"scripts/run.py": "print(1)\n"})
        body = GOOD + "\nRun `python3 scripts/run.py` and see `skills/demo-skill`.\n"
        (self.skills / "demo-skill" / "SKILL.md").write_text(body, encoding="utf-8")
        self.assertEqual(self.problems(), [])

    def test_placeholders_and_wildcards_are_not_paths(self):
        self.good()
        body = GOOD + "\nUse `scripts/<name>.py`, `scripts/*.py` and `references/{a,b}.md`.\n"
        (self.skills / "demo-skill" / "SKILL.md").write_text(body, encoding="utf-8")
        self.assertEqual(self.problems(), [])

    def test_pack_layout_paths_are_allowed(self):
        self.good()
        (self.skills / "demo-skill" / "SKILL.md").write_text(GOOD + "\nThe pack has `scripts/main.js`.\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])

    def test_links(self):
        self.good()
        body = GOOD + "\n[ok](references/notes.md) [web](https://example.org) [top](#demo) [bad](references/nope.md)\n"
        (self.skills / "demo-skill" / "SKILL.md").write_text(body, encoding="utf-8")
        found = [p for p in self.problems() if "link target" in p]
        self.assertEqual(len(found), 1)
        self.assertIn("references/nope.md", found[0])

    def test_links_inside_code_blocks_are_examples(self):
        self.good()
        body = GOOD + "\n```markdown\n[example](nowhere.md)\n```\n"
        (self.skills / "demo-skill" / "SKILL.md").write_text(body, encoding="utf-8")
        self.assertEqual(self.problems(), [])


class HygieneTests(Base):
    def test_cache_folder_and_junk(self):
        self.good(**{"scripts/__pycache__/x.cpython-313.pyc": "x", ".DS_Store": "x"})
        found = self.problems()
        self.assertTrue(any("cache or tool folder" in p for p in found), found)
        self.assertTrue(any("junk file" in p for p in found), found)

    def test_symlink_is_refused(self):
        base = self.good()
        try:
            (base / "link.md").symlink_to(base / "SKILL.md")
        except OSError:
            self.skipTest("symlinks not available")
        self.assertProblem("symbolic links")

    def test_big_file(self):
        base = self.good()
        (base / "big.bin").write_bytes(b"0" * (cs.MAX_FILE_BYTES + 1))
        self.assertProblem("larger than")

    def test_no_skills_at_all(self):
        self.assertProblem("no skills found")

    def test_not_a_folder(self):
        self.assertEqual(cs.check_all(self.root / "nope"), ["%s: not a folder" % (self.root / "nope")])


class SharedCopyTests(Base):
    def test_identical_copies_pass(self):
        self.good("one-skill", **{"scripts/bdb.py": "x = 1\n"})
        self.good("two-skill", **{"scripts/bdb.py": "x = 1\n"})
        self.assertEqual(cs.check_shared(self.skills), [])

    def test_different_copies_are_reported(self):
        self.good("one-skill", **{"scripts/bdb.py": "x = 1\n"})
        self.good("two-skill", **{"scripts/bdb.py": "x = 2\n"})
        found = cs.check_shared(self.skills)
        self.assertEqual(len(found), 1)
        self.assertIn("copies differ", found[0])


class CommandLineTests(Base):
    def run_main(self, *args: str):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cs.main(list(args))
        return code, out.getvalue()

    def test_ok_exit_zero(self):
        self.good()
        code, out = self.run_main(str(self.skills))
        self.assertEqual(code, 0)
        self.assertIn("OK  1 skills checked", out)

    def test_problem_exit_one(self):
        self.make("demo-skill", {"SKILL.md": "nothing\n"})
        code, out = self.run_main(str(self.skills))
        self.assertEqual(code, 1)
        self.assertIn("PROBLEM", out)

    def test_usage(self):
        code, _ = self.run_main("a", "b")
        self.assertEqual(code, 2)
        code, out = self.run_main("--help")
        self.assertEqual(code, 0)
        self.assertIn("Usage", out)


class RealRepositoryTests(unittest.TestCase):
    def test_the_real_skills_pass(self):
        self.assertEqual(cs.check_all(ROOT / "skills"), [])

    def test_expected_skills_are_present(self):
        names = sorted(p.name for p in (ROOT / "skills").iterdir() if p.is_dir())
        self.assertEqual(names, [
            "bedrock-addon-merge-fps", "bedrock-commandblocks-to-functions", "bedrock-organized-city-generator",
            "bedrock-world-leveldb", "blockrap", "blockrap-build", "blockrap-control", "blockrap-design",
            "java-structures-to-bedrock", "mc-master-builder", "minecraft-bedrock-addon", "skill-audit"])


if __name__ == "__main__":
    unittest.main()
