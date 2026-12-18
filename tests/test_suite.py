"""The skills must hold together as one suite.

This repository is a skill repository for Claude. A new skill is easy to add and just as easy to
forget in one of the places that list the skills, so these tests check that the pieces agree:

  * the front-door skill `blockrap` is valid and routes to every other skill,
  * every skill folder is in the skills catalog and in both READMEs, and every listed skill exists,
  * the number of skills written in words or digits equals the number of folders,
  * every skill says when to use it, and no two skills describe themselves in the same words,
  * a request that fits two skills still reaches the right one: the hub routes in a fixed order, skills with
    overlapping subjects name each other, and no description promises a file type that the skill never mentions,
  * every skill is named by one rule (`blockrap`, then its type), carries the licence, and ends with
    hand-offs that name real skills, so that no skill stands alone,
  * the plugin and marketplace files are strict JSON, agree with each other and with the package
    metadata, and hold no personal data,
  * the install commands in the documents match those files,
  * the READMEs start with the skills and not with a tool, and the package metadata describes skills.

The helpers are small functions, and each of them has a test that shows it catches a mistake.
The last test runs `claude plugin validate` when you ask for it with BLOCKRAP_TEST_CLAUDE=1.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

from tools import check_skills

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "skills"
PLUGIN_DIR = ROOT / ".claude-plugin"
HUB = "blockrap"
REPO = "jindox/blockrap"
REPO_URL = "https://github.com/" + REPO
RESERVED_PREFIXES = ("claude-", "anthropic-", "cc-plugin-")
NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
}
# Pages that state how many skills there are. PROVENANCE is left out on purpose: it also counts subsets.
COUNT_PAGES = (
    "README.md", "skills/README.md", "CONTRIBUTING.md", "docs/ROADMAP.md", "docs/PLAN.md",
    ".claude-plugin/marketplace.json", ".claude-plugin/plugin.json",
)
MUST_STATE_THE_COUNT = ("README.md", "skills/README.md", ".claude-plugin/marketplace.json")
PLUGIN_KEYS = {"name", "displayName", "version", "description", "author", "homepage", "repository", "license",
               "keywords"}
MARKETPLACE_KEYS = {"name", "description", "owner", "plugins"}
MARKETPLACE_PLUGIN_KEYS = {"name", "source", "description", "version", "category", "tags"}
HANDOFF_LABELS = ("Before", "Alongside", "After")
NAME_RULE = re.compile(r"^blockrap(-[a-z0-9]+)*$")
# Skills whose subjects overlap. The first skill's description must tell the reader when to use the second, so
# that a request that fits both is sent to the better one.
TIE_BREAKS = (
    ("blockrap-bedrock-addon", "blockrap-bedrock-commandblocks"),   # lag from add-ons, or lag from command blocks
    ("blockrap-bedrock-commandblocks", "blockrap-bedrock-world"),   # convert command blocks, or only list or delete them
    ("blockrap-bedrock-world", "blockrap-bedrock-commandblocks"),   # edit a world file, or convert command blocks
    ("blockrap-bedrock-world", "blockrap-bedrock-addon"),           # world data, or add-on code
)
# What the hub says no skill covers yet. No routing row may promise any of it.
UNCOVERED_WORDS = ("advancement", "loot table", "predicate", "recipe", "plugin", "resource pack", "game connection")
TEXT_SUFFIXES = {".md", ".py", ".json", ".jsonc", ".txt", ".toml", ".yml", ".yaml", ".mcfunction"}


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def skill_names() -> List[str]:
    return sorted(p.name for p in SKILLS_DIR.iterdir() if p.is_dir() and p.name not in check_skills.JUNK_DIRS)


def mentions(text: str, name: str) -> bool:
    """True when `name` appears as a whole word. `blockrap` must not match `blockrap-build`."""
    return re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(name), text) is not None


def missing_names(text: str, names: Iterable[str]) -> List[str]:
    return [n for n in names if not mentions(text, n)]


def catalog_rows(text: str, prefix: str) -> List[Tuple[str, str]]:
    """(link text, folder) for each table row that starts with a link like [name](skills/name/SKILL.md)."""
    pattern = re.compile(r"^\|\s*\[([^\]]+)\]\(%s([a-z0-9-]+)/SKILL\.md\)" % re.escape(prefix))
    rows = []
    for line in text.splitlines():
        m = pattern.match(line)
        if m:
            rows.append((m.group(1), m.group(2)))
    return rows


def section(text: str, title: str) -> str:
    """The body of the first level-2 section whose heading contains `title`."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("## ") and title in line:
            body = []
            for later in lines[i + 1:]:
                if later.startswith("## "):
                    break
                body.append(later)
            return "\n".join(body)
    return ""


def routing_rows(hub_text: str) -> List[Tuple[str, List[str]]]:
    """(what the user wants, skills to load in order) for each row of the hub's routing table."""
    rows: List[Tuple[str, List[str]]] = []
    for line in section(hub_text, "Route the request").splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or set(cells[0]) <= set("-: ") or cells[0].lower().startswith("the user wants"):
            continue
        rows.append((cells[0], re.findall(r"`([a-z0-9-]+)`", cells[1])))
    return rows


def routing_targets(hub_text: str) -> List[str]:
    """Skill names written in backticks in the second column of the hub's routing table."""
    return [name for _, names in routing_rows(hub_text) for name in names]


def route_for(hub_text: str, phrase: str) -> List[str]:
    """The skills, in order, of the first routing row whose first column contains `phrase`."""
    for wanted, skills in routing_rows(hub_text):
        if phrase.lower() in wanted.lower():
            return skills
    return []


def in_order(found: List[str], wanted: List[str]) -> bool:
    """True when every name in `wanted` is in `found`, in that order. Other names may sit between them."""
    if any(name not in found for name in wanted):
        return False
    places = [found.index(name) for name in wanted]
    return places == sorted(places)


def redirects_to(description: str, name: str) -> bool:
    """True when a description tells the reader to go to `name`: "use NAME" or "goes to NAME" in one sentence."""
    pattern = r"\b(?:use|goes to)\b[^.;]*?(?<![\w-])%s(?![\w-])" % re.escape(name)
    return re.search(pattern, description, flags=re.IGNORECASE) is not None


def file_types_named(description: str) -> List[str]:
    """File extensions written in a description, such as `.mcaddon` or `.litematic`. `level.dat` is not one."""
    return sorted(set(re.findall(r"(?<![\w/])(\.[a-z][a-z0-9]{1,11})\b", description)))


def skill_files_text(folder: Path) -> str:
    """Everything a skill carries except its description: the body of SKILL.md, references, scripts, assets."""
    text = (folder / "SKILL.md").read_text(encoding="utf-8")
    parts = [text.split("\n---", 1)[1] if text.startswith("---") and "\n---" in text else text]
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.name != "SKILL.md" and path.suffix in TEXT_SUFFIXES:
            parts.append(path.read_text(encoding="utf-8", errors="ignore"))
    return "\n".join(parts)


def counts_in_text(text: str) -> List[int]:
    """Numbers written right before the word 'skills', as words or digits: 'twelve skills', '12 skills'."""
    pattern = r"\b(%s|\d+)\s+skills\b" % "|".join(NUMBER_WORDS)
    found = []
    for m in re.finditer(pattern, text, flags=re.IGNORECASE):
        token = m.group(1).lower()
        found.append(NUMBER_WORDS[token] if token in NUMBER_WORDS else int(token))
    return found


def strict_json(text: str) -> object:
    """Parse JSON and refuse repeated keys, which json.loads would silently overwrite."""
    def no_repeats(pairs):
        seen: Dict[str, object] = {}
        for key, value in pairs:
            if key in seen:
                raise ValueError("repeated key %r" % key)
            seen[key] = value
        return seen
    return json.loads(text, object_pairs_hook=no_repeats)


def plugin_commands(text: str) -> Dict[str, List[str]]:
    """The arguments of the plugin commands that a document tells the reader to run."""
    return {
        "marketplace": re.findall(r"(?:claude plugin|/plugin) marketplace add ([^\s`]+)", text),
        "install": re.findall(r"(?:claude plugin|/plugin) install ([^\s`]+)", text),
    }


def first_quote(text: str) -> str:
    """The first block quote of a page: the one-paragraph pitch under the title."""
    out: List[str] = []
    for line in text.splitlines():
        if line.startswith(">"):
            out.append(line.lstrip("> ").rstrip())
        elif out:
            break
    return " ".join(out)


def headings(text: str) -> List[str]:
    return re.findall(r"^## (.+)$", text, flags=re.MULTILINE)


def project_table(text: str) -> str:
    m = re.search(r"^\[project\]\n(.*?)(?=^\[)", text, flags=re.MULTILINE | re.DOTALL)
    return m.group(1) if m else ""


def toml_text(table: str, key: str) -> str:
    m = re.search(r'^%s\s*=\s*"([^"\n]*)"' % re.escape(key), table, flags=re.MULTILINE)
    return m.group(1) if m else ""


def toml_list(table: str, key: str) -> List[str]:
    m = re.search(r"^%s\s*=\s*\[(.*?)\]" % re.escape(key), table, flags=re.MULTILINE | re.DOTALL)
    return re.findall(r'"([^"\n]*)"', m.group(1)) if m else []


def descriptions() -> Dict[str, str]:
    out = {}
    for name in skill_names():
        meta, _ = check_skills.parse_frontmatter((SKILLS_DIR / name / "SKILL.md").read_text(encoding="utf-8"))
        out[name] = meta.get("description", "")
    return out


def catalog_last_cells(text: str, prefix: str) -> Dict[str, str]:
    """Folder -> text of the last cell, for each catalog row (edition in the README, origin in skills/README)."""
    pattern = re.compile(r"^\|\s*\[([^\]]+)\]\(%s([a-z0-9-]+)/SKILL\.md\)" % re.escape(prefix))
    cells: Dict[str, str] = {}
    for line in text.splitlines():
        m = pattern.match(line)
        if m:
            cells[m.group(2)] = line.strip().strip("|").split("|")[-1].strip()
    return cells


def handoff_text(skill_text: str) -> str:
    return section(skill_text, "Hand-offs")


def skill_references(text: str) -> List[str]:
    """Skill names written alone in backticks: the hub, or any `blockrap-...` name."""
    return sorted(set(re.findall(r"`(blockrap(?:-[a-z0-9]+)*)`", text)))


def missing_handoff_labels(text: str) -> List[str]:
    return [label for label in HANDOFF_LABELS if "**%s:**" % label not in text]


def name_problems(names: Iterable[str]) -> List[str]:
    """Names that break the rule: `blockrap`, or `blockrap-` and lowercase words, at most 64 characters."""
    return [n for n in names if not NAME_RULE.match(n) or len(n) > 64]


def edition_problems(editions: Dict[str, str]) -> List[str]:
    """A skill is for Bedrock exactly when its name says `blockrap-bedrock-`."""
    problems = []
    for name, edition in editions.items():
        named = name.startswith("blockrap-bedrock-")
        if named and "Bedrock" not in edition:
            problems.append("%s says Bedrock in its name but the catalog says %r" % (name, edition))
        if not named and edition.strip() == "Bedrock":
            problems.append("%s is listed for Bedrock only but its name does not say so" % name)
    return problems


class HelperTests(unittest.TestCase):
    """Every helper must catch the mistake it exists for."""

    def test_whole_word_match_keeps_blockrap_apart_from_blockrap_build(self):
        self.assertTrue(mentions("use `blockrap-build` first", "blockrap-build"))
        self.assertFalse(mentions("use `blockrap-build` first", "blockrap"))
        self.assertTrue(mentions("start with blockrap, then build", "blockrap"))
        self.assertTrue(mentions("the blockrap:blockrap-build skill", "blockrap-build"))
        self.assertEqual(missing_names("only blockrap-design here", ["blockrap", "blockrap-design"]), ["blockrap"])

    def test_catalog_rows_are_read_from_table_rows_only(self):
        text = "\n".join([
            "| Skill | Use it |", "|---|---|",
            "| [alpha](skills/alpha/SKILL.md) | does a |",
            "| [beta](skills/gamma/SKILL.md) | label and folder differ |",
            "See [delta](skills/delta/SKILL.md) in prose.",
        ])
        self.assertEqual(catalog_rows(text, "skills/"), [("alpha", "alpha"), ("beta", "gamma")])
        self.assertEqual(catalog_rows("| [alpha](alpha/SKILL.md) | x |", ""), [("alpha", "alpha")])
        self.assertEqual(catalog_rows("| [alpha](alpha/SKILL.md) | x |", "skills/"), [])

    def test_routing_targets_come_from_the_routing_section_only(self):
        hub = "\n".join([
            "## 1. Facts", "| a | `ignored-here` | c |",
            "## 2. Route the request", "",
            "| The user wants | Load | You hand back |", "|---|---|---|",
            "| a tower | `blockrap-design`, then `blockrap-build` | a pack |",
            "| a world edit | `blockrap-bedrock-world` | a copy |",
            "## 3. Later", "| x | `also-ignored` | z |",
        ])
        self.assertEqual(routing_targets(hub), ["blockrap-design", "blockrap-build", "blockrap-bedrock-world"])
        self.assertEqual(routing_targets("no table here"), [])

    def test_routing_rows_pair_each_wish_with_its_skills_in_order(self):
        hub = "\n".join([
            "## 2. Route the request", "",
            "| The user wants | Load | You hand back |", "|---|---|---|",
            "| A tower (`.mcpack`) | `blockrap-design`, then `blockrap-build` | A pack |",
            "| Lag | `blockrap-a` | x |",
            "## 3. Later", "| Z | `blockrap-z` | y |",
        ])
        self.assertEqual(routing_rows(hub), [("A tower (`.mcpack`)", ["blockrap-design", "blockrap-build"]),
                                             ("Lag", ["blockrap-a"])])
        self.assertEqual(route_for(hub, "LAG"), ["blockrap-a"])
        self.assertEqual(route_for(hub, "nothing like this"), [])
        self.assertEqual(route_for("no table here", "lag"), [])

    def test_in_order_needs_every_name_and_the_right_order(self):
        self.assertTrue(in_order(["a", "x", "b"], ["a", "b"]))
        self.assertFalse(in_order(["b", "a"], ["a", "b"]))
        self.assertFalse(in_order(["a"], ["a", "b"]))
        self.assertTrue(in_order([], []))

    def test_a_redirect_needs_use_or_goes_to_before_the_name(self):
        self.assertTrue(redirects_to("Lag from command blocks goes to blockrap-a.", "blockrap-a"))
        self.assertTrue(redirects_to("Not for add-ons (use blockrap-a), thanks.", "blockrap-a"))
        self.assertTrue(redirects_to("To only list them, use blockrap-a.", "blockrap-a"))
        self.assertFalse(redirects_to("It edits it through blockrap-a.", "blockrap-a"))
        self.assertFalse(redirects_to("Use it often. Then blockrap-a.", "blockrap-a"))
        self.assertFalse(redirects_to("Use blockrap-a-b here.", "blockrap-a"))

    def test_file_types_are_read_from_descriptions(self):
        text = "Make a .mcaddon (or .mcpack), read level.dat and a.b, convert x.schem. Use .bp too."
        self.assertEqual(file_types_named(text), [".bp", ".mcaddon", ".mcpack"])
        self.assertEqual(file_types_named("no files here."), [])

    def test_skill_files_text_leaves_out_the_description_and_reads_the_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "demo"
            (folder / "references").mkdir(parents=True)
            (folder / "SKILL.md").write_text("---\nname: demo\ndescription: needs .zzz\n---\n# Demo\nbody .yyy\n",
                                             encoding="utf-8")
            (folder / "references" / "a.md").write_text("reference .xxx", encoding="utf-8")
            (folder / "references" / "b.bin").write_bytes(b"\xff\xfe .binary")
            text = skill_files_text(folder)
        self.assertNotIn(".zzz", text)
        self.assertIn(".yyy", text)
        self.assertIn(".xxx", text)
        self.assertNotIn(".binary", text)

    def test_counts_are_found_as_words_and_digits(self):
        self.assertEqual(counts_in_text("Twelve skills and all 12 skills, but five were written"), [12, 12])
        self.assertEqual(counts_in_text("one skill, and a skill"), [])
        self.assertEqual(counts_in_text("a suite of seven skills"), [7])

    def test_strict_json_refuses_a_repeated_key(self):
        self.assertEqual(strict_json('{"a": 1, "b": [2]}'), {"a": 1, "b": [2]})
        with self.assertRaises(ValueError):
            strict_json('{"a": 1, "a": 2}')
        with self.assertRaises(ValueError):
            strict_json('{"outer": {"a": 1, "a": 2}}')

    def test_plugin_commands_are_read_in_both_forms(self):
        text = "claude plugin marketplace add a/b\nclaude plugin install x@y\n`/plugin marketplace add c/d` `/plugin install p@q`"
        self.assertEqual(plugin_commands(text), {"marketplace": ["a/b", "c/d"], "install": ["x@y", "p@q"]})

    def test_pitch_and_headings(self):
        text = "# T\n\n> **Pitch.** One line\n> and a second.\n\ntext\n> later quote\n\n## A\n\n## B\n"
        self.assertEqual(first_quote(text), "**Pitch.** One line and a second.")
        self.assertEqual(headings(text), ["A", "B"])
        self.assertEqual(first_quote("no quote"), "")

    def test_catalog_cells_are_read_from_the_last_column(self):
        text = "| [a](skills/a/SKILL.md) | does a | Both |\n| [b](skills/b/SKILL.md) | does b | Java | Mine |\nprose [c](skills/c/SKILL.md)"
        self.assertEqual(catalog_last_cells(text, "skills/"), {"a": "Both", "b": "Mine"})
        self.assertEqual(catalog_last_cells(text, ""), {})

    def test_hand_off_helpers(self):
        text = "- **Before:** `blockrap-design`\n- **After:** `blockrap-build`, `blockrap`; run it with `--target bedrock`"
        self.assertEqual(skill_references(text), ["blockrap", "blockrap-build", "blockrap-design"])
        self.assertEqual(skill_references("`skills/blockrap-build` and `blockrap build`"), [])
        self.assertEqual(missing_handoff_labels(text), ["Alongside"])
        self.assertEqual(handoff_text("## A\nx\n## Hand-offs\ny\n## B\nz"), "y")
        self.assertEqual(handoff_text("## A\nx"), "")

    def test_name_rule_helper(self):
        self.assertEqual(name_problems(["blockrap", "blockrap-build", "blockrap-bedrock-world"]), [])
        bad = ["builder", "blockrapx", "blockrap-", "Blockrap-Build", "blockrap--x", "other-blockrap", "blockrap-" + "a" * 60]
        self.assertEqual(name_problems(bad), bad)

    def test_edition_helper(self):
        fine = {"blockrap-bedrock-world": "Bedrock", "blockrap-bedrock-import": "Java to Bedrock", "blockrap-build": "Both"}
        self.assertEqual(edition_problems(fine), [])
        self.assertEqual(len(edition_problems({"blockrap-bedrock-world": "Java"})), 1)
        self.assertEqual(len(edition_problems({"blockrap-world": "Bedrock"})), 1)

    def test_package_metadata_is_read_without_a_toml_library(self):
        text = '[build-system]\nx = 1\n\n[project]\nname = "n"\ndescription = "d e"\nkeywords = ["a", "b"]\n' \
               'classifiers = [\n  "C :: One",\n  "C :: Two",\n]\n\n[tool.x]\nname = "other"\n'
        table = project_table(text)
        self.assertEqual(toml_text(table, "name"), "n")
        self.assertEqual(toml_text(table, "description"), "d e")
        self.assertEqual(toml_list(table, "keywords"), ["a", "b"])
        self.assertEqual(toml_list(table, "classifiers"), ["C :: One", "C :: Two"])
        self.assertEqual(toml_text(table, "missing"), "")


class HubTests(unittest.TestCase):
    """The front-door skill is what makes the skill folders one product."""

    def setUp(self) -> None:
        self.names = skill_names()
        self.hub_text = read("skills/%s/SKILL.md" % HUB)

    def test_the_hub_exists_and_passes_the_skill_checks(self):
        self.assertIn(HUB, self.names)
        self.assertEqual(check_skills.check_skill(SKILLS_DIR / HUB, ROOT), [])
        meta, error = check_skills.parse_frontmatter(self.hub_text)
        self.assertIsNone(error)
        self.assertEqual(meta["name"], HUB)

    def test_the_hub_description_says_to_start_here(self):
        meta, _ = check_skills.parse_frontmatter(self.hub_text)
        self.assertTrue(meta["description"].startswith("Start here"), meta["description"][:40])

    def test_the_hub_routes_to_every_other_skill(self):
        targets = routing_targets(self.hub_text)
        self.assertGreaterEqual(len(targets), len(self.names) - 1)
        self.assertEqual(sorted(set(self.names) - {HUB} - set(targets)), [], "skills the hub never routes to")
        self.assertEqual(sorted(set(targets) - set(self.names)), [], "routes to skills that do not exist")
        self.assertNotIn(HUB, targets, "the hub must not route to itself")

    def test_the_hub_names_the_references_it_points_to(self):
        for rel in ("references/workflows.md", "references/running-the-toolkit.md", "references/extending.md"):
            with self.subTest(rel):
                self.assertTrue((SKILLS_DIR / HUB / rel).is_file())
                self.assertIn(rel, self.hub_text)

    def test_every_skill_has_a_provenance_statement(self):
        provenance = read("docs/PROVENANCE.md")
        self.assertEqual([n for n in self.names if "`%s`" % n not in provenance], [])


class DescriptionTests(unittest.TestCase):
    def test_every_description_says_when_to_use_the_skill(self):
        for name, text in descriptions().items():
            with self.subTest(name):
                self.assertGreaterEqual(len(text), 120, "too short to route a request")
                self.assertRegex(text, r"(?i)\b(use|trigger)\b")

    def test_no_two_skills_describe_themselves_in_the_same_words(self):
        seen: Dict[str, str] = {}
        for name, text in descriptions().items():
            key = re.sub(r"\W+", " ", text.lower()).strip()[:60]
            self.assertNotIn(key, seen, "%s and %s start alike" % (name, seen.get(key)))
            seen[key] = name


class CatalogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.names = skill_names()

    def assertListsEveryFolderOnce(self, page: str, prefix: str) -> None:
        rows = catalog_rows(read(page), prefix)
        folders = [folder for _, folder in rows]
        self.assertEqual(sorted(set(self.names) - set(folders)), [], "%s lacks skills" % page)
        self.assertEqual(sorted(set(folders) - set(self.names)), [], "%s lists skills that do not exist" % page)
        self.assertEqual(len(folders), len(set(folders)), "%s lists a skill twice" % page)
        for label, folder in rows:
            self.assertEqual(label, folder, "%s: link text differs from the folder" % page)

    def test_skills_catalog_lists_every_skill_once(self):
        self.assertListsEveryFolderOnce("skills/README.md", "")

    def test_english_readme_lists_every_skill_once(self):
        self.assertListsEveryFolderOnce("README.md", "skills/")

    def test_arabic_readme_lists_every_skill_once(self):
        self.assertListsEveryFolderOnce("README.ar.md", "skills/")

    def test_the_catalog_check_would_notice_a_forgotten_skill(self):
        text = "| [alpha](skills/alpha/SKILL.md) | a |\n| [beta](skills/beta/SKILL.md) | b |\n"
        folders = [folder for _, folder in catalog_rows(text, "skills/")]
        self.assertEqual(sorted({"alpha", "beta", "gamma"} - set(folders)), ["gamma"])


class CountTests(unittest.TestCase):
    def test_counts_written_in_words_match_the_folders(self):
        total = len(skill_names())
        for page in COUNT_PAGES:
            found = counts_in_text(read(page))
            with self.subTest(page):
                self.assertEqual([n for n in found if n != total], [], "stale count of skills")
                if page in MUST_STATE_THE_COUNT:
                    self.assertTrue(found, "the page should say how many skills there are")

    def test_the_arabic_readme_states_the_same_count(self):
        text = read("README.ar.md")
        total = len(skill_names())
        counted = [int(n) for n in re.findall(r"(\d+)\s+مهارة", text)]
        counted += [int(n) for n in re.findall(r"^## المهارات الـ(\d+)", text, flags=re.MULTILINE)]
        self.assertTrue(counted)
        self.assertEqual([n for n in counted if n != total], [])


class LinkTests(unittest.TestCase):
    """The skills are one suite: named by one rule, licensed alike, and linked to each other."""

    def setUp(self) -> None:
        self.names = skill_names()
        self.texts = {n: read("skills/%s/SKILL.md" % n) for n in self.names}

    def test_every_name_follows_the_naming_rule(self):
        self.assertEqual(name_problems(self.names), [])

    def test_the_hub_explains_the_naming_rule(self):
        self.assertIn("How the names work", self.texts[HUB])
        self.assertIn("`blockrap-bedrock-*`", self.texts[HUB])

    def test_bedrock_in_the_name_matches_bedrock_in_the_catalog(self):
        editions = catalog_last_cells(read("README.md"), "skills/")
        self.assertEqual(sorted(editions), self.names)
        self.assertEqual(edition_problems(editions), [])

    def test_every_skill_carries_the_licence(self):
        for name, text in self.texts.items():
            with self.subTest(name):
                meta, _ = check_skills.parse_frontmatter(text)
                self.assertEqual(meta.get("license"), "MIT")

    def test_every_skill_has_hand_offs_with_the_three_labels(self):
        for name, text in self.texts.items():
            with self.subTest(name):
                part = handoff_text(text)
                self.assertTrue(part, "no Hand-offs section")
                self.assertEqual(missing_handoff_labels(part), [])

    def test_hand_offs_name_only_real_skills(self):
        for name, text in self.texts.items():
            named = skill_references(handoff_text(text))
            with self.subTest(name):
                self.assertTrue(named, "names no skill")
                self.assertEqual(sorted(set(named) - set(self.names)), [], "names a skill that does not exist")
                self.assertNotIn(name, named, "a skill cannot hand over to itself")

    def test_every_skill_points_back_to_the_hub(self):
        for name, text in self.texts.items():
            if name != HUB:
                with self.subTest(name):
                    self.assertIn(HUB, skill_references(handoff_text(text)))

    def test_no_skill_is_left_out_of_the_hand_offs(self):
        linked = set()
        for name, text in self.texts.items():
            linked |= set(skill_references(handoff_text(text))) - {name}
        self.assertEqual(sorted(set(self.names) - {HUB} - linked), [], "skills that no other skill hands over to")


class RoutingTests(unittest.TestCase):
    """A request that fits two skills must still reach the right one, and no page may promise what is missing."""

    def setUp(self) -> None:
        self.hub = read("skills/%s/SKILL.md" % HUB)
        self.described = descriptions()

    def test_setting_up_rcon_goes_to_the_live_skill(self):
        self.assertEqual(route_for(self.hub, "RCON"), ["blockrap-live"])
        self.assertIn("RCON", self.described["blockrap-live"])

    def test_lag_from_command_blocks_goes_to_the_converter_and_then_the_world_skill(self):
        self.assertTrue(in_order(route_for(self.hub, "laggy world"),
                                 ["blockrap-bedrock-commandblocks", "blockrap-bedrock-world"]))

    def test_a_city_starts_from_the_imports_and_ends_in_the_world_file(self):
        self.assertEqual(route_for(self.hub, "organised city"),
                         ["blockrap-bedrock-import", "blockrap-bedrock-city", "blockrap-bedrock-world"])

    def test_structure_files_are_read_by_the_import_skill_and_written_by_the_build_skill(self):
        self.assertEqual(route_for(self.hub, "`.schem`, `.nbt`) brought into Bedrock"), ["blockrap-bedrock-import"])
        self.assertEqual(route_for(self.hub, "structure file"), ["blockrap-design", "blockrap-build"])
        for ext in (".schem", ".nbt"):
            with self.subTest(ext):
                self.assertIn(ext, self.described["blockrap-bedrock-import"])
                self.assertIn(ext, self.described["blockrap-build"])
        self.assertNotIn("structure files", section(self.hub, "What is not covered"))

    def test_removing_command_blocks_without_converting_them_goes_to_the_world_skill(self):
        self.assertEqual(route_for(self.hub, "removing command blocks"), ["blockrap-bedrock-world"])

    def test_neighbouring_skills_tell_the_reader_when_the_other_one_is_better(self):
        for name, neighbour in TIE_BREAKS:
            with self.subTest("%s -> %s" % (name, neighbour)):
                self.assertTrue(redirects_to(self.described[name], neighbour),
                                "%s never says to use %s when it is the better choice" % (name, neighbour))

    def test_descriptions_name_only_skills_that_exist(self):
        names = set(skill_names())
        for name, text in self.described.items():
            with self.subTest(name):
                named = set(re.findall(r"blockrap(?:-[a-z0-9]+)*", text))
                self.assertEqual(sorted(named - names), [], "names a skill that does not exist")

    def test_the_build_skill_says_what_it_does_not_write(self):
        for word in ("advancements", "loot tables", "recipes", "predicates"):
            with self.subTest(word):
                self.assertIn(word, self.described["blockrap-build"])

    def test_the_hub_is_honest_about_what_no_skill_covers(self):
        gaps = section(self.hub, "What is not covered")
        for phrase in ("advancements", "loot tables", "resource packs", "Java Edition", "game connection"):
            with self.subTest(phrase):
                self.assertIn(phrase, gaps)
        for name in ("blockrap-bedrock-addon", "blockrap-design", "blockrap-build"):
            with self.subTest(name):
                self.assertTrue(mentions(gaps, name), "the gap list does not say what to use instead")

    def test_nothing_listed_as_not_covered_is_promised_by_the_routing_table(self):
        for wanted, _ in routing_rows(self.hub):
            for word in UNCOVERED_WORDS:
                with self.subTest("%s / %s" % (wanted[:30], word)):
                    self.assertNotIn(word, wanted.lower())

    def test_a_description_only_names_file_types_that_the_skill_really_mentions(self):
        for name, text in self.described.items():
            body = skill_files_text(SKILLS_DIR / name)
            for ext in file_types_named(text):
                with self.subTest("%s %s" % (name, ext)):
                    self.assertIn(ext, body, "%s names %s but nothing else in the skill mentions it" % (name, ext))


class ManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plugin = strict_json((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))
        self.market = strict_json((PLUGIN_DIR / "marketplace.json").read_text(encoding="utf-8"))
        self.package = project_table(read("pyproject.toml"))

    def test_the_plugin_folder_holds_only_the_two_manifests(self):
        self.assertEqual(sorted(p.name for p in PLUGIN_DIR.iterdir()), ["marketplace.json", "plugin.json"])
        self.assertTrue((SKILLS_DIR).is_dir(), "Claude Code looks for skills/ at the plugin root")

    def test_plugin_manifest_fields(self):
        p = self.plugin
        self.assertIsInstance(p, dict)
        self.assertEqual(sorted(set(p) - PLUGIN_KEYS), [], "unknown keys: add them to this test on purpose")
        self.assertRegex(p["name"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
        self.assertGreaterEqual(len(p["description"]), 40)
        self.assertLessEqual(len(p["description"]), 400)
        self.assertEqual(p["license"], "MIT")
        self.assertEqual(p["homepage"], REPO_URL)
        self.assertEqual(p["repository"], REPO_URL)
        self.assertEqual(sorted(p["author"]), ["name", "url"])
        self.assertEqual(p["author"]["url"], "https://github.com/" + REPO.split("/")[0])
        self.assertTrue(p["keywords"] and all(k == k.lower() for k in p["keywords"]))
        self.assertIn("minecraft", p["keywords"])
        self.assertIn("agent-skills", p["keywords"])

    def test_marketplace_manifest_fields(self):
        m = self.market
        self.assertIsInstance(m, dict)
        self.assertEqual(sorted(set(m) - MARKETPLACE_KEYS), [], "unknown keys: add them to this test on purpose")
        self.assertRegex(m["name"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
        self.assertTrue(m["owner"]["name"])
        self.assertTrue(m["plugins"], "a marketplace without plugins installs nothing")
        for entry in m["plugins"]:
            with self.subTest(entry.get("name")):
                self.assertEqual(sorted(set(entry) - MARKETPLACE_PLUGIN_KEYS), [])
                self.assertRegex(entry["name"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
                source = entry["source"]
                self.assertIsInstance(source, str)
                self.assertTrue(source.startswith("./"), "a relative source starts with ./")
                self.assertNotIn("..", Path(source).parts)
                self.assertTrue((ROOT / source).is_dir())
                self.assertTrue(entry["description"])

    def test_the_two_manifests_agree(self):
        names = [e["name"] for e in self.market["plugins"]]
        self.assertIn(self.plugin["name"], names)
        for e in self.market["plugins"]:
            if e["source"] in ("./", "."):
                self.assertEqual(e["name"], self.plugin["name"], "the plugin that lives at the root has one name")
        for name in names + [self.plugin["name"], self.market["name"]]:
            self.assertFalse(name.startswith(RESERVED_PREFIXES), "%s looks like an official name" % name)

    def test_a_version_is_only_allowed_when_it_matches_the_package(self):
        version = toml_text(self.package, "version")
        self.assertRegex(version, r"^\d+\.\d+\.\d+")
        versions = [self.plugin.get("version")] + [e.get("version") for e in self.market["plugins"]]
        for found in versions:
            self.assertIn(found, (None, version), "plugin version differs from pyproject.toml")

    def test_the_manifests_hold_no_personal_data(self):
        for name in ("plugin.json", "marketplace.json"):
            text = (PLUGIN_DIR / name).read_text(encoding="utf-8")
            with self.subTest(name):
                self.assertNotRegex(text, r"[\w.+-]+@[\w-]+\.[\w.-]+", "an email address")
                self.assertNotRegex(text, r"/home/|/Users/|[A-Za-z]:\\\\", "a personal path")
                self.assertNotIn("tel:", text)

    def test_the_documents_use_the_names_in_the_manifests(self):
        expected_install = "%s@%s" % (self.plugin["name"], self.market["name"])
        for page in ("README.md", "README.ar.md", "skills/README.md"):
            commands = plugin_commands(read(page))
            with self.subTest(page):
                self.assertTrue(commands["marketplace"] and commands["install"], "no install commands")
                self.assertEqual({c for c in commands["marketplace"]}, {REPO})
                self.assertEqual({c for c in commands["install"]}, {expected_install})

    def test_json_files_in_the_plugin_folder_are_utf8_without_a_byte_order_mark(self):
        for name in ("plugin.json", "marketplace.json"):
            raw = (PLUGIN_DIR / name).read_bytes()
            with self.subTest(name):
                self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
                raw.decode("utf-8")

    def test_the_manifest_checks_would_notice_a_mismatch(self):
        wrong = {"name": "other", "plugins": [{"name": "x", "source": "../outside"}]}
        self.assertIn("..", Path(wrong["plugins"][0]["source"]).parts)
        self.assertNotEqual(wrong["plugins"][0]["name"], self.plugin["name"])


class FrontPageTests(unittest.TestCase):
    """The first thing a developer reads must be about the skills."""

    def test_the_english_pitch_is_about_skills_for_claude(self):
        pitch = first_quote(read("README.md")).lower()
        for word in ("skills", "claude", "minecraft"):
            self.assertIn(word, pitch)
        for word in ("audit", "security", "scanner"):
            self.assertNotIn(word, pitch, "the pitch must not lead with the safety tool")

    def test_the_arabic_pitch_is_about_skills_for_claude(self):
        pitch = first_quote(read("README.ar.md"))
        for word in ("مهارات", "Claude", "ماينكرافت"):
            self.assertIn(word, pitch)
        for word in ("الأمن", "أمني", "تدقيق"):
            self.assertNotIn(word, pitch)

    def test_installing_the_skills_comes_before_the_toolkit(self):
        for page, install, toolkit in (("README.md", "Install the skills", "toolkit"),
                                       ("README.ar.md", "ثبّت المهارات", "الأداة")):
            found = headings(read(page))
            with self.subTest(page):
                self.assertTrue(found[0].startswith(install), found[0])
                later = [i for i, h in enumerate(found) if toolkit in h]
                self.assertTrue(later and later[0] > 0)

    def test_package_metadata_describes_skills_for_claude(self):
        table = project_table(read("pyproject.toml"))
        description = toml_text(table, "description").lower()
        for word in ("skills", "claude", "minecraft"):
            self.assertIn(word, description)
        keywords = toml_list(table, "keywords")
        for word in ("minecraft", "claude", "agent-skills"):
            self.assertIn(word, keywords)
        self.assertEqual([c for c in toml_list(table, "classifiers") if "Security" in c], [])


@unittest.skipUnless(os.environ.get("BLOCKRAP_TEST_CLAUDE") == "1" and shutil.which("claude"),
                     "set BLOCKRAP_TEST_CLAUDE=1 with the Claude Code command line installed to run this")
class ClaudeValidateTests(unittest.TestCase):
    def test_claude_plugin_validate_accepts_the_repository(self):
        done = subprocess.run(["claude", "plugin", "validate", str(ROOT)], capture_output=True, text=True,
                              timeout=180)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("Validating plugin", done.stdout)


if __name__ == "__main__":
    unittest.main()
