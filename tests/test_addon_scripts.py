"""Tests for the two scripts of the Bedrock add-on skill.

`check_pack_merge.py` looks at the packs inside a world folder and reports what is wrong. `inventory_packs.py` lists
the packs in a folder. Both run on worlds and pack folders that these tests build themselves, small enough to read
here. Nothing needs the game. The checker asks Node to look at every script: most tests answer in place of Node (so
that they run the same everywhere), and one test uses the real Node when it is installed.

These tests also hold the output of both scripts to its exact words, because a person reads those lines and a
change in them should be a decision.
"""
from __future__ import annotations

import contextlib
import gc
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from typing import Dict, Iterator, List, Optional
from unittest import mock

from scripts import _common as common
from tests.quickfail import QuickFailureCase
from tests.scripthelp import capture, no_bytecode, run

ROOT = Path(__file__).resolve().parent.parent
ADDON_SCRIPTS = ROOT / "skills" / "blockrap-bedrock-addon" / "scripts"
CACHE_EXISTED = (ADDON_SCRIPTS / "__pycache__").exists()   # looked at once, before any test runs


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, str(ADDON_SCRIPTS / (name + ".py")))
    module = importlib.util.module_from_spec(spec)
    with no_bytecode():
        spec.loader.exec_module(module)
    return module


check_pack_merge = load_script("check_pack_merge")
inventory_packs = load_script("inventory_packs")

BP = "aaaaaaaa-0000-4000-8000-000000000001"
RP = "bbbbbbbb-0000-4000-8000-000000000002"
OTHER = "cccccccc-0000-4000-8000-000000000003"
GHOST = "dddddddd-0000-4000-8000-000000000004"
SCRIPT_MODULE = {"type": "script", "language": "javascript", "uuid": "eeeeeeee-0000-4000-8000-000000000005",
                 "version": "1.0.0", "entry": "scripts/main.js"}
RESOURCE_MODULE = {"type": "resources", "uuid": "ffffffff-0000-4000-8000-000000000006", "version": [1, 0, 0]}
GOOD_MAIN = ('import { world } from "@minecraft/server";\nimport { helper } from "./lib/helper.js";\n'
             'world.afterEvents.worldLoad.subscribe(() => helper());\n')


@contextlib.contextmanager
def no_unclosed_files(case: unittest.TestCase) -> Iterator[None]:
    """Fail the test when something that runs inside the block leaves a file open."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        yield
        gc.collect()
    case.assertEqual([str(item.message) for item in caught if issubclass(item.category, ResourceWarning)], [])


class World:
    """A world folder (or a folder of packs) that a test builds piece by piece."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def pack(self, kind: str, folder: str, uuid: str, version=(1, 0, 0), *, modules=None, dependencies=None,
             scripts: Optional[Dict[str, str]] = None, files: Optional[Dict[str, str]] = None,
             header: Optional[dict] = None) -> Path:
        base = self.root / kind / folder
        base.mkdir(parents=True, exist_ok=True)
        head = {"name": folder, "uuid": uuid, "version": list(version) if isinstance(version, tuple) else version}
        head.update(header or {})
        manifest = {"format_version": 2, "header": head, "modules": modules if modules is not None else []}
        if dependencies is not None:
            manifest["dependencies"] = dependencies
        (base / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        for name, text in (scripts or {}).items():
            self.write(base / "scripts" / name, text)
        for rel, text in (files or {}).items():
            self.write(base / rel, text)
        return base

    @staticmethod
    def write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def activate(self, kind: str, entries) -> None:
        name = "world_%s.json" % kind
        (self.root / name).write_text(json.dumps(entries), encoding="utf-8")


class AddonCase(QuickFailureCase):
    def setUp(self) -> None:
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp(prefix="blockrap-addon-"))
        self.addCleanup(common.remove_tree, self.tmp)

    def clean_world(self) -> World:
        """A behavior pack with a script, a resource pack it depends on, and both activated at the right version."""
        world = World(self.tmp / "world")
        world.pack("behavior_packs", "bp", BP, modules=[SCRIPT_MODULE],
                   dependencies=[{"module_name": "@minecraft/server", "version": "1.11.0"}, {"uuid": RP, "version": [1, 0, 0]}],
                   scripts={"main.js": GOOD_MAIN, "lib/helper.js": "export function helper() {}\n"})
        world.pack("resource_packs", "rp", RP, modules=[RESOURCE_MODULE])
        world.activate("behavior_packs", [{"pack_id": BP, "version": [1, 0, 0]}])
        world.activate("resource_packs", [{"pack_id": RP, "version": [1, 0, 0]}])
        return world

    def check(self, world, node: Optional[str] = None):
        """Run the checker. node=None pretends that Node is not installed. Returns (problems, lines)."""
        path = str(world.root if isinstance(world, World) else world)
        with mock.patch.object(check_pack_merge.shutil, "which", return_value=node), no_unclosed_files(self):
            code, out, err = capture(check_pack_merge.main, path)
        self.assertEqual(err, "")
        return code, out.splitlines()

    def inventory(self, root, collisions: bool = False):
        with no_unclosed_files(self):
            code, out, err = capture(inventory_packs.main, str(root), collisions)
        self.assertEqual(err, "")
        return code, out.splitlines()

    @staticmethod
    def node_word() -> str:
        """What the summary says about Node on this computer (the program that runs the script finds it the same way)."""
        return "yes" if shutil.which("node") else "node not installed"

    def run_script(self, name: str, *args: str) -> "subprocess.CompletedProcess[str]":
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        return run([sys.executable, "-I", "-B", str(ADDON_SCRIPTS / name)] + list(args), self.tmp, env)


def summary(packs: int, scripts: int, problems: int, node: str = "node not installed", notes: int = 0) -> str:
    """The last line of the checker's report."""
    return "packs: %d | js files: %d | node check: %s | problems: %d%s" % (
        packs, scripts, node, problems, " | notes: %d" % notes if notes else "")


class FakeNode:
    """Stands in for subprocess.run while the checker asks Node about a script. It records what it was asked."""

    def __init__(self, returncode: int = 0, stderr: str = "", error: Optional[BaseException] = None) -> None:
        self.returncode, self.stderr, self.error = returncode, stderr, error
        self.calls: List[dict] = []

    def __call__(self, command, **kwargs):
        copy = Path(command[-1])
        self.calls.append({"command": list(command), "name": copy.name, "text": copy.read_text(encoding="utf-8"),
                           "kwargs": kwargs})
        if self.error is not None:
            raise self.error
        return subprocess.CompletedProcess(command, self.returncode, "", self.stderr)


class OneCleanWorldTests(AddonCase):
    def test_a_clean_world_has_no_problems(self):
        problems, lines = self.check(self.clean_world())
        self.assertEqual(lines, [summary(packs=2, scripts=2, problems=0)])
        self.assertEqual(problems, 0)

    def test_the_summary_says_that_node_is_used_when_it_is_installed(self):
        fake = FakeNode()
        with mock.patch.object(check_pack_merge.subprocess, "run", fake):
            problems, lines = self.check(self.clean_world(), node="/fake/node")
        self.assertEqual(lines, [summary(packs=2, scripts=2, problems=0, node="yes")])
        self.assertEqual(problems, 0)

    def test_a_world_with_only_resource_packs_is_fine(self):
        world = World(self.tmp / "world")
        world.pack("resource_packs", "rp", RP, modules=[RESOURCE_MODULE])
        problems, lines = self.check(world)
        self.assertEqual((problems, lines), (0, [summary(packs=1, scripts=0, problems=0)]))

    def test_a_folder_without_packs_is_not_taken_for_a_clean_world(self):
        problems, lines = self.check(World(self.tmp / "empty").root)
        self.assertEqual(lines, ["NOT A WORLD FOLDER: no behavior_packs or resource_packs folder in %s" % (self.tmp / "empty"),
                                 summary(packs=0, scripts=0, problems=1)])
        self.assertEqual(problems, 1)

    def test_a_world_without_a_pack_list_is_fine(self):
        world = self.clean_world()
        (world.root / "world_behavior_packs.json").unlink()
        (world.root / "world_resource_packs.json").unlink()
        self.assertEqual(self.check(world)[0], 0)


class ManifestTests(AddonCase):
    def broken(self, text: str, raw: Optional[bytes] = None):
        """Check a world whose only pack has this manifest. Each call builds a world of its own."""
        self.worlds = getattr(self, "worlds", 0) + 1
        world = World(self.tmp / ("world%d" % self.worlds))
        base = world.root / "behavior_packs" / "bp"
        base.mkdir(parents=True)
        if raw is None:
            (base / "manifest.json").write_text(text, encoding="utf-8")
        else:
            (base / "manifest.json").write_bytes(raw)
        return self.check(world)

    def assertBad(self, result, kind="behavior_packs", folder="bp"):
        problems, lines = result
        self.assertEqual(problems, 1)
        self.assertEqual(len(lines), 2, lines)
        self.assertTrue(lines[0].startswith("BAD manifest %s %s " % (kind, folder)), lines[0])
        self.assertEqual(lines[1], summary(packs=0, scripts=0, problems=1))
        return lines[0]

    def test_a_trailing_comma_is_reported_and_the_check_goes_on(self):
        line = self.assertBad(self.broken('{"header": {"uuid": "x",}}'))
        self.assertIn("line 1", line)

    def test_a_file_that_is_not_text_is_reported(self):
        self.assertBad(self.broken("", raw=b"\xff\xfe\x00{"))

    def test_a_manifest_nested_too_deeply_is_reported(self):
        line = self.assertBad(self.broken("[" * 100000))
        self.assertEqual(line, "BAD manifest behavior_packs bp nested too deeply")

    def test_a_manifest_without_the_fields_that_are_needed_is_reported(self):
        for text in ("{}", "[]", '"text"', "7", "null", '{"header": []}', '{"header": {}}',
                     '{"header": {"uuid": "x"}}', '{"header": {"version": [1, 0, 0]}}'):
            with self.subTest(text=text):
                line = self.assertBad(self.broken(text))
                self.assertEqual(line, "BAD manifest behavior_packs bp header, uuid or version is missing")

    def test_a_uuid_or_version_in_a_form_that_cannot_be_used_is_reported(self):
        for uuid, version in ((7, [1, 0, 0]), (None, [1, 0, 0]), ("x", "1.0"), ("x", []), ("x", [True]), ("x", ["1", 0]),
                              ("x", None), ("x", 5), ("x", {"a": 1})):
            with self.subTest(uuid=uuid, version=version):
                line = self.assertBad(self.broken(json.dumps({"header": {"uuid": uuid, "version": version}})))
                self.assertEqual(line, "BAD manifest behavior_packs bp uuid or version has a form that cannot be used")

    def test_a_folder_without_a_manifest_is_reported_without_the_path_of_this_computer(self):
        world = World(self.tmp / "world")
        (world.root / "resource_packs" / "empty").mkdir(parents=True)
        problems, lines = self.check(world)
        self.assertEqual(problems, 1)
        self.assertTrue(lines[0].startswith("BAD manifest resource_packs empty "), lines[0])
        self.assertNotIn(str(self.tmp), lines[0])

    def test_a_stray_file_in_a_pack_folder_is_not_a_pack(self):
        world = self.clean_world()
        (world.root / "behavior_packs" / ".DS_Store").write_text("x", encoding="utf-8")
        self.assertEqual(self.check(world)[1], [summary(packs=2, scripts=2, problems=0)])

    def test_a_byte_order_mark_is_accepted(self):
        world = World(self.tmp / "world")
        base = world.root / "behavior_packs" / "bp"
        base.mkdir(parents=True)
        (base / "manifest.json").write_bytes(b"\xef\xbb\xbf" + json.dumps({"header": {"uuid": BP, "version": [1, 0, 0]}}).encode())
        self.assertEqual(self.check(world), (0, [summary(packs=1, scripts=0, problems=0)]))

    def test_a_version_may_be_a_string(self):
        world = World(self.tmp / "world")
        world.pack("behavior_packs", "bp", BP, version="1.2.3")
        world.activate("behavior_packs", [{"pack_id": BP, "version": [1, 2, 3]}])
        self.assertEqual(self.check(world), (0, [summary(packs=1, scripts=0, problems=0)]))

    def test_two_packs_with_one_uuid_are_reported_and_both_count(self):
        world = self.clean_world()
        world.pack("resource_packs", "rp-copy", RP, modules=[RESOURCE_MODULE])
        problems, lines = self.check(world)
        self.assertEqual(lines, ["DUPLICATE uuid %s rp-copy" % RP, summary(packs=3, scripts=2, problems=1)])
        self.assertEqual(problems, 1)

    def test_the_same_uuid_in_a_behavior_and_a_resource_pack_is_one_duplicate(self):
        world = World(self.tmp / "world")
        world.pack("behavior_packs", "bp", BP)
        world.pack("resource_packs", "rp", BP)
        self.assertEqual(self.check(world)[1], ["DUPLICATE uuid %s rp" % BP, summary(packs=2, scripts=0, problems=1)])


class PackListTests(AddonCase):
    def test_a_pack_at_another_version_than_the_list_asks_for_is_reported(self):
        world = self.clean_world()
        world.activate("behavior_packs", [{"pack_id": BP, "version": [1, 0, 1]}])
        problems, lines = self.check(world)
        self.assertEqual(lines, ["MISMATCH world_behavior_packs.json aaaaaaaa [1, 0, 1] -> bp (behavior_packs 1.0.0)",
                                 summary(packs=2, scripts=2, problems=1)])
        self.assertEqual(problems, 1)

    def test_a_pack_that_is_not_in_the_world_is_reported(self):
        world = self.clean_world()
        world.activate("resource_packs", [{"pack_id": RP, "version": [1, 0, 0]}, {"pack_id": GHOST, "version": [2, 0, 0]}])
        self.assertEqual(self.check(world)[1], ["MISMATCH world_resource_packs.json dddddddd [2, 0, 0] -> no pack with this id",
                                                summary(packs=2, scripts=2, problems=1)])

    def test_a_pack_listed_as_the_wrong_kind_is_reported(self):
        world = self.clean_world()
        world.activate("behavior_packs", [{"pack_id": BP, "version": [1, 0, 0]}, {"pack_id": RP, "version": [1, 0, 0]}])
        self.assertEqual(self.check(world)[1], ["MISMATCH world_behavior_packs.json bbbbbbbb [1, 0, 0] -> rp (resource_packs 1.0.0)",
                                                summary(packs=2, scripts=2, problems=1)])

    def test_a_pack_that_is_activated_twice_is_reported_once(self):
        world = self.clean_world()
        world.activate("behavior_packs", [{"pack_id": BP, "version": [1, 0, 0]}, {"pack_id": BP, "version": [1, 0, 0]}])
        self.assertEqual(self.check(world)[1], ["DUPLICATE activation world_behavior_packs.json %s" % BP,
                                                summary(packs=2, scripts=2, problems=1)])

    def test_a_pack_activated_twice_at_two_versions_is_reported_twice(self):
        world = self.clean_world()
        world.activate("resource_packs", [{"pack_id": RP, "version": [1, 0, 0]}, {"pack_id": RP, "version": [0, 9, 0]}])
        self.assertEqual(self.check(world)[1], [
            "DUPLICATE activation world_resource_packs.json %s" % RP,
            "MISMATCH world_resource_packs.json bbbbbbbb [0, 9, 0] -> rp (resource_packs 1.0.0)",
            summary(packs=2, scripts=2, problems=2)])

    def test_a_version_written_as_a_string_means_the_same_as_a_list(self):
        world = self.clean_world()
        world.activate("behavior_packs", [{"pack_id": BP, "version": "1.0.0"}])
        self.assertEqual(self.check(world)[0], 0)
        world.activate("behavior_packs", [{"pack_id": BP, "version": "1.0.1"}])
        self.assertEqual(self.check(world)[1][0], "MISMATCH world_behavior_packs.json aaaaaaaa 1.0.1 -> bp (behavior_packs 1.0.0)")

    def test_an_entry_without_a_version_is_a_mismatch(self):
        world = self.clean_world()
        world.activate("behavior_packs", [{"pack_id": BP}])
        self.assertEqual(self.check(world)[1][0], "MISMATCH world_behavior_packs.json aaaaaaaa None -> bp (behavior_packs 1.0.0)")

    def test_a_list_that_is_not_json_is_reported_and_the_check_goes_on(self):
        world = self.clean_world()
        (world.root / "world_behavior_packs.json").write_text('[{"pack_id": ', encoding="utf-8")
        problems, lines = self.check(world)
        self.assertEqual(problems, 1)
        self.assertTrue(lines[0].startswith("BAD pack list world_behavior_packs.json "), lines[0])
        self.assertEqual(lines[1], summary(packs=2, scripts=2, problems=1))

    def test_a_list_that_is_not_a_list_is_reported(self):
        world = self.clean_world()
        (world.root / "world_resource_packs.json").write_text('{"pack_id": "%s"}' % RP, encoding="utf-8")
        self.assertEqual(self.check(world)[1], ["BAD pack list world_resource_packs.json a list was expected",
                                                summary(packs=2, scripts=2, problems=1)])

    def test_entries_that_cannot_be_read_are_reported_one_by_one(self):
        world = self.clean_world()
        world.activate("behavior_packs", ["text", 5, None, {"version": [1, 0, 0]}, {"pack_id": 7}, {"pack_id": BP, "version": [1, 0, 0]}])
        problems, lines = self.check(world)
        self.assertEqual(lines, [
            "BAD pack list entry world_behavior_packs.json text",
            "BAD pack list entry world_behavior_packs.json 5",
            "BAD pack list entry world_behavior_packs.json None",
            "BAD pack list entry world_behavior_packs.json {'version': [1, 0, 0]}",
            "BAD pack list entry world_behavior_packs.json {'pack_id': 7}",
            summary(packs=2, scripts=2, problems=5)])
        self.assertEqual(problems, 5)

    def test_a_list_with_a_byte_order_mark_is_accepted(self):
        world = self.clean_world()
        (world.root / "world_behavior_packs.json").write_bytes(b"\xef\xbb\xbf" + json.dumps([{"pack_id": BP, "version": [1, 0, 0]}]).encode())
        self.assertEqual(self.check(world)[0], 0)


class DependencyTests(AddonCase):
    def test_a_dependency_on_a_pack_that_is_not_there_is_reported(self):
        world = self.clean_world()
        world.pack("resource_packs", "rp", RP, modules=[RESOURCE_MODULE], dependencies=[{"uuid": GHOST, "version": [1, 0, 0]}])
        problems, lines = self.check(world)
        self.assertEqual(lines, ["DANGLING dependency in rp {'uuid': '%s', 'version': [1, 0, 0]}" % GHOST,
                                 summary(packs=2, scripts=2, problems=1)])
        self.assertEqual(problems, 1)

    def test_a_dependency_on_a_pack_of_the_other_kind_is_fine(self):
        self.assertEqual(self.check(self.clean_world())[0], 0)   # bp depends on the resource pack rp

    def test_every_dangling_dependency_is_reported(self):
        world = self.clean_world()
        world.pack("behavior_packs", "second", OTHER, dependencies=[{"uuid": GHOST}, {"uuid": BP}, {"uuid": "e" * 8}])
        self.assertEqual(self.check(world)[1], [
            "DANGLING dependency in second {'uuid': '%s'}" % GHOST,
            "DANGLING dependency in second {'uuid': 'eeeeeeee'}",
            summary(packs=3, scripts=2, problems=2)])

    def test_dependencies_that_are_not_a_pack_are_ignored(self):
        world = World(self.tmp / "world")
        world.pack("behavior_packs", "a", BP, dependencies=[{"module_name": "@minecraft/server", "version": "1.11.0"}, "text", 5, None, ["uuid"]])
        world.pack("behavior_packs", "b", OTHER, dependencies="not a list")
        self.assertEqual(self.check(world), (0, [summary(packs=2, scripts=0, problems=0)]))


class ScriptTests(AddonCase):
    def world_with(self, scripts: Dict[str, str]) -> World:
        world = World(self.tmp / "world")
        world.pack("behavior_packs", "bp", BP, modules=[SCRIPT_MODULE], scripts=scripts)
        return world

    def test_the_patterns_that_were_removed_in_script_api_2_are_reported(self):
        world = self.world_with({"main.js": "dimension.runCommandAsync('say hi');\nworld.afterEvents.worldInitialize.subscribe(f);\n"})
        problems, lines = self.check(world)
        self.assertEqual(lines, [
            "Script API 2.0 removal pattern runCommandAsync in behavior_packs/bp/scripts/main.js",
            "Script API 2.0 removal pattern worldInitialize in behavior_packs/bp/scripts/main.js",
            summary(packs=1, scripts=1, problems=2)])
        self.assertEqual(problems, 2)

    def test_a_pattern_is_reported_once_for_each_file_however_often_it_is_used(self):
        world = self.world_with({"main.js": "a.runCommandAsync(1);\nb.runCommandAsync(2);\n", "other.js": "c.runCommandAsync(3);\n"})
        self.assertEqual(self.check(world)[1], [
            "Script API 2.0 removal pattern runCommandAsync in behavior_packs/bp/scripts/main.js",
            "Script API 2.0 removal pattern runCommandAsync in behavior_packs/bp/scripts/other.js",
            summary(packs=1, scripts=2, problems=2)])

    def test_the_new_names_are_not_reported(self):
        world = self.world_with({"main.js": "world.afterEvents.worldLoad.subscribe(f);\nsystem.beforeEvents.startup.subscribe(g);\n"
                                            "dimension.runCommand('say hi');\n"})
        self.assertEqual(self.check(world)[0], 0)

    def test_a_comment_that_fills_a_line_raises_no_alarm(self):
        world = self.world_with({"main.js": (
            "// runCommandAsync was removed\n"
            "   // worldInitialize too, and import x from './nothing.js'\n"
            "/* a block comment that starts a line:\n   worldInitialize, runCommandAsync, import './nothing.js'\n*/\n"
            "  /** and a doc comment\n * import { a } from './nothing.js';\n */\n"
            "const fine = 1;\n")})
        self.assertEqual(self.check(world), (0, [summary(packs=1, scripts=1, problems=0)]))

    def test_a_comment_at_the_end_of_a_code_line_is_not_skipped(self):
        # a person who wants to silence the check has to remove the call itself
        world = self.world_with({"main.js": "dimension.runCommandAsync('say hi'); // old way\n"})
        self.assertEqual(self.check(world)[0], 1)

    def test_a_call_without_a_filter_is_only_a_note(self):
        world = self.world_with({"main.js": "const all = dimension.getEntities();\nconst more = d.getEntities( );\n"})
        problems, lines = self.check(world)
        self.assertEqual(lines, ["NOTE getEntities() without a filter reads every entity, in behavior_packs/bp/scripts/main.js",
                                 summary(packs=1, scripts=1, problems=0, notes=1)])
        self.assertEqual(problems, 0)

    def test_a_call_with_a_filter_is_not_a_note(self):
        world = self.world_with({"main.js": "dimension.getEntities({ type: 'minecraft:cow' });\n"})
        self.assertEqual(self.check(world), (0, [summary(packs=1, scripts=1, problems=0)]))

    def test_imports_that_resolve_are_fine(self):
        world = self.world_with({
            "main.js": ('import { a } from "./lib/a.js";\nimport b from "./lib/../lib/b.js";\nimport "./lib/side.js";\n'
                        "export * from './lib/a.js';\nexport { c } from './lib/c.js';\n"),
            "lib/a.js": "import { up } from '../main.js';\nexport const a = 1;\n", "lib/b.js": "", "lib/side.js": "", "lib/c.js": ""})
        self.assertEqual(self.check(world), (0, [summary(packs=1, scripts=5, problems=0)]))

    def test_imports_that_do_not_resolve_are_reported(self):
        world = self.world_with({"main.js": (
            'import { a } from "./nothing.js";\n'
            "import b from '../elsewhere.js';\n"
            'import "./side.js";\n'
            "export * from './all.js';\n"
            "export { c } from './c.js';\n"
            "import x from './lib';\n"),
            "lib/inner.js": ""})
        # './lib' is a folder. The check only asks that something exists at the place, so it is not reported.
        self.assertEqual(self.check(world)[1], [
            "UNRESOLVED import ./nothing.js in behavior_packs/bp/scripts/main.js",
            "UNRESOLVED import ../elsewhere.js in behavior_packs/bp/scripts/main.js",
            "UNRESOLVED import ./side.js in behavior_packs/bp/scripts/main.js",
            "UNRESOLVED import ./all.js in behavior_packs/bp/scripts/main.js",
            "UNRESOLVED import ./c.js in behavior_packs/bp/scripts/main.js",
            summary(packs=1, scripts=2, problems=5)])

    def test_an_import_over_several_lines_is_checked(self):
        world = self.world_with({"main.js": 'import {\n  first,\n  second,\n} from "./missing.js";\nexport {\n a,\n} from "./also-missing.js";\n'})
        self.assertEqual(self.check(world)[1], [
            "UNRESOLVED import ./missing.js in behavior_packs/bp/scripts/main.js",
            "UNRESOLVED import ./also-missing.js in behavior_packs/bp/scripts/main.js",
            summary(packs=1, scripts=1, problems=2)])

    def test_an_import_without_spaces_is_checked(self):
        world = self.world_with({"main.js": "import'./side.js';\nimport{a}from'./a.js';\n"})
        self.assertEqual(self.check(world)[0], 2)

    def test_modules_of_the_game_and_words_in_text_are_not_imports(self):
        world = self.world_with({"main.js": (
            'import { world } from "@minecraft/server";\nimport { ActionFormData } from "@minecraft/server-ui";\n'
            'const text = "import this from ./nowhere.js";\nconst from = \'./nowhere.js\';\n')})
        self.assertEqual(self.check(world), (0, [summary(packs=1, scripts=1, problems=0)]))

    def test_the_check_reads_text_and_not_code(self):
        # A string that looks exactly like an import statement is reported. A person sees at once that it is a string.
        world = self.world_with({"main.js": 'const text = `export it from "./nowhere.js"`;\n'})
        self.assertEqual(self.check(world)[1], ["UNRESOLVED import ./nowhere.js in behavior_packs/bp/scripts/main.js",
                                                summary(packs=1, scripts=1, problems=1)])

    def test_the_files_of_every_pack_are_looked_at_but_only_js_files(self):
        world = self.clean_world()
        base = world.root / "behavior_packs" / "bp"
        World.write(base / "scripts" / "notes.txt", "runCommandAsync import './x.js'")
        World.write(base / "scripts" / "data.json", '{"worldInitialize": 1}')
        World.write(base / "scripts" / "deep" / "er" / "more.js", "a.runCommandAsync(1);\n")
        World.write(base / "functions" / "tick.js", "a.runCommandAsync(1);\n")     # not in the scripts folder
        problems, lines = self.check(world)
        self.assertEqual(lines, ["Script API 2.0 removal pattern runCommandAsync in behavior_packs/bp/scripts/deep/er/more.js",
                                 summary(packs=2, scripts=3, problems=1)])

    def test_the_scripts_of_a_second_pack_with_the_same_uuid_are_looked_at_too(self):
        world = self.clean_world()
        world.pack("behavior_packs", "bp2", BP, scripts={"main.js": "a.runCommandAsync(1);\n"})
        self.assertEqual(self.check(world)[1], [
            "DUPLICATE uuid %s bp2" % BP,
            "Script API 2.0 removal pattern runCommandAsync in behavior_packs/bp2/scripts/main.js",
            summary(packs=3, scripts=3, problems=2)])

    def test_the_report_comes_in_the_same_order_on_every_system(self):
        world = World(self.tmp / "world")
        world.pack("behavior_packs", "zeta", BP, scripts={"b.js": "x.runCommandAsync(1);", "a.js": "x.runCommandAsync(1);",
                                                           "c/z.js": "x.runCommandAsync(1);", "c/a.js": "x.runCommandAsync(1);"})
        world.pack("behavior_packs", "alpha", OTHER, scripts={"m.js": "x.runCommandAsync(1);"})
        places = [line.split(" in ")[1] for line in self.check(world)[1] if " in " in line]
        self.assertEqual(places, ["behavior_packs/alpha/scripts/m.js", "behavior_packs/zeta/scripts/a.js",
                                  "behavior_packs/zeta/scripts/b.js", "behavior_packs/zeta/scripts/c/a.js",
                                  "behavior_packs/zeta/scripts/c/z.js"])

    def test_the_report_does_not_depend_on_the_order_in_which_the_system_lists_a_folder(self):
        # A system may list a folder in any order. Here every listing comes in the worst order, backwards.
        world = World(self.tmp / "world")
        for folder, uuid in (("a-pack", BP), ("b-pack", OTHER)):
            world.pack("behavior_packs", folder, uuid, scripts={"%s/%s.js" % (d, f): "x.runCommandAsync(1);"
                                                                 for d in ("a-dir", "b-dir") for f in ("a", "b")})
        real_listdir, real_walk = os.listdir, os.walk

        def backwards_listdir(path):
            return sorted(real_listdir(path), reverse=True)

        def backwards_walk(top, topdown=True, **options):
            if not topdown:  # shutil.rmtree walks bottom-up on Windows: leave that alone
                yield from real_walk(top, topdown=topdown, **options)
                return
            for folder, dirs, files in real_walk(top, **options):
                dirs.sort(reverse=True)
                yield folder, dirs, sorted(files, reverse=True)
        with mock.patch.object(check_pack_merge.os, "listdir", backwards_listdir), \
                mock.patch.object(check_pack_merge.os, "walk", backwards_walk):
            places = [line.split(" in ")[1] for line in self.check(world)[1] if " in " in line]
        self.assertEqual(places, ["behavior_packs/%s/scripts/%s/%s.js" % (pack, d, f) for pack in ("a-pack", "b-pack")
                                  for d in ("a-dir", "b-dir") for f in ("a", "b")])

    def test_a_script_that_cannot_be_read_is_reported_and_the_check_goes_on(self):
        world = self.world_with({"main.js": "a.runCommandAsync(1);\n", "other.js": "const fine = 1;\n"})
        real_open = open

        def refusing(path, *args, **kwargs):
            if str(path).endswith("main.js"):
                raise PermissionError(13, "Permission denied")
            return real_open(path, *args, **kwargs)
        with mock.patch.object(check_pack_merge, "open", refusing, create=True):
            problems, lines = self.check(world)
        self.assertEqual(lines, ["UNREADABLE behavior_packs/bp/scripts/main.js Permission denied",
                                 summary(packs=1, scripts=2, problems=1)])


class NodeTests(AddonCase):
    def world_with_one_script(self, text: str = GOOD_MAIN, name: str = "main.js") -> World:
        world = World(self.tmp / "world")
        world.pack("behavior_packs", "bp", BP, modules=[SCRIPT_MODULE], scripts={name: text, "lib/helper.js": ""})
        return world

    def run_with(self, fake: FakeNode, world: World, node: str = "/fake/node"):
        with mock.patch.object(check_pack_merge.subprocess, "run", fake):
            return self.check(world, node=node)

    def test_node_is_asked_about_a_copy_of_each_script_that_is_called_mjs(self):
        # An older Node reads a .js file as a CommonJS script and refuses every import in it. A Bedrock script is a module.
        fake = FakeNode()
        self.run_with(fake, self.world_with_one_script())
        self.assertEqual([call["name"] for call in fake.calls], ["check.mjs", "check.mjs"])
        self.assertEqual(sorted(call["text"] for call in fake.calls), ["", GOOD_MAIN])
        for call in fake.calls:
            self.assertEqual(call["command"][:2], ["/fake/node", "--check"])
            self.assertEqual(call["kwargs"]["timeout"], 60)
            self.assertTrue(call["kwargs"]["capture_output"])
            self.assertEqual(call["kwargs"]["encoding"], "utf-8")
            self.assertEqual(call["kwargs"]["errors"], "replace")
        self.assertFalse(Path(fake.calls[0]["command"][-1]).parent.exists(), "the folder of the copies is removed afterwards")

    def test_the_script_in_the_world_is_not_changed_or_renamed(self):
        world = self.world_with_one_script()
        before = sorted(p.relative_to(world.root).as_posix() for p in world.root.rglob("*"))
        self.run_with(FakeNode(), world)
        self.assertEqual(sorted(p.relative_to(world.root).as_posix() for p in world.root.rglob("*")), before)

    def test_a_syntax_error_is_shown_with_its_place_and_its_message(self):
        stderr = ("file:///tmp/work/check.mjs:7\nlet = = 1;\n    ^\n\nSyntaxError: Unexpected token '='\n"
                  "    at compileSourceTextModule (node:internal/modules/esm/utils:340:16)\n\nNode.js v22.0.0\n")
        problems, lines = self.run_with(FakeNode(1, stderr), self.world_with_one_script())
        self.assertEqual(lines, [
            "SYNTAX behavior_packs/bp/scripts/main.js:7 SyntaxError: Unexpected token '='",
            "SYNTAX behavior_packs/bp/scripts/lib/helper.js:7 SyntaxError: Unexpected token '='",
            summary(packs=1, scripts=2, problems=2, node="yes")])
        self.assertEqual(problems, 2)

    def test_a_path_of_a_windows_machine_is_read_too(self):
        stderr = "file:///C:/Users/me/AppData/Local/Temp/tmpab12/check.mjs:12\nfoo bar\n    ^^^\n\nSyntaxError: Unexpected identifier 'bar'\n"
        lines = self.run_with(FakeNode(1, stderr), self.world_with_one_script())[1]
        self.assertEqual(lines[0], "SYNTAX behavior_packs/bp/scripts/main.js:12 SyntaxError: Unexpected identifier 'bar'")

    def test_another_kind_of_error_is_shown_as_it_is(self):
        stderr = "/tmp/work/check.mjs:3\nfoo\n\nReferenceError: foo is not defined\n"
        lines = self.run_with(FakeNode(1, stderr), self.world_with_one_script())[1]
        self.assertEqual(lines[0], "SYNTAX behavior_packs/bp/scripts/main.js:3 ReferenceError: foo is not defined")

    def test_without_a_message_the_first_line_is_shown(self):
        lines = self.run_with(FakeNode(1, "something went wrong\nsecond line\n"), self.world_with_one_script())[1]
        self.assertEqual(lines[0], "SYNTAX behavior_packs/bp/scripts/main.js something went wrong")

    def test_without_any_output_the_error_is_still_reported(self):
        lines = self.run_with(FakeNode(1, ""), self.world_with_one_script())[1]
        self.assertEqual(lines[0], "SYNTAX behavior_packs/bp/scripts/main.js syntax error")

    def test_a_script_that_passes_is_not_listed(self):
        problems, lines = self.run_with(FakeNode(0, "a warning that does not matter\n"), self.world_with_one_script())
        self.assertEqual((problems, lines), (0, [summary(packs=1, scripts=2, problems=0, node="yes")]))

    def test_when_node_cannot_run_it_is_said_once_and_the_other_checks_go_on(self):
        world = self.world_with_one_script("a.runCommandAsync(1);\n")
        fake = FakeNode(error=OSError("exec format error"))
        problems, lines = self.run_with(fake, world)
        self.assertEqual(len(fake.calls), 1, "node is not tried again")
        self.assertEqual(lines, [
            "Script API 2.0 removal pattern runCommandAsync in behavior_packs/bp/scripts/main.js",
            "NODE could not run: exec format error",
            summary(packs=1, scripts=2, problems=2, node="node could not run")])
        self.assertEqual(problems, 2)

    def test_a_check_that_takes_too_long_is_reported_like_a_node_that_cannot_run(self):
        fake = FakeNode(error=subprocess.TimeoutExpired(["node"], 60))
        problems, lines = self.run_with(fake, self.world_with_one_script())
        self.assertEqual(len(fake.calls), 1)
        self.assertTrue(lines[0].startswith("NODE could not run: "), lines[0])
        self.assertEqual(lines[-1], summary(packs=1, scripts=2, problems=1, node="node could not run"))

    def test_node_is_not_started_when_it_is_not_installed(self):
        fake = FakeNode()
        problems, lines = self.run_with(fake, self.world_with_one_script(), node=None)
        self.assertEqual((fake.calls, problems, lines), ([], 0, [summary(packs=1, scripts=2, problems=0)]))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_real_node_accepts_a_module_and_names_a_real_mistake(self):
        world = self.world_with_one_script()
        with no_unclosed_files(self):
            code, out, err = capture(check_pack_merge.main, str(world.root))
        self.assertEqual(out.splitlines(), [summary(packs=1, scripts=2, problems=0, node="yes")], out)
        World.write(world.root / "behavior_packs" / "bp" / "scripts" / "broken.js", "const a = ;\nlet b = 2;\n")
        with no_unclosed_files(self):
            code, out, err = capture(check_pack_merge.main, str(world.root))
        lines = out.splitlines()
        self.assertEqual(code, 1)
        self.assertRegex(lines[0], r"^SYNTAX behavior_packs/bp/scripts/broken\.js:1 SyntaxError: ")
        self.assertEqual(lines[1], summary(packs=1, scripts=3, problems=1, node="yes"))


class SmallPartsTests(AddonCase):
    def test_versions_written_as_a_list_or_as_a_string(self):
        parse = check_pack_merge.as_version
        self.assertEqual(parse([1, 2, 3]), (1, 2, 3))
        self.assertEqual(parse([1, 21, 80, 0]), (1, 21, 80, 0))
        self.assertEqual(parse("1.2.3"), (1, 2, 3))
        self.assertEqual(parse("10.20.30"), (10, 20, 30))
        self.assertEqual(parse("1.2.3-beta"), (1, 2, 3))
        self.assertEqual(parse("1.2.3-beta.4+build"), (1, 2, 3))

    def test_versions_that_cannot_be_read_give_none(self):
        parse = check_pack_merge.as_version
        for value in (None, 7, 1.5, {}, (), [], "", "1", "1.2", "a.b.c", "v1.2.3", [True], [1, True], [1, "2", 3], [1.5], "1.2.x"):
            with self.subTest(value=value):
                self.assertIsNone(parse(value))

    def test_a_comment_cut_leaves_the_code_around_it(self):
        cut = check_pack_merge.strip_comments
        self.assertEqual(cut("a();\n// gone\nb();\n"), "a();\n\nb();\n")
        self.assertEqual(cut("a(); // stays\n"), "a(); // stays\n")
        self.assertEqual(cut("x = 'http://example.com';\n"), "x = 'http://example.com';\n")
        self.assertEqual(cut("/* one */\nkeep();\n/* two\n lines */\nalso();\n"), "\nkeep();\n\nalso();\n")
        self.assertEqual(cut("keep(); /* inline */ more();\n"), "keep(); /* inline */ more();\n")
        self.assertEqual(cut("\t// tab\n   /* spaces */\nkeep\n"), "\n\nkeep\n")

    def test_a_file_that_cannot_be_opened_says_why_without_its_path(self):
        data, why = check_pack_merge.read_json(str(self.tmp / "missing.json"))
        self.assertIsNone(data)
        self.assertNotIn(str(self.tmp), why)
        self.assertTrue(why)


class CheckAsAProgramTests(AddonCase):
    def test_a_clean_world_gives_exit_code_0(self):
        world = World(self.tmp / "world")
        world.pack("resource_packs", "rp", RP, modules=[RESOURCE_MODULE])
        done = self.run_script("check_pack_merge.py", str(world.root))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, summary(1, 0, 0, node=self.node_word()) + "\n", ""))

    def test_problems_give_exit_code_1(self):
        world = World(self.tmp / "world")
        world.pack("resource_packs", "rp", RP, modules=[RESOURCE_MODULE], dependencies=[{"uuid": GHOST}])
        done = self.run_script("check_pack_merge.py", str(world.root))
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stdout.splitlines(), ["DANGLING dependency in rp {'uuid': '%s'}" % GHOST,
                                                    summary(1, 0, 1, node=self.node_word())])

    def test_a_missing_folder_gives_exit_code_2_and_a_clear_message(self):
        done = self.run_script("check_pack_merge.py", str(self.tmp / "no such folder"))
        self.assertEqual(done.returncode, 2)
        self.assertEqual(done.stdout, "")
        self.assertIn("not a folder: ", done.stderr)

    def test_a_file_in_place_of_a_folder_gives_exit_code_2(self):
        (self.tmp / "file.txt").write_text("x", encoding="utf-8")
        self.assertEqual(self.run_script("check_pack_merge.py", str(self.tmp / "file.txt")).returncode, 2)

    def test_no_argument_and_too_many_arguments_give_exit_code_2_and_the_usage(self):
        for args in ((), ("one", "two")):
            with self.subTest(args=args):
                done = self.run_script("check_pack_merge.py", *args)
                self.assertEqual(done.returncode, 2)
                self.assertIn("usage: check_pack_merge.py", done.stderr)

    def test_the_help_says_what_the_exit_codes_mean(self):
        done = self.run_script("check_pack_merge.py", "--help")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("world_folder", done.stdout)
        self.assertIn("Exit code: 0 nothing reported, 1 problems reported, 2 the folder cannot be read.", " ".join(done.stdout.split()))

    def test_a_script_is_checked_when_the_program_runs_with_the_real_node_or_without_it(self):
        world = World(self.tmp / "world")
        world.pack("behavior_packs", "bp", BP, modules=[SCRIPT_MODULE], scripts={"main.js": "export const x = 1;\n"})
        done = self.run_script("check_pack_merge.py", str(world.root))
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertRegex(done.stdout, r"^packs: 1 \| js files: 1 \| node check: (yes|node not installed) \| problems: 0\n$")


class InventoryTests(AddonCase):
    def line_for(self, lines: List[str], folder: str) -> str:
        found = [line for line in lines if line.startswith(folder.ljust(40) + " | ")]
        self.assertEqual(len(found), 1, lines)
        return found[0]

    def test_a_pack_is_listed_with_everything_that_the_page_promises(self):
        world = World(self.tmp / "packs")
        base = world.pack("behavior_packs", "bp", BP, version=(1, 2, 3), modules=[SCRIPT_MODULE],
                          dependencies=[{"module_name": "@minecraft/server", "version": "1.11.0"}, {"uuid": RP, "version": [1, 0, 0]}],
                          scripts={"main.js": "x" * 3000, "lib/helper.js": "y" * 2500},
                          header={"min_engine_version": [1, 21, 0], "name": "My Pack"})
        total = sum(path.stat().st_size for path in base.rglob("*") if path.is_file())
        count, lines = self.inventory(world.root)
        self.assertEqual(count, 1)
        self.assertEqual(lines, ["%s | My Pack v1.2.3 eng[1, 21, 0] | [('script', 'javascript', '1.0.0')] "
                                 "[('@minecraft/server', '1.11.0'), ('bbbbbbbb', [1, 0, 0])] | 3 files %d KB | "
                                 "{'scripts': 2, 'manifest.json': 1}" % ("behavior_packs/bp".ljust(40), total // 1024)])
        self.assertGreaterEqual(total // 1024, 5)

    def test_a_long_folder_name_is_cut_to_forty_characters_and_a_short_one_is_filled_up(self):
        world = World(self.tmp / "packs")
        long = "a" * 30 + "/" + "b" * 30
        world.pack("behavior_packs", long, BP)
        world.pack("behavior_packs", "short", OTHER)
        lines = self.inventory(world.root)[1]
        self.assertEqual(lines[0][:43], "behavior_packs/short".ljust(40) + " | ")
        self.assertEqual(lines[1][:43], "behavior_packs/" + "a" * 25 + " | ")
        self.assertTrue(all(line.index(" | ") == 40 for line in lines), lines)

    def test_a_version_written_as_a_string_is_shown_like_a_list_and_a_missing_one_as_a_question_mark(self):
        world = World(self.tmp / "packs")
        world.pack("behavior_packs", "text", BP, version="2.0.1")
        base = world.pack("behavior_packs", "none", OTHER)
        (base / "manifest.json").write_text('{"header": {"name": "N"}}', encoding="utf-8")
        lines = self.inventory(world.root)[1]
        self.assertIn(" | text v2.0.1 engNone | ", self.line_for(lines, "behavior_packs/text"))
        self.assertIn(" | N v? engNone | ", self.line_for(lines, "behavior_packs/none"))

    def test_a_manifest_with_comments_and_trailing_commas_is_read_the_way_the_game_reads_it(self):
        world = World(self.tmp / "packs")
        folder = world.root / "p"
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_bytes(b'\xef\xbb\xbf// a comment\n{\n  "header": {"name": "Loose", "version": [1, 0, 0],},\n'
                                                b'   // another\n  "modules": [{"type": "data", "version": [1, 0, 0],},],\n}\n')
        line = self.line_for(self.inventory(world.root)[1], "p")
        self.assertIn(" | Loose v1.0.0 engNone | [('data', '', [1, 0, 0])] [] | ", line)

    def test_a_manifest_that_is_not_json_is_still_listed(self):
        world = World(self.tmp / "packs")
        (world.root / "broken").mkdir(parents=True)
        (world.root / "broken" / "manifest.json").write_text("{ not json", encoding="utf-8")
        (world.root / "broken" / "x.txt").write_text("x", encoding="utf-8")
        count, lines = self.inventory(world.root)
        self.assertEqual(count, 1)
        self.assertEqual(lines, ["%s | None v? engNone | [] [] | 2 files 0 KB | {'manifest.json': 1, 'x.txt': 1}" % "broken".ljust(40)])

    def test_a_manifest_of_an_unexpected_shape_does_not_stop_the_list(self):
        world = World(self.tmp / "packs")
        shapes = {"a-list": "[1, 2]", "text": '"text"', "empty": "", "null": "null", "header-list": '{"header": []}',
                  "modules-text": '{"header": {"name": "M"}, "modules": "x", "dependencies": 5}',
                  "items-not-objects": '{"header": {"name": "I"}, "modules": ["x", 1, null], "dependencies": ["y", [], null]}',
                  "uuid-number": '{"header": {"name": "U"}, "dependencies": [{"uuid": 12345678901234}]}'}
        for folder, text in shapes.items():
            (world.root / folder).mkdir(parents=True)
            (world.root / folder / "manifest.json").write_text(text, encoding="utf-8")
        count, lines = self.inventory(world.root)
        self.assertEqual(count, len(shapes))
        self.assertIn(" | U v? engNone | [] [('12345678', None)] | ", self.line_for(lines, "uuid-number"))
        self.assertIn(" | M v? engNone | [] [] | ", self.line_for(lines, "modules-text"))
        self.assertIn(" | I v? engNone | [] [] | ", self.line_for(lines, "items-not-objects"))

    def test_the_packs_come_in_the_same_order_on_every_system(self):
        world = World(self.tmp / "packs")
        for folder in ("b2", "a1", "deep/x", "c3"):
            world.pack("", folder, BP)
        lines = self.inventory(world.root)[1]
        self.assertEqual([line.split(" | ")[0].strip() for line in lines], ["a1", "b2", "c3", "deep/x"])

    def test_a_pack_inside_another_pack_or_inside_subpacks_is_not_listed_again(self):
        world = World(self.tmp / "packs")
        world.pack("", "outer", BP, files={"scripts/inner/manifest.json": '{"header": {"name": "Inner"}}'})
        world.pack("", "rp", RP, modules=[RESOURCE_MODULE], files={"subpacks/low/manifest.json": '{"header": {"name": "Low"}}'})
        count, lines = self.inventory(world.root)
        self.assertEqual((count, len(lines)), (2, 2))
        self.assertNotIn("Inner", " ".join(lines))
        self.assertNotIn("Low", " ".join(lines))

    def test_a_manifest_in_a_subpacks_folder_is_not_a_pack_even_without_a_pack_around_it(self):
        world = World(self.tmp / "packs")
        world.pack("", "real", BP)
        World.write(world.root / "loose" / "subpacks" / "low" / "manifest.json", '{"header": {"name": "Low"}}')
        count, lines = self.inventory(world.root)
        self.assertEqual(count, 1)
        self.assertEqual(self.line_for(lines, "real")[:4], "real")
        self.assertEqual(self.inventory(world.root)[0], 1)

    def test_a_pack_is_found_when_a_folder_above_the_search_folder_is_called_subpacks(self):
        # a folder called subpacks hides the packs that sit inside it, but not when it is part of the path of the search
        world = World(self.tmp / "subpacks" / "mine")
        world.pack("", "p1", BP)
        count, lines = self.inventory(world.root)
        self.assertEqual(count, 1)
        self.assertEqual(self.line_for(lines, "p1")[:2], "p1")

    def test_the_search_folder_can_be_a_pack_itself(self):
        world = World(self.tmp / "one")
        world.pack("", ".", BP)
        count, lines = self.inventory(world.root)
        self.assertEqual(count, 1)
        self.assertEqual(lines[0][:43], "." + " " * 39 + " | ")

    def test_nothing_found_is_said_and_counted(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        (empty / "readme.txt").write_text("x", encoding="utf-8")
        count, lines = self.inventory(empty)
        self.assertEqual((count, lines), (0, ["no pack found: there is no manifest.json below %s" % empty]))

    def test_only_resource_packs_are_compared_and_only_the_paths_they_share(self):
        world = World(self.tmp / "packs")
        shared = {"texts/en_US.lang": "a", "textures/item_texture.json": "{}", "pack_icon.png": "png"}
        world.pack("", "rp1", BP, modules=[RESOURCE_MODULE], files=dict(shared, **{"textures/only_one.png": "1", "subpacks/low/x.png": "x"}))
        world.pack("", "rp2", RP, modules=[RESOURCE_MODULE], files=dict(shared, **{"textures/only_two.png": "2", "subpacks/low/x.png": "x"}))
        world.pack("", "bp", OTHER, modules=[SCRIPT_MODULE], files=dict(shared))
        count, lines = self.inventory(world.root, collisions=True)
        start = lines.index("")
        self.assertEqual(lines[start:], ["", "paths present in more than one resource pack: 2",
                                         "   texts/en_US.lang ['rp1', 'rp2']", "   textures/item_texture.json ['rp1', 'rp2']"])
        self.assertEqual(count, 3)

    def test_no_comparison_is_printed_unless_it_is_asked_for(self):
        world = World(self.tmp / "packs")
        world.pack("", "rp1", BP, modules=[RESOURCE_MODULE], files={"a.txt": "1"})
        world.pack("", "rp2", RP, modules=[RESOURCE_MODULE], files={"a.txt": "1"})
        lines = self.inventory(world.root)[1]
        self.assertEqual(len(lines), 2)
        self.assertNotIn("paths present", "\n".join(lines))

    def test_the_comparison_names_every_pack_that_has_the_path(self):
        world = World(self.tmp / "packs")
        for folder, uuid in (("r3", OTHER), ("r1", BP), ("r2", RP)):
            world.pack("", folder, uuid, modules=[RESOURCE_MODULE], files={"texts/en_US.lang": folder})
        self.assertEqual(self.inventory(world.root, collisions=True)[1][-2:],
                         ["paths present in more than one resource pack: 1", "   texts/en_US.lang ['r1', 'r2', 'r3']"])

    def test_the_comparison_is_empty_when_nothing_is_shared(self):
        world = World(self.tmp / "packs")
        world.pack("", "rp1", BP, modules=[RESOURCE_MODULE], files={"a.txt": "1"})
        self.assertEqual(self.inventory(world.root, collisions=True)[1][-2:], ["", "paths present in more than one resource pack: 0"])

    def test_a_link_that_points_nowhere_does_not_stop_the_list(self):
        world = World(self.tmp / "packs")
        base = world.pack("", "p", BP, files={"real.txt": "abc"})
        try:
            os.symlink(str(self.tmp / "nowhere"), str(base / "dangling"))
        except (OSError, NotImplementedError, AttributeError):
            self.skipTest("this system does not let the test make a symbolic link")
        count, lines = self.inventory(world.root)
        self.assertEqual(count, 1)
        self.assertIn(" | 3 files 0 KB | ", lines[0])

    def test_the_number_of_files_and_the_size_include_everything_in_the_pack(self):
        world = World(self.tmp / "packs")
        base = world.pack("", "p", BP, files={"a/b/c.bin": "x" * 10000, "d.txt": "y" * 1024})
        total = sum(path.stat().st_size for path in base.rglob("*") if path.is_file())
        self.assertIn(" | 3 files %d KB | " % (total // 1024), self.inventory(world.root)[1][0])
        self.assertGreaterEqual(total // 1024, 10)

    def exact_pack(self, size: int) -> Path:
        """A pack folder whose files together are exactly this many bytes (the manifest is padded with spaces)."""
        world = World(self.tmp / ("packs%d" % size))
        base = world.pack("", "p", BP)
        manifest = base / "manifest.json"
        raw = manifest.read_bytes()  # bytes, because a text write turns every new line into two bytes on Windows
        self.assertLessEqual(len(raw), size)
        manifest.write_bytes(raw + b" " * (size - len(raw)))
        self.assertEqual(manifest.stat().st_size, size)
        return world.root

    def test_the_size_is_counted_in_blocks_of_1024_bytes_and_rounded_down(self):
        for size, shown in ((1023, "0 KB"), (1024, "1 KB"), (1025, "1 KB"), (2047, "1 KB"), (2048, "2 KB"), (5 * 1024, "5 KB")):
            with self.subTest(size=size):
                self.assertIn(" | 1 files %s | " % shown, self.inventory(self.exact_pack(size))[1][0])

    def test_the_comparison_is_off_unless_it_is_asked_for(self):
        world = World(self.tmp / "packs")
        world.pack("", "rp1", BP, modules=[RESOURCE_MODULE], files={"a.txt": "1"})
        world.pack("", "rp2", RP, modules=[RESOURCE_MODULE], files={"a.txt": "1"})
        with no_unclosed_files(self):
            code, out, err = capture(inventory_packs.main, str(world.root))
        self.assertEqual((code, err), (2, ""))
        self.assertNotIn("paths present", out)

    def test_the_size_of_something_that_is_not_there_is_nothing(self):
        (self.tmp / "five").write_bytes(b"12345")
        self.assertEqual(inventory_packs.size_of(str(self.tmp / "five")), 5)
        self.assertEqual(inventory_packs.size_of(str(self.tmp / "nothing")), 0)

    def test_only_the_eight_biggest_top_folders_are_shown(self):
        world = World(self.tmp / "packs")
        world.pack("", "p", BP, files={"f%d/x.txt" % number: "x" for number in range(12)})
        line = self.inventory(world.root)[1][0]
        shown = json.loads(line.rsplit(" | ", 1)[1].replace("'", '"'))
        self.assertEqual(len(shown), 8)


class InventoryAsAProgramTests(AddonCase):
    def make_packs(self) -> Path:
        world = World(self.tmp / "packs")
        world.pack("", "rp1", BP, modules=[RESOURCE_MODULE], files={"a.txt": "1"})
        world.pack("", "rp2", RP, modules=[RESOURCE_MODULE], files={"a.txt": "1"})
        return world.root

    def test_the_command_of_the_page_works(self):
        root = self.make_packs()
        done = self.run_script("inventory_packs.py", str(root), "--collisions")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout.splitlines()[-2:], ["paths present in more than one resource pack: 1", "   a.txt ['rp1', 'rp2']"])

    def test_the_flag_may_come_before_the_folder(self):
        root = self.make_packs()
        done = self.run_script("inventory_packs.py", "--collisions", str(root))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("paths present in more than one resource pack: 1", done.stdout)

    def test_without_the_flag_there_is_no_comparison(self):
        done = self.run_script("inventory_packs.py", str(self.make_packs()))
        self.assertEqual(done.returncode, 0)
        self.assertNotIn("paths present", done.stdout)

    def test_a_folder_without_packs_gives_exit_code_1(self):
        (self.tmp / "empty").mkdir()
        done = self.run_script("inventory_packs.py", str(self.tmp / "empty"))
        self.assertEqual(done.returncode, 1)
        self.assertIn("no pack found", done.stdout)

    def test_a_missing_folder_gives_exit_code_2_and_a_clear_message(self):
        done = self.run_script("inventory_packs.py", str(self.tmp / "no such folder"))
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("not a folder: ", done.stderr)

    def test_no_argument_gives_exit_code_2_and_the_usage(self):
        done = self.run_script("inventory_packs.py")
        self.assertEqual(done.returncode, 2)
        self.assertIn("usage: inventory_packs.py", done.stderr)

    def test_the_help_says_what_the_exit_codes_mean(self):
        done = self.run_script("inventory_packs.py", "--help")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("--collisions", done.stdout)
        self.assertIn("Exit code: 0 a pack was found, 1 no pack was found, 2 the folder cannot be read.", " ".join(done.stdout.split()))


class NoCacheLeftTests(unittest.TestCase):
    def test_loading_and_running_the_scripts_leaves_no_cache_folder_in_the_skill(self):
        # a cache folder inside skills/ would fail the skill checks and be shipped with the skill
        if CACHE_EXISTED:
            self.skipTest("the cache folder was there before the tests started")
        self.assertFalse((ADDON_SCRIPTS / "__pycache__").exists())


if __name__ == "__main__":
    unittest.main()
