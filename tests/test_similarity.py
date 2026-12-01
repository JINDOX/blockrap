"""Tests for tools/similarity.py (the copied-text finder)."""
from __future__ import annotations

import contextlib
import io
import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import Dict, Optional

from tools import similarity as sim


def passage(prefix: str, count: int) -> str:
    """Distinct words, so no run of words repeats by accident."""
    return " ".join("%s%d" % (prefix, i) for i in range(count))


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write(self, rel: str, text: str) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def make_zip(self, name: str, members: Dict[str, str], symlinks: Optional[Dict[str, str]] = None) -> Path:
        path = self.root / name
        with zipfile.ZipFile(path, "w") as zf:
            for member, text in members.items():
                zf.writestr(member, text)
            for member, target in (symlinks or {}).items():
                info = zipfile.ZipInfo(member)
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                zf.writestr(info, target)
        return path

    def run_cli(self, *args: str):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sim.main(list(args))
        return code, out.getvalue(), err.getvalue()


class WordTests(unittest.TestCase):
    def test_case_punctuation_and_layout_are_ignored(self):
        self.assertEqual(sim.words("Hello,  World!\n\tIt's-fine."), ["hello", "world", "it", "s", "fine"])

    def test_unicode_words(self):
        self.assertEqual(sim.words("مرحبا بالعالم"), ["مرحبا", "بالعالم"])


class CompareTests(Base):
    def index(self, text: str, n: int = 8) -> sim.Index:
        idx = sim.Index(n)
        idx.add("ref.md", text)
        return idx

    def test_copied_passage_is_found_even_if_reformatted(self):
        copied = passage("w", 60)
        idx = self.index("Intro words here.\n" + copied + "\nOutro words.")
        reformatted = "# New heading\n\n" + copied.upper().replace(" ", ",  ") + "\n\nMy own closing remarks here."
        result = sim.compare_text("mine.md", reformatted, idx, min_words=25)
        self.assertEqual(len(result.runs), 1)
        run = result.runs[0]
        self.assertGreaterEqual(run.length, 60)
        self.assertEqual(run.source, "ref.md")
        self.assertTrue(run.excerpt.startswith("w0 w1 w2"))

    def test_different_text_is_clean(self):
        idx = self.index(passage("a", 100))
        result = sim.compare_text("mine.md", passage("b", 100), idx, min_words=25)
        self.assertEqual((result.shared, result.runs), (0, []))
        self.assertEqual(result.overlap, 0.0)

    def test_a_short_shared_phrase_is_not_a_run(self):
        shared = passage("s", 12)
        idx = self.index(passage("a", 80) + " " + shared)
        mine = passage("b", 80) + " " + shared + " " + passage("c", 80)
        result = sim.compare_text("mine.md", mine, idx, min_words=25)
        self.assertEqual(result.runs, [])
        self.assertGreater(result.shared, 0)
        self.assertEqual(sim.flagged([result], 0.10), [])

    def test_scattered_copying_is_caught_by_the_overlap_rule(self):
        base = passage("w", 300).split()
        edited = [("changed%d" % i if i % 10 == 9 else w) for i, w in enumerate(base)]  # breaks every run
        idx = self.index(" ".join(base))
        result = sim.compare_text("mine.md", " ".join(edited), idx, min_words=25)
        self.assertEqual(result.runs, [])
        self.assertGreater(result.overlap, 0.10)
        self.assertEqual(sim.flagged([result], 0.10), [result])

    def test_files_shorter_than_a_shingle_are_ignored(self):
        idx = self.index(passage("a", 50))
        result = sim.compare_text("tiny.md", "just three words", idx, min_words=25)
        self.assertEqual((result.shingles, result.runs), (0, []))
        self.assertEqual(result.overlap, 0.0)


class ReferenceReadingTests(Base):
    def test_zip_member_is_read_and_labelled(self):
        z = self.make_zip("ref.zip", {"docs/a.md": passage("w", 40), "data/big.json": passage("w", 40)})
        idx = sim.build_index([z])
        self.assertEqual(idx.files, 1)  # the json member is not text we compare against
        result = sim.compare_text("m.md", passage("w", 40), idx, 25)
        self.assertEqual(result.runs[0].source, "ref.zip:docs/a.md")

    def test_unsafe_members_are_skipped_and_reported(self):
        z = self.make_zip("ref.zip", {"../evil.md": passage("w", 40), "/abs.md": passage("w", 40), "ok.md": passage("q", 40)},
                          symlinks={"link.md": "/etc/passwd"})
        idx = sim.build_index([z])
        self.assertEqual(idx.files, 1)
        reasons = " ".join(idx.skipped)
        self.assertIn("unsafe path", reasons)
        self.assertIn("symbolic link", reasons)

    def test_oversized_member_is_skipped(self):
        z = self.make_zip("ref.zip", {"big.md": passage("w", 400)})
        old = sim.MAX_MEMBER_BYTES
        sim.MAX_MEMBER_BYTES = 100
        self.addCleanup(setattr, sim, "MAX_MEMBER_BYTES", old)
        idx = sim.build_index([z])
        self.assertEqual(idx.files, 0)
        self.assertTrue(any("too large" in s for s in idx.skipped))

    def test_compression_bomb_ratio_is_refused(self):
        z = self.root / "bomb.zip"
        with zipfile.ZipFile(z, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("zeros.md", "a " * 300_000)
        idx = sim.build_index([z])
        self.assertEqual(idx.files, 0)
        self.assertTrue(any("compression ratio" in s for s in idx.skipped))

    def test_folder_and_single_file_references(self):
        self.write("refdir/sub/a.md", passage("w", 40))
        self.write("refdir/node_modules/b.md", passage("n", 40))
        single = self.write("single.txt", passage("s", 40))
        idx = sim.build_index([self.root / "refdir", single])
        self.assertEqual(idx.files, 2)
        self.assertTrue(any(src.endswith("sub/a.md") for src in idx.sources))

    def test_missing_reference_is_reported_not_fatal(self):
        idx = sim.build_index([self.root / "nope"])
        self.assertEqual(idx.files, 0)
        self.assertTrue(any("not found" in s for s in idx.skipped))

    def test_reference_code_is_never_executed(self):
        marker = self.root / "marker.txt"
        self.write("refdir/evil.py", "open(%r, 'w').write('ran')\n" % str(marker) + passage("w", 40))
        sim.build_index([self.root / "refdir"])
        self.assertFalse(marker.exists())


class TreeTests(Base):
    def test_excludes_and_junk_folders(self):
        self.write("proj/README.md", passage("w", 60))
        self.write("proj/LICENSE", passage("w", 60))
        self.write("proj/.git/x.md", passage("w", 60))
        self.write("proj/__pycache__/y.py", passage("w", 60))
        self.write("proj/data.bin", passage("w", 60))
        names = [p.relative_to(self.root / "proj").as_posix() for p in sim.candidate_files(self.root / "proj", ["LICENSE"])]
        self.assertEqual(names, ["README.md"])

    def test_compare_tree_reports_per_file(self):
        self.write("proj/a.md", passage("w", 60))
        self.write("proj/b.md", passage("z", 60))
        idx = sim.Index()
        idx.add("ref", passage("w", 60))
        results = {r.path: r for r in sim.compare_tree(self.root / "proj", idx, 25, [])}
        self.assertTrue(results["a.md"].runs)
        self.assertFalse(results["b.md"].runs)


class CommandLineTests(Base):
    def test_clean_run_exits_zero(self):
        self.write("proj/a.md", passage("b", 60))
        ref = self.write("ref/r.md", passage("a", 60))
        code, out, _ = self.run_cli(str(self.root / "proj"), "--against", str(ref.parent))
        self.assertEqual(code, 0)
        self.assertIn("to look at: 0", out)

    def test_copy_exits_one_and_shows_the_excerpt(self):
        self.write("proj/a.md", "My notes. " + passage("w", 60))
        self.make_zip("ref.zip", {"r.md": passage("w", 60)})
        code, out, _ = self.run_cli(str(self.root / "proj"), "--against", str(self.root / "ref.zip"))
        self.assertEqual(code, 1)
        self.assertIn("a.md", out)
        self.assertIn("ref.zip:r.md", out)
        self.assertIn("w0 w1 w2", out)

    def test_json_output(self):
        self.write("proj/a.md", passage("w", 60))
        self.write("ref/r.md", passage("w", 60))
        code, out, _ = self.run_cli(str(self.root / "proj"), "--against", str(self.root / "ref"), "--format", "json")
        data = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(data["files"][0]["path"], "a.md")
        self.assertGreaterEqual(data["files"][0]["runs"][0]["words"], 60)

    def test_usage_errors_exit_two(self):
        ref = self.write("ref/r.md", "x")
        code, _, err = self.run_cli(str(self.root / "missing"), "--against", str(ref))
        self.assertEqual(code, 2)
        self.assertIn("not a folder", err)
        self.write("proj/a.md", "x")
        code, _, err = self.run_cli(str(self.root / "proj"), "--against", str(ref), "--words", "10", "--min-words", "5")
        self.assertEqual(code, 2)
        code, _, _ = self.run_cli(str(self.root / "proj"))
        self.assertEqual(code, 2)

    def test_exclude_option(self):
        self.write("proj/a.md", passage("w", 60))
        self.write("ref/r.md", passage("w", 60))
        code, _, _ = self.run_cli(str(self.root / "proj"), "--against", str(self.root / "ref"), "--exclude", "a.md")
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
