"""Small helpers shared by the tests of the maintainer scripts."""
from __future__ import annotations

import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Optional, Tuple

from scripts import _common as common
from tests.quickfail import QuickFailureCase

ROOT = Path(__file__).resolve().parent.parent
HAVE_GIT = shutil.which("git") is not None


def _git_version() -> Tuple[int, int]:
    """The (major, minor) version of the installed git, or (0, 0) when git is missing or says something else."""
    if not HAVE_GIT:
        return (0, 0)
    try:
        said = subprocess.run(["git", "--version"], capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return (0, 0)
    found = re.search(r"(\d+)\.(\d+)", said)
    return (int(found.group(1)), int(found.group(2))) if found else (0, 0)


GIT_VERSION = _git_version()
NOREPLY = "12345+example-user@users.noreply.github.com"
REAL_EMAIL = "real.person@example.com"
# A personal-looking address that is not at an example domain. It is put together at run time, so that no such
# address sits in the files of the project (tests/test_repo.py looks for them).
PERSONAL_EMAIL = "jane.doe" + "@" + "gmail.com"


@contextlib.contextmanager
def no_bytecode() -> Iterator[None]:
    """Write no .pyc files while the block runs.

    Loading a skill script normally leaves a __pycache__ folder next to it. A cache folder inside skills/ fails the
    skill checks, and it would be shipped with the skill.
    """
    before = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        yield
    finally:
        sys.dont_write_bytecode = before


def fake_token() -> str:
    """A fake GitHub token, put together at run time so that no token-shaped text sits in this file."""
    return "gh" + "p_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"


def capture(func: Callable[..., int], *args, **kwargs) -> Tuple[int, str, str]:
    """Run func and return (result, what it printed, what it wrote to stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = func(*args, **kwargs)
    return code, out.getvalue(), err.getvalue()


def write_files(root: Path, files: Dict[str, str]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def copy_tooling(dest: Path) -> None:
    """Copy the real scripts and the audit package into a test project, so that real hooks can run there."""
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for name in ("scripts", "blockrap"):
        shutil.copytree(str(ROOT / name), str(dest / name), ignore=ignore)
    shutil.copy(str(ROOT / ".privacy-terms.example"), str(dest / ".privacy-terms.example"))


def run(cmd, cwd: Path, env: Optional[Dict[str, str]] = None) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(list(cmd), cwd=str(cwd), env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace")


class GitCase(QuickFailureCase):
    """A test case with a throw-away folder, a home folder of its own, and small helpers for git.

    Git runs with the environment that scripts/_common.py builds for the publish script: no global or system
    settings are read, so nothing from the person who runs the tests can change a result.
    """

    def setUp(self) -> None:
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp(prefix="blockrap-git-"))
        self.addCleanup(common.remove_tree, self.tmp)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.env = common.isolated_env(self.home)
        # git must not look for a repository above the test folders (a computer whose temp folder lies inside
        # a repository would otherwise change the result), and it must not take an address from $EMAIL.
        self.env["GIT_CEILING_DIRECTORIES"] = str(self.tmp.resolve().parent)
        self.env.pop("EMAIL", None)
        self.env.pop("BLOCKRAP_PRIVACY_TERMS", None)  # the person who runs the tests may have set it

    def git(self, cwd: Path, *args: str, input_text: Optional[str] = None, check: bool = True,
            env: Optional[Dict[str, str]] = None) -> "subprocess.CompletedProcess[str]":
        return common.git(list(args), cwd, env or self.env, input_text=input_text, check=check)

    def make_repo(self, name: str = "project", email: Optional[str] = NOREPLY, user: str = "Example User") -> Path:
        """A repository on the main branch. With email=None no identity is set."""
        repo = self.tmp / name
        repo.mkdir(parents=True)
        self.git(repo, "init", "-q")
        self.git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
        if email is not None:
            self.git(repo, "config", "user.name", user)
            self.git(repo, "config", "user.email", email)
        return repo

    def stage(self, repo: Path, files: Dict[str, str]) -> None:
        write_files(repo, files)
        self.git(repo, "add", "--all")

    def stage_link(self, repo: Path, path: str, mode: str = "120000") -> None:
        """Put a symbolic link (or, with mode 160000, a submodule) into the index without creating one on disk."""
        blob = self.git(repo, "hash-object", "-w", "--stdin", input_text="target").stdout.strip()
        self.git(repo, "update-index", "--add", "--cacheinfo", "%s,%s,%s" % (mode, blob, path))

    def terms_file(self, *lines: str, name: str = "terms.txt") -> Path:
        """A private-terms file, outside any project folder."""
        folder = self.tmp / "private"
        folder.mkdir(exist_ok=True)
        path = folder / name
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    @contextlib.contextmanager
    def inside(self, cwd: Path) -> Iterator[None]:
        """Run a block with cwd as the working folder and the isolated environment as the process environment."""
        before = os.getcwd()
        os.chdir(str(cwd))
        try:
            with common.process_env(self.env):
                yield
        finally:
            os.chdir(before)

    def log(self, repo: Path, fmt: str, *more: str) -> List[str]:
        return self.git(repo, "log", "--format=" + fmt, *more).stdout.splitlines()
