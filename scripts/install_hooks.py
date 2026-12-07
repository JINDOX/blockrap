#!/usr/bin/env python3
"""Install the privacy hooks in this clone, so that a commit with private data is stopped before it exists.

    python3 scripts/install_hooks.py                       install the pre-commit and commit-msg hooks
    python3 scripts/install_hooks.py --deny-file PATH      also remember where your private-terms file is
    python3 scripts/install_hooks.py --force               replace hooks that something else installed

Each hook is a small shell script that runs scripts/precommit.py. Remove a hook by deleting its file.
"git commit --no-verify" skips hooks, so they are a safety net and not a lock.
"""
from __future__ import annotations

import argparse
import os
import shlex
import sys
from pathlib import Path
from typing import List, Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._common import REPO_ROOT, GitError, check_terms_file, format_problems, git, repo_top  # noqa: E402
from scripts.precommit import CONFIG_KEY  # noqa: E402

MARKER = "# blockrap-managed-hook"
HOOK_NAMES = ("pre-commit", "commit-msg")
BACKUP_SUFFIX = ".before-blockrap"

_TEMPLATE = """#!/bin/sh
%(marker)s
# Installed by scripts/install_hooks.py. Delete this file to remove the hook.
ROOT=$(git rev-parse --show-toplevel) || exit 2
CHECK="$ROOT/scripts/precommit.py"
if [ ! -f "$CHECK" ]; then
  echo "blockrap hook: scripts/precommit.py is missing, so no privacy check was run." >&2
  exit 0
fi
PY=%(python)s
if [ ! -x "$PY" ]; then
  PY=$(command -v python3 || command -v python)
fi
if [ -z "$PY" ]; then
  echo "blockrap hook: Python was not found. The commit is blocked." >&2
  exit 2
fi
cd "$ROOT" || exit 2
exec "$PY" -I "$CHECK" %(name)s "$@"
"""


def hook_text(name: str, python: str) -> str:
    """The text of one hook. ``python`` is the interpreter that is tried first."""
    return _TEMPLATE % {"marker": MARKER, "python": shlex.quote(python or "python3"), "name": name}


def hooks_dir(root: Path) -> Path:
    path = Path(git(["rev-parse", "--git-path", "hooks"], root).stdout.strip())
    return path if path.is_absolute() else root / path


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="install_hooks.py", description="Install the blockrap privacy hooks.")
    ap.add_argument("--deny-file", metavar="PATH", help="your private-terms file (keep it outside the project)")
    ap.add_argument("--force", action="store_true",
                    help="replace hooks that something else installed (the old file is kept as NAME%s)" % BACKUP_SUFFIX)
    return ap


def _fail(message: str) -> int:
    sys.stderr.write(message.rstrip("\n") + "\n")
    return 1


def main(argv: Optional[Sequence[str]] = None, root: Optional[Path] = None) -> int:
    args = build_parser().parse_args(argv)
    root = (root or REPO_ROOT).resolve()

    # 1. Everything is checked before anything is written.
    try:
        top = repo_top(root)
    except GitError:
        return _fail("This folder is not a git repository yet. Run scripts/publish.py to create a clean one.")
    if top.resolve() != root:
        return _fail("This project folder is inside another git repository, so the hooks would be installed "
                     "there. Run git init in the project folder first, or move the project.")
    configured = git(["config", "--get", "core.hooksPath"], root, check=False)
    if configured.returncode == 0:  # also when the value is empty: git then runs no hooks at all
        return _fail("git is set to use a custom hooks folder (core.hooksPath), so hooks in .git/hooks would "
                     "never run. Unset it with: git config --unset core.hooksPath")

    terms_path: Optional[Path] = None
    if args.deny_file:
        terms_path = Path(args.deny_file).expanduser()
        problems = check_terms_file(terms_path, root)
        if problems:
            return _fail(format_problems("The private-terms file cannot be used:", problems))

    target = hooks_dir(root)
    todo: List[str] = []
    conflicts: List[str] = []
    for name in HOOK_NAMES:
        path = target / name
        if path.exists() or path.is_symlink():
            try:
                mine = MARKER in path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                mine = False
            if not mine:
                if not args.force:
                    conflicts.append("%s already exists and was not installed by blockrap" % name)
                elif (target / (name + BACKUP_SUFFIX)).exists():
                    conflicts.append("%s%s already exists, so %s cannot be saved there" % (name, BACKUP_SUFFIX, name))
        todo.append(name)
    if conflicts:
        return _fail(format_problems("Nothing was changed:", conflicts)
                     + "Use --force to replace them (the old files are kept), or add the check to them by hand.")

    # 2. Write.
    target.mkdir(parents=True, exist_ok=True)
    for name in todo:
        path = target / name
        if (path.exists() or path.is_symlink()) and MARKER not in _read(path):
            os.replace(str(path), str(target / (name + BACKUP_SUFFIX)))
        with open(str(path), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(hook_text(name, sys.executable))
        os.chmod(str(path), 0o755)
    if terms_path is not None:
        git(["config", "--local", CONFIG_KEY, str(terms_path.resolve())], root)

    print("Installed the %s hooks." % " and ".join(todo))
    if terms_path is not None:
        print("Your private-terms file is remembered in this clone's git settings (the file itself is not copied).")
    else:
        print("No private-terms file was given. The hooks still stop personal e-mail addresses, secrets and personal\n"
              "paths, but not your own private words. Run this script again with --deny-file PATH to add them.")
    return 0


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


if __name__ == "__main__":
    sys.exit(main())
