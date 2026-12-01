#!/usr/bin/env python3
"""Git hook checks that keep private data out of the history.

The hooks that scripts/install_hooks.py puts in .git/hooks call this file. Two modes:

    precommit.py pre-commit              check what is staged
    precommit.py commit-msg FILE         check the commit message

What it blocks:
  * an e-mail address that is not a GitHub no-reply address (the author or the committer of the commit)
  * a private term from your private-terms file, in a staged file or in the commit message
  * anything that "blockrap audit" rates medium or higher (secrets, personal paths, hidden characters, ...)
  * symbolic links and submodules
  * an e-mail address or a link to a private AI chat in the commit message

Private terms are never printed: a hit is shown as <term #N>, the line number in your terms file.
Exit codes: 0 fine, 1 blocked, 2 the check itself failed (the commit is blocked in that case too).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._common import (  # noqa: E402
    audit_index, check_identity, check_message, check_terms_file, deny_patterns, format_problems, git, load_terms,
    mask, repo_top, staged_names)

EXIT_OK, EXIT_BLOCKED, EXIT_ERROR = 0, 1, 2
ENV_VAR = "BLOCKRAP_PRIVACY_TERMS"
CONFIG_KEY = "blockrap.privacyTerms"
NO_TERMS_WARNING = ("no private-terms file is set up, so your private words are NOT checked "
                    "(see docs/PRIVACY-AND-ACCOUNT-SECURITY.md)")


def find_terms_file(option: Optional[str], cwd: Path) -> Optional[Path]:
    """The private-terms file: the option, then the environment variable, then the local git setting."""
    value = option or os.environ.get(ENV_VAR) or ""
    if not value:
        proc = git(["config", "--get", CONFIG_KEY], cwd, check=False)
        value = proc.stdout.strip() if proc.returncode == 0 else ""
    return Path(value).expanduser() if value else None


def private_terms(option: Optional[str], cwd: Path) -> Tuple[List[str], List[str], List[str], List[str]]:
    """(terms, whole words, problems, warnings). A file that is set but not usable is a problem, not a warning."""
    path = find_terms_file(option, cwd)
    if path is None:
        return [], [], [], [NO_TERMS_WARNING]
    problems = check_terms_file(path, cwd)
    if problems:
        return [], [], ["private-terms file: " + p for p in problems], []
    terms, words = load_terms(path)
    return terms, words, [], []


def check_staged(cwd: Path, terms: Sequence[str], words: Sequence[str]) -> List[str]:
    """Problems with the identity of the next commit and with the files it would contain."""
    problems = check_identity(cwd, None)
    problems += audit_index(cwd, None, terms, words, only=staged_names(cwd, None))
    return problems


def check_commit_message(path: Path, terms: Sequence[str], words: Sequence[str]) -> List[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    return check_message(text, deny_patterns(terms, words))


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="precommit.py", description="Privacy checks for git hooks.")
    ap.add_argument("kind", choices=("pre-commit", "commit-msg"))
    ap.add_argument("message_file", nargs="?", help="the commit message file (commit-msg only)")
    ap.add_argument("--deny-file", metavar="FILE",
                    help="file with your private terms (default: $%s, then git config %s)" % (ENV_VAR, CONFIG_KEY))
    return ap


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.kind == "commit-msg" and not args.message_file:
        ap.error("commit-msg needs the path of the message file")
    deny: List[Tuple[int, "re.Pattern[str]"]] = []
    try:
        cwd = repo_top(Path.cwd())
        terms, words, problems, warnings = private_terms(args.deny_file, cwd)
        deny = deny_patterns(terms, words)  # kept so that an error message can be masked too
        for warning in warnings:
            sys.stderr.write("warning: %s\n" % warning)
        if not problems:
            if args.kind == "pre-commit":
                problems = check_staged(cwd, terms, words)
            else:
                problems = check_commit_message(Path(args.message_file), terms, words)
    except Exception as exc:  # noqa: BLE001 - any failure must block the commit, never let it through
        reason = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
        sys.stderr.write("The privacy check could not run (%s: %s). The commit is blocked.\n"
                         % (exc.__class__.__name__, mask(reason, deny)))
        return EXIT_ERROR

    if problems:
        what = "commit message" if args.kind == "commit-msg" else "commit"
        sys.stderr.write(format_problems("Blocked: this %s would not be private enough." % what, problems))
        sys.stderr.write("Nothing was committed. Fix the problems above and commit again.\n")
        return EXIT_BLOCKED
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
