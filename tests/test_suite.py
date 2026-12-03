"""The skills must hold together as one suite.

This repository is a skill repository for Claude. A new skill is easy to add and just as easy to
forget in one of the places that list the skills, so these tests check that the pieces agree:

  * the front-door skill `blockrap` is valid and routes to every other skill,
  * every skill folder is in the skills catalog and in both READMEs, and every listed skill exists,
  * the number of skills written in words or digits equals the number of folders,
  * every skill says when to use it, and no two skills describe themselves in the same words,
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


def routing_targets(hub_text: str) -> List[str]:
    """Skill names written in backticks in the second column of the hub's routing table."""
    targets: List[str] = []
    for line in section(hub_text, "Route the request").splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or set(cells[0]) <= set("-: ") or cells[0].lower().startswith("the user wants"):
            continue
        targets.extend(re.findall(r"`([a-z0-9-]+)`", cells[1]))
    return targets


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
