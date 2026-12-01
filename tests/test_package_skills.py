"""Tests for scripts/package_skills.py: reproducible .skill files, and refusals that write nothing."""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from scripts import _common as common
from scripts import package_skills
from tests.scripthelp import ROOT, capture

SKILL_MD = "---\nname: %s\ndescription: A skill that is only used in a test.\n---\n\n# %s\n"


def make_skill(skills: Path, name: str, extra=None) -> Path:
    folder = skills / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(SKILL_MD % (name, name), encoding="utf-8")
    for rel, data in (extra or {}).items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return folder


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="blockrap-pack-"))
        self.addCleanup(common.remove_tree, self.tmp)
        self.skills = self.tmp / "skills"
        self.out = self.tmp / "out"

    def pack(self, *names):
        return capture(package_skills.main, list(names) + ["-o", str(self.out), "--skills-dir", str(self.skills)])

    def members(self, name):
        with zipfile.ZipFile(str(self.out / (name + ".skill"))) as z:
            return z.namelist()


class TestContent(Base):
    def test_one_file_per_skill_with_one_top_folder(self):
        make_skill(self.skills, "alpha", {"references/a.md": "# a\n"})
        make_skill(self.skills, "beta")
        code, _, err = self.pack()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["alpha.skill", "beta.skill"])
        self.assertEqual(self.members("alpha"), ["alpha/SKILL.md", "alpha/references/a.md"])
        self.assertEqual(self.members("beta"), ["beta/SKILL.md"])

    def test_only_the_named_skills_are_packed(self):
        make_skill(self.skills, "alpha")
        make_skill(self.skills, "beta")
        code, _, _ = self.pack("beta", "beta")
        self.assertEqual(code, 0)
        self.assertEqual([p.name for p in self.out.iterdir()], ["beta.skill"])

    def test_junk_is_left_out_and_reported(self):
        make_skill(self.skills, "alpha", {"__pycache__/x.pyc": b"\0", ".DS_Store": b"x", "notes.swp": b"x",
                                          "scripts/a.py~": "x", "scripts/run.py": "print(1)\n"})
        code, out, _ = self.pack()
        self.assertEqual(code, 0)
        self.assertEqual(self.members("alpha"), ["alpha/SKILL.md", "alpha/scripts/run.py"])
        self.assertIn("left out 4 junk files", out)

    def test_files_are_stored_with_fixed_dates_and_modes(self):
        make_skill(self.skills, "alpha", {"scripts/run.sh": "#!/bin/sh\necho hi\n", "references/a.md": "# a\n"})
        self.pack()
        with zipfile.ZipFile(str(self.out / "alpha.skill")) as z:
            for info in z.infolist():
                self.assertEqual(info.date_time, package_skills.FIXED_TIME)
                self.assertEqual(info.compress_type, zipfile.ZIP_STORED)
            modes = {i.filename: (i.external_attr >> 16) & 0o777 for i in z.infolist()}
        self.assertEqual(modes["alpha/scripts/run.sh"], 0o755)
        self.assertEqual(modes["alpha/references/a.md"], 0o644)

    def test_the_same_folder_gives_the_same_bytes_even_when_file_dates_change(self):
        folder = make_skill(self.skills, "alpha", {"references/a.md": "# a\n"})
        self.pack()
        first = (self.out / "alpha.skill").read_bytes()
        for path in folder.rglob("*"):
            os.utime(str(path), (1_000_000_000, 1_000_000_000))
        self.pack()
        self.assertEqual((self.out / "alpha.skill").read_bytes(), first)

    def test_a_changed_file_changes_the_bytes(self):
        folder = make_skill(self.skills, "alpha", {"references/a.md": "# a\n"})
        self.pack()
        first = (self.out / "alpha.skill").read_bytes()
        (folder / "references" / "a.md").write_text("# changed\n", encoding="utf-8")
        self.pack()
        self.assertNotEqual((self.out / "alpha.skill").read_bytes(), first)

    def test_the_printed_checksum_is_the_checksum_of_the_file(self):
        make_skill(self.skills, "alpha")
        _, out, _ = self.pack()
        digest = hashlib.sha256((self.out / "alpha.skill").read_bytes()).hexdigest()
        self.assertIn("sha256 " + digest, out)

    def test_default_output_folder_is_dist_skills(self):
        make_skill(self.skills, "alpha")
        with mock.patch.object(package_skills, "REPO_ROOT", self.tmp):
            code, _, _ = capture(package_skills.main, ["--skills-dir", str(self.skills)])
        self.assertEqual(code, 0)
        self.assertTrue((self.tmp / "dist" / "skills" / "alpha.skill").is_file())

    def test_the_script_runs_from_any_folder_in_isolated_mode(self):
        make_skill(self.skills, "alpha")
        script = ROOT / "scripts" / "package_skills.py"
        proc = subprocess.run([sys.executable, "-I", str(script), "-o", str(self.out), "--skills-dir", str(self.skills)],
                              cwd=str(self.tmp), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((self.out / "alpha.skill").is_file())


class TestRefusals(Base):
    def test_unknown_skill_and_unsafe_names(self):
        make_skill(self.skills, "alpha")
        for bad in ("nope", "../alpha", "a/b"):
            code, _, err = self.pack(bad)
            self.assertEqual(code, 2, bad)
            self.assertIn("Unknown skill", err)
        self.assertFalse(self.out.exists())

    def test_no_skills_found(self):
        self.skills.mkdir()
        code, _, err = self.pack()
        self.assertEqual(code, 2)
        self.assertIn("No skills found", err)

    def test_output_inside_the_skills_folder_is_refused(self):
        make_skill(self.skills, "alpha")
        code, _, err = capture(package_skills.main,
                               ["-o", str(self.skills / "alpha" / "dist"), "--skills-dir", str(self.skills)])
        self.assertEqual(code, 2)
        self.assertIn("must not be inside", err)

    def test_one_bad_skill_means_nothing_is_written(self):
        make_skill(self.skills, "good")
        bad = make_skill(self.skills, "bad")
        (bad / "SKILL.md").write_text(SKILL_MD % ("other", "x"), encoding="utf-8")
        code, _, err = self.pack()
        self.assertEqual(code, 1)
        self.assertIn("bad was not packed", err)
        self.assertIn("Nothing was written", err)
        self.assertFalse(self.out.exists())

    def test_symbolic_links_are_refused(self):
        folder = make_skill(self.skills, "alpha")
        try:
            os.symlink(str(self.tmp), str(folder / "link"))
        except (OSError, NotImplementedError):
            self.skipTest("this system cannot make symbolic links")
        code, _, err = self.pack()
        self.assertEqual(code, 1)
        self.assertIn("symbolic links are not allowed", err)
        self.assertFalse(self.out.exists())

    def test_a_file_that_is_too_big_is_refused(self):
        make_skill(self.skills, "alpha", {"big.bin": b"x" * 50})
        with mock.patch.object(package_skills, "MAX_FILE_BYTES", 40):
            code, _, err = self.pack()
        self.assertEqual(code, 1)
        self.assertIn("big.bin: larger than", err)

    def test_skill_md_that_is_not_utf8_is_refused(self):
        folder = make_skill(self.skills, "alpha")
        (folder / "SKILL.md").write_bytes(b"\xff\xfe\x00bad")
        code, _, err = self.pack()
        self.assertEqual(code, 1)
        self.assertIn("cannot be read as UTF-8", err)

    def test_no_half_written_file_is_left_behind(self):
        make_skill(self.skills, "alpha")
        with mock.patch.object(package_skills.os, "replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.pack()
        self.assertEqual([p.name for p in self.out.iterdir()], [])


class TestRealSkills(Base):
    def test_every_real_skill_packs_and_lists_exactly_its_files(self):
        code, _, err = capture(package_skills.main, ["-o", str(self.out)])
        self.assertEqual((code, err), (0, ""))
        skills = package_skills.find_skills(ROOT / "skills")
        self.assertGreaterEqual(len(skills), 11)
        for skill in skills:
            expected = sorted("%s/%s" % (skill.name, p.relative_to(skill).as_posix()) for p in skill.rglob("*")
                              if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith((".pyc", ".pyo")))
            self.assertEqual(self.members(skill.name), expected, skill.name)
            self.assertIn(skill.name + "/SKILL.md", expected)


if __name__ == "__main__":
    unittest.main()
