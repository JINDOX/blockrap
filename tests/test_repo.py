"""Tests for the repository as a whole.

Three kinds of checks live here:

  * what git tracks: no cache folders, private files, links, binary files, invisible characters, stray
    whitespace, oversized files or unexpected email addresses, and a clean result from the same audit the CI runs;
  * how the files that describe the project fit together: pyproject.toml, the CI workflow, the licence, the
    READMEs and the plan must tell the same story (Python versions, owner, audit settings, decision numbers);
  * the test folder itself: a test file that discovery would skip, or a test method that another method with the
    same name silently replaces, would hide a test without any message.

The tests read the real repository and never change it. They look only at the files that git tracks, so a file
that a developer keeps next to the project (a private-terms file, notes, a cache folder) cannot change a result.
When this folder is not a git checkout (a downloaded zip, for example) the tests that need git are skipped. On
GitHub Actions they may not be skipped.

Every rule is a small function that works on text. The "...RuleTests" classes give those functions made-up good
and bad text, so that a rule that stopped finding anything would be noticed. The other classes apply the rules to
the real files. Addresses and hidden characters that the tests need are written as escapes or put together at run
time, so that this file stays clean under its own rules.
"""
from __future__ import annotations

import ast
import functools
import os
import re
import shlex
import shutil
import sys
import unicodedata
import unittest
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import blockrap
from scripts import _common as common
from scripts import publish
from tests.scripthelp import HAVE_GIT, ROOT, GitCase

needs_git = unittest.skipUnless(HAVE_GIT, "git is not installed")
needs_stdlib_names = unittest.skipUnless(hasattr(sys, "stdlib_module_names"),
                                         "knowing the standard library needs Python 3.10 or newer")

#: Packages that live in this repository.
INTERNAL_PACKAGES = frozenset({"blockrap", "scripts", "tools"})
#: The packages a skill script may import besides the standard library, and how a skill page spells each of them.
SKILL_PACKAGES = {"PIL": "Pillow", "numpy": "numpy", "scipy": "scipy"}
#: Files in tests/ that are not test modules.
TEST_HELPERS = frozenset({"__init__.py", "quickfail.py", "scripthelp.py"})
MAX_FILE_BYTES = 256 * 1024
#: Unicode categories of characters that cannot be seen: controls, formatting marks, private use, separators.
INVISIBLE_KINDS = frozenset({"Cc", "Cf", "Co", "Zl", "Zp"})
JUNK_NAMES = frozenset({".DS_Store", "Thumbs.db", ".env", ".privacy-terms"})
JUNK_SUFFIXES = (".pyc", ".pyo", ".pyd", ".pem", ".key", ".mcpack", ".mcaddon", ".mcworld", ".litematic", ".zip",
                 ".log", ".bak", ".orig", ".rej", ".swp", ".tmp")
JUNK_FOLDERS = frozenset({"__pycache__", ".venv", "venv", "node_modules", ".local", ".idea", ".vscode"})
#: Pages that must say which Python versions the project supports.
PAGES_WITH_MINIMUM = ("README.md", "README.ar.md", "CONTRIBUTING.md", "docs/PUBLISHING.md")
PAGES_WITH_RANGE = ("README.md", "README.ar.md", "docs/PLAN.md")
#: Addresses that hold no personal data: GitHub's noreply domain (it only carries a public user name), domains that
#: exist for examples, and two fixed addresses (the one git uses for SSH, and Anthropic's no-reply address).
NOREPLY_DOMAIN = "users.noreply.github.com"
EXAMPLE_DOMAINS = frozenset({"example.com", "example.net", "example.org"})
EXAMPLE_TOP_LEVELS = frozenset({"example", "test", "invalid", "localhost"})
EXPECTED_ADDRESSES = frozenset({"git@github.com", "noreply@anthropic.com"})
#: The tests that hold made-up links to AI chats, to prove that the commit-message check refuses such links.
CHAT_LINK_FIXTURES = frozenset({"tests/test_common.py", "tests/test_hooks.py", "tests/test_publish.py"})
TEST_COMMAND = r"python3? -m unittest discover[^`\n]*"
AUDIT_COMMAND = r"python3? -m blockrap audit[^`\n]*"


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def pair(text_a: str, text_b: str) -> Tuple[int, int]:
    return int(text_a), int(text_b)


# ---------------------------------------------------------------------------------------------------------------
# the rules: small functions that work on text
# ---------------------------------------------------------------------------------------------------------------
_UNUSUAL = re.compile(r"[^\x20-\x7e\t\n]")


def invisible_characters(text: str) -> List[Tuple[int, str]]:
    """(line, description) of every character that cannot be seen, except the tab and the line feed.

    A zero-width space, a byte order mark or a text-direction override can change what a file does or says
    without showing in an editor. A carriage return is reported too: the files use line feeds only.
    """
    found = []
    for match in _UNUSUAL.finditer(text):
        char = match.group()
        if unicodedata.category(char) in INVISIBLE_KINDS:
            line = text.count("\n", 0, match.start()) + 1
            found.append((line, "U+%04X %s" % (ord(char), unicodedata.name(char, "invisible character"))))
    return found


def whitespace_problems(text: str) -> List[str]:
    """A text file ends with exactly one line break, and no line ends with a space or a tab."""
    if not text:
        return []
    problems = []
    if not text.endswith("\n"):
        problems.append("the last line has no line break")
    elif text.endswith("\n\n"):
        problems.append("the file ends with a blank line")
    for number, line in enumerate(text.split("\n"), 1):
        if line.endswith((" ", "\t")):
            problems.append("line %d ends with a space or a tab" % number)
    return problems


def unexpected_addresses(text: str) -> List[str]:
    """Email addresses that are not a GitHub noreply address, an address at an example domain, or git@github.com."""
    found = []
    for match in common.EMAIL.finditer(text):
        address = match.group(0)
        domain = address.rpartition("@")[2].lower()
        labels = domain.split(".")
        if (domain == NOREPLY_DOMAIN or address.lower() in EXPECTED_ADDRESSES
                or ".".join(labels[-2:]) in EXAMPLE_DOMAINS or labels[-1] in EXAMPLE_TOP_LEVELS):
            continue
        found.append(address)
    return found


def junk_paths(paths: Iterable[str]) -> List[str]:
    """Tracked paths that are caches, editor or system files, private files, build output or archives."""
    found = []
    for path in paths:
        parts = path.split("/")
        name = parts[-1]
        in_junk_folder = any(part in JUNK_FOLDERS or part.endswith(".egg-info") for part in parts[:-1])
        if (name in JUNK_NAMES or name.endswith(JUNK_SUFFIXES) or in_junk_folder
                or (name.startswith(".env.") and name != ".env.example")):
            found.append(path)
    return found


def eol_problems(listing: str) -> List[str]:
    """Files whose stored copy has Windows or mixed line endings, from the output of ``git ls-files --eol -z``."""
    problems = []
    for record in listing.split("\0"):
        info, _, path = record.partition("\t")
        state = info.split()[0] if info.split() else ""
        if state in ("i/crlf", "i/mixed"):
            problems.append("%s (%s)" % (path, state[2:]))
    return problems


def imported_modules(source: str) -> Set[str]:
    """The top-level names of everything a Python file imports (relative imports stay inside the folder)."""
    names: Set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def outside_the_standard_library(names: Set[str], standard: Set[str], local: Set[str] = frozenset()) -> Set[str]:
    """The names that are neither standard, nor one of this repository's packages, nor a sibling module."""
    return {n for n in names if n not in standard and n not in INTERNAL_PACKAGES and n not in local}


def skill_import_problems(sources: Dict[str, str], page: str, standard: Set[str]) -> List[str]:
    """What a skill's scripts import must be standard, local, or one of SKILL_PACKAGES - and its page must say so."""
    local = {Path(path).stem for path in sources}
    local.update(part for path in sources for part in path.split("/")[:-1])
    users: Dict[str, List[str]] = {}
    for path, source in sorted(sources.items()):
        for name in outside_the_standard_library(imported_modules(source), standard, local):
            users.setdefault(name, []).append(path)
    problems = []
    for name, paths in sorted(users.items()):
        if name not in SKILL_PACKAGES:
            problems.append("%s imports %s, which is not one of %s" % (paths[0], name, ", ".join(sorted(SKILL_PACKAGES))))
        elif SKILL_PACKAGES[name].lower() not in page.lower():
            problems.append("%s imports %s, but the skill page does not mention %s" % (paths[0], name,
                                                                                         SKILL_PACKAGES[name]))
    return problems


def duplicate_names(source: str) -> List[str]:
    """Classes, and functions inside a class, that are defined twice in the same place. The first one is lost."""
    problems: List[str] = []
    tree = ast.parse(source)

    def check(body: Sequence[ast.stmt], where: str) -> None:
        seen: Set[str] = set()
        for node in body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name in seen:
                    problems.append("%s defines %s twice (line %d)" % (where, node.name, node.lineno))
                seen.add(node.name)

    check(tree.body, "the module")
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            check(node.body, "class " + node.name)
    return problems


def test_method_count(source: str) -> int:
    """How many methods that unittest would collect (names starting with "test") the classes in the file define."""
    count = 0
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef):
            count += sum(1 for item in node.body if isinstance(item, ast.FunctionDef) and item.name.startswith("test"))
    return count


def uncollected_classes(source: str) -> List[str]:
    """Classes with test methods and no base class: unittest only collects subclasses of TestCase."""
    return [node.name for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.ClassDef) and not node.bases
            and any(isinstance(item, ast.FunctionDef) and item.name.startswith("test") for item in node.body)]


def misnamed_test_files(names: Iterable[str]) -> List[str]:
    """Python files in tests/ that unittest discovery would not run and that are not known helpers."""
    return sorted(name for name in names if name.endswith(".py") and not name.startswith("test_")
                  and name not in TEST_HELPERS)


def decision_numbers(plan: str) -> List[int]:
    """The numbers of the rows ``| D12 | ... |`` of the decision table, in order."""
    return [int(match.group(1)) for match in re.finditer(r"^\| D(\d+) \|", plan, re.M)]


# --- Python versions -------------------------------------------------------------------------------------------
def minimum_python(pyproject: str) -> Optional[Tuple[int, int]]:
    match = re.search(r'^requires-python\s*=\s*"\s*>=\s*(\d+)\.(\d+)\s*"', pyproject, re.M)
    return pair(match.group(1), match.group(2)) if match else None


def python_versions(workflow: str) -> List[Tuple[int, int]]:
    """The Python versions of the test matrix in the workflow, lowest first (as numbers: 3.9 comes before 3.10)."""
    match = re.search(r"^\s*python:\s*\[([^\]]*)\]", workflow, re.M)
    if not match:
        return []
    return sorted({pair(a, b) for a, b in re.findall(r"(\d+)\.(\d+)", match.group(1))})


def claimed_ranges(text: str) -> List[Tuple[Tuple[int, int], Tuple[int, int]]]:
    """Every "Python 3.9 to 3.13" (or the Arabic spelling) in the text, as (lowest, highest)."""
    return [(pair(a, b), pair(c, d))
            for a, b, c, d in re.findall(r"(?:Python|بايثون) (\d+)\.(\d+) (?:to|حتى) (\d+)\.(\d+)", text)]


def listed_pythons(text: str) -> List[Tuple[int, int]]:
    """The versions in the table row that starts with "Python 3.9, 3.10, ..." (the page of tested platforms)."""
    match = re.search(r"(?m)^\|\s*Python (\d+\.\d+(?:,\s*\d+\.\d+)*)\s*\|", text)
    return sorted(pair(a, b) for a, b in re.findall(r"(\d+)\.(\d+)", match.group(1))) if match else []


def claimed_minimums(text: str) -> List[Tuple[int, int]]:
    """Every "Python 3.9 or newer" (or the Arabic spelling) in the text."""
    return [pair(a, b) for a, b in re.findall(r"(?:Python|بايثون) (\d+)\.(\d+) (?:or newer|أو أحدث)", text)]


def commands(text: str, pattern: str) -> List[str]:
    """Commands in the text that match the pattern, with quotes removed and without the python/python3 difference."""
    return [" ".join(shlex.split(match.group(0))[1:]) for match in re.finditer(pattern, text)]


# --- the CI workflow -------------------------------------------------------------------------------------------
_USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(?P<ref>\S+)(?:\s+#\s*(?P<note>\S.*))?\s*$")
_PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
_RELEASE = re.compile(r"^v?\d+(?:\.\d+)*\b")
_UNTRUSTED = re.compile(r"\$\{\{[^}]*\b(?:github\.event|github\.head_ref|inputs\.)")


def code_lines(text: str) -> List[str]:
    """The lines of a YAML file without their comments."""
    return [re.sub(r"(^|\s)#.*$", "", line).rstrip() for line in text.splitlines()]


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def workflow_steps(code: Sequence[str]) -> List[List[str]]:
    """Every step of every job, as the list of its lines (comments already removed)."""
    steps: List[List[str]] = []
    i = 0
    while i < len(code):
        header = re.match(r"^(\s*)steps:\s*$", code[i])
        i += 1
        if not header:
            continue
        item_indent: Optional[int] = None
        current: Optional[List[str]] = None
        while i < len(code):
            line = code[i]
            if line.strip() and _indent(line) <= len(header.group(1)):
                break
            if line.strip():
                if line.lstrip().startswith("- ") and item_indent in (None, _indent(line)):
                    item_indent = _indent(line)
                    current = [line]
                    steps.append(current)
                elif current is not None:
                    current.append(line)
            i += 1
    return steps


def permission_problems(code: Sequence[str]) -> List[str]:
    problems = []
    top = [i for i, line in enumerate(code) if line.startswith("permissions:")]
    if not top:
        problems.append("there is no top-level permissions block, so the token gets the default rights")
    else:
        block = []
        for line in code[top[0] + 1:]:
            if line and not line.startswith(" "):
                break
            block.append(line.strip())
        if "contents: read" not in block:
            problems.append("the top-level permissions block does not say 'contents: read'")
    if any(re.search(r":\s*write(?:-all)?\s*$", line) for line in code):
        problems.append("the workflow asks for write permission")
    return problems


def pin_problems(lines: Sequence[str]) -> List[str]:
    problems = []
    for number, line in enumerate(lines, 1):
        match = _USES.match(line)
        if not match or match.group("ref").startswith("./"):
            continue
        ref, note = match.group("ref"), match.group("note")
        if not _PINNED.match(ref):
            problems.append("line %d: %s is not pinned to a full commit hash" % (number, ref))
        elif not note or not _RELEASE.match(note):
            problems.append("line %d: %s has no release comment such as '# v1.2.3'" % (number, ref))
    return problems


def step_problems(code: Sequence[str]) -> List[str]:
    problems = []
    for step in workflow_steps(code):
        text = "\n".join(step)
        if re.search(r"\buses:\s*actions/checkout@", text) and not re.search(r"persist-credentials:\s*false\b", text):
            problems.append("a checkout step keeps the token in the repository (persist-credentials is not false)")
        script_indent: Optional[int] = None
        for line in step:
            key = re.match(r"^(\s*)(?:-\s+)?run:", line)
            if key:
                script_indent = _indent(line) + (2 if line.lstrip().startswith("- ") else 0)
            elif script_indent is not None and line.strip() and _indent(line) <= script_indent:
                script_indent = None
            if script_indent is not None and _UNTRUSTED.search(line):
                problems.append("a run step puts text from the event into a shell command: %s" % line.strip())
    return problems


def trigger_problems(code: Sequence[str]) -> List[str]:
    problems = []
    if any("pull_request_target" in line for line in code):
        problems.append("pull_request_target runs with secrets on code from forks")
    if any("secrets." in line for line in code):
        problems.append("the workflow uses a secret: allow that on purpose in tests/test_repo.py")
    return problems


def timeout_problems(code: Sequence[str]) -> List[str]:
    if "jobs:" not in code:
        return ["the workflow has no jobs"]
    jobs: Dict[str, List[str]] = {}
    current: Optional[str] = None
    for line in code[code.index("jobs:") + 1:]:
        if line and not line.startswith(" "):
            break
        header = re.match(r"^  ([\w-]+):\s*$", line)
        if header:
            current = header.group(1)
            jobs[current] = []
        elif current is not None:
            jobs[current].append(line)
    problems = [] if jobs else ["the workflow has no jobs"]
    for name, body in jobs.items():
        if not any(re.match(r"^    timeout-minutes:\s*\d+\s*$", line) for line in body):
            problems.append("job '%s' has no timeout-minutes, so a hung job would run for six hours" % name)
    return problems


def workflow_problems(text: str) -> List[str]:
    code = code_lines(text)
    return (permission_problems(code) + pin_problems(text.splitlines()) + step_problems(code)
            + trigger_problems(code) + timeout_problems(code))


# ---------------------------------------------------------------------------------------------------------------
# the checkout
# ---------------------------------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=None)
def tracked_entries() -> Optional[Tuple[Tuple[str, str], ...]]:
    """(mode, path) of every file that git tracks here, or None when this folder is not a checkout git can read."""
    if not HAVE_GIT or not (ROOT / ".git").exists():
        return None
    with common.scratch_dir("blockrap-home-") as home:
        try:
            return tuple(common.index_entries(ROOT, common.isolated_env(home)))
        except common.GitError:
            return None


class CheckoutCase(unittest.TestCase):
    """A test case that looks at the files git tracks. It is skipped when this is not a checkout git can read."""

    entries: Tuple[Tuple[str, str], ...] = ()
    paths: List[str] = []
    texts: Dict[str, str] = {}
    unreadable: List[str] = []

    @classmethod
    def setUpClass(cls) -> None:
        entries = tracked_entries()
        if entries is None:
            raise unittest.SkipTest("this folder is not a git checkout that git can read")
        cls.entries = entries
        cls.paths = [path for _, path in entries]
        cls.texts, cls.unreadable = {}, []
        for path in cls.paths:
            target = ROOT / path
            if not target.is_file():  # tracked, but deleted from the working folder and not yet committed
                continue
            data = target.read_bytes()
            try:
                if b"\0" in data:
                    raise ValueError("binary")
                cls.texts[path] = data.decode("utf-8")
            except (UnicodeDecodeError, ValueError):
                cls.unreadable.append(path)

    def sources(self, *prefixes: str) -> Dict[str, str]:
        """Python files among the tracked ones whose path starts with one of the prefixes."""
        return {path: text for path, text in self.texts.items()
                if path.endswith(".py") and path.startswith(tuple(prefixes))}


class CheckoutInCiTests(unittest.TestCase):
    def test_a_checkout_on_github_actions_can_be_read(self):
        if os.environ.get("GITHUB_ACTIONS") != "true":
            self.skipTest("only checked on GitHub Actions")
        self.assertIsNotNone(tracked_entries(),
                             "git cannot list the files of this checkout, so the repository checks would be skipped")


# ---------------------------------------------------------------------------------------------------------------
# rule tests: made-up text
# ---------------------------------------------------------------------------------------------------------------
class InvisibleCharacterRuleTests(unittest.TestCase):
    def test_plain_text_has_none(self):
        self.assertEqual(invisible_characters("plain text\twith a tab\nand Arabic: \u0645\u0631\u062d\u0628\u0627\n"), [])

    def test_a_zero_width_space_is_found_on_its_line(self):
        self.assertEqual(invisible_characters("one\ntwo\u200bthree\n"), [(2, "U+200B ZERO WIDTH SPACE")])

    def test_text_direction_overrides_are_found(self):
        found = invisible_characters("a\u202eb\u2066c\n")
        self.assertEqual([item[1].split()[0] for item in found], ["U+202E", "U+2066"])

    def test_a_byte_order_mark_is_found(self):
        self.assertEqual(invisible_characters("\ufeffhello\n"), [(1, "U+FEFF ZERO WIDTH NO-BREAK SPACE")])

    def test_a_carriage_return_and_other_controls_are_found(self):
        found = invisible_characters("a\r\nb\x00\n")
        self.assertEqual([(line, what.split()[0]) for line, what in found], [(1, "U+000D"), (2, "U+0000")])

    def test_line_and_paragraph_separators_and_private_use_are_found(self):
        found = invisible_characters("a\u2028b\u2029c\ue000\n")
        self.assertEqual([what.split()[0] for _, what in found], ["U+2028", "U+2029", "U+E000"])

    def test_visible_non_ascii_text_is_fine(self):
        self.assertEqual(invisible_characters("caf\u00e9 \u00bb \u2014 \u2713 \u0627\u0644\u0639\u0631\u0628\u064a\u0629\n"), [])


class WhitespaceRuleTests(unittest.TestCase):
    def test_clean_text_has_no_problems(self):
        self.assertEqual(whitespace_problems("a\n\nb\n"), [])

    def test_an_empty_file_is_fine(self):
        self.assertEqual(whitespace_problems(""), [])

    def test_a_missing_final_line_break_is_reported(self):
        self.assertEqual(whitespace_problems("a\nb"), ["the last line has no line break"])

    def test_a_blank_line_at_the_end_is_reported(self):
        self.assertEqual(whitespace_problems("a\n\n"), ["the file ends with a blank line"])

    def test_trailing_spaces_and_tabs_are_reported_with_their_line(self):
        self.assertEqual(whitespace_problems("a \nb\nc\t\n"), ["line 1 ends with a space or a tab",
                                                              "line 3 ends with a space or a tab"])

    def test_a_blank_line_that_holds_spaces_is_reported(self):
        self.assertEqual(whitespace_problems("a\n    \nb\n"), ["line 2 ends with a space or a tab"])


class AddressRuleTests(unittest.TestCase):
    def test_noreply_example_and_git_addresses_are_expected(self):
        text = ("12345+jane@users.noreply.github.com noreply@anthropic.com git@github.com "
                "someone@example.com a@sub.example.org b@host.example c@mail.test d@x.invalid")
        self.assertEqual(unexpected_addresses(text), [])

    def test_a_real_looking_address_is_reported(self):
        address = "jane.doe" + "@" + "gmail.com"
        self.assertEqual(unexpected_addresses("write to %s today" % address), [address])

    def test_a_look_alike_domain_is_reported(self):
        address = "x" + "@" + "notexample.com"
        other = "y" + "@" + "example.com.evil.io"
        self.assertEqual(unexpected_addresses("%s %s" % (address, other)), [address, other])

    def test_a_noreply_look_alike_is_reported(self):
        address = "x" + "@" + "users.noreply.github.com.evil.io"
        self.assertEqual(unexpected_addresses(address), [address])


class JunkRuleTests(unittest.TestCase):
    def test_ordinary_files_are_fine(self):
        self.assertEqual(junk_paths(["README.md", "skills/a/SKILL.md", ".env.example", ".privacy-terms.example",
                                     ".github/workflows/ci.yml"]), [])

    def test_caches_private_files_and_output_are_found(self):
        bad = ["pkg/__pycache__/x.cpython-312.pyc", "mod.pyc", ".env", ".env.local", "a/.privacy-terms", "id.pem",
               "deploy.key", "out.mcaddon", "w.mcworld", "b.litematic", "pack.mcpack", ".DS_Store", "x/Thumbs.db",
               "blockrap.egg-info/PKG-INFO", ".venv/bin/python", "node_modules/a/b.js", ".local/notes.txt",
               "backup.zip", "run.log", "a.py.orig", "b.rej", ".x.swp", "c.tmp", "d.bak"]
        self.assertEqual(junk_paths(bad), bad)


class EolRuleTests(unittest.TestCase):
    LISTING = ("i/lf    w/lf    attr/text=auto eol=lf \tgood.txt\0"
               "i/crlf   w/crlf   attr/ \tdos.txt\0"
               "i/mixed  w/mixed  attr/ \tmixed.txt\0"
               "i/none   w/none   attr/text=auto eol=lf \tempty.txt\0"
               "i/-text  w/-text  attr/-text \timage.png\0")

    def test_crlf_and_mixed_files_are_found(self):
        self.assertEqual(eol_problems(self.LISTING), ["dos.txt (crlf)", "mixed.txt (mixed)"])

    def test_an_empty_listing_has_no_problems(self):
        self.assertEqual(eol_problems(""), [])


class ImportRuleTests(unittest.TestCase):
    SOURCE = ("import os, json.decoder\nfrom pathlib import Path\nfrom . import sibling\nfrom .x import y\n"
              "def f():\n    import numpy as np\n    from PIL import Image\n")

    def test_top_level_names_are_found_even_inside_functions(self):
        self.assertEqual(imported_modules(self.SOURCE), {"os", "json", "pathlib", "numpy", "PIL"})

    def test_relative_imports_are_not_counted(self):
        self.assertEqual(imported_modules("from . import a\nfrom .b import c\n"), set())

    def test_names_outside_the_standard_library_are_found(self):
        names = {"os", "json", "numpy", "blockrap", "scripts", "mcb"}
        self.assertEqual(outside_the_standard_library(names, {"os", "json"}, {"mcb"}), {"numpy"})


class SkillImportRuleTests(unittest.TestCase):
    STANDARD = {"os", "json"}

    def problems(self, sources, page):
        return skill_import_problems(sources, page, self.STANDARD)

    def test_a_skill_that_names_its_packages_passes(self):
        sources = {"scripts/a.py": "import numpy\nfrom PIL import Image\nimport helper\n",
                   "scripts/helper.py": "import os\n"}
        self.assertEqual(self.problems(sources, "Needs numpy and Pillow."), [])

    def test_a_package_the_page_does_not_name_is_reported(self):
        sources = {"scripts/a.py": "import numpy\nfrom PIL import Image\n"}
        self.assertEqual(self.problems(sources, "Needs numpy."),
                         ["scripts/a.py imports PIL, but the skill page does not mention Pillow"])

    def test_the_page_may_spell_a_package_in_any_case(self):
        self.assertEqual(self.problems({"scripts/a.py": "import PIL\n"}, "needs PILLOW"), [])

    def test_a_package_that_is_not_allowed_is_reported(self):
        problems = self.problems({"scripts/a.py": "import requests\n"}, "requests numpy Pillow scipy")
        self.assertEqual(len(problems), 1)
        self.assertIn("imports requests", problems[0])

    def test_sibling_modules_and_packages_are_local(self):
        sources = {"scripts/tool.py": "from mcb import build\nimport helpers\n", "scripts/mcb/__init__.py": "",
                   "scripts/mcb/build.py": "import os\n", "scripts/helpers.py": ""}
        self.assertEqual(self.problems(sources, ""), [])


class TestFolderRuleTests(unittest.TestCase):
    def test_a_class_defined_twice_is_found(self):
        source = "class A:\n    pass\nclass A:\n    pass\n"
        self.assertEqual(duplicate_names(source), ["the module defines A twice (line 3)"])

    def test_a_method_defined_twice_is_found(self):
        source = "class A:\n    def test_x(self):\n        pass\n    def test_x(self):\n        pass\n"
        self.assertEqual(duplicate_names(source), ["class A defines test_x twice (line 4)"])

    def test_the_same_method_name_in_two_classes_is_fine(self):
        source = "class A:\n    def test_x(self):\n        pass\nclass B:\n    def test_x(self):\n        pass\n"
        self.assertEqual(duplicate_names(source), [])

    def test_a_branch_that_defines_a_helper_twice_is_fine(self):
        source = "if True:\n    def helper():\n        pass\nelse:\n    def helper():\n        pass\n"
        self.assertEqual(duplicate_names(source), [])

    def test_test_methods_are_counted_inside_classes_only(self):
        source = "def test_loose():\n    pass\nclass A:\n    def test_a(self):\n        pass\n    def helper(self):\n        pass\n"
        self.assertEqual(test_method_count(source), 1)

    def test_a_class_without_a_base_class_is_not_collected(self):
        source = "class Plain:\n    def test_a(self):\n        pass\nclass Good(Base):\n    def test_b(self):\n        pass\n"
        self.assertEqual(uncollected_classes(source), ["Plain"])

    def test_a_helper_class_without_test_methods_is_fine(self):
        self.assertEqual(uncollected_classes("class Helper:\n    def run(self):\n        pass\n"), [])

    def test_only_misnamed_modules_are_reported(self):
        names = ["__init__.py", "scripthelp.py", "test_a.py", "check_b.py", "notes.txt", "fixtures.py"]
        self.assertEqual(misnamed_test_files(names), ["check_b.py", "fixtures.py"])


class DecisionNumberRuleTests(unittest.TestCase):
    def test_numbers_are_read_in_order(self):
        plan = "| # | Decision | Why |\n|---|---|---|\n| D1 | a | b |\n| D2 | c | d |\n| D10 | e | f |\nD3 in prose\n"
        self.assertEqual(decision_numbers(plan), [1, 2, 10])


class PythonVersionRuleTests(unittest.TestCase):
    def test_the_minimum_is_read_from_requires_python(self):
        self.assertEqual(minimum_python('[project]\nrequires-python = ">=3.9"\n'), (3, 9))
        self.assertEqual(minimum_python('requires-python = ">= 3.10"\n'), (3, 10))
        self.assertIsNone(minimum_python('requires-python = "~=3.9"\n'))

    def test_matrix_versions_are_numbers_and_sort_as_numbers(self):
        text = '    matrix:\n        python: ["3.13", "3.9", "3.10"]\n'
        self.assertEqual(python_versions(text), [(3, 9), (3, 10), (3, 13)])

    def test_the_matrix_line_is_not_confused_with_the_expression(self):
        text = '        python-version: ${{ matrix.python }}\n        python: ["3.12"]\n'
        self.assertEqual(python_versions(text), [(3, 12)])

    def test_ranges_are_read_in_english_and_arabic(self):
        text = "runs on Python 3.9 to 3.13 and \u0628\u0627\u064a\u062b\u0648\u0646 3.9 \u062d\u062a\u0649 3.13"
        self.assertEqual(claimed_ranges(text), [((3, 9), (3, 13))] * 2)

    def test_minimums_are_read_in_english_and_arabic(self):
        text = "you need Python 3.9 or newer, \u0628\u0627\u064a\u062b\u0648\u0646 3.10 \u0623\u0648 \u0623\u062d\u062f\u062b"
        self.assertEqual(claimed_minimums(text), [(3, 9), (3, 10)])

    def test_the_listed_versions_are_read_from_the_table_row(self):
        text = "| Platform | Result |\n|---|---|\n| Python 3.9, 3.10, 3.13 | passed |\n| Windows 3.9 | yes |\n"
        self.assertEqual(listed_pythons(text), [(3, 9), (3, 10), (3, 13)])
        self.assertEqual(listed_pythons("| Python 3.12 | passed |\n"), [(3, 12)])
        self.assertEqual(listed_pythons("no table here, only Python 3.9 to 3.13\n"), [])

    def test_commands_ignore_quotes_and_the_python_name(self):
        text = 'run `python3 -m blockrap audit . --exclude "tests/*" --fail-on medium` or python -m blockrap audit .\n'
        self.assertEqual(commands(text, AUDIT_COMMAND), ["-m blockrap audit . --exclude tests/* --fail-on medium",
                                                         "-m blockrap audit ."])


HASH = "0123456789abcdef" * 2 + "01234567"
GOOD_WORKFLOW = """\
name: CI
# A comment may say pull_request_target, secrets.TOKEN or write without any effect.
on:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  tests:
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    strategy:
      matrix:
        python: ["3.9", "3.13"]
    steps:
      - name: Check out the code
        uses: actions/checkout@%(hash)s # v7.0.1
        with:
          persist-credentials: false
      - name: Unit tests
        run: python -m unittest discover -s tests -t .
  checks:
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@%(hash)s # v7.0.1
        with:
          persist-credentials: false
      - name: Audit
        run: python -m blockrap audit . --exclude "tests/*" --fail-on medium
""" % {"hash": HASH}


class WorkflowRuleTests(unittest.TestCase):
    def problems(self, text):
        return workflow_problems(text)

    def broken(self, old, new):
        """The problems of the good workflow after its first ``old`` text is replaced by ``new``."""
        self.assertIn(old, GOOD_WORKFLOW)
        return self.problems(GOOD_WORKFLOW.replace(old, new, 1))

    def test_a_good_workflow_has_no_problems(self):
        self.assertEqual(self.problems(GOOD_WORKFLOW), [])

    def test_an_action_that_is_not_pinned_is_reported(self):
        problems = self.broken("actions/checkout@%s # v7.0.1\n        with:" % HASH, "actions/checkout@v4\n        with:")
        self.assertEqual(len(problems), 1)
        self.assertIn("actions/checkout@v4 is not pinned", problems[0])

    def test_a_hash_without_a_release_comment_is_reported(self):
        problems = self.broken("actions/checkout@%s # v7.0.1\n        with:" % HASH,
                               "actions/checkout@%s\n        with:" % HASH)
        self.assertEqual(len(problems), 1)
        self.assertIn("has no release comment", problems[0])

    def test_a_short_hash_is_not_a_pin(self):
        problems = self.broken("@" + HASH + " # v7.0.1\n        with:", "@" + HASH[:12] + " # v7.0.1\n        with:")
        self.assertEqual(len(problems), 1)
        self.assertIn("not pinned", problems[0])

    def test_a_local_action_is_not_judged(self):
        text = GOOD_WORKFLOW.replace("      - name: Unit tests\n", "      - uses: ./.github/actions/setup\n      - name: Unit tests\n")
        self.assertEqual(self.problems(text), [])

    def test_a_checkout_that_keeps_its_credentials_is_reported(self):
        problems = self.broken("          persist-credentials: false\n      - name: Unit tests",
                               "          persist-credentials: true\n      - name: Unit tests")
        self.assertEqual(len(problems), 1)
        self.assertIn("persist-credentials", problems[0])

    def test_a_checkout_without_a_with_block_is_reported(self):
        problems = self.broken("        with:\n          persist-credentials: false\n      - name: Unit tests",
                               "      - name: Unit tests")
        self.assertEqual(len(problems), 1)

    def test_the_setting_is_found_when_it_comes_before_uses(self):
        text = GOOD_WORKFLOW.replace(
            "        uses: actions/checkout@%s # v7.0.1\n        with:\n          persist-credentials: false\n" % HASH,
            "        with:\n          persist-credentials: false\n        uses: actions/checkout@%s # v7.0.1\n" % HASH)
        self.assertEqual(self.problems(text), [])

    def test_a_missing_permissions_block_is_reported(self):
        problems = self.broken("permissions:\n  contents: read\n", "")
        self.assertEqual(len(problems), 1)
        self.assertIn("no top-level permissions", problems[0])

    def test_permissions_without_contents_read_are_reported(self):
        problems = self.broken("permissions:\n  contents: read\n", "permissions:\n  issues: read\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("contents: read", problems[0])

    def test_write_permission_is_reported_in_every_form(self):
        for old, new in (("  contents: read\n", "  contents: read\n  pull-requests: write\n"),
                         ("permissions:\n  contents: read\n", "permissions: write-all\n")):
            with self.subTest(new):
                self.assertTrue(any("write permission" in p for p in self.broken(old, new)))

    def test_pull_request_target_is_reported(self):
        problems = self.broken("on:\n  push:\n    branches: [main]\n", "on:\n  pull_request_target:\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("pull_request_target", problems[0])

    def test_a_secret_is_reported(self):
        problems = self.broken("        run: python -m unittest discover -s tests -t .\n",
                               "        run: python -m unittest discover -s tests -t .\n"
                               "        env:\n          TOKEN: ${{ secrets.TOKEN }}\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("secret", problems[0])

    def test_text_from_the_event_inside_a_run_step_is_reported(self):
        problems = self.broken("        run: python -m unittest discover -s tests -t .\n",
                               '        run: echo "${{ github.event.pull_request.title }}"\n')
        self.assertEqual(len(problems), 1)
        self.assertIn("text from the event", problems[0])

    def test_text_from_the_event_inside_a_multi_line_script_is_reported(self):
        problems = self.broken("        run: python -m unittest discover -s tests -t .\n",
                               "        run: |\n          echo start\n          echo ${{ github.head_ref }}\n")
        self.assertEqual(len(problems), 1)

    def test_the_same_text_outside_a_script_is_fine(self):
        text = GOOD_WORKFLOW.replace("      - name: Unit tests\n",
                                     "      - name: Tests for ${{ github.event.number }}\n")
        self.assertEqual(self.problems(text), [])

    def test_a_job_without_a_timeout_is_reported(self):
        problems = self.broken("    runs-on: ubuntu-24.04\n    timeout-minutes: 10\n", "    runs-on: ubuntu-24.04\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("job 'checks'", problems[0])

    def test_a_workflow_without_jobs_is_reported(self):
        self.assertIn("the workflow has no jobs", self.problems("name: CI\npermissions:\n  contents: read\n"))

    def test_comments_do_not_count(self):
        text = "# permissions: write-all\n" + GOOD_WORKFLOW + "# pull_request_target and secrets.X again\n"
        self.assertEqual(self.problems(text), [])


# ---------------------------------------------------------------------------------------------------------------
# the real repository
# ---------------------------------------------------------------------------------------------------------------
class TrackedFilesTests(CheckoutCase):
    def test_the_list_holds_the_main_folders_and_files(self):
        folders = {path.split("/")[0] for path in self.paths if "/" in path}
        for folder in ("blockrap", "docs", "scripts", "skills", "tests", "tools", ".github", ".claude-plugin"):
            self.assertIn(folder, folders)
        for name in ("LICENSE", "README.md", "README.ar.md", "pyproject.toml", ".gitignore", ".gitattributes"):
            self.assertIn(name, self.paths)
        self.assertGreater(len(self.paths), 100, "the checks below would look at almost nothing")

    def test_only_plain_files_are_tracked(self):
        self.assertEqual(common.special_entries(list(self.entries)), [])
        self.assertEqual(sorted({mode for mode, _ in self.entries} - {"100644", "100755"}), [])

    def test_no_tracked_file_matches_a_gitignore_rule(self):
        with common.scratch_dir("blockrap-home-") as home:
            out = common.git(["ls-files", "-z", "-c", "-i", "--exclude-per-directory=.gitignore"], ROOT,
                             common.isolated_env(home)).stdout
        self.assertEqual([path for path in out.split("\0") if path], [])

    def test_no_junk_or_private_file_is_tracked(self):
        self.assertEqual(junk_paths(self.paths), [])

    def test_every_tracked_file_is_utf8_text(self):
        self.assertEqual(self.unreadable, [], "binary files and other encodings do not belong here")

    def test_line_endings_are_lf_in_the_index_and_the_attributes_keep_it_so(self):
        with common.scratch_dir("blockrap-home-") as home:
            listing = common.git(["ls-files", "--eol", "-z"], ROOT, common.isolated_env(home)).stdout
        self.assertEqual(eol_problems(listing), [])
        rules = [line.strip() for line in self.texts[".gitattributes"].splitlines()]
        self.assertIn("* text=auto eol=lf", rules)

    def test_no_file_has_hidden_characters(self):
        found = ["%s:%d: %s" % (path, line, what) for path, text in sorted(self.texts.items())
                 for line, what in invisible_characters(text)]
        self.assertEqual(found, [])

    def test_no_file_has_stray_whitespace(self):
        found = ["%s: %s" % (path, problem) for path, text in sorted(self.texts.items())
                 for problem in whitespace_problems(text)]
        self.assertEqual(found, [])

    def test_no_file_is_big(self):
        big = ["%s (%d bytes)" % (path, (ROOT / path).stat().st_size) for path in sorted(self.texts)
               if (ROOT / path).stat().st_size > MAX_FILE_BYTES]
        self.assertEqual(big, [], "a file this size is probably data, not source: raise MAX_FILE_BYTES on purpose")

    def test_only_expected_email_addresses_appear(self):
        found = ["%s: %s" % (path, address) for path, text in sorted(self.texts.items())
                 for address in unexpected_addresses(text)]
        self.assertEqual(found, [], "the project holds no personal data: use a noreply or an example address")


class PythonSourceTests(CheckoutCase):
    def test_there_are_python_files_to_check(self):
        self.assertGreater(len(self.sources("")), 50)

    def test_every_python_file_uses_only_syntax_of_the_oldest_python(self):
        oldest = minimum_python(read("pyproject.toml"))
        self.assertIsNotNone(oldest)
        problems = []
        for path, text in sorted(self.sources("").items()):
            try:
                ast.parse(text, filename=path, feature_version=oldest)
            except SyntaxError as error:
                problems.append("%s:%s: %s" % (path, error.lineno, error.msg))
        self.assertEqual(problems, [])

    @needs_stdlib_names
    def test_the_toolkit_and_the_maintainer_scripts_import_only_the_standard_library(self):
        sources = self.sources("blockrap/", "scripts/", "tools/")
        self.assertGreater(len(sources), 20)
        for path, text in sorted(sources.items()):
            with self.subTest(path):
                self.assertEqual(outside_the_standard_library(imported_modules(text), sys.stdlib_module_names), set())

    @needs_stdlib_names
    def test_the_skill_scripts_use_only_the_packages_their_skill_page_names(self):
        per_skill: Dict[str, Dict[str, str]] = {}
        for path, text in self.sources("skills/").items():
            _, skill, rest = path.split("/", 2)
            per_skill.setdefault(skill, {})[rest] = text
        self.assertGreaterEqual(len(per_skill), 4)
        for skill, sources in sorted(per_skill.items()):
            with self.subTest(skill):
                self.assertEqual(skill_import_problems(sources, self.texts["skills/%s/SKILL.md" % skill],
                                                       set(sys.stdlib_module_names)), [])

    def test_the_messages_of_the_scripts_point_to_files_that_exist(self):
        pattern = re.compile(r"(?<![\w/.\-])((?:docs|scripts|tools|examples|tests|blockrap|skills|\.github)/"
                             r"[\w./\-]*\.(?:md|py|json|yml|toml|txt))(?![\w])")
        missing = []
        mentioned = 0
        for path, text in sorted(self.texts.items()):
            if not (path.startswith(("blockrap/", "scripts/", "tools/", ".github/")) and path.endswith((".py", ".yml"))):
                continue
            for match in pattern.finditer(text):
                mentioned += 1
                if not (ROOT / match.group(1)).is_file():
                    missing.append("%s mentions %s" % (path, match.group(1)))
        self.assertEqual(missing, [])
        self.assertGreater(mentioned, 10, "the pattern found almost nothing, so it checks almost nothing")


class SelfAuditTests(CheckoutCase):
    def test_the_tracked_files_pass_the_audit_that_the_ci_runs(self):
        with common.scratch_dir("blockrap-audit-") as tmp:
            tree = tmp / "project"
            for path in self.texts:
                target = tree / path
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(str(ROOT / path), str(target))
            self.assertEqual(common.audit_tree(tree, [], []), [])

    def test_the_tracked_files_hold_no_ai_chat_links(self):
        found = ["%s: %s" % (path, match.group(0)) for path, text in sorted(self.texts.items())
                 if path not in CHAT_LINK_FIXTURES for match in common.AI_CHAT_LINK.finditer(text)]
        self.assertEqual(found, [], "a link to a chat can show a private conversation")

    def test_the_files_that_may_hold_chat_links_still_do(self):
        for path in sorted(CHAT_LINK_FIXTURES):
            with self.subTest(path):
                self.assertRegex(read(path), common.AI_CHAT_LINK, "remove %s from CHAT_LINK_FIXTURES" % path)


class TestCommandInDocumentsTests(CheckoutCase):
    def test_every_page_uses_the_test_command_of_the_ci(self):
        ci = set(commands(read(".github/workflows/ci.yml"), TEST_COMMAND))
        self.assertEqual(len(ci), 1, "the unit tests run the same way in every job")
        mentioned = 0
        for path, text in sorted(self.texts.items()):
            if path.endswith((".md", ".yml")) and path != ".github/workflows/ci.yml":
                for command in commands(text, TEST_COMMAND):
                    mentioned += 1
                    with self.subTest("%s: %s" % (path, command)):
                        self.assertEqual({command}, ci)
        self.assertGreaterEqual(mentioned, 6, "the pattern found almost nothing, so it checks almost nothing")


class RealWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = read(".github/workflows/ci.yml")

    def test_the_workflow_follows_its_own_rules(self):
        self.assertEqual(workflow_problems(self.text), [])

    def test_the_workflow_runs_the_audit_with_the_settings_of_the_scripts(self):
        commands_found = commands(self.text, AUDIT_COMMAND)
        self.assertEqual(len(commands_found), 1)
        arguments = commands_found[0].split()
        excludes = tuple(arguments[i + 1] for i, argument in enumerate(arguments[:-1]) if argument == "--exclude")
        self.assertEqual(excludes, common.SELF_SCAN_EXCLUDES)
        self.assertEqual(arguments[arguments.index("--fail-on") + 1], common.BLOCK_AT)

    def test_the_matrix_starts_at_the_oldest_supported_python_and_has_no_gap(self):
        versions = python_versions(self.text)
        self.assertEqual(versions[0], minimum_python(read("pyproject.toml")))
        self.assertEqual([minor for _, minor in versions], list(range(versions[0][1], versions[-1][1] + 1)))
        self.assertEqual({major for major, _ in versions}, {3})

    def test_dependabot_keeps_the_pinned_actions_up_to_date(self):
        self.assertRegex(read(".github/dependabot.yml"), r'package-ecosystem:\s*"github-actions"')

    def test_the_package_job_pins_the_exact_versions_it_tests_with(self):
        for package in ("numpy", "Pillow", "scipy"):
            self.assertRegex(self.text, r"\b%s==\d+\.\d+\.\d+\b" % package)
        self.assertIn("--only-binary=:all:", self.text)


class DocumentsAgreeTests(unittest.TestCase):
    def test_the_pages_state_the_range_that_the_ci_tests(self):
        versions = python_versions(read(".github/workflows/ci.yml"))
        expected = (versions[0], versions[-1])
        for page in PAGES_WITH_RANGE:
            with self.subTest(page):
                found = claimed_ranges(read(page))
                self.assertTrue(found, "%s no longer says which Python versions are supported" % page)
                self.assertEqual(set(found), {expected})

    def test_the_pages_state_the_minimum_python_of_pyproject(self):
        minimum = minimum_python(read("pyproject.toml"))
        for page in PAGES_WITH_MINIMUM:
            with self.subTest(page):
                found = claimed_minimums(read(page))
                self.assertTrue(found, "%s no longer says which Python is needed" % page)
                self.assertEqual(set(found), {minimum})

    def test_the_compatibility_page_lists_exactly_the_pythons_the_ci_tests(self):
        listed = listed_pythons(read("docs/COMPATIBILITY.md"))
        self.assertTrue(listed, "the table row with the Python versions is gone")
        self.assertEqual(listed, python_versions(read(".github/workflows/ci.yml")))

    def test_the_publishing_page_uses_the_audit_command_of_the_ci(self):
        ci = set(commands(read(".github/workflows/ci.yml"), AUDIT_COMMAND))
        self.assertEqual(len(ci), 1)
        found = commands(read("docs/PUBLISHING.md"), AUDIT_COMMAND)
        self.assertTrue(found, "the page no longer shows the audit command")
        self.assertEqual(set(found), ci)

    def test_the_decisions_are_numbered_without_gaps_and_the_dates_cover_the_last_one(self):
        plan = read("docs/PLAN.md")
        numbers = decision_numbers(plan)
        self.assertGreaterEqual(len(numbers), 17)
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))
        dates = re.search(r"^Decisions D\d+ to D\d+ were taken on [^\n]*$", plan, re.M)
        self.assertIsNotNone(dates, "the line that dates the decisions is gone")
        self.assertIn("D%d" % numbers[-1], dates.group(0), "the line that dates the decisions misses the last one")


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.pyproject = read("pyproject.toml")

    def test_the_licence_is_mit_and_names_the_owner(self):
        lines = read("LICENSE").splitlines()
        self.assertEqual(lines[0], "MIT License")
        self.assertIn("Copyright (c) 2026 jindox", lines)
        self.assertRegex(self.pyproject, r'(?m)^license\s*=\s*\{\s*text\s*=\s*"MIT"\s*\}')
        self.assertIn('"License :: OSI Approved :: MIT License"', self.pyproject)

    def test_the_package_has_no_dependencies_and_no_author_address(self):
        self.assertRegex(self.pyproject, r"(?m)^dependencies\s*=\s*\[\s*\]\s*$")
        self.assertRegex(self.pyproject, r'(?m)^authors\s*=\s*\[\s*\{\s*name\s*=\s*"jindox"\s*\}\s*\]')
        self.assertNotIn("email", self.pyproject.lower())

    def test_the_urls_point_to_the_repository_the_publish_script_creates(self):
        repository = ("https://github.com/%s/%s" % (publish.DEFAULT_OWNER, publish.DEFAULT_REPO)).lower()
        homepage = re.search(r'(?m)^Homepage\s*=\s*"([^"]+)"', self.pyproject)
        issues = re.search(r'(?m)^Issues\s*=\s*"([^"]+)"', self.pyproject)
        self.assertEqual(homepage.group(1).lower(), repository)
        self.assertEqual(issues.group(1).lower(), repository + "/issues")

    def test_the_clone_address_in_the_guides_is_the_repository_the_publish_script_creates(self):
        address = ("https://github.com/%s/%s" % (publish.DEFAULT_OWNER, publish.DEFAULT_REPO)).lower()
        for page in ("README.md", "CONTRIBUTING.md"):
            with self.subTest(page=page):
                found = re.findall(r"(?m)^git clone (\S+)\s*$", read(page))
                self.assertEqual([url.lower() for url in found], [address])

    def test_the_version_is_the_same_in_the_package_and_in_both_readmes(self):
        version = re.search(r'(?m)^version\s*=\s*"([^"]+)"', self.pyproject).group(1)
        self.assertEqual(blockrap.__version__, version)
        self.assertEqual(re.findall(r"Status: alpha \((\d+\.\d+\.\d+)\)", read("README.md")), [version])
        self.assertEqual(re.findall(r"\u0623\u0644\u0641\u0627 \((\d+\.\d+\.\d+)\)", read("README.ar.md")), [version])

    def test_the_command_line_entry_points_exist(self):
        entries = re.findall(r'(?m)^(blockrap(?:-audit)?)\s*=\s*"([\w.]+):(\w+)"', self.pyproject)
        self.assertEqual(sorted(name for name, _, _ in entries), ["blockrap", "blockrap-audit"])
        for _, module, function in entries:
            with self.subTest(module):
                path = ROOT / (module.replace(".", "/") + ".py")
                self.assertTrue(path.is_file(), "%s does not exist" % path)
                self.assertRegex(path.read_text(encoding="utf-8"), r"(?m)^def %s\(" % function)


@needs_git
class GitignoreTests(GitCase):
    def test_private_and_generated_files_are_never_added(self):
        repo = self.make_repo()
        shutil.copyfile(str(ROOT / ".gitignore"), str(repo / ".gitignore"))
        kept = {".env.example", ".privacy-terms.example", "README.md", "docs/notes.md"}
        # One file for each rule of .gitignore, chosen so that no other rule would ignore it: if a rule is lost,
        # its file shows up in the index.
        ignored = {"pkg/__pycache__/notes.txt", "mod.pyc", "blockrap.egg-info/PKG-INFO", ".pytest_cache/v/cache",
                   ".ruff_cache/cache", ".venv/bin/python", "venv/bin/python", "build/lib/module.txt", "dist/file.txt",
                   ".env", ".env.local", "server.pem", "deploy.key", ".privacy-terms", ".local/notes.txt",
                   "out/readme.txt", "a.mcpack", "pack.mcaddon", "w.mcworld", "b.litematic", ".DS_Store",
                   "Thumbs.db", ".idea/workspace.xml", ".vscode/settings.json"}
        self.stage(repo, {name: "x\n" for name in kept | ignored})
        staged = {name for name in self.git(repo, "ls-files", "-z").stdout.split("\0") if name}
        self.assertEqual(staged, kept | {".gitignore"})

    def test_a_tracked_file_that_a_rule_would_ignore_is_found_by_the_check_used_above(self):
        repo = self.make_repo()
        self.stage(repo, {"a.txt": "x\n"})
        self.git(repo, "commit", "-q", "-m", "first")
        (repo / ".gitignore").write_text("a.txt\n", encoding="utf-8")
        out = self.git(repo, "ls-files", "-z", "-c", "-i", "--exclude-per-directory=.gitignore").stdout
        self.assertEqual([name for name in out.split("\0") if name], ["a.txt"])


class TestFolderTests(unittest.TestCase):
    def modules(self):
        return sorted((ROOT / "tests").glob("*.py"))

    def test_every_python_file_in_the_folder_is_run_by_discovery_or_is_a_known_helper(self):
        self.assertEqual(misnamed_test_files(path.name for path in self.modules()), [])

    def test_every_test_module_defines_tests_that_unittest_collects(self):
        modules = [path for path in self.modules() if path.name.startswith("test_")]
        self.assertGreater(len(modules), 15)
        for path in modules:
            with self.subTest(path.name):
                source = path.read_text(encoding="utf-8")
                self.assertGreater(test_method_count(source), 0)
                self.assertEqual(uncollected_classes(source), [])

    def test_no_test_is_hidden_by_a_second_definition_with_the_same_name(self):
        for path in self.modules():
            with self.subTest(path.name):
                self.assertEqual(duplicate_names(path.read_text(encoding="utf-8")), [])

    def test_the_helper_list_names_files_that_exist(self):
        self.assertEqual(sorted(TEST_HELPERS - {path.name for path in self.modules()}), [])


if __name__ == "__main__":
    unittest.main()
