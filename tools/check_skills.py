#!/usr/bin/env python3
"""Check that the skills in this repository are well formed.

Usage:  python3 tools/check_skills.py [SKILLS_DIR]      (default: ./skills)

It reads files only. It never runs or imports anything from the skills.

What it checks (the rules are unit-tested in tests/test_tools.py):
  1. Every folder in skills/ has a SKILL.md that starts with a frontmatter block.
  2. `name` is lowercase letters, digits and single hyphens, at most 64 characters,
     and equals the folder name. `description` is 1..1024 characters and has no < or >.
     Only known frontmatter keys are used, and no key appears twice.
  3. SKILL.md is at most 500 lines (long material belongs in references/).
  4. Paths written in `backticks` or code blocks that start with references/, scripts/,
     assets/, skills/, docs/ or examples/ really exist.
  5. Relative Markdown links resolve to files that exist.
  6. No cache or junk files (__pycache__, .pyc, .DS_Store ...) and no file over 1 MB.
  7. Files that must be identical copies (SHARED_COPIES) are byte for byte identical.

Exit code: 0 if everything is fine, 1 if there is any problem, 2 for a usage error.
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

NAME_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MAX_NAME = 64
MAX_DESCRIPTION = 1024
MAX_SKILL_LINES = 500
MAX_FILE_BYTES = 1_000_000
ALLOWED_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
JUNK_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git", "node_modules"}
JUNK_NAMES = {".DS_Store", "Thumbs.db"}
JUNK_SUFFIXES = (".pyc", ".pyo", ".swp", ".swo", "~")
# Same file in several skills: keep the copies identical so a fix lands everywhere.
SHARED_COPIES = ("bdb.py",)
# Paths that look like repo paths but name a file inside a Minecraft add-on pack that the
# skill teaches you to build (the pack is not part of this repository).
PACK_LAYOUT_PATHS = {"scripts/main.js"}

_PATH_IN_TEXT = re.compile(
    r"(?<![\w./~-])((?:references|scripts|assets|skills|docs|examples)/[A-Za-z0-9_./-]*[A-Za-z0-9_/])")
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_FENCE = re.compile(r"^(```|~~~)")
_LINK = re.compile(r"(?<!!)\[[^\]\n]*\]\(([^)\s]+)\)")


def parse_frontmatter(text: str) -> Tuple[Dict[str, str], Optional[str]]:
    """Return ({key: value}, error). A tiny reader for the simple `key: value` form."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, "the file must start with a line containing only ---"
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}, "the frontmatter block is not closed with ---"
    data: Dict[str, str] = {}
    key: Optional[str] = None
    for raw in lines[1:end]:
        if not raw.strip():
            continue
        if raw[:1] in (" ", "\t"):
            if key is None:
                return {}, "indented line before any key: %r" % raw.strip()[:40]
            data[key] = (data[key] + " " + raw.strip()).strip()
            continue
        m = re.match(r"([A-Za-z][A-Za-z0-9_-]*)\s*:\s*(.*)$", raw)
        if not m:
            return {}, "cannot read frontmatter line: %r" % raw[:60]
        key, value = m.group(1), m.group(2).strip()
        if key in data:
            return {}, "key %r appears twice" % key
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        data[key] = value
    return data, None


def check_frontmatter(skill_dir: Path, text: str) -> List[str]:
    problems: List[str] = []
    data, err = parse_frontmatter(text)
    if err:
        return [err]
    for k in data:
        if k not in ALLOWED_KEYS:
            problems.append("unknown frontmatter key %r (allowed: %s)" % (k, ", ".join(sorted(ALLOWED_KEYS))))
    name = data.get("name", "")
    if not name:
        problems.append("missing `name`")
    else:
        if len(name) > MAX_NAME:
            problems.append("`name` is longer than %d characters" % MAX_NAME)
        if not NAME_RE.fullmatch(name):
            problems.append("`name` %r must be lowercase letters, digits and single hyphens" % name)
        if name != skill_dir.name:
            problems.append("`name` %r does not match the folder name %r" % (name, skill_dir.name))
    desc = data.get("description", "")
    if not desc:
        problems.append("missing `description`")
    else:
        if len(desc) > MAX_DESCRIPTION:
            problems.append("`description` is %d characters (maximum %d)" % (len(desc), MAX_DESCRIPTION))
        if "<" in desc or ">" in desc:
            problems.append("`description` must not contain < or >")
    return problems


def _code_texts(text: str) -> List[Tuple[int, str]]:
    """(line number, text) of every inline code span and every line inside a fenced block."""
    out: List[Tuple[int, str]] = []
    in_fence = False
    for n, line in enumerate(text.split("\n"), 1):
        if _FENCE.match(line.strip()):
            in_fence = not in_fence
            continue
        if in_fence:
            out.append((n, line))
        else:
            out.extend((n, m.group(1)) for m in _CODE_SPAN.finditer(line))
    return out


def check_paths(md_file: Path, text: str, skill_dir: Path, repo_root: Path) -> List[str]:
    """Paths named in code spans and code blocks must exist (here, in the skill, or at the root)."""
    problems: List[str] = []
    seen = set()
    for n, snippet in _code_texts(text):
        for m in _PATH_IN_TEXT.finditer(snippet):
            ref = m.group(1)
            if (n, ref) in seen or ref in PACK_LAYOUT_PATHS:
                continue
            seen.add((n, ref))
            bases = (md_file.parent, skill_dir, repo_root)
            if not any((b / ref).exists() for b in bases):
                problems.append("line %d: path does not exist: %s" % (n, ref))
    return problems


def check_links(md_file: Path, text: str) -> List[str]:
    problems: List[str] = []
    in_fence = False
    for n, line in enumerate(text.split("\n"), 1):
        if _FENCE.match(line.strip()):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for m in _LINK.finditer(line):
            target = m.group(1)
            if re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith("#"):
                continue
            rel = target.split("#", 1)[0]
            if rel and not (md_file.parent / rel).exists():
                problems.append("line %d: link target does not exist: %s" % (n, target))
    return problems


def check_hygiene(skill_dir: Path) -> List[str]:
    problems: List[str] = []
    for p in sorted(skill_dir.rglob("*")):
        rel = p.relative_to(skill_dir).as_posix()
        if p.is_symlink():
            problems.append("%s: symbolic links are not allowed" % rel)
            continue
        if p.is_dir():
            if p.name in JUNK_DIRS:
                problems.append("%s: cache or tool folder must not be committed" % rel)
            continue
        if any(part in JUNK_DIRS for part in p.relative_to(skill_dir).parts[:-1]):
            continue  # already reported at the folder level
        if p.name in JUNK_NAMES or p.name.endswith(JUNK_SUFFIXES):
            problems.append("%s: junk file" % rel)
        elif p.stat().st_size > MAX_FILE_BYTES:
            problems.append("%s: larger than %d bytes" % (rel, MAX_FILE_BYTES))
    return problems


def check_skill(skill_dir: Path, repo_root: Path) -> List[str]:
    """All problems for one skill folder, as 'path: message' lines."""
    out: List[str] = []
    label = skill_dir.name
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return ["%s: SKILL.md is missing" % label]
    try:
        text = skill_md.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return ["%s/SKILL.md: cannot read as UTF-8 text (%s)" % (label, exc)]
    out += ["%s/SKILL.md: %s" % (label, p) for p in check_frontmatter(skill_dir, text)]
    n_lines = len(text.splitlines())
    if n_lines > MAX_SKILL_LINES:
        out.append("%s/SKILL.md: %d lines (maximum %d); move detail into references/" % (label, n_lines, MAX_SKILL_LINES))
    for md in sorted(skill_dir.rglob("*.md")):
        if any(part in JUNK_DIRS for part in md.relative_to(skill_dir).parts):
            continue
        try:
            body = md.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            out.append("%s/%s: cannot read as UTF-8 text (%s)" % (label, md.relative_to(skill_dir).as_posix(), exc))
            continue
        rel = "%s/%s" % (label, md.relative_to(skill_dir).as_posix())
        out += ["%s: %s" % (rel, p) for p in check_paths(md, body, skill_dir, repo_root)]
        out += ["%s: %s" % (rel, p) for p in check_links(md, body)]
    out += ["%s/%s" % (label, p) for p in check_hygiene(skill_dir)]
    return out


def check_shared(skills_dir: Path) -> List[str]:
    """Copies of the same helper file in several skills must be identical."""
    problems: List[str] = []
    for fname in SHARED_COPIES:
        copies = sorted(skills_dir.glob("*/scripts/" + fname))
        digests = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in copies}
        if len(set(digests.values())) > 1:
            names = ", ".join("%s=%s" % (p.parent.parent.name, d[:8]) for p, d in digests.items())
            problems.append("%s: copies differ (%s)" % (fname, names))
    return problems


def check_all(skills_dir: Path) -> List[str]:
    skills_dir = Path(skills_dir)
    if not skills_dir.is_dir():
        return ["%s: not a folder" % skills_dir]
    repo_root = skills_dir.resolve().parent
    problems: List[str] = []
    dirs = sorted(p for p in skills_dir.iterdir() if p.is_dir() and p.name not in JUNK_DIRS)
    if not dirs:
        problems.append("%s: no skills found" % skills_dir)
    for d in dirs:
        problems += check_skill(d, repo_root)
    for p in sorted(skills_dir.iterdir()):
        if p.is_dir() and p.name in JUNK_DIRS:
            problems.append("%s: cache or tool folder must not be committed" % p.name)
    problems += check_shared(skills_dir)
    return problems


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) > 1 or (argv and argv[0] in ("-h", "--help")):
        print(__doc__)
        return 2 if len(argv) > 1 else 0
    skills_dir = Path(argv[0]) if argv else Path(__file__).resolve().parent.parent / "skills"
    problems = check_all(skills_dir)
    count = sum(1 for p in skills_dir.iterdir() if p.is_dir() and p.name not in JUNK_DIRS) if skills_dir.is_dir() else 0
    if problems:
        for p in problems:
            print("PROBLEM  " + p)
        print("\n%d problem(s) in %d skill(s)." % (len(problems), count))
        return 1
    print("OK  %d skills checked, no problems." % count)
    return 0


if __name__ == "__main__":
    sys.exit(main())
