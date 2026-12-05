"""Small helpers shared by the tests of the maintainer scripts."""
from __future__ import annotations

import contextlib
import io
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Dict, Iterator, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
HAVE_GIT = shutil.which("git") is not None
NOREPLY = "12345+example-user@users.noreply.github.com"
REAL_EMAIL = "real.person@example.com"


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
