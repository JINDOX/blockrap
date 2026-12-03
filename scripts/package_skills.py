#!/usr/bin/env python3
"""Pack each skill into a .skill file (a zip) whose bytes are the same every time.

    python3 scripts/package_skills.py                  all skills, written to dist/skills/
    python3 scripts/package_skills.py blockrap-audit      only the skills you name
    python3 scripts/package_skills.py -o /tmp/skills   another output folder

A .skill file has one top-level folder with the name of the skill. Cache folders and editor
leftovers are left out. Symbolic links and oversized files are refused, and nothing is written
unless every skill you asked for is valid.

The files are stored without compression, in sorted order, with fixed dates and permissions. The
bytes therefore do not depend on the computer, the Python version or the zlib version, and the
SHA-256 printed here can be published and checked by anyone.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import stat
import sys
import zipfile
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._common import REPO_ROOT  # noqa: E402
from tools.check_skills import (  # noqa: E402
    JUNK_DIRS, JUNK_NAMES, JUNK_SUFFIXES, MAX_FILE_BYTES, NAME_RE, check_frontmatter)

#: Zip files cannot hold a date before 1980. A fixed date keeps the bytes stable.
FIXED_TIME = (2026, 1, 1, 0, 0, 0)


def find_skills(skills_dir: Path) -> List[Path]:
    """Every folder in skills_dir that has a SKILL.md, sorted by name."""
    if not skills_dir.is_dir():
        return []
    return sorted(p for p in skills_dir.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())


def collect(skill_dir: Path) -> Tuple[List[Path], List[str], List[str]]:
    """(files to pack, junk left out, problems that stop the packing) for one skill folder."""
    files: List[Path] = []
    junk: List[str] = []
    problems: List[str] = []
    # Sorted by the text of the path, so that the order is the same on every operating system.
    for path in sorted(skill_dir.rglob("*"), key=lambda p: p.relative_to(skill_dir).as_posix()):
        rel = path.relative_to(skill_dir)
        label = rel.as_posix()
        if path.is_symlink():
            problems.append("%s: symbolic links are not allowed" % label)
        elif (any(part in JUNK_DIRS for part in rel.parts) or path.name in JUNK_NAMES
              or path.name.endswith(JUNK_SUFFIXES)):
            if not path.is_dir():
                junk.append(label)
        elif path.is_dir():
            continue
        elif not path.is_file():
            problems.append("%s: not a regular file" % label)
        elif path.stat().st_size > MAX_FILE_BYTES:
            problems.append("%s: larger than %d bytes" % (label, MAX_FILE_BYTES))
        else:
            files.append(path)
    try:
        text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        problems.append("SKILL.md: cannot be read as UTF-8 text (%s)" % exc.__class__.__name__)
    else:
        problems += ["SKILL.md: %s" % p for p in check_frontmatter(skill_dir, text)]
    return files, junk, problems


def write_skill(skill_dir: Path, files: Sequence[Path], dest: Path) -> Tuple[int, str]:
    """Write one .skill file. Returns (size in bytes, sha256). The file appears only when it is complete."""
    part = dest.with_name(dest.name + ".part")
    try:
        with zipfile.ZipFile(str(part), "w", zipfile.ZIP_STORED) as zf:
            for path in files:
                data = path.read_bytes()
                info = zipfile.ZipInfo("%s/%s" % (skill_dir.name, path.relative_to(skill_dir).as_posix()), FIXED_TIME)
                info.compress_type = zipfile.ZIP_STORED
                info.create_system = 3  # Unix, so that the permission bits below are kept
                info.external_attr = (stat.S_IFREG | (0o755 if data.startswith(b"#!") else 0o644)) << 16
                zf.writestr(info, data)
        with zipfile.ZipFile(str(part)) as check:  # read it back before it is published
            wanted = ["%s/%s" % (skill_dir.name, p.relative_to(skill_dir).as_posix()) for p in files]
            if check.testzip() is not None or check.namelist() != wanted:
                raise OSError("the new archive did not read back correctly")
        os.replace(str(part), str(dest))
    finally:
        if part.exists():
            part.unlink()
    blob = dest.read_bytes()
    return len(blob), hashlib.sha256(blob).hexdigest()


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="package_skills.py",
        description="Pack each skill into a reproducible .skill file (a zip with one top-level folder).")
    ap.add_argument("names", nargs="*", metavar="NAME", help="skills to pack (default: all of them)")
    ap.add_argument("-o", "--out", metavar="DIR", help="output folder (default: dist/skills in the project)")
    ap.add_argument("--skills-dir", metavar="DIR", help="folder that holds the skills (default: skills in the project)")
    return ap


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    skills_dir = Path(args.skills_dir) if args.skills_dir else REPO_ROOT / "skills"
    out_dir = Path(args.out) if args.out else REPO_ROOT / "dist" / "skills"

    available = {p.name: p for p in find_skills(skills_dir)}
    if not available:
        print("No skills found in %s" % skills_dir, file=sys.stderr)
        return 2
    unknown = [n for n in args.names if n not in available]
    if unknown:
        shown = ", ".join(repr(n) if NAME_RE.fullmatch(n) else "(invalid name)" for n in unknown)
        print("Unknown skill: %s. Available: %s" % (shown, ", ".join(sorted(available))), file=sys.stderr)
        return 2
    selected = [available[n] for n in (dict.fromkeys(args.names) if args.names else sorted(available))]

    resolved_out, resolved_skills = out_dir.resolve(), skills_dir.resolve()
    if resolved_out == resolved_skills or resolved_skills in resolved_out.parents:
        print("The output folder must not be inside the skills folder.", file=sys.stderr)
        return 2

    plan = []
    failed = False
    for skill in selected:
        files, junk, problems = collect(skill)
        if problems:
            failed = True
            print("%s was not packed:" % skill.name, file=sys.stderr)
            for p in problems:
                print("  - %s" % p, file=sys.stderr)
        plan.append((skill, files, junk))
    if failed:
        print("Nothing was written.", file=sys.stderr)
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    for skill, files, junk in plan:
        size, digest = write_skill(skill, files, out_dir / (skill.name + ".skill"))
        note = "  (left out %d junk file%s)" % (len(junk), "" if len(junk) == 1 else "s") if junk else ""
        print("%s.skill  %d files  %d bytes  sha256 %s%s" % (skill.name, len(files), size, digest, note))
    print("Written to %s" % out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
