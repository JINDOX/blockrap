"""Helpers shared by the maintainer scripts (publish, git hooks, packaging).

Git is always started without a shell, and nothing in this file uses the network.
Nothing that is printed from here contains a private term: matches are shown as ``<term #N>``.
"""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

from blockrap.audit.rules import RANK
from blockrap.audit.scanner import Scanner, load_deny_file

REPO_ROOT = Path(__file__).resolve().parent.parent

#: Left out of the generic scan, exactly like the CI step: test files hold fake secrets and fake
#: personal data on purpose. They are still searched for private terms.
SELF_SCAN_EXCLUDES = ("tests/*",)
#: A finding at this level or above blocks a commit or a publish.
BLOCK_AT = "medium"
#: The template that people copy and fill in. Words that are still in it mean the file was not edited.
TEMPLATE_NAME = ".privacy-terms.example"

#: A GitHub no-reply address, with or without the numeric id: 12345+name@users.noreply.github.com
#: (\Z, not $: a dollar sign would also accept an address that is followed by a line break.)
NOREPLY = re.compile(
    r"^(?:[0-9]+\+)?[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?@users\.noreply\.github\.com\Z", re.IGNORECASE)
#: The numeric form: 12345+name@users.noreply.github.com. It keeps working when the username changes.
ID_NOREPLY = re.compile(
    r"^[0-9]+\+[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?@users\.noreply\.github\.com\Z", re.IGNORECASE)
#: Addresses that may appear in a public commit message.
SAFE_EMAIL = re.compile(
    r"^(?:(?:[0-9]+\+)?[A-Za-z0-9-]{1,39}@users\.noreply\.github\.com|noreply@anthropic\.com)\Z", re.IGNORECASE)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
#: Links to a private AI conversation. They tie a public repository to a private session.
AI_CHAT_LINK = re.compile(r"(?i)\b(?:claude\.ai|chatgpt\.com|chat\.openai\.com|gemini\.google\.com)/\S*")

_IDENT = re.compile(r"^.*? <(?P<email>[^<>]*)> \d+ [+-]\d{4}$")
_REPO_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
              "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")
_MAX_LINES = 25


class GitError(RuntimeError):
    """A git command failed."""


# ---------------------------------------------------------------------------
# running git
# ---------------------------------------------------------------------------
def isolated_env(home: Path) -> Dict[str, str]:
    """An environment in which git knows nothing about the person who runs it.

    No global or system configuration is read, so an identity, a signing key, a hooks folder or a
    template folder from the person's own setup cannot leak into the new repository. All GIT_*
    variables are dropped, including GIT_AUTHOR_EMAIL.

    Background work is switched off as well. After "git commit", git starts "git maintenance run --auto" in the
    background, and that takes a lock file inside the repository for a moment. A temporary folder that is removed
    at that moment cannot be removed. (git 2.31 and newer read the two settings from the environment; an older
    git ignores them.)
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    where = str(home)
    env.update({"HOME": where, "USERPROFILE": where, "XDG_CONFIG_HOME": where,
                "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
                "GIT_CONFIG_COUNT": "2",
                "GIT_CONFIG_KEY_0": "maintenance.auto", "GIT_CONFIG_VALUE_0": "false",
                "GIT_CONFIG_KEY_1": "gc.auto", "GIT_CONFIG_VALUE_1": "0"})
    return env


def caller_env() -> Dict[str, str]:
    """The caller's own environment (credential helpers and so on), minus variables that aim git at another repository."""
    return {k: v for k, v in os.environ.items() if k not in _REPO_VARS}


def git(args: Sequence[str], cwd: Path, env: Optional[Dict[str, str]] = None, input_text: Optional[str] = None,
        check: bool = True, git_dir: Optional[Path] = None, work_tree: Optional[Path] = None
        ) -> "subprocess.CompletedProcess[str]":
    cmd = ["git"]
    if git_dir is not None:
        cmd += ["--git-dir", str(git_dir)]
    if work_tree is not None:
        cmd += ["--work-tree", str(work_tree)]
    cmd += list(args)
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), env=env, input=input_text, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", shell=False)
    except FileNotFoundError:
        raise GitError("git was not found. Install git and try again.") from None
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise GitError("git %s failed: %s" % (args[0] if args else "", detail[0] if detail else "no message"))
    return proc


@contextlib.contextmanager
def process_env(env: Dict[str, str]) -> Iterator[None]:
    """Run a block with exactly this environment, then put the old one back."""
    saved = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def _retry_writable(function, target, _error) -> None:  # type: ignore[no-untyped-def]
    """Called by shutil.rmtree for a path it could not remove: make the path writable and try once more."""
    if not os.path.lexists(target):
        return  # it is gone already, for example removed by a program that was still running in the folder
    # git makes its object files read-only, which Windows will not delete. A folder also needs the right to be
    # read and entered, or rmtree cannot list what is in it.
    os.chmod(target, stat.S_IRWXU if os.path.isdir(target) else stat.S_IWRITE)
    function(target)


def remove_tree(path: Path) -> None:
    if sys.version_info >= (3, 12):
        shutil.rmtree(str(path), onexc=_retry_writable)
    else:
        shutil.rmtree(str(path), onerror=_retry_writable)


@contextlib.contextmanager
def scratch_dir(prefix: str = "blockrap-") -> Iterator[Path]:
    """A temporary folder that is always removed, also when it holds a git repository."""
    path = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        yield path
    finally:
        remove_tree(path)


def repo_top(cwd: Path, env: Optional[Dict[str, str]] = None) -> Path:
    """The top folder of the git repository that contains cwd."""
    return Path(git(["rev-parse", "--show-toplevel"], cwd, env).stdout.strip())


# ---------------------------------------------------------------------------
# private terms
# ---------------------------------------------------------------------------
def load_terms(path: Path) -> Tuple[List[str], List[str]]:
    """(terms, whole-word terms) from a private-terms file. Raises OSError or UnicodeDecodeError."""
    return load_deny_file(str(path))


def deny_patterns(terms: Sequence[str], words: Sequence[str]) -> List[Tuple[int, "re.Pattern[str]"]]:
    """The numbered patterns, numbered the way the audit numbers them (terms first, then words)."""
    return Scanner(deny_terms=terms, deny_words=words).deny


def mask(text: str, deny: Sequence[Tuple[int, "re.Pattern[str]"]]) -> str:
    """Replace every private term in text with <term #N>, so that a message can be shown or pasted safely."""
    for n, rx in deny:
        text = rx.sub("<term #%d>" % n, text)
    return text


def template_terms(root: Path) -> set:
    """The example words in the template, in lower case."""
    template = root / TEMPLATE_NAME
    if not template.is_file():
        return set()
    terms, words = load_deny_file(str(template))
    return {t.lower() for t in list(terms) + list(words)}


def check_terms_file(path: Path, root: Path) -> List[str]:
    """Problems that make a private-terms file useless or unsafe. An empty list means it is fine."""
    if not path.is_file():
        return ["the private-terms file does not exist. Check the path you gave"]
    resolved, top = path.resolve(), root.resolve()
    problems: List[str] = []
    if resolved == top or top in resolved.parents:
        problems.append("the private-terms file is inside the project folder. Keep it somewhere else, so that it can "
                        "never be committed by mistake")
    try:
        terms, words = load_terms(path)
    except (OSError, UnicodeDecodeError) as exc:
        return problems + ["the private-terms file cannot be read (%s). Save it as UTF-8 text" % exc.__class__.__name__]
    if not terms and not words:
        problems.append("the private-terms file has no terms. Write one word or phrase per line; "
                        "a line that starts with # is a comment")
    sample = template_terms(root)
    left = [t for t in list(terms) + list(words) if t.lower() in sample]
    if left:
        problems.append("the private-terms file still has %d example word(s) from %s. Replace them with your own" %
                        (len(left), TEMPLATE_NAME))
    return problems


# ---------------------------------------------------------------------------
# checks
# ---------------------------------------------------------------------------
def hide_email(email: str) -> str:
    return "***@" + email.split("@", 1)[1] if "@" in email else "***"


def check_identity(cwd: Path, env: Optional[Dict[str, str]]) -> List[str]:
    """The address git would put in the next commit must be a GitHub no-reply address."""
    fix = 'Fix it with:  git config user.email "ID+USERNAME@users.noreply.github.com"'
    missing: List[str] = []
    bad: Dict[str, List[str]] = {}  # e-mail address -> the roles that use it
    for var, label in (("GIT_AUTHOR_IDENT", "author"), ("GIT_COMMITTER_IDENT", "committer")):
        proc = git(["var", var], cwd, env, check=False)
        match = _IDENT.match(proc.stdout.strip()) if proc.returncode == 0 else None
        if not match:
            missing.append(label)
        elif not NOREPLY.match(match.group("email")):
            bad.setdefault(match.group("email"), []).append(label)
    problems: List[str] = []
    if missing:
        problems.append("git has no usable %s identity yet.\n%s" % (" and ".join(missing), fix))
    for email, labels in bad.items():
        problems.append("the e-mail address used as %s of this commit (%s) is not a GitHub no-reply address. A normal "
                        "address would become public in the history.\n%s" % (" and ".join(labels), hide_email(email), fix))
    return problems


#: git removes this line, and everything below it, from a message (below it "git commit -v" shows the diff).
SCISSORS = "# ------------------------ >8 ------------------------"


def check_message(text: str, deny: Sequence[Tuple[int, "re.Pattern[str]"]]) -> List[str]:
    """Problems in a commit message: private terms, e-mail addresses and links to a private AI chat.

    Lines that start with # are checked too. git removes them only when the message is written in an editor;
    with -m or -F (and in scripts/publish.py) they stay in the history.
    """
    problems: List[str] = []
    for number, line in enumerate(text.splitlines(), 1):
        if line.rstrip() == SCISSORS:
            break
        for n, rx in deny:
            if rx.search(line):
                problems.append("line %d of the message contains private term #%d" % (number, n))
        for m in EMAIL.finditer(line):
            if not SAFE_EMAIL.match(m.group(0)):
                problems.append("line %d of the message has an e-mail address (%s). Only GitHub no-reply addresses "
                                "belong in a public message" % (number, hide_email(m.group(0))))
        if AI_CHAT_LINK.search(line):
            problems.append("line %d of the message links to a private AI chat. Remove it: the link would tie this "
                            "public repository to your private conversation" % number)
    return problems


def index_entries(cwd: Path, env: Optional[Dict[str, str]], git_dir: Optional[Path] = None,
                  work_tree: Optional[Path] = None) -> List[Tuple[str, str]]:
    """(mode, path) of everything in the index."""
    out = git(["ls-files", "-s", "-z"], cwd, env, git_dir=git_dir, work_tree=work_tree).stdout
    entries = []
    for record in out.split("\0"):
        if record:
            meta, _, path = record.partition("\t")
            entries.append((meta.split()[0], path))
    return entries


#: Index modes that are not plain files: a symbolic link and a submodule.
SPECIAL_MODES = {"120000": "a symbolic link", "160000": "a submodule"}


def special_entries(entries: Sequence[Tuple[str, str]],
                    deny: Sequence[Tuple[int, "re.Pattern[str]"]] = ()) -> List[str]:
    """Symbolic links and submodules do not belong in this repository: a link can point at a private path."""
    return ["%s is %s. Replace it with a normal file or remove it" % (mask(path, deny), SPECIAL_MODES[mode])
            for mode, path in entries if mode in SPECIAL_MODES]


def staged_names(cwd: Path, env: Optional[Dict[str, str]]) -> List[str]:
    """Paths that the next commit adds, copies, changes, renames or changes the type of."""
    out = git(["diff", "--cached", "--name-only", "--diff-filter=ACMRT", "-z"], cwd, env).stdout
    return [name for name in out.split("\0") if name]


def export_index(dest: Path, paths: Sequence[str], cwd: Path, env: Optional[Dict[str, str]],
                 git_dir: Optional[Path] = None, work_tree: Optional[Path] = None) -> None:
    """Write the indexed (staged) version of the given files into dest."""
    if paths:
        prefix = "--prefix=" + dest.as_posix().rstrip("/") + "/"
        git(["checkout-index", "-f", "-z", "--stdin", prefix], cwd, env, input_text="\0".join(paths) + "\0",
            git_dir=git_dir, work_tree=work_tree)


def audit_tree(tree: Path, terms: Sequence[str], words: Sequence[str]) -> List[str]:
    """Scan a folder the way the CI does, and also look for private terms in the files the CI leaves out.

    Returns a list of problems (an empty list means nothing was found). Every finding at BLOCK_AT or above
    blocks, and so does any file that could not be scanned.
    """
    skip = len(tree.name) + 1  # the scanner prefixes every path with the folder name
    deny = deny_patterns(terms, words)
    generic = Scanner(deny_terms=terms, deny_words=words, excludes=list(SELF_SCAN_EXCLUDES)).scan([str(tree)])
    blocking = [f for f in generic.findings if RANK[f.severity] >= RANK[BLOCK_AT]]
    if terms or words:
        everything = Scanner(deny_terms=terms, deny_words=words).scan([str(tree)])
        known = {(f.path, f.line, f.rule) for f in blocking}
        blocking += [f for f in everything.findings
                     if f.rule == "PII-DENY-TERM" and (f.path, f.line, f.rule) not in known]
    problems: List[str] = []
    if blocking:
        lines = ["%d finding(s) at %s or above in the files that would be committed:" % (len(blocking), BLOCK_AT)]
        for f in blocking[:_MAX_LINES]:
            lines.append("  [%s] %s  %s:%d  %s" % (f.severity.upper(), f.rule, mask(f.path[skip:], deny), f.line,
                                                  f.snippet))
        if len(blocking) > _MAX_LINES:
            lines.append("  ... and %d more" % (len(blocking) - _MAX_LINES))
        problems.append("\n".join(lines))
    for item in generic.skipped:
        problems.append("%s could not be scanned (%s)" % (mask(item["path"][skip:], deny), item["reason"]))
    return problems


def audit_index(cwd: Path, env: Optional[Dict[str, str]], terms: Sequence[str], words: Sequence[str],
                only: Optional[Sequence[str]] = None, git_dir: Optional[Path] = None,
                work_tree: Optional[Path] = None) -> List[str]:
    """Check what is in the index (all of it, or only the paths in ``only``).

    Links and submodules are refused. The other files are written to a temporary folder and audited
    there, so what is checked is the staged content and not whatever is in the working folder.
    """
    entries = index_entries(cwd, env, git_dir, work_tree)
    if only is not None:
        chosen = set(only)
        entries = [e for e in entries if e[1] in chosen]
    deny = deny_patterns(terms, words)
    problems = special_entries(entries, deny)
    for n, rx in deny:  # a file name is part of the public tree too
        if any(rx.search(path) for _, path in entries):
            problems.append("a file name contains private term #%d. Rename the file (the name is not shown here)" % n)
    regular = [path for mode, path in entries if mode not in SPECIAL_MODES]
    if not regular:
        return problems
    with scratch_dir("blockrap-check-") as tmp:
        tree = tmp / "project"
        tree.mkdir()
        export_index(tree, regular, cwd, env, git_dir, work_tree)
        problems += audit_tree(tree, terms, words)
    return problems


def format_problems(title: str, problems: Sequence[str]) -> str:
    out = [title]
    for i, problem in enumerate(problems, 1):
        first, *rest = problem.splitlines() or [""]
        out.append("  %d. %s" % (i, first))
        out.extend("     " + line for line in rest)
    return "\n".join(out) + "\n"
