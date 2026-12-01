#!/usr/bin/env python3
"""Find passages that were copied from other people's material.

Usage:
    python3 -I tools/similarity.py CANDIDATE --against REFERENCE [REFERENCE ...] [options]

CANDIDATE is a folder (your project). Each REFERENCE is a folder, a file, or a .zip / .skill
archive that you do NOT want to copy from. Nothing is extracted, imported or run: archives are
read in memory, and unsafe members (absolute paths, "..", symbolic links, very large files) are skipped.

How it works: text is cut into lower-case words (punctuation and layout are ignored). Every run of
WORDS words (default 8) in a reference is remembered. A candidate file is then checked word by word.
A stretch of at least --min-words words (default 25) that also appears in a reference is reported
as a copied passage, and a file whose shingles overlap a reference by more than --max-overlap
(default 10 %) is reported too. Matches are only *evidence to look at*: licence texts, shared
technical names and common code idioms can match without any copying.

Exit code: 0 nothing to look at, 1 something to look at, 2 usage error.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import stat
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

TEXT_SUFFIXES = {
    ".md", ".txt", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".sh", ".yml", ".yaml", ".mcfunction",
    ".kts", ".java", ".toml", ".cfg", ".rst",
}
CANDIDATE_SUFFIXES = TEXT_SUFFIXES | {".json"}
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "build", "dist"}
MAX_MEMBER_BYTES = 3_000_000
MAX_TOTAL_BYTES = 400_000_000
MAX_RATIO = 200          # uncompressed / compressed size of one archive member
_WORD = re.compile(r"\w+", re.UNICODE)


def words(text: str) -> List[str]:
    return _WORD.findall(text.lower())


@dataclass
class Run:
    start: int
    length: int
    source: str
    excerpt: str


@dataclass
class FileResult:
    path: str
    words: int
    shingles: int
    shared: int
    runs: List[Run] = field(default_factory=list)

    @property
    def overlap(self) -> float:
        return self.shared / self.shingles if self.shingles else 0.0


class Index:
    """Hashes of every WORDS-word run found in the reference material."""

    def __init__(self, n: int = 8) -> None:
        self.n = n
        self.sources: List[str] = []
        self.table: Dict[int, int] = {}
        self.files = 0
        self.skipped: List[str] = []

    def add(self, source: str, text: str) -> None:
        toks = words(text)
        sid = len(self.sources)
        self.sources.append(source)
        self.files += 1
        n = self.n
        for i in range(len(toks) - n + 1):
            self.table.setdefault(hash(" ".join(toks[i:i + n])), sid)


def _member_problem(info: zipfile.ZipInfo) -> Optional[str]:
    name = info.filename
    if name.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", name) or ".." in Path(name.replace("\\", "/")).parts:
        return "unsafe path"
    if stat.S_ISLNK(info.external_attr >> 16):
        return "symbolic link"
    if info.file_size > MAX_MEMBER_BYTES:
        return "too large"
    if info.compress_size and info.file_size / max(info.compress_size, 1) > MAX_RATIO:
        return "suspicious compression ratio"
    return None


def iter_reference_texts(path: Path, skipped: List[str]) -> Iterator[Tuple[str, str]]:
    """Yield (label, text) for every readable text file under a reference path."""
    if path.is_dir():
        for p in sorted(path.rglob("*")):
            if p.is_symlink() or not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
                continue
            if p.suffix.lower() in TEXT_SUFFIXES and p.stat().st_size <= MAX_MEMBER_BYTES:
                yield "%s:%s" % (path.name, p.relative_to(path).as_posix()), p.read_text(encoding="utf-8", errors="replace")
    elif zipfile.is_zipfile(path):
        total = 0
        with zipfile.ZipFile(path) as zf:
            for info in zf.infolist():
                if info.is_dir() or Path(info.filename).suffix.lower() not in TEXT_SUFFIXES:
                    continue
                problem = _member_problem(info)
                if problem:
                    skipped.append("%s:%s (%s)" % (path.name, info.filename, problem))
                    continue
                total += info.file_size
                if total > MAX_TOTAL_BYTES:
                    skipped.append("%s: stopped, archive is too large in total" % path.name)
                    return
                yield "%s:%s" % (path.name, info.filename), zf.read(info).decode("utf-8", errors="replace")
    elif path.is_file():
        if path.stat().st_size <= MAX_MEMBER_BYTES:
            yield path.name, path.read_text(encoding="utf-8", errors="replace")
    else:
        skipped.append("%s: not found" % path)


def build_index(references: Sequence[Path], n: int = 8) -> Index:
    idx = Index(n)
    for ref in references:
        for label, text in iter_reference_texts(Path(ref), idx.skipped):
            idx.add(label, text)
    return idx


def compare_text(path: str, text: str, idx: Index, min_words: int) -> FileResult:
    toks = words(text)
    n = idx.n
    count = len(toks) - n + 1
    if count <= 0:
        return FileResult(path, len(toks), 0, 0)
    hits: List[Optional[int]] = [idx.table.get(hash(" ".join(toks[i:i + n]))) for i in range(count)]
    result = FileResult(path, len(toks), count, sum(h is not None for h in hits))
    i = 0
    while i < count:
        if hits[i] is None:
            i += 1
            continue
        j = i
        while j < count and hits[j] is not None:
            j += 1
        length = (j - i) + n - 1
        if length >= min_words:
            excerpt = " ".join(toks[i:i + min(length, 24)])
            result.runs.append(Run(i, length, idx.sources[hits[i]], excerpt))  # type: ignore[index]
        i = j
    return result


def candidate_files(root: Path, excludes: Sequence[str]) -> Iterator[Path]:
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_symlink() or not p.is_file() or any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        if p.suffix.lower() not in CANDIDATE_SUFFIXES or p.stat().st_size > MAX_MEMBER_BYTES:
            continue
        if any(fnmatch.fnmatch(rel, pat) for pat in excludes):
            continue
        yield p


def compare_tree(root: Path, idx: Index, min_words: int, excludes: Sequence[str]) -> List[FileResult]:
    out = []
    for p in candidate_files(root, excludes):
        out.append(compare_text(p.relative_to(root).as_posix(), p.read_text(encoding="utf-8", errors="replace"), idx, min_words))
    return out


def flagged(results: Sequence[FileResult], max_overlap: float) -> List[FileResult]:
    return [r for r in results if r.runs or r.overlap > max_overlap]


def render(results: Sequence[FileResult], idx: Index, max_overlap: float, min_words: int) -> str:
    bad = flagged(results, max_overlap)
    lines = [
        "similarity check: %d candidate files against %d reference files (%d-word shingles)"
        % (len(results), idx.files, idx.n),
        "to look at: %d file(s)  [a stretch of >= %d shared words, or overlap > %d%%]" % (len(bad), min_words, round(max_overlap * 100)),
    ]
    for s in idx.skipped[:20]:
        lines.append("skipped reference member: " + s)
    if len(idx.skipped) > 20:
        lines.append("... and %d more skipped" % (len(idx.skipped) - 20))
    worst = sorted(results, key=lambda r: (-r.overlap, r.path))[:5]
    lines.append("highest overlap: " + ", ".join("%s %.1f%%" % (r.path, 100 * r.overlap) for r in worst))
    for r in bad:
        lines.append("")
        lines.append("%s  overlap %.1f%% (%d of %d shingles), longest shared stretch %d words"
                     % (r.path, 100 * r.overlap, r.shared, r.shingles, max((x.length for x in r.runs), default=0)))
        for run in sorted(r.runs, key=lambda x: -x.length)[:5]:
            lines.append("    %3d words  also in %s" % (run.length, run.source))
            lines.append("        \"%s\"" % run.excerpt)
    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="similarity.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("candidate", help="folder to check (your project)")
    ap.add_argument("--against", nargs="+", required=True, metavar="REFERENCE", help="folders, files or zip archives not to copy from")
    ap.add_argument("--words", type=int, default=8, help="shingle size in words (default 8)")
    ap.add_argument("--min-words", type=int, default=25, help="report shared stretches of at least this many words (default 25)")
    ap.add_argument("--max-overlap", type=float, default=0.10, help="report files above this overlap fraction (default 0.10)")
    ap.add_argument("--exclude", action="append", default=[], metavar="GLOB", help="skip candidate files matching this glob (repeatable)")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code not in (0, None) else 0
    root = Path(args.candidate)
    if not root.is_dir():
        print("error: candidate is not a folder: %s" % root, file=sys.stderr)
        return 2
    if args.words < 3 or args.min_words < args.words:
        print("error: need --words >= 3 and --min-words >= --words", file=sys.stderr)
        return 2
    idx = build_index([Path(r) for r in args.against], args.words)
    results = compare_tree(root, idx, args.min_words, args.exclude)
    bad = flagged(results, args.max_overlap)
    if args.format == "json":
        print(json.dumps({
            "reference_files": idx.files, "candidate_files": len(results), "skipped": idx.skipped,
            "files": [{"path": r.path, "words": r.words, "overlap": round(r.overlap, 4),
                       "runs": [{"words": x.length, "source": x.source, "excerpt": x.excerpt} for x in r.runs]}
                      for r in results if r in bad],
        }, indent=2))
    else:
        sys.stdout.write(render(results, idx, args.max_overlap, args.min_words))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
