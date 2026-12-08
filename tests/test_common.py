"""Tests for scripts/_common.py, the checks behind the git hooks and the safe publish script.

All names, addresses and terms below are made up. The private term in these tests is the invented word "zorbo".
Tests that need git are skipped, with a message, when git is not installed.
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from scripts import _common as common
from tests.quickfail import QuickFailureCase
from tests.scripthelp import GIT_VERSION, HAVE_GIT, NOREPLY, REAL_EMAIL, ROOT, GitCase

needs_git = unittest.skipUnless(HAVE_GIT, "git is not installed")
TERM = "zorbo"
USER_PART = "@users.noreply.github.com"


def deny(*terms: str, words=()):
    return common.deny_patterns(list(terms), list(words))


class AddressPatternTests(QuickFailureCase):
    def test_no_reply_addresses_are_accepted_with_or_without_the_numeric_id(self):
        for address in (NOREPLY, "example-user" + USER_PART, "7+a" + USER_PART, "a" + USER_PART,
                        "12345+Example-User@USERS.NOREPLY.GITHUB.COM"):
            with self.subTest(address=address):
                self.assertTrue(common.NOREPLY.match(address))
                self.assertTrue(common.SAFE_EMAIL.match(address))

    def test_the_numeric_form_needs_the_id(self):
        self.assertTrue(common.ID_NOREPLY.match(NOREPLY))
        self.assertTrue(common.ID_NOREPLY.match("7+a" + USER_PART))
        self.assertIsNone(common.ID_NOREPLY.match("example-user" + USER_PART))
        self.assertIsNone(common.ID_NOREPLY.match("+example-user" + USER_PART))

    def test_other_addresses_are_refused_by_every_pattern(self):
        for address in (REAL_EMAIL, NOREPLY + ".example.org", "12345+example-user@" + "noreply.github.com",
                        "12345+example-user@users.noreply.example.com", "12345+" + USER_PART, USER_PART, "",
                        " " + NOREPLY, NOREPLY + " ", "x " + NOREPLY, "12345+" + "a" * 40 + USER_PART):
            for pattern in (common.NOREPLY, common.ID_NOREPLY, common.SAFE_EMAIL):
                with self.subTest(address=address, pattern=pattern.pattern[:24]):
                    self.assertIsNone(pattern.match(address))

    def test_a_user_name_may_have_up_to_39_characters(self):
        for pattern in (common.NOREPLY, common.ID_NOREPLY, common.SAFE_EMAIL):
            with self.subTest(pattern=pattern.pattern[:24]):
                self.assertTrue(pattern.match("12345+" + "a" * 39 + USER_PART))
                self.assertIsNone(pattern.match("12345+" + "a" * 40 + USER_PART))

    def test_a_user_name_cannot_start_or_end_with_a_hyphen(self):
        for address in ("12345+-user" + USER_PART, "12345+user-" + USER_PART, "-user" + USER_PART):
            with self.subTest(address=address):
                self.assertIsNone(common.NOREPLY.match(address))
                self.assertIsNone(common.ID_NOREPLY.match(address))

    def test_an_address_followed_by_a_line_break_is_refused(self):
        # A "$" at the end of a pattern also accepts an address that is followed by one line break.
        for pattern in (common.NOREPLY, common.ID_NOREPLY, common.SAFE_EMAIL):
            for ending in ("\n", "\r\n", " \n", "\n\n"):
                with self.subTest(pattern=pattern.pattern[:24], ending=repr(ending)):
                    self.assertIsNone(pattern.match(NOREPLY + ending))

    def test_the_anthropic_no_reply_address_is_safe_in_a_message_but_not_an_identity(self):
        self.assertTrue(common.SAFE_EMAIL.match("noreply@anthropic.com"))
        self.assertTrue(common.SAFE_EMAIL.match("NoReply@Anthropic.com"))
        self.assertIsNone(common.NOREPLY.match("noreply@anthropic.com"))
        self.assertIsNone(common.SAFE_EMAIL.match("noreply@anthropic.com.example.org"))
        self.assertIsNone(common.SAFE_EMAIL.match("other" + "@anthropic.com"))


class AddressFinderTests(QuickFailureCase):
    def test_addresses_are_picked_out_of_a_sentence(self):
        text = "Write to a.b+c@sub.example.org, or to <x@y.example>. Not this one: @handle or name@host"
        self.assertEqual([m.group(0) for m in common.EMAIL.finditer(text)], ["a.b+c@sub.example.org", "x@y.example"])

    def test_links_to_private_ai_chats_are_found(self):
        for text in ("see https://claude.ai/chat/abc", "https://chatgpt.com/c/1", "http://chat.openai.com/share/x",
                     "gemini.google.com/app/1", "CLAUDE.AI/code/session_1", "[log](https://claude.ai/code/s_01)"):
            with self.subTest(text=text):
                self.assertTrue(common.AI_CHAT_LINK.search(text))

    def test_a_plain_mention_of_a_site_is_not_a_link(self):
        for text in ("I used claude.ai to draft this", "claude.ai.", "chatgpt.com is a site", "notclaude.ai/x",
                     "https://claude.com/product"):
            with self.subTest(text=text):
                self.assertIsNone(common.AI_CHAT_LINK.search(text))


class HideEmailTests(QuickFailureCase):
    def test_the_local_part_is_hidden_and_the_domain_stays(self):
        self.assertEqual(common.hide_email(REAL_EMAIL), "***@example.com")

    def test_text_without_an_at_sign_is_hidden_completely(self):
        self.assertEqual(common.hide_email("nothing"), "***")

    def test_only_the_first_at_sign_splits(self):
        self.assertEqual(common.hide_email("a@b@c.example"), "***@b@c.example")


class CheckMessageTests(QuickFailureCase):
    def test_a_clean_message_has_no_problems(self):
        text = "Add the stair table\n\nCo-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>\n"
        self.assertEqual(common.check_message(text, ()), [])
        self.assertEqual(common.check_message("", ()), [])

    def test_private_terms_are_reported_by_line_and_number(self):
        text = "Fix things\n\nthanks to ZORBO for the idea\nand to Ann\n"
        problems = common.check_message(text, deny(TERM, words=["ann"]))
        self.assertEqual(problems, ["line 3 of the message contains private term #1",
                                    "line 4 of the message contains private term #2"])

    def test_two_terms_on_one_line_are_two_problems(self):
        problems = common.check_message("zorbo and plugh", deny(TERM, "plugh"))
        self.assertEqual(problems, ["line 1 of the message contains private term #1",
                                    "line 1 of the message contains private term #2"])

    def test_a_private_term_is_never_repeated_in_a_problem(self):
        problems = common.check_message("hello zorbo", deny(TERM))
        self.assertNotIn(TERM, "\n".join(problems))

    def test_a_personal_address_is_reported_with_the_name_part_hidden(self):
        problems = common.check_message("Subject\n\nmail me: real.person@example.com\n", ())
        self.assertEqual(len(problems), 1)
        self.assertIn("line 3 of the message has an e-mail address (***@example.com)", problems[0])
        self.assertNotIn("real.person", problems[0])

    def test_every_address_on_a_line_is_checked(self):
        text = "a@one.example.org and %s and b@two.example.org" % NOREPLY
        problems = common.check_message(text, ())
        self.assertEqual(len(problems), 2)
        self.assertIn("***@one.example.org", problems[0])
        self.assertIn("***@two.example.org", problems[1])

    def test_safe_addresses_are_allowed(self):
        for text in ("Co-Authored-By: Claude <noreply@anthropic.com>", "by " + NOREPLY, "by example-user" + USER_PART):
            with self.subTest(text=text):
                self.assertEqual(common.check_message(text, ()), [])

    def test_a_link_to_a_private_ai_chat_is_reported(self):
        problems = common.check_message("Subject\n\nSession: https://claude.ai/code/session_01ABC\n", ())
        self.assertEqual(len(problems), 1)
        self.assertIn("line 3 of the message links to a private AI chat", problems[0])
        self.assertNotIn("session_01ABC", problems[0])

    def test_a_plain_mention_of_a_site_is_fine(self):
        self.assertEqual(common.check_message("drafted with help from claude.ai", ()), [])

    def test_comment_lines_are_checked_too(self):
        # git keeps a line that starts with # when the message comes from -m or -F, as publish.py does
        for text in ("# zorbo heading", "Title\n\n#zorbo", "Title\n\n  # zorbo"):
            with self.subTest(text=text):
                self.assertTrue(common.check_message(text, deny(TERM)))
        problems = common.check_message("# mail real.person@example.com", ())
        self.assertEqual(len(problems), 1)
        self.assertTrue(common.check_message("# https://claude.ai/code/s_1", ()))

    def test_the_part_below_the_scissors_line_is_not_checked(self):
        # "git commit -v" puts the diff of the staged files below this line, and git removes it again
        text = ("Subject\n\n# Changes to be committed:\n" + common.SCISSORS + "\n"
                "# Do not modify or remove the line above.\n"
                "+mail real.person@example.com and zorbo\n")
        self.assertEqual(common.check_message(text, deny(TERM)), [])

    def test_the_scissors_line_is_the_one_git_itself_writes(self):
        # written out in full: the constant must stay equal to the line in git's own message template
        git_line = "# ------------------------ >8 ------------------------"
        self.assertEqual(common.SCISSORS, git_line)
        text = "Subject\n" + git_line + "\n+zorbo\n"
        self.assertEqual(common.check_message(text, deny(TERM)), [])

    def test_the_part_above_the_scissors_line_is_checked(self):
        text = "zorbo\n" + common.SCISSORS + "\nzorbo\n"
        self.assertEqual(common.check_message(text, deny(TERM)), ["line 1 of the message contains private term #1"])

    def test_the_scissors_line_may_end_with_spaces_but_must_be_complete(self):
        spaced = "Subject\n" + common.SCISSORS + "   \nzorbo\n"
        self.assertEqual(common.check_message(spaced, deny(TERM)), [])
        partial = "Subject\n# ------------------------ >8\nzorbo\n"
        self.assertEqual(len(common.check_message(partial, deny(TERM))), 1)

    def test_a_windows_line_ending_does_not_hide_a_term(self):
        problems = common.check_message("Subject\r\n\r\nzorbo\r\n", deny(TERM))
        self.assertEqual(problems, ["line 3 of the message contains private term #1"])


class FormatProblemsTests(QuickFailureCase):
    def test_problems_are_numbered_and_extra_lines_are_indented(self):
        text = common.format_problems("Title:", ["one", "two\nmore detail\nand more"])
        self.assertEqual(text, "Title:\n  1. one\n  2. two\n     more detail\n     and more\n")

    def test_no_problems_gives_the_title_only(self):
        self.assertEqual(common.format_problems("Title:", []), "Title:\n")

    def test_an_empty_problem_does_not_crash(self):
        self.assertEqual(common.format_problems("T", [""]), "T\n  1. \n")


class DenyPatternTests(QuickFailureCase):
    def test_terms_are_numbered_before_words(self):
        patterns = deny("alpha", "beta", words=["gamma"])
        self.assertEqual([n for n, _ in patterns], [1, 2, 3])
        self.assertEqual(common.mask("alpha beta gamma", patterns), "<term #1> <term #2> <term #3>")

    def test_matching_ignores_case(self):
        self.assertEqual(common.mask("ALPHA Alpha alpha", deny("alpha")), "<term #1> <term #1> <term #1>")

    def test_a_term_matches_inside_a_longer_word_but_a_word_does_not(self):
        self.assertEqual(common.mask("joanne", deny("ann")), "jo<term #1>e")
        self.assertEqual(common.mask("ann and joanne and ann.", deny(words=["ann"])),
                         "<term #1> and joanne and <term #1>.")

    def test_special_characters_are_taken_literally(self):
        self.assertEqual(common.mask("axb a.b", deny("a.b")), "axb <term #1>")

    def test_without_patterns_nothing_changes(self):
        self.assertEqual(common.mask("text", []), "text")

    def test_empty_terms_are_ignored(self):
        self.assertEqual([n for n, _ in deny("", "alpha")], [1])
        self.assertEqual(common.mask("alpha", deny("", "alpha")), "<term #1>")


class SpecialEntryTests(QuickFailureCase):
    def test_links_and_submodules_are_reported(self):
        entries = [("100644", "a.txt"), ("120000", "link"), ("160000", "sub"), ("100755", "run.sh")]
        self.assertEqual(common.special_entries(entries), [
            "link is a symbolic link. Replace it with a normal file or remove it",
            "sub is a submodule. Replace it with a normal file or remove it"])

    def test_plain_files_are_fine(self):
        self.assertEqual(common.special_entries([("100644", "a"), ("100755", "b")]), [])

    def test_names_in_the_messages_are_masked(self):
        problems = common.special_entries([("120000", "zorbo-link")], deny(TERM))
        self.assertEqual(problems, ["<term #1>-link is a symbolic link. Replace it with a normal file or remove it"])


class EnvironmentTests(GitCase):
    def test_the_isolated_environment_points_home_at_the_given_folder(self):
        env = common.isolated_env(self.home)
        for key in ("HOME", "USERPROFILE", "XDG_CONFIG_HOME"):
            self.assertEqual(env[key], str(self.home))
        self.assertEqual(env["GIT_CONFIG_NOSYSTEM"], "1")
        self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")

    def test_the_isolated_environment_drops_every_git_variable_of_the_caller(self):
        caller = {"GIT_AUTHOR_EMAIL": REAL_EMAIL, "GIT_DIR": "/elsewhere", "GIT_SSH_COMMAND": "ssh -i key"}
        with mock.patch.dict(os.environ, caller):
            env = common.isolated_env(self.home)
        self.assertEqual(sorted(k for k in env if k.startswith("GIT_")),
                         ["GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_KEY_1", "GIT_CONFIG_NOSYSTEM",
                          "GIT_CONFIG_VALUE_0", "GIT_CONFIG_VALUE_1", "GIT_TERMINAL_PROMPT"])

    def test_the_isolated_environment_switches_off_the_background_work_of_git(self):
        # after "git commit", git starts "git maintenance run --auto" in the background; it holds a lock file in
        # the repository for a moment, and a folder that is removed at that moment cannot be removed
        env = common.isolated_env(self.home)
        self.assertEqual(env["GIT_CONFIG_COUNT"], "2")
        settings = {env["GIT_CONFIG_KEY_0"]: env["GIT_CONFIG_VALUE_0"], env["GIT_CONFIG_KEY_1"]: env["GIT_CONFIG_VALUE_1"]}
        self.assertEqual(settings, {"maintenance.auto": "false", "gc.auto": "0"})

    @unittest.skipUnless(GIT_VERSION >= (2, 31), "git reads settings from the environment since version 2.31")
    def test_git_reads_those_settings_from_the_isolated_environment(self):
        repo = self.make_repo()
        self.assertEqual(self.git(repo, "config", "--get", "maintenance.auto").stdout.strip(), "false")
        self.assertEqual(self.git(repo, "config", "--get", "gc.auto").stdout.strip(), "0")

    @unittest.skipUnless(GIT_VERSION >= (2, 31), "git reads settings from the environment since version 2.31")
    def test_a_commit_starts_no_maintenance_in_the_background(self):
        # without the two settings, git 2.43 traces "git maintenance run --auto --quiet" after every commit
        repo = self.make_repo()
        self.stage(repo, {"a.txt": "x"})
        done = common.git(["commit", "-q", "-m", "x"], repo, dict(self.env, GIT_TRACE="1"))
        self.assertNotIn("maintenance", done.stderr)

    def test_the_isolated_environment_keeps_the_other_variables(self):
        with mock.patch.dict(os.environ, {"PATH": "/some/bin", "BLOCKRAP_TEST_VALUE": "kept"}):
            env = common.isolated_env(self.home)
        self.assertEqual(env["PATH"], "/some/bin")
        self.assertEqual(env["BLOCKRAP_TEST_VALUE"], "kept")

    def test_the_caller_environment_keeps_credentials_but_not_repository_variables(self):
        repo_vars = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
                     "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")
        extra = {name: "x" for name in repo_vars}
        extra.update({"GIT_ASKPASS": "/helper", "SSH_AUTH_SOCK": "/sock"})
        with mock.patch.dict(os.environ, extra):
            env = common.caller_env()
        for name in repo_vars:
            with self.subTest(name=name):
                self.assertNotIn(name, env)
        self.assertEqual(env["GIT_ASKPASS"], "/helper")
        self.assertEqual(env["SSH_AUTH_SOCK"], "/sock")

    def test_process_env_swaps_the_environment_and_puts_it_back(self):
        before = dict(os.environ)
        with common.process_env({"ONLY_THIS": "1"}):
            self.assertEqual(dict(os.environ), {"ONLY_THIS": "1"})
        self.assertEqual(dict(os.environ), before)

    def test_process_env_puts_it_back_after_an_error(self):
        before = dict(os.environ)
        with self.assertRaises(RuntimeError):
            with common.process_env({"ONLY_THIS": "1"}):
                raise RuntimeError("boom")
        self.assertEqual(dict(os.environ), before)


class GitRunnerTests(GitCase):
    def fake_run(self, code=0, out="", err=""):
        return mock.patch.object(common.subprocess, "run",
                                 return_value=subprocess.CompletedProcess(["git"], code, stdout=out, stderr=err))

    def test_git_is_started_without_a_shell_in_the_given_folder(self):
        with self.fake_run(out="done") as run:
            result = common.git(["status", "-s"], self.tmp, {"A": "b"}, input_text="in")
        self.assertEqual(result.stdout, "done")
        self.assertEqual(run.call_args[0][0], ["git", "status", "-s"])
        options = run.call_args[1]
        self.assertIs(options["shell"], False)
        self.assertEqual(options["cwd"], str(self.tmp))
        self.assertEqual(options["env"], {"A": "b"})
        self.assertEqual(options["input"], "in")
        self.assertEqual(options["encoding"], "utf-8")

    def test_the_git_folder_and_the_work_tree_come_before_the_command(self):
        with self.fake_run() as run:
            common.git(["add", "x"], self.tmp, git_dir=Path("gd"), work_tree=Path("wt"))
        self.assertEqual(run.call_args[0][0], ["git", "--git-dir", "gd", "--work-tree", "wt", "add", "x"])
        with self.fake_run() as run:
            common.git(["add", "x"], self.tmp, git_dir=Path("gd"))
        self.assertEqual(run.call_args[0][0], ["git", "--git-dir", "gd", "add", "x"])

    def test_a_failing_command_raises_with_the_first_line_of_the_message(self):
        with self.fake_run(128, err="fatal: not a git repository\nsecond line\n"):
            with self.assertRaises(common.GitError) as caught:
                common.git(["status", "-s"], self.tmp)
        self.assertEqual(str(caught.exception), "git status failed: fatal: not a git repository")

    def test_the_standard_output_is_used_when_there_is_no_error_text(self):
        with self.fake_run(1, out="problem here\n"):
            with self.assertRaises(common.GitError) as caught:
                common.git(["diff"], self.tmp)
        self.assertEqual(str(caught.exception), "git diff failed: problem here")

    def test_a_failure_without_any_text_says_so(self):
        with self.fake_run(1):
            with self.assertRaises(common.GitError) as caught:
                common.git(["diff"], self.tmp)
        self.assertEqual(str(caught.exception), "git diff failed: no message")
        with self.fake_run(1):
            with self.assertRaises(common.GitError) as caught:
                common.git([], self.tmp)
        self.assertEqual(str(caught.exception), "git  failed: no message")

    def test_check_false_returns_the_failed_result(self):
        with self.fake_run(1, err="nope"):
            result = common.git(["diff"], self.tmp, check=False)
        self.assertEqual(result.returncode, 1)

    def test_a_missing_git_program_gives_a_clear_error(self):
        with mock.patch.object(common.subprocess, "run", side_effect=FileNotFoundError("git")):
            with self.assertRaises(common.GitError) as caught:
                common.git(["status"], self.tmp)
        self.assertEqual(str(caught.exception), "git was not found. Install git and try again.")

    @needs_git
    def test_real_git_runs_and_returns_its_output(self):
        self.assertTrue(common.git(["--version"], self.tmp, self.env).stdout.startswith("git version"))

    @needs_git
    def test_real_git_failures_raise_git_error(self):
        with self.assertRaises(common.GitError) as caught:
            common.git(["rev-parse", "--show-toplevel"], self.tmp, self.env)
        self.assertTrue(str(caught.exception).startswith("git rev-parse failed: "))

    @needs_git
    def test_the_top_folder_is_found_from_a_subfolder(self):
        repo = self.make_repo()
        sub = repo / "a" / "b"
        sub.mkdir(parents=True)
        self.assertEqual(common.repo_top(sub, self.env).resolve(), repo.resolve())

    @needs_git
    def test_there_is_no_top_folder_outside_a_repository(self):
        with self.assertRaises(common.GitError):
            common.repo_top(self.tmp, self.env)


class RemoveTreeTests(GitCase):
    def test_a_folder_with_files_is_removed(self):
        folder = self.tmp / "tree"
        (folder / "a" / "b").mkdir(parents=True)
        (folder / "a" / "b" / "f.txt").write_text("x", encoding="utf-8")
        common.remove_tree(folder)
        self.assertFalse(folder.exists())

    def test_the_retry_makes_the_target_writable_and_runs_the_function_again(self):
        target = self.tmp / "read-only.txt"
        target.write_text("x", encoding="utf-8")
        os.chmod(str(target), stat.S_IREAD)
        calls = []
        common._retry_writable(calls.append, str(target), None)
        self.assertEqual(calls, [str(target)])
        self.assertTrue(os.stat(str(target)).st_mode & stat.S_IWRITE)

    def test_the_retry_does_nothing_for_a_path_that_is_gone(self):
        # a program that was still running in the folder can remove a file while the folder is being removed
        calls = []
        common._retry_writable(calls.append, str(self.tmp / "gone.txt"), None)
        self.assertEqual(calls, [])

    @unittest.skipIf(os.name == "nt", "Windows has no owner permission bits for folders")
    def test_the_retry_gives_a_folder_the_right_to_be_read_and_entered(self):
        # a folder that can only be written cannot be listed, so rmtree could not empty it
        folder = self.tmp / "closed"
        folder.mkdir()
        os.chmod(str(folder), stat.S_IREAD)
        calls = []
        common._retry_writable(calls.append, str(folder), None)
        self.assertEqual(calls, [str(folder)])
        self.assertEqual(stat.S_IMODE(os.stat(str(folder)).st_mode) & stat.S_IRWXU, stat.S_IRWXU)

    @needs_git
    def test_a_repository_with_read_only_objects_is_removed(self):
        repo = self.make_repo("victim")
        self.stage(repo, {"a.txt": "hello"})
        self.git(repo, "commit", "-q", "-m", "x")
        common.remove_tree(repo)
        self.assertFalse(repo.exists())

    def test_the_scratch_folder_exists_inside_the_block_and_is_gone_after_it(self):
        with common.scratch_dir("blockrap-test-") as path:
            self.assertTrue(path.is_dir())
            self.assertTrue(path.name.startswith("blockrap-test-"))
            (path / "f.txt").write_text("x", encoding="utf-8")
        self.assertFalse(path.exists())

    def test_the_scratch_folder_is_removed_after_an_error_too(self):
        with self.assertRaises(RuntimeError):
            with common.scratch_dir() as path:
                raise RuntimeError("boom")
        self.assertFalse(path.exists())
        self.assertTrue(path.name.startswith("blockrap-"))


class TermsFileTests(GitCase):
    def project(self, template=None) -> Path:
        project = self.tmp / "project"
        project.mkdir(exist_ok=True)
        if template is not None:
            (project / common.TEMPLATE_NAME).write_text(template, encoding="utf-8")
        return project

    def raw(self, data: bytes, name="terms.txt") -> Path:
        folder = self.tmp / "private"
        folder.mkdir(exist_ok=True)
        path = folder / name
        path.write_bytes(data)
        return path

    def test_the_terms_and_the_whole_words_are_split_by_load_terms(self):
        path = self.terms_file("# comment", "", "alpha beta", "w:ann", "  w:  bob  ", "w:", "Gamma")
        self.assertEqual(common.load_terms(path), (["alpha beta", "Gamma"], ["ann", "bob"]))

    def test_the_template_words_are_found_in_lower_case(self):
        project = self.project("# example\nExample-One\nw:Example-Two\n")
        self.assertEqual(common.template_terms(project), {"example-one", "example-two"})

    def test_a_project_without_a_template_has_no_example_words(self):
        self.assertEqual(common.template_terms(self.project()), set())

    def test_a_good_file_has_no_problems(self):
        self.assertEqual(common.check_terms_file(self.terms_file("zorbo", "w:ann"), self.project("Example-One\n")), [])

    def test_a_missing_file_is_reported(self):
        problems = common.check_terms_file(self.tmp / "none.txt", self.project())
        self.assertEqual(problems, ["the private-terms file does not exist. Check the path you gave"])

    def test_a_folder_is_not_a_terms_file(self):
        problems = common.check_terms_file(self.tmp, self.project())
        self.assertEqual(problems, ["the private-terms file does not exist. Check the path you gave"])

    def test_a_file_inside_the_project_is_refused(self):
        project = self.project()
        inside = project / "notes" / "terms.txt"
        inside.parent.mkdir()
        inside.write_text("zorbo\n", encoding="utf-8")
        problems = common.check_terms_file(inside, project)
        self.assertEqual(len(problems), 1)
        self.assertIn("is inside the project folder", problems[0])

    def test_a_file_next_to_the_project_is_fine(self):
        project = self.project()
        beside = self.tmp / "project-terms.txt"
        beside.write_text("zorbo\n", encoding="utf-8")
        self.assertEqual(common.check_terms_file(beside, project), [])

    def test_a_file_that_is_not_utf8_cannot_be_read(self):
        problems = common.check_terms_file(self.raw(b"\xff\xfez\x00o\x00"), self.project())
        self.assertEqual(problems, ["the private-terms file cannot be read (UnicodeDecodeError). Save it as UTF-8 text"])

    def test_both_problems_are_reported_for_an_unreadable_file_inside_the_project(self):
        project = self.project()
        bad = project / "terms.txt"
        bad.write_bytes(b"\xff\xfe\x00")
        problems = common.check_terms_file(bad, project)
        self.assertEqual(len(problems), 2)
        self.assertIn("inside the project folder", problems[0])
        self.assertIn("cannot be read", problems[1])

    def test_a_file_with_only_comments_has_no_terms(self):
        problems = common.check_terms_file(self.terms_file("# nothing", "", "   "), self.project())
        self.assertEqual(len(problems), 1)
        self.assertIn("has no terms", problems[0])

    def test_words_that_are_still_from_the_template_are_reported(self):
        project = self.project("# example\nExample-One\nw:Example-Two\n")
        problems = common.check_terms_file(self.terms_file("EXAMPLE-ONE", "w:example-two", "zorbo"), project)
        self.assertEqual(len(problems), 1)
        self.assertIn("still has 2 example word(s) from .privacy-terms.example", problems[0])

    def test_one_example_word_among_real_ones_is_counted_once(self):
        project = self.project("Example-One\n")
        problems = common.check_terms_file(self.terms_file("zorbo", "example-one"), project)
        self.assertEqual(len(problems), 1)
        self.assertIn("still has 1 example word(s)", problems[0])

    def test_example_words_are_not_checked_when_the_project_has_no_template(self):
        self.assertEqual(common.check_terms_file(self.terms_file("example-one"), self.project()), [])

    def test_the_real_template_is_recognised_as_not_edited(self):
        copy = self.tmp / "private" / "copy.txt"
        copy.parent.mkdir()
        shutil.copy(str(ROOT / common.TEMPLATE_NAME), str(copy))
        problems = common.check_terms_file(copy, ROOT)
        self.assertEqual(len(problems), 1)
        self.assertIn("example word(s)", problems[0])

    def test_a_byte_order_mark_at_the_start_is_ignored(self):
        path = self.raw(b"\xef\xbb\xbfzorbo\n")
        self.assertEqual(common.load_terms(path), (["zorbo"], []))
        self.assertEqual(common.check_terms_file(path, self.project()), [])


if __name__ == "__main__":
    unittest.main()
