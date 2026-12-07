#!/usr/bin/env python3
"""Turn this folder into a clean git repository that is safe to publish, in one command.

    python3 scripts/publish.py --email 12345+YOUR-USERNAME@users.noreply.github.com --push
    python3 scripts/publish.py --email 12345+YOUR-USERNAME@users.noreply.github.com --check-only

What it does, in this order:
  1. Stops if a .git folder already exists, so that no old history can come along.
  2. Checks the arguments: your name and e-mail address must be public-safe (a GitHub no-reply address).
  3. Runs the unit tests and the skill checks (--skip-checks skips only these two, never the privacy audit).
  4. Stages every file in a temporary git folder and audits exactly what would be committed: secrets,
     personal paths, hidden characters, and your private terms if you give --deny-file. A finding at
     medium or above stops everything, and nothing is created.
  5. Creates the repository: one commit on the main branch, with the no-reply address and a UTC time.
  6. Installs the privacy hooks, so that later commits are checked too.
  7. With --push: adds the remote and pushes. You need an empty repository on GitHub first.

Git runs in an isolated environment, so your global git settings (name, e-mail, signing key, hooks) are not
read. This script never handles passwords or tokens; git asks for them in its usual way when you push.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import install_hooks  # noqa: E402
from scripts._common import (  # noqa: E402
    BLOCK_AT, ID_NOREPLY, REPO_ROOT, GitError, audit_index, caller_env, check_message, check_terms_file,
    deny_patterns, format_problems, git, index_entries, isolated_env, load_terms, mask, process_env,
    remove_tree, scratch_dir)

DEFAULT_OWNER = "jindox"
DEFAULT_REPO = "blockrap"
DEFAULT_MESSAGE = "Initial commit"
CO_AUTHOR_TRAILER = "Co-Authored-By: Claude <noreply@anthropic.com>"
OWNER_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
REPO_RE = re.compile(r"[A-Za-z0-9._-]{1,100}")
CHECK_TIMEOUT = 1800  # seconds

Checks = Callable[[Path], List[str]]


def remote_url(owner: str, repo: str) -> str:
    return "https://github.com/%s/%s.git" % (owner, repo)


def run_project_checks(root: Path) -> List[str]:
    """The unit tests and the skill checks. Returns the problems (an empty list means all passed)."""
    env = dict(os.environ)
    # -I makes Python ignore PYTHON* variables, so -B is what stops these two programs from leaving __pycache__
    # folders in the project (the skill checks refuse one inside skills/). The variable is for programs they start.
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    steps = (("the unit tests", ["-m", "unittest", "discover", "-s", "tests", "-t", "."]),
             ("the skill checks", ["tools/check_skills.py"]))
    problems: List[str] = []
    for label, argv in steps:
        try:
            proc = subprocess.run([sys.executable, "-I", "-B"] + argv, cwd=str(root), env=env, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=CHECK_TIMEOUT)
        except subprocess.TimeoutExpired:
            problems.append("%s took longer than %d seconds" % (label, CHECK_TIMEOUT))
            continue
        if proc.returncode != 0:
            tail = (proc.stdout + "\n" + proc.stderr).strip().splitlines()[-15:]
            problems.append("%s failed:\n%s" % (label, "\n".join(tail)))
    return problems


def validate_arguments(args: argparse.Namespace, name: str, message: str,
                       deny: Sequence[Tuple[int, "re.Pattern[str]"]]) -> List[str]:
    problems: List[str] = []
    if not OWNER_RE.fullmatch(args.owner):
        problems.append("--owner is not a valid GitHub username")
    if not REPO_RE.fullmatch(args.repo) or args.repo in (".", ".."):
        problems.append("--repo is not a valid repository name")
    if not ID_NOREPLY.match(args.email):
        problems.append("--email must be your GitHub no-reply address in the numeric form, for example "
                        "12345+YOUR-USERNAME@users.noreply.github.com. GitHub shows it on the Emails page of your account "
                        "settings. A normal address would become public.")
    if not name.strip() or len(name) > 100 or any(c in name for c in "<>\r\n\0"):
        problems.append("--name is not a valid name")
    if "@" in name:
        problems.append("--name must not contain an e-mail address")
    problems += ["--name contains private term #%d" % n for n, rx in deny if rx.search(name)]
    if not message.strip() or len(message) > 5000:
        problems.append("--message must not be empty or longer than 5000 characters")
    problems += ["--message: " + p for p in check_message(message, deny)]
    return problems


def stage_and_audit(root: Path, home: Path, env: dict, terms: Sequence[str],
                    words: Sequence[str]) -> Tuple[str, List[str], int]:
    """Stage every file in a temporary git folder and audit it. Nothing is created in the project."""
    stage = home / "stage"
    git(["init", "-q", str(stage)], home, env)
    gd = stage / ".git"
    git(["add", "--all"], root, env, git_dir=gd, work_tree=root)
    tree = git(["write-tree"], root, env, git_dir=gd, work_tree=root).stdout.strip()
    count = len(index_entries(root, env, gd, root))
    problems = audit_index(root, env, terms, words, None, gd, root)
    return tree, problems, count


def verify_commit(root: Path, env: dict, name: str, email: str, tree: str) -> List[str]:
    """Read the new repository back and check the things that matter for privacy."""
    problems: List[str] = []
    count = git(["rev-list", "--count", "HEAD"], root, env).stdout.strip()
    if count != "1":
        problems.append("the new repository has %s commits instead of 1" % count)
    fields = git(["log", "-1", "--format=%an%n%ae%n%cn%n%ce%n%ad%n%cd", "--date=raw"], root, env).stdout.split("\n")
    author_name, author_email, committer_name, committer_email, author_date, committer_date = (fields + [""] * 6)[:6]
    if (author_name, author_email, committer_name, committer_email) != (name, email, name, email):
        problems.append("the author or committer of the commit is not the identity you gave")
    if not (author_date.endswith(" +0000") and committer_date.endswith(" +0000")):
        problems.append("the commit time is not in UTC")
    if git(["symbolic-ref", "--short", "HEAD"], root, env).stdout.strip() != "main":
        problems.append("the branch is not called main")
    if git(["rev-parse", "HEAD^{tree}"], root, env).stdout.strip() != tree:
        problems.append("the committed files are not the files that were audited")
    if git(["remote"], root, env).stdout.strip():
        problems.append("the new repository already has a remote")
    return problems


def create_repository(root: Path, env: dict, name: str, email: str, message: str, tree: str) -> None:
    """Create .git with a single commit. On any failure the .git folder is removed again."""
    created = root / ".git"
    try:
        git(["init", "-q"], root, env)
        git(["symbolic-ref", "HEAD", "refs/heads/main"], root, env)  # works on every git version
        git(["config", "--local", "user.name", name], root, env)
        git(["config", "--local", "user.email", email], root, env)
        git(["add", "--all"], root, env)
        if git(["write-tree"], root, env).stdout.strip() != tree:
            raise GitError("the files changed while the repository was being created. Run the script again")
        stamp = "%d +0000" % int(time.time())  # UTC: a time zone in a commit would reveal where you live
        commit_env = dict(env)
        commit_env.update({"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": stamp,
                           "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email, "GIT_COMMITTER_DATE": stamp})
        git(["commit", "-q", "-F", "-"], root, commit_env, input_text=message.rstrip() + "\n")
        problems = verify_commit(root, env, name, email, tree)
        if problems:
            raise GitError("; ".join(problems))
    except BaseException:
        if created.exists():
            remove_tree(created)
        raise


def push(root: Path, owner: str, repo: str, deny: Sequence[Tuple[int, "re.Pattern[str]"]]) -> int:
    url = remote_url(owner, repo)
    env = caller_env()
    git(["remote", "add", "origin", url], root, env)
    proc = git(["push", "-u", "origin", "main"], root, env, check=False)
    if proc.returncode == 0:
        return 0
    lines = [ln for ln in (proc.stderr or proc.stdout).strip().splitlines() if ln.strip()]
    sys.stderr.write("The push did not work. The repository is ready on this computer.\n")
    if lines:
        sys.stderr.write("git said: %s\n" % mask(lines[-1], deny))
    sys.stderr.write("Usual reasons: the empty repository %s/%s does not exist on GitHub yet, git is not signed in\n"
                     "to GitHub, or your GitHub username is not %s yet. Fix that and run:  git push -u origin main\n"
                     % (owner, repo, owner))
    return 1


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="publish.py", description="Create a clean, private-by-construction git repository.")
    ap.add_argument("--email", required=True, metavar="ADDRESS",
                    help="your GitHub no-reply address, numeric form: 12345+USERNAME@users.noreply.github.com")
    ap.add_argument("--deny-file", metavar="FILE",
                    help="optional: a file with your private words (one per line), kept outside the project. "
                    "The audit then also looks for them.")
    ap.add_argument("--name", help="name for the commit (default: the owner, so no real name is used)")
    ap.add_argument("--owner", default=DEFAULT_OWNER, help="GitHub username that will own the repository (default: %(default)s)")
    ap.add_argument("--repo", default=DEFAULT_REPO, help="repository name (default: %(default)s)")
    ap.add_argument("--message", default=DEFAULT_MESSAGE, help="commit message (default: %(default)r)")
    ap.add_argument("--co-author-claude", action="store_true",
                    help="add a Co-Authored-By trailer for Claude (off by default; the README already says the project is AI-assisted)")
    ap.add_argument("--skip-checks", action="store_true",
                    help="skip the unit tests and the skill checks. The privacy audit always runs.")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true", help="run all checks, then stop before anything is created")
    mode.add_argument("--push", action="store_true", help="after creating the repository, push it to GitHub")
    return ap


def _fail(text: str) -> int:
    sys.stderr.write(text.rstrip("\n") + "\n")
    return 1


def main(argv: Optional[Sequence[str]] = None, root: Optional[Path] = None, checks: Optional[Checks] = None) -> int:
    args = build_parser().parse_args(argv)
    root = (root or REPO_ROOT).resolve()
    run_checks = checks if checks is not None else run_project_checks

    git_entry = root / ".git"
    if git_entry.exists() or git_entry.is_symlink():
        return _fail("This folder already has a .git folder. Publish from a fresh copy without it, so that no old "
                     "history, settings or identities come along.")
    try:
        git(["--version"], root)
    except GitError as exc:
        return _fail(str(exc))

    terms: List[str] = []
    words: List[str] = []
    deny_path: Optional[Path] = None
    if args.deny_file:
        deny_path = Path(args.deny_file).expanduser()
        problems = check_terms_file(deny_path, root)
        if problems:
            return _fail(format_problems("The private-terms file cannot be used:", problems))
        terms, words = load_terms(deny_path)
    else:
        print("Note: no --deny-file, so your private words are not searched for. The audit still looks for secrets,\n"
              "e-mail addresses, personal paths and similar. A private-terms file is a good extra safety net.")
    deny = deny_patterns(terms, words)

    name = args.name or args.owner
    message = args.message.rstrip()
    if args.co_author_claude:
        message += "\n\n" + CO_AUTHOR_TRAILER
    problems = validate_arguments(args, name, message, deny)
    if problems:
        return _fail(format_problems("Nothing was created. Fix these first:", problems))

    if args.skip_checks:
        print("Warning: the unit tests and the skill checks were skipped.")
    else:
        print("Running the unit tests and the skill checks (this can take a minute)...")
        problems = run_checks(root)
        if problems:
            return _fail(format_problems("The project checks failed. Nothing was created.", problems))
        print("The unit tests and the skill checks passed.")

    with scratch_dir("blockrap-publish-") as home:
        env = isolated_env(home)
        try:
            tree, problems, count = stage_and_audit(root, home, env, terms, words)
        except GitError as exc:
            return _fail("Staging the files failed: %s" % mask(str(exc), deny))
        if problems:
            return _fail(format_problems("The privacy audit found problems. Nothing was created.", problems))
        print("The privacy audit passed: %d files, no finding at %s or above%s." % (
            count, BLOCK_AT, ", no private terms" if (terms or words) else ""))
        if args.check_only:
            print("Check only: nothing was created.")
            return 0

        try:
            create_repository(root, env, name, args.email, message, tree)
        except GitError as exc:
            return _fail("The repository was not created: %s" % mask(str(exc), deny))
        print("Created a repository with one commit on the main branch (author %s, time in UTC)." % args.email)

        hook_args = ["--deny-file", str(deny_path)] if deny_path else []
        with process_env(env):
            hooks_code = install_hooks.main(hook_args, root=root)
        if hooks_code != 0:
            sys.stderr.write("The repository is ready, but the hooks were not installed. Run "
                             "scripts/install_hooks.py later.\n")

    if args.push:
        try:
            return push(root, args.owner, args.repo, deny)
        except GitError as exc:
            return _fail("The push could not start: %s" % mask(str(exc), deny))
    print("\nNext steps:\n"
          "  1. On GitHub, create an EMPTY repository named %(o)s/%(r)s (no README, no license, no .gitignore).\n"
          "  2. git remote add origin %(u)s\n"
          "  3. git push -u origin main\n"
          "  4. Turn on the protections listed in docs/PRIVACY-AND-ACCOUNT-SECURITY.md."
          % {"o": args.owner, "r": args.repo, "u": remote_url(args.owner, args.repo)})
    return 0 if hooks_code == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
