"""Tests for the git-based checks in scripts/_common.py: the identity of the next commit, the staged files,
and the audit of what is in the index.

Each test builds its own throw-away repository. git runs with no global or system settings, so the person
who runs the tests cannot change a result. All names, addresses and terms are made up ("zorbo" is the term).
"""
from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from blockrap.audit import scanner as scanner_module
from scripts import _common as common
from tests.scripthelp import HAVE_GIT, NOREPLY, PERSONAL_EMAIL, REAL_EMAIL, GitCase, fake_token, write_files

needs_git = unittest.skipUnless(HAVE_GIT, "git is not installed")
TERM = "zorbo"


def ident(email: str) -> str:
    return "Example User <%s> 1700000000 +0000\n" % email


@needs_git
class IdentityTests(GitCase):
    def test_a_no_reply_identity_is_fine(self):
        self.assertEqual(common.check_identity(self.make_repo(), self.env), [])

    def test_a_no_reply_address_in_other_letter_case_is_fine(self):
        repo = self.make_repo(email="12345+Example-User@Users.NoReply.GitHub.com")
        self.assertEqual(common.check_identity(repo, self.env), [])

    def test_a_personal_address_is_reported_once_for_author_and_committer(self):
        problems = common.check_identity(self.make_repo(email=REAL_EMAIL), self.env)
        self.assertEqual(len(problems), 1)
        self.assertIn("used as author and committer of this commit (***@example.com) is not a GitHub no-reply "
                      "address", problems[0])
        self.assertIn('Fix it with:  git config user.email "ID+USERNAME@users.noreply.github.com"', problems[0])
        self.assertNotIn("real.person", problems[0])

    def test_only_the_author_is_named_when_only_the_author_differs(self):
        problems = common.check_identity(self.make_repo(), dict(self.env, GIT_AUTHOR_EMAIL=REAL_EMAIL))
        self.assertEqual(len(problems), 1)
        self.assertIn("used as author of this commit", problems[0])
        self.assertNotIn("committer", problems[0])

    def test_only_the_committer_is_named_when_only_the_committer_differs(self):
        problems = common.check_identity(self.make_repo(), dict(self.env, GIT_COMMITTER_EMAIL=REAL_EMAIL))
        self.assertEqual(len(problems), 1)
        self.assertIn("used as committer of this commit", problems[0])
        self.assertNotIn("author", problems[0].split("\n")[0])

    def test_two_different_bad_addresses_are_two_problems(self):
        env = dict(self.env, GIT_AUTHOR_EMAIL="a@one.example.org", GIT_COMMITTER_EMAIL="b@two.example.org")
        problems = common.check_identity(self.make_repo(), env)
        self.assertEqual(len(problems), 2)
        self.assertIn("used as author of this commit (***@one.example.org)", problems[0])
        self.assertIn("used as committer of this commit (***@two.example.org)", problems[1])

    def test_a_missing_identity_is_reported(self):
        repo = self.make_repo(email=None)
        self.git(repo, "config", "user.useConfigOnly", "true")
        problems = common.check_identity(repo, self.env)
        self.assertEqual(len(problems), 1)
        self.assertIn("git has no usable author and committer identity yet.", problems[0])
        self.assertIn('git config user.email "ID+USERNAME@users.noreply.github.com"', problems[0])

    def test_the_environment_of_the_process_is_used_when_none_is_given(self):
        repo = self.make_repo()
        with self.inside(repo):
            self.assertEqual(common.check_identity(repo, None), [])
        self.env["GIT_AUTHOR_EMAIL"] = REAL_EMAIL
        with self.inside(repo):
            problems = common.check_identity(repo, None)
        self.assertEqual(len(problems), 1)
        self.assertIn("used as author of this commit", problems[0])


class IdentityParsingTests(GitCase):
    """The answers of git are replaced here, so that every branch of the parsing is reached."""

    def check(self, answers):
        def fake(args, cwd, env=None, **options):
            code, out = answers[args[1]]
            return subprocess.CompletedProcess(["git"] + list(args), code, stdout=out, stderr="")

        with mock.patch.object(common, "git", side_effect=fake):
            return common.check_identity(self.tmp, None)

    def test_both_identities_fine(self):
        self.assertEqual(self.check({"GIT_AUTHOR_IDENT": (0, ident(NOREPLY)),
                                     "GIT_COMMITTER_IDENT": (0, ident(NOREPLY))}), [])

    def test_a_missing_committer_only(self):
        problems = self.check({"GIT_AUTHOR_IDENT": (0, ident(NOREPLY)), "GIT_COMMITTER_IDENT": (128, "")})
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("git has no usable committer identity yet."))

    def test_a_missing_author_only(self):
        problems = self.check({"GIT_AUTHOR_IDENT": (128, ""), "GIT_COMMITTER_IDENT": (0, ident(NOREPLY))})
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("git has no usable author identity yet."))

    def test_an_answer_that_cannot_be_read_counts_as_missing(self):
        problems = self.check({"GIT_AUTHOR_IDENT": (0, "garbage\n"), "GIT_COMMITTER_IDENT": (0, ident(NOREPLY))})
        self.assertEqual(len(problems), 1)
        self.assertIn("no usable author identity", problems[0])

    def test_missing_and_wrong_are_reported_separately(self):
        problems = self.check({"GIT_AUTHOR_IDENT": (128, ""), "GIT_COMMITTER_IDENT": (0, ident(REAL_EMAIL))})
        self.assertEqual(len(problems), 2)
        self.assertIn("no usable author identity", problems[0])
        self.assertIn("used as committer of this commit (***@example.com)", problems[1])

    def test_a_name_with_angle_brackets_does_not_hide_the_address(self):
        text = "Name <x> <%s> 1700000000 +0000\n" % REAL_EMAIL
        problems = self.check({"GIT_AUTHOR_IDENT": (0, text), "GIT_COMMITTER_IDENT": (0, ident(NOREPLY))})
        self.assertEqual(len(problems), 1)
        self.assertIn("(***@example.com)", problems[0])

    def test_the_time_zone_may_be_negative(self):
        text = "Example User <%s> 1700000000 -0530\n" % NOREPLY
        self.assertEqual(self.check({"GIT_AUTHOR_IDENT": (0, text), "GIT_COMMITTER_IDENT": (0, text)}), [])


@needs_git
class IndexEntryTests(GitCase):
    def test_an_empty_index_has_no_entries(self):
        self.assertEqual(common.index_entries(self.make_repo(), self.env), [])

    def test_entries_have_a_mode_and_a_path(self):
        repo = self.make_repo()
        self.stage(repo, {"a.txt": "x", "dir/b.txt": "y"})
        self.assertEqual(common.index_entries(repo, self.env), [("100644", "a.txt"), ("100644", "dir/b.txt")])

    def test_the_executable_bit_is_visible(self):
        repo = self.make_repo()
        self.stage(repo, {"run.sh": "echo hi\n"})
        self.git(repo, "update-index", "--chmod=+x", "run.sh")
        self.assertEqual(common.index_entries(repo, self.env), [("100755", "run.sh")])

    def test_links_and_submodules_are_listed_with_their_modes(self):
        repo = self.make_repo()
        self.stage_link(repo, "link")
        self.stage_link(repo, "sub", "160000")
        self.assertEqual(common.index_entries(repo, self.env), [("120000", "link"), ("160000", "sub")])

    def test_names_with_spaces_and_non_ascii_letters_come_back_whole(self):
        repo = self.make_repo()
        self.stage(repo, {"my file.txt": "x", "café-ü.txt": "y"})
        paths = [path for _, path in common.index_entries(repo, self.env)]
        self.assertEqual(sorted(paths), sorted(["my file.txt", "café-ü.txt"]))

    def test_a_separate_git_folder_and_work_tree_can_be_used(self):
        stage = self.tmp / "stage"
        self.git(self.tmp, "init", "-q", str(stage))
        work = self.tmp / "work"
        write_files(work, {"a.txt": "x", "b/c.txt": "y"})
        gd = stage / ".git"
        common.git(["add", "--all"], work, self.env, git_dir=gd, work_tree=work)
        self.assertEqual(common.index_entries(work, self.env, gd, work), [("100644", "a.txt"), ("100644", "b/c.txt")])


@needs_git
class StagedNameTests(GitCase):
    def test_nothing_staged_gives_an_empty_list(self):
        repo = self.make_repo()
        write_files(repo, {"a.txt": "x"})
        self.assertEqual(common.staged_names(repo, self.env), [])

    def test_added_changed_and_renamed_files_are_listed_but_deleted_ones_are_not(self):
        repo = self.make_repo()
        self.stage(repo, {"keep.txt": "1\n", "old.txt": "2\n", "gone.txt": "3\n"})
        self.git(repo, "commit", "-q", "-m", "first")
        write_files(repo, {"keep.txt": "changed\n", "new.txt": "n\n"})
        self.git(repo, "mv", "old.txt", "renamed.txt")
        self.git(repo, "rm", "-q", "gone.txt")
        self.git(repo, "add", "--all")
        self.assertEqual(sorted(common.staged_names(repo, self.env)), ["keep.txt", "new.txt", "renamed.txt"])

    def test_a_change_of_type_is_listed(self):
        repo = self.make_repo()
        self.stage(repo, {"x": "plain\n"})
        self.git(repo, "commit", "-q", "-m", "first")
        self.stage_link(repo, "x")
        self.assertEqual(common.staged_names(repo, self.env), ["x"])

    def test_names_with_spaces_and_non_ascii_letters_come_back_whole(self):
        repo = self.make_repo()
        self.stage(repo, {"my file.txt": "x", "café-ü.txt": "y"})
        self.assertEqual(sorted(common.staged_names(repo, self.env)), sorted(["my file.txt", "café-ü.txt"]))


@needs_git
class ExportIndexTests(GitCase):
    def dest(self, name="out") -> Path:
        path = self.tmp / name
        path.mkdir()
        return path

    def test_the_staged_content_is_written_and_not_the_working_copy(self):
        repo = self.make_repo()
        self.stage(repo, {"a.txt": "staged\n", "dir/b.txt": "b\n"})
        write_files(repo, {"a.txt": "working copy\n"})
        dest = self.dest()
        common.export_index(dest, ["a.txt", "dir/b.txt"], repo, self.env)
        self.assertEqual((dest / "a.txt").read_text(encoding="utf-8"), "staged\n")
        self.assertEqual((dest / "dir" / "b.txt").read_text(encoding="utf-8"), "b\n")

    def test_only_the_listed_files_are_written(self):
        repo = self.make_repo()
        self.stage(repo, {"a.txt": "a\n", "b.txt": "b\n"})
        dest = self.dest()
        common.export_index(dest, ["b.txt"], repo, self.env)
        self.assertEqual(sorted(p.name for p in dest.iterdir()), ["b.txt"])

    def test_an_empty_list_does_nothing_and_does_not_start_git(self):
        dest = self.dest()
        with mock.patch.object(common, "git", side_effect=AssertionError("git must not run")):
            common.export_index(dest, [], self.tmp, self.env)
        self.assertEqual(list(dest.iterdir()), [])

    def test_a_destination_whose_name_ends_in_x_works(self):
        # only the slashes at the end of the destination are cut off, never a letter
        repo = self.make_repo()
        self.stage(repo, {"a.txt": "a\n"})
        dest = self.dest("outbox")
        common.export_index(dest, ["a.txt"], repo, self.env)
        self.assertEqual((dest / "a.txt").read_text(encoding="utf-8"), "a\n")
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir() if p.name.startswith("outbo")), ["outbox"])

    def test_a_destination_with_a_space_in_its_name_works(self):
        repo = self.make_repo()
        self.stage(repo, {"a.txt": "a\n"})
        dest = self.dest("out folder")
        common.export_index(dest, ["a.txt"], repo, self.env)
        self.assertEqual((dest / "a.txt").read_text(encoding="utf-8"), "a\n")

    def test_names_with_spaces_and_non_ascii_letters_are_written(self):
        repo = self.make_repo()
        names = ["my file.txt", "café-ü.txt"]
        self.stage(repo, {name: "x\n" for name in names})
        dest = self.dest()
        common.export_index(dest, names, repo, self.env)
        self.assertEqual(sorted(p.name for p in dest.iterdir()), sorted(names))

    def test_a_file_that_was_deleted_in_the_working_folder_is_still_written(self):
        repo = self.make_repo()
        self.stage(repo, {"a.txt": "staged\n"})
        (repo / "a.txt").unlink()
        dest = self.dest()
        common.export_index(dest, ["a.txt"], repo, self.env)
        self.assertEqual((dest / "a.txt").read_text(encoding="utf-8"), "staged\n")


class AuditTreeTests(GitCase):
    def tree(self, files) -> Path:
        tree = self.tmp / "project"
        write_files(tree, files)
        return tree

    def test_a_clean_tree_has_no_problems(self):
        self.assertEqual(common.audit_tree(self.tree({"README.md": "# Hello\n", "a.py": "x = 1\n"}), [], []), [])

    def test_findings_block_from_the_medium_level(self):
        self.assertEqual(common.BLOCK_AT, "medium")
        self.assertEqual(common.SELF_SCAN_EXCLUDES, ("tests/*",))

    def test_a_secret_is_reported_with_its_value_hidden(self):
        token = fake_token()
        problems = common.audit_tree(self.tree({"config.txt": "token = %s\n" % token}), [], [])
        self.assertEqual(len(problems), 1)
        self.assertEqual(problems[0].splitlines(), [
            "1 finding(s) at medium or above in the files that would be committed:",
            "  [CRITICAL] SEC-GITHUB  config.txt:1  token = ghp_...[40 chars]"])
        self.assertNotIn(token, problems[0])

    def test_a_path_is_shown_relative_to_the_project(self):
        tree = self.tree({"deep/er/config.txt": "token = %s\n" % fake_token()})
        problem = common.audit_tree(tree, [], [])[0]
        self.assertIn("  deep/er/config.txt:1  ", problem)
        self.assertNotIn(tree.name, problem)

    def test_a_medium_finding_blocks(self):
        problems = common.audit_tree(self.tree({"setup.sh": "chmod 777 /tmp/data\n"}), [], [])
        self.assertEqual(len(problems), 1)
        self.assertIn("  [MEDIUM] EXEC-PERMS  setup.sh:1  chmod 777 /tmp/data", problems[0])

    def test_a_personal_path_blocks(self):
        problems = common.audit_tree(self.tree({"notes.txt": "see /home/janedoe/project/x\n"}), [], [])
        self.assertEqual(len(problems), 1)
        self.assertIn("PII-LOCAL-PATH", problems[0])

    def test_a_low_finding_does_not_block(self):
        self.assertEqual(common.audit_tree(self.tree({"README.md": "mail %s\n" % PERSONAL_EMAIL}), [], []), [])

    def test_a_folder_named_tests_is_left_out_of_the_generic_scan(self):
        tree = self.tree({"tests/test_a.py": "x = '%s'\n" % fake_token(), "tests/sub/test_b.py": "chmod 777 /tmp/b\n"})
        self.assertEqual(common.audit_tree(tree, [], []), [])

    def test_a_private_term_is_reported_with_the_term_hidden(self):
        problems = common.audit_tree(self.tree({"notes.md": "hello zorbo\n"}), [TERM], [])
        self.assertEqual(len(problems), 1)
        self.assertIn("  [HIGH] PII-DENY-TERM  notes.md:1  hello <term #1>", problems[0])
        self.assertNotIn(TERM, problems[0])

    def test_a_private_word_is_numbered_after_the_terms(self):
        problems = common.audit_tree(self.tree({"notes.md": "hello ann\n"}), ["zorbo"], ["ann"])
        self.assertEqual(len(problems), 1)
        self.assertIn("hello <term #2>", problems[0])

    def test_a_private_term_is_found_in_the_tests_folder_too(self):
        problems = common.audit_tree(self.tree({"tests/test_a.py": "name = 'zorbo'\n"}), [TERM], [])
        self.assertEqual(len(problems), 1)
        self.assertIn("  [HIGH] PII-DENY-TERM  tests/test_a.py:1  name = '<term #1>'", problems[0])

    def test_a_private_term_outside_the_tests_folder_is_listed_once(self):
        problems = common.audit_tree(self.tree({"notes.md": "zorbo\n"}), [TERM], [])
        self.assertTrue(problems[0].startswith("1 finding(s) at medium or above"))

    def test_a_private_term_in_a_path_is_hidden_in_the_report(self):
        tree = self.tree({"zorbo-notes/config.txt": "token = %s\n" % fake_token()})
        problems = common.audit_tree(tree, [TERM], [])
        self.assertEqual(len(problems), 1)
        self.assertIn("  <term #1>-notes/config.txt:1  ", problems[0])
        self.assertNotIn(TERM, problems[0])

    def test_a_private_term_on_the_line_of_a_secret_is_hidden_too(self):
        tree = self.tree({"config.txt": "zorbo token = %s\n" % fake_token()})
        problem = common.audit_tree(tree, [TERM], [])[0]
        self.assertIn("<term #1> token = ghp_...[40 chars]", problem)
        self.assertNotIn(TERM, problem)

    def test_a_long_list_is_cut_after_25_lines(self):
        tree = self.tree({"f%02d.sh" % i: "chmod 777 /tmp/data%d\n" % i for i in range(30)})
        lines = common.audit_tree(tree, [], [])[0].splitlines()
        self.assertEqual(lines[0], "30 finding(s) at medium or above in the files that would be committed:")
        self.assertEqual(len(lines), 1 + 25 + 1)
        self.assertTrue(lines[1].startswith("  [MEDIUM] EXEC-PERMS  f00.sh:1"))
        self.assertTrue(lines[25].startswith("  [MEDIUM] EXEC-PERMS  f24.sh:1"))
        self.assertEqual(lines[26], "  ... and 5 more")

    def test_exactly_25_findings_are_all_shown(self):
        tree = self.tree({"f%02d.sh" % i: "chmod 777 /tmp/data%d\n" % i for i in range(25)})
        lines = common.audit_tree(tree, [], [])[0].splitlines()
        self.assertEqual(len(lines), 1 + 25)
        self.assertNotIn("more", lines[-1])

    def test_a_file_that_could_not_be_scanned_blocks(self):
        tree = self.tree({"big.txt": "a" * 100, "small.txt": "ok\n"})
        with mock.patch.object(scanner_module, "MAX_FILE_BYTES", 10):
            problems = common.audit_tree(tree, [], [])
        self.assertEqual(sorted(problems), ["big.txt could not be scanned (larger than 0 MB)"])

    def test_the_name_of_a_file_that_could_not_be_scanned_is_masked(self):
        tree = self.tree({"zorbo-big.txt": "a" * 100})
        with mock.patch.object(scanner_module, "MAX_FILE_BYTES", 10):
            problems = common.audit_tree(tree, [TERM], [])
        self.assertIn("<term #1>-big.txt could not be scanned (larger than 0 MB)", problems)
        self.assertNotIn(TERM, "\n".join(problems))

    def test_a_symbolic_link_is_reported_as_not_scanned(self):
        tree = self.tree({"real.txt": "ok\n"})
        try:
            os.symlink(str(tree / "real.txt"), str(tree / "link.txt"))
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links cannot be created here")
        problems = common.audit_tree(tree, [], [])
        self.assertEqual(problems, ["link.txt could not be scanned (symlink (not followed))"])


@needs_git
class AuditIndexTests(GitCase):
    def audit(self, repo, terms=(), words=(), only=None):
        return common.audit_index(repo, self.env, list(terms), list(words), only)

    def test_an_empty_index_has_no_problems(self):
        self.assertEqual(self.audit(self.make_repo()), [])

    def test_a_clean_index_has_no_problems(self):
        repo = self.make_repo()
        self.stage(repo, {"README.md": "# Hello\n", "src/a.py": "x = 1\n"})
        self.assertEqual(self.audit(repo, [TERM]), [])

    def test_a_staged_secret_is_found_and_its_value_is_hidden(self):
        repo = self.make_repo()
        token = fake_token()
        self.stage(repo, {"config.txt": "token = %s\n" % token, "ok.txt": "hello\n"})
        problems = self.audit(repo)
        self.assertEqual(len(problems), 1)
        self.assertIn("[CRITICAL] SEC-GITHUB  config.txt:1  token = ghp_...[40 chars]", problems[0])
        self.assertNotIn(token, problems[0])

    def test_the_staged_content_is_checked_and_not_the_working_copy(self):
        repo = self.make_repo()
        self.stage(repo, {"a.txt": "clean\n"})
        write_files(repo, {"a.txt": "token = %s\n" % fake_token()})  # changed, but not staged
        self.assertEqual(self.audit(repo), [])
        self.git(repo, "add", "a.txt")
        self.assertEqual(len(self.audit(repo)), 1)

    def test_a_secret_that_was_staged_and_then_removed_from_the_working_copy_is_still_found(self):
        repo = self.make_repo()
        self.stage(repo, {"a.txt": "token = %s\n" % fake_token()})
        write_files(repo, {"a.txt": "clean now\n"})
        self.assertEqual(len(self.audit(repo)), 1)

    def test_only_the_wanted_paths_are_checked(self):
        repo = self.make_repo()
        self.stage(repo, {"bad.txt": "token = %s\n" % fake_token(), "good.txt": "hello\n"})
        self.assertEqual(self.audit(repo, only=["good.txt"]), [])
        self.assertEqual(len(self.audit(repo, only=["bad.txt"])), 1)
        self.assertEqual(len(self.audit(repo, only=["bad.txt", "good.txt"])), 1)

    def test_an_empty_list_of_wanted_paths_checks_nothing(self):
        repo = self.make_repo()
        self.stage(repo, {"bad.txt": "token = %s\n" % fake_token()})
        self.assertEqual(self.audit(repo, only=[]), [])

    def test_a_private_term_in_a_file_is_found_and_hidden(self):
        repo = self.make_repo()
        self.stage(repo, {"notes.md": "greetings, zorbo\n"})
        problems = self.audit(repo, [TERM])
        self.assertEqual(len(problems), 1)
        self.assertIn("PII-DENY-TERM  notes.md:1  greetings, <term #1>", problems[0])
        self.assertNotIn(TERM, problems[0])

    def test_a_private_term_in_a_file_name_is_found_and_hidden(self):
        repo = self.make_repo()
        self.stage(repo, {"notes/zorbo-draft.txt": "nothing private inside\n"})
        problems = self.audit(repo, [TERM])
        self.assertEqual(problems, ["a file name contains private term #1. Rename the file (the name is not shown "
                                    "here)"])

    def test_a_private_word_in_a_file_name_is_found_only_as_a_whole_word(self):
        repo = self.make_repo()
        self.stage(repo, {"joanne.txt": "x\n"})
        self.assertEqual(self.audit(repo, words=["ann"]), [])
        self.stage(repo, {"ann.txt": "x\n"})
        self.assertEqual(self.audit(repo, words=["ann"]),
                         ["a file name contains private term #1. Rename the file (the name is not shown here)"])

    def test_a_name_is_reported_once_per_term_however_many_files_match(self):
        repo = self.make_repo()
        self.stage(repo, {"zorbo-a.txt": "a\n", "zorbo-b.txt": "b\n"})
        self.assertEqual(len(self.audit(repo, [TERM])), 1)

    def test_a_symbolic_link_is_refused_and_the_other_files_are_still_checked(self):
        repo = self.make_repo()
        self.stage(repo, {"config.txt": "token = %s\n" % fake_token()})
        self.stage_link(repo, "link")
        problems = self.audit(repo)
        self.assertEqual(len(problems), 2)
        self.assertEqual(problems[0], "link is a symbolic link. Replace it with a normal file or remove it")
        self.assertIn("SEC-GITHUB", problems[1])

    def test_a_submodule_is_refused(self):
        repo = self.make_repo()
        self.stage_link(repo, "vendor/tool", "160000")
        self.assertEqual(self.audit(repo), ["vendor/tool is a submodule. Replace it with a normal file or remove it"])

    def test_the_name_of_a_refused_link_is_masked(self):
        repo = self.make_repo()
        self.stage_link(repo, "zorbo-link")
        problems = self.audit(repo, [TERM])
        self.assertEqual(problems[0], "<term #1>-link is a symbolic link. Replace it with a normal file or remove it")
        self.assertNotIn(TERM, "\n".join(problems))

    def test_a_link_outside_the_wanted_paths_is_not_reported(self):
        repo = self.make_repo()
        self.stage(repo, {"a.txt": "x\n"})
        self.stage_link(repo, "link")
        self.assertEqual(self.audit(repo, only=["a.txt"]), [])

    def test_a_folder_named_tests_is_left_out_of_the_generic_scan(self):
        repo = self.make_repo()
        self.stage(repo, {"tests/test_a.py": "x = '%s'\n" % fake_token()})
        self.assertEqual(self.audit(repo), [])

    def test_private_terms_are_still_found_in_the_tests_folder(self):
        repo = self.make_repo()
        self.stage(repo, {"tests/test_a.py": "name = 'zorbo'\n"})
        problems = self.audit(repo, [TERM])
        self.assertEqual(len(problems), 1)
        self.assertIn("tests/test_a.py:1", problems[0])

    def test_a_medium_finding_blocks_and_a_low_finding_does_not(self):
        repo = self.make_repo()
        self.stage(repo, {"README.md": "mail %s\n" % PERSONAL_EMAIL})
        self.assertEqual(self.audit(repo), [])
        self.stage(repo, {"setup.sh": "chmod 777 /tmp/data\n"})
        self.assertEqual(len(self.audit(repo)), 1)

    def test_a_file_that_could_not_be_scanned_blocks(self):
        repo = self.make_repo()
        self.stage(repo, {"big.txt": "a" * 100})
        with mock.patch.object(scanner_module, "MAX_FILE_BYTES", 10):
            self.assertEqual(self.audit(repo), ["big.txt could not be scanned (larger than 0 MB)"])

    def test_the_working_folder_is_left_as_it_was(self):
        repo = self.make_repo()
        self.stage(repo, {"a.txt": "x\n", "dir/b.txt": "y\n"})
        before = sorted(str(p.relative_to(repo)) for p in repo.rglob("*") if ".git" not in p.parts)
        self.audit(repo, [TERM])
        after = sorted(str(p.relative_to(repo)) for p in repo.rglob("*") if ".git" not in p.parts)
        self.assertEqual(after, before)

    def test_the_temporary_folder_is_removed_again(self):
        repo = self.make_repo()
        self.stage(repo, {"a.txt": "x\n"})
        used = []
        real = common.scratch_dir

        def spy(prefix="blockrap-"):
            manager = real(prefix)

            class Recorder:
                def __enter__(self_inner):
                    path = manager.__enter__()
                    used.append(path)
                    return path

                def __exit__(self_inner, *details):
                    return manager.__exit__(*details)

            return Recorder()

        with mock.patch.object(common, "scratch_dir", spy):
            self.audit(repo)
        self.assertEqual(len(used), 1)
        self.assertTrue(used[0].name.startswith("blockrap-check-"))
        self.assertFalse(used[0].exists())

    def test_a_separate_git_folder_and_work_tree_can_be_audited(self):
        stage = self.tmp / "stage"
        self.git(self.tmp, "init", "-q", str(stage))
        work = self.tmp / "work"
        write_files(work, {"a.txt": "ok\n", "b.txt": "token = %s\n" % fake_token()})
        gd = stage / ".git"
        common.git(["add", "--all"], work, self.env, git_dir=gd, work_tree=work)
        problems = common.audit_index(work, self.env, [], [], None, gd, work)
        self.assertEqual(len(problems), 1)
        self.assertIn("b.txt:1", problems[0])


if __name__ == "__main__":
    unittest.main()
