"""Tests for the git hooks: scripts/precommit.py (the checks), scripts/install_hooks.py (the installer), and the two
working together in real commits.

The in-process tests run main() of the scripts inside a throw-away repository. The end-to-end tests copy the real
scripts into a throw-away project, install the hooks there with the real installer, and run real "git commit"
commands. git runs with no global or system settings. All names, addresses and terms are made up ("zorbo" is the
private term).
"""
from __future__ import annotations

import contextlib
import io
import os
import shlex
import shutil
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from scripts import _common as common
from scripts import install_hooks, precommit
from tests.quickfail import QuickFailureCase
from tests.scripthelp import HAVE_GIT, NOREPLY, REAL_EMAIL, GitCase, capture, copy_tooling, fake_token, run, write_files

needs_git = unittest.skipUnless(HAVE_GIT, "git is not installed")
TERM = "zorbo"
POSIX = os.name == "posix"
BLOCKED_COMMIT = "Blocked: this commit would not be private enough.\n"
BLOCKED_MESSAGE = "Blocked: this commit message would not be private enough.\n"
NOTHING_COMMITTED = "Nothing was committed. Fix the problems above and commit again.\n"


@needs_git
class FindTermsFileTests(GitCase):
    def find(self, option=None):
        repo = self.tmp / "project"
        if not repo.exists():
            repo = self.make_repo()
        with self.inside(repo):
            return precommit.find_terms_file(option, repo)

    def test_nothing_is_found_when_nothing_is_set(self):
        self.assertIsNone(self.find())

    def test_the_option_comes_first(self):
        repo = self.make_repo()
        self.git(repo, "config", "--local", precommit.CONFIG_KEY, "from-config.txt")
        self.env[precommit.ENV_VAR] = "from-env.txt"
        self.assertEqual(self.find("from-option.txt"), Path("from-option.txt"))

    def test_the_environment_variable_comes_second(self):
        repo = self.make_repo()
        self.git(repo, "config", "--local", precommit.CONFIG_KEY, "from-config.txt")
        self.env[precommit.ENV_VAR] = "from-env.txt"
        self.assertEqual(self.find(), Path("from-env.txt"))

    def test_the_git_setting_comes_last(self):
        repo = self.make_repo()
        self.git(repo, "config", "--local", precommit.CONFIG_KEY, "from-config.txt")
        self.assertEqual(self.find(), Path("from-config.txt"))

    def test_an_empty_environment_variable_is_ignored(self):
        repo = self.make_repo()
        self.git(repo, "config", "--local", precommit.CONFIG_KEY, "from-config.txt")
        self.env[precommit.ENV_VAR] = ""
        self.assertEqual(self.find(), Path("from-config.txt"))

    def test_a_home_folder_mark_is_expanded(self):
        self.assertEqual(self.find("~/terms.txt"), self.home / "terms.txt")

    def test_the_variable_and_the_git_setting_have_the_names_the_documents_give(self):
        # written out in full: people set these names by hand, so the code must not rename them
        repo = self.make_repo()
        self.git(repo, "config", "--local", "blockrap.privacyTerms", "from-config.txt")
        self.assertEqual(self.find(), Path("from-config.txt"))
        self.env["BLOCKRAP_PRIVACY_TERMS"] = "from-env.txt"
        self.assertEqual(self.find(), Path("from-env.txt"))


@needs_git
class PrivateTermsTests(GitCase):
    def terms(self, option):
        repo = self.tmp / "project"
        if not repo.exists():
            repo = self.make_repo()
        with self.inside(repo):
            return precommit.private_terms(option, repo)

    def test_without_a_file_there_is_a_warning_and_no_terms(self):
        self.assertEqual(self.terms(None), ([], [], [], [precommit.NO_TERMS_WARNING]))

    def test_a_good_file_gives_its_terms_and_words(self):
        path = self.terms_file("zorbo", "w:ann")
        self.assertEqual(self.terms(str(path)), (["zorbo"], ["ann"], [], []))

    def test_a_file_that_cannot_be_used_is_a_problem_and_not_a_warning(self):
        terms, words, problems, warnings = self.terms(str(self.tmp / "missing.txt"))
        self.assertEqual((terms, words, warnings), ([], [], []))
        self.assertEqual(problems, ["private-terms file: the private-terms file does not exist. Check the path you gave"])


@needs_git
class PreCommitTests(GitCase):
    def staged_repo(self, files, email=NOREPLY):
        repo = self.make_repo(email=email)
        self.stage(repo, files)
        return repo

    def run_hook(self, repo, *argv):
        with self.inside(repo):
            return capture(precommit.main, ["pre-commit"] + list(argv))

    def with_terms(self, *terms):
        return ["--deny-file", str(self.terms_file(*terms))]

    def test_a_clean_commit_passes_but_warns_that_no_terms_file_is_set(self):
        repo = self.staged_repo({"README.md": "# Hello\n"})
        code, out, err = self.run_hook(repo)
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(err, "warning: " + precommit.NO_TERMS_WARNING + "\n")

    def test_with_a_terms_file_there_is_no_warning(self):
        repo = self.staged_repo({"README.md": "# Hello\n"})
        self.assertEqual(self.run_hook(repo, *self.with_terms("plugh")), (0, "", ""))

    def test_a_personal_address_blocks(self):
        repo = self.staged_repo({"README.md": "# Hello\n"}, email=REAL_EMAIL)
        code, out, err = self.run_hook(repo, *self.with_terms("plugh"))
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith(BLOCKED_COMMIT + "  1. the e-mail address used as author and committer of "
                                       "this commit (***@example.com) is not a GitHub no-reply address."))
        self.assertTrue(err.endswith(NOTHING_COMMITTED))
        self.assertNotIn("real.person", err)

    def test_a_staged_secret_blocks_and_is_not_shown(self):
        repo = self.staged_repo({"config.txt": "token = %s\n" % fake_token()})
        code, out, err = self.run_hook(repo, *self.with_terms("plugh"))
        self.assertEqual(code, 1)
        self.assertIn("SEC-GITHUB  config.txt:1  token = ghp_...[40 chars]", err)
        self.assertNotIn(fake_token(), out + err)

    def test_the_problems_are_numbered_identity_first(self):
        repo = self.staged_repo({"config.txt": "token = %s\n" % fake_token()}, email=REAL_EMAIL)
        code, _, err = self.run_hook(repo, *self.with_terms("plugh"))
        self.assertEqual(code, 1)
        self.assertIn("\n  1. the e-mail address used as", err)
        self.assertIn("\n  2. 1 finding(s) at medium or above", err)

    def test_a_private_term_blocks_and_is_never_printed(self):
        repo = self.staged_repo({"notes.md": "hello zorbo\n"})
        code, out, err = self.run_hook(repo, *self.with_terms(TERM))
        self.assertEqual(code, 1)
        self.assertIn("PII-DENY-TERM  notes.md:1  hello <term #1>", err)
        self.assertNotIn(TERM, out + err)

    def test_a_private_term_in_a_file_name_blocks_and_is_never_printed(self):
        repo = self.staged_repo({"zorbo.txt": "nothing\n"})
        code, out, err = self.run_hook(repo, *self.with_terms(TERM))
        self.assertEqual(code, 1)
        self.assertIn("a file name contains private term #1", err)
        self.assertNotIn(TERM, out + err)

    def test_a_staged_link_blocks(self):
        repo = self.staged_repo({"a.txt": "x\n"})
        self.stage_link(repo, "link")
        code, _, err = self.run_hook(repo, *self.with_terms("plugh"))
        self.assertEqual(code, 1)
        self.assertIn("link is a symbolic link", err)

    def test_files_that_are_not_staged_are_ignored(self):
        repo = self.staged_repo({"a.txt": "clean\n"})
        write_files(repo, {"new.txt": "token = %s\n" % fake_token()})  # not added
        write_files(repo, {"a.txt": "token = %s\n" % fake_token()})  # changed, not staged
        self.assertEqual(self.run_hook(repo, *self.with_terms("plugh")), (0, "", ""))

    def test_only_the_files_of_this_commit_are_checked(self):
        repo = self.make_repo()
        self.stage(repo, {"old.txt": "token = %s\n" % fake_token()})
        self.git(repo, "commit", "-q", "-m", "an old commit, made without the hooks")
        self.stage(repo, {"new.txt": "clean\n"})
        self.assertEqual(self.run_hook(repo, *self.with_terms("plugh")), (0, "", ""))

    def test_a_folder_that_is_not_a_repository_blocks_with_a_clear_message(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        code, out, err = self.run_hook(plain)
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("The privacy check could not run (GitError: git rev-parse failed: "))
        self.assertTrue(err.endswith("The commit is blocked.\n"))

    def test_a_failure_inside_the_check_blocks_and_hides_private_terms(self):
        repo = self.staged_repo({"a.txt": "x\n"})
        with mock.patch.object(precommit, "check_staged", side_effect=RuntimeError("cannot read /x/zorbo/file")):
            code, out, err = self.run_hook(repo, *self.with_terms(TERM))
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "The privacy check could not run (RuntimeError: cannot read /x/<term #1>/file). "
                              "The commit is blocked.\n")

    def test_a_file_error_shows_the_reason_but_not_the_file_name(self):
        repo = self.staged_repo({"a.txt": "x\n"})
        problem = FileNotFoundError(2, "No such file or directory", "/secret/zorbo.txt")
        with mock.patch.object(precommit, "check_staged", side_effect=problem):
            code, _, err = self.run_hook(repo, *self.with_terms("plugh"))
        self.assertEqual(code, 2)
        self.assertEqual(err, "The privacy check could not run (FileNotFoundError: No such file or directory). "
                              "The commit is blocked.\n")

    def test_a_terms_file_that_cannot_be_used_blocks(self):
        repo = self.staged_repo({"a.txt": "x\n"})
        code, out, err = self.run_hook(repo, "--deny-file", str(self.tmp / "missing.txt"))
        self.assertEqual((code, out), (1, ""))
        self.assertIn(BLOCKED_COMMIT + "  1. private-terms file: the private-terms file does not exist.", err)

    def test_a_terms_file_inside_the_project_blocks(self):
        repo = self.staged_repo({"a.txt": "x\n"})
        write_files(repo, {"my-terms.txt": "plugh\n"})
        code, _, err = self.run_hook(repo, "--deny-file", str(repo / "my-terms.txt"))
        self.assertEqual(code, 1)
        self.assertIn("is inside the project folder", err)

    def test_the_terms_file_is_found_through_the_environment_variable(self):
        repo = self.staged_repo({"notes.md": "hello zorbo\n"})
        self.env[precommit.ENV_VAR] = str(self.terms_file(TERM))
        code, out, err = self.run_hook(repo)
        self.assertEqual(code, 1)
        self.assertNotIn("warning:", err)
        self.assertNotIn(TERM, out + err)

    def test_the_terms_file_is_found_through_the_git_setting(self):
        repo = self.staged_repo({"notes.md": "hello zorbo\n"})
        self.git(repo, "config", "--local", precommit.CONFIG_KEY, str(self.terms_file(TERM)))
        code, out, err = self.run_hook(repo)
        self.assertEqual(code, 1)
        self.assertNotIn("warning:", err)
        self.assertNotIn(TERM, out + err)

    def test_an_unknown_mode_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                precommit.main(["post-commit"])
        self.assertEqual(caught.exception.code, 2)

    def test_the_message_mode_needs_a_file(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                precommit.main(["commit-msg"])
        self.assertEqual(caught.exception.code, 2)


@needs_git
class CommitMessageHookTests(GitCase):
    def message(self, text="", raw=None, name="msg.txt") -> Path:
        path = self.tmp / name
        path.write_bytes(raw if raw is not None else text.encode("utf-8"))
        return path

    def run_hook(self, repo, path, *argv):
        with self.inside(repo):
            return capture(precommit.main, ["commit-msg", str(path)] + list(argv))

    def setUp(self):
        super().setUp()
        self.repo = self.make_repo()
        self.terms = ["--deny-file", str(self.terms_file(TERM))]

    def test_a_clean_message_passes(self):
        text = "Add the stair table\n\nCo-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>\n"
        self.assertEqual(self.run_hook(self.repo, self.message(text), *self.terms), (0, "", ""))

    def test_a_clean_message_without_a_terms_file_warns(self):
        code, out, err = self.run_hook(self.repo, self.message("Add a file\n"))
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(err, "warning: " + precommit.NO_TERMS_WARNING + "\n")

    def test_a_personal_address_in_the_message_blocks(self):
        code, out, err = self.run_hook(self.repo, self.message("Subject\n\nask real.person@example.com\n"), *self.terms)
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith(BLOCKED_MESSAGE + "  1. line 3 of the message has an e-mail address "
                                       "(***@example.com)."))
        self.assertTrue(err.endswith(NOTHING_COMMITTED))
        self.assertNotIn("real.person", err)

    def test_a_link_to_a_private_chat_blocks(self):
        text = "Subject\n\nhttps://claude.ai/code/session_01ABC\n"
        code, _, err = self.run_hook(self.repo, self.message(text), *self.terms)
        self.assertEqual(code, 1)
        self.assertIn("line 3 of the message links to a private AI chat", err)
        self.assertNotIn("session_01ABC", err)

    def test_a_private_term_blocks_and_is_never_printed(self):
        code, out, err = self.run_hook(self.repo, self.message("thanks, Zorbo\n"), *self.terms)
        self.assertEqual(code, 1)
        self.assertIn("line 1 of the message contains private term #1", err)
        self.assertNotIn(TERM, (out + err).lower())

    def test_a_comment_line_is_checked_too(self):
        code, _, err = self.run_hook(self.repo, self.message("Subject\n\n# zorbo\n"), *self.terms)
        self.assertEqual(code, 1)
        self.assertIn("line 3 of the message contains private term #1", err)

    def test_the_diff_below_the_scissors_line_is_not_checked(self):
        text = "Subject\n\n%s\n+hello zorbo and real.person@example.com\n" % common.SCISSORS
        self.assertEqual(self.run_hook(self.repo, self.message(text), *self.terms), (0, "", ""))

    def test_text_that_is_not_utf8_is_still_checked(self):
        code, _, err = self.run_hook(self.repo, self.message(raw=b"Subject\n\n\xff\xfe zorbo\n"), *self.terms)
        self.assertEqual(code, 1)
        self.assertIn("line 3 of the message contains private term #1", err)

    def test_the_staged_files_are_not_looked_at_in_this_mode(self):
        self.stage(self.repo, {"config.txt": "token = %s\n" % fake_token()})
        self.assertEqual(self.run_hook(self.repo, self.message("Add a file\n"), *self.terms), (0, "", ""))

    def test_a_relative_path_is_read_from_the_current_folder(self):
        write_files(self.repo, {"msg.txt": "hello zorbo\n"})
        with self.inside(self.repo):
            code, _, _ = capture(precommit.main, ["commit-msg", "msg.txt"] + self.terms)
        self.assertEqual(code, 1)

    def test_a_message_file_that_does_not_exist_blocks(self):
        code, out, err = self.run_hook(self.repo, self.tmp / "missing.txt", *self.terms)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "The privacy check could not run (FileNotFoundError: No such file or directory). "
                              "The commit is blocked.\n")

    def test_a_folder_that_is_not_a_repository_blocks(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        code, _, err = self.run_hook(plain, self.message("Add a file\n"), *self.terms)
        self.assertEqual(code, 2)
        self.assertIn("The privacy check could not run (GitError:", err)


class HookTextTests(QuickFailureCase):
    def python_line(self, python):
        lines = [ln for ln in install_hooks.hook_text("pre-commit", python).splitlines() if ln.startswith("PY=")]
        self.assertEqual(len(lines), 1)
        return lines[0]

    def test_the_text_starts_like_a_shell_script_with_the_marker(self):
        text = install_hooks.hook_text("pre-commit", "/usr/bin/python3")
        self.assertTrue(text.startswith("#!/bin/sh\n" + install_hooks.MARKER + "\n"))
        # written out in full: hooks that are installed already carry exactly this line, and the installer
        # only recognises its own hooks by it
        self.assertTrue(text.startswith("#!/bin/sh\n# blockrap-managed-hook\n"))

    def test_the_name_of_the_hook_is_passed_to_the_check(self):
        for name in install_hooks.HOOK_NAMES:
            with self.subTest(name=name):
                text = install_hooks.hook_text(name, "/usr/bin/python3")
                self.assertIn('exec "$PY" -I "$CHECK" %s "$@"\n' % name, text)

    def test_the_hooks_are_called_pre_commit_and_commit_msg(self):
        self.assertEqual(install_hooks.HOOK_NAMES, ("pre-commit", "commit-msg"))

    def test_a_safe_path_is_written_as_it_is(self):
        self.assertEqual(self.python_line("/usr/bin/python3"), "PY=/usr/bin/python3")

    def test_an_empty_interpreter_falls_back_to_python3(self):
        self.assertEqual(self.python_line(""), "PY=python3")

    def test_unusual_paths_are_quoted_so_that_the_shell_reads_them_back_unchanged(self):
        for python in ("/path with space/python", "it's/python", "/tmp/a$(touch pwned)/python", "/tmp/`id`/python",
                       "C:\\Python 3\\python.exe", 'a"b/python', "semi;colon/python"):
            with self.subTest(python=python):
                self.assertEqual(shlex.split(self.python_line(python)), ["PY=" + python])

    def test_a_hook_without_a_python_blocks_the_commit_and_one_without_the_check_does_not(self):
        text = install_hooks.hook_text("pre-commit", "/usr/bin/python3")
        self.assertIn('echo "blockrap hook: Python was not found. The commit is blocked." >&2\n  exit 2', text)
        self.assertIn("scripts/precommit.py is missing, so no privacy check was run.\" >&2\n  exit 0", text)

    @unittest.skipUnless(shutil.which("sh"), "sh is not installed")
    def test_the_shell_accepts_the_text(self):
        for python in ("/usr/bin/python3", "/a b/python", "it's/python", ""):
            with self.subTest(python=python):
                done = subprocess.run(["sh", "-n"], input=install_hooks.hook_text("commit-msg", python),
                                      capture_output=True, text=True)
                self.assertEqual((done.returncode, done.stderr), (0, ""))


@needs_git
class InstallHooksTests(GitCase):
    def install(self, repo, *argv, root=None):
        with self.inside(repo):
            return capture(install_hooks.main, list(argv), root or repo)

    def hook(self, repo, name="pre-commit") -> Path:
        return repo / ".git" / "hooks" / name

    def make_foreign_hooks(self, repo, names=("pre-commit",), text="#!/bin/sh\necho someone else\n"):
        for name in names:
            path = self.hook(repo, name)
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def test_a_fresh_install_writes_both_hooks(self):
        repo = self.make_repo()
        code, out, err = self.install(repo)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines()[0], "Installed the pre-commit and commit-msg hooks.")
        self.assertIn("No private-terms file was given.", out)
        for name in install_hooks.HOOK_NAMES:
            with self.subTest(name=name):
                self.assertEqual(self.hook(repo, name).read_text(encoding="utf-8"),
                                 install_hooks.hook_text(name, sys.executable))

    def test_the_hooks_use_unix_line_endings(self):
        repo = self.make_repo()
        self.install(repo)
        for name in install_hooks.HOOK_NAMES:
            with self.subTest(name=name):
                self.assertNotIn(b"\r", self.hook(repo, name).read_bytes())

    @unittest.skipUnless(POSIX, "file permissions work differently on Windows")
    def test_the_hooks_can_be_run(self):
        repo = self.make_repo()
        self.install(repo)
        for name in install_hooks.HOOK_NAMES:
            with self.subTest(name=name):
                self.assertEqual(stat.S_IMODE(os.stat(str(self.hook(repo, name))).st_mode), 0o755)

    def test_the_install_works_when_the_hooks_folder_is_missing(self):
        repo = self.make_repo()
        common.remove_tree(repo / ".git" / "hooks")
        self.assertEqual(self.install(repo)[0], 0)
        self.assertTrue(self.hook(repo).is_file())

    def test_installing_twice_changes_nothing_and_keeps_no_backup(self):
        repo = self.make_repo()
        self.install(repo)
        first = self.hook(repo).read_text(encoding="utf-8")
        code, _, err = self.install(repo)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.hook(repo).read_text(encoding="utf-8"), first)
        self.assertEqual(sorted(p.name for p in self.hook(repo).parent.glob("*" + install_hooks.BACKUP_SUFFIX)), [])

    def test_a_hook_that_something_else_installed_is_not_touched(self):
        repo = self.make_repo()
        self.make_foreign_hooks(repo)
        code, out, err = self.install(repo)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "Nothing was changed:\n  1. pre-commit already exists and was not installed by "
                              "blockrap\nUse --force to replace them (the old files are kept), or add the check to "
                              "them by hand.\n")
        self.assertEqual(self.hook(repo).read_text(encoding="utf-8"), "#!/bin/sh\necho someone else\n")
        self.assertFalse(self.hook(repo, "commit-msg").exists())

    def test_both_conflicts_are_listed(self):
        repo = self.make_repo()
        self.make_foreign_hooks(repo, install_hooks.HOOK_NAMES)
        _, _, err = self.install(repo)
        self.assertIn("  1. pre-commit already exists", err)
        self.assertIn("  2. commit-msg already exists", err)

    def test_force_replaces_the_hook_and_keeps_the_old_one(self):
        repo = self.make_repo()
        self.make_foreign_hooks(repo)
        code, _, err = self.install(repo, "--force")
        self.assertEqual((code, err), (0, ""))
        backup = self.hook(repo, "pre-commit" + install_hooks.BACKUP_SUFFIX)
        self.assertEqual(backup.read_text(encoding="utf-8"), "#!/bin/sh\necho someone else\n")
        self.assertIn(install_hooks.MARKER, self.hook(repo).read_text(encoding="utf-8"))
        self.assertTrue(self.hook(repo, "commit-msg").is_file())
        self.assertFalse(self.hook(repo, "commit-msg" + install_hooks.BACKUP_SUFFIX).exists())

    def test_force_does_not_back_up_a_hook_of_its_own(self):
        repo = self.make_repo()
        self.install(repo)
        self.install(repo, "--force")
        self.assertEqual(list(self.hook(repo).parent.glob("*" + install_hooks.BACKUP_SUFFIX)), [])

    def test_an_old_backup_is_never_overwritten(self):
        repo = self.make_repo()
        self.make_foreign_hooks(repo)
        old_backup = self.hook(repo, "pre-commit" + install_hooks.BACKUP_SUFFIX)
        old_backup.write_text("older still\n", encoding="utf-8")
        code, out, err = self.install(repo, "--force")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("1. pre-commit.before-blockrap already exists, so pre-commit cannot be saved there", err)
        self.assertEqual(old_backup.read_text(encoding="utf-8"), "older still\n")
        self.assertEqual(self.hook(repo).read_text(encoding="utf-8"), "#!/bin/sh\necho someone else\n")

    def test_a_hook_with_the_marker_line_of_an_earlier_install_is_recognised_as_its_own(self):
        repo = self.make_repo()
        self.make_foreign_hooks(repo, text="#!/bin/sh\n# blockrap-managed-hook\nan older body\n")
        code, _, err = self.install(repo)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.hook(repo).read_text(encoding="utf-8"),
                         install_hooks.hook_text("pre-commit", sys.executable))
        self.assertFalse(self.hook(repo, "pre-commit" + install_hooks.BACKUP_SUFFIX).exists())

    def test_a_folder_where_a_hook_should_be_counts_as_something_else(self):
        repo = self.make_repo()
        self.hook(repo).mkdir(parents=True)
        code, _, err = self.install(repo)
        self.assertEqual(code, 1)
        self.assertIn("pre-commit already exists and was not installed by blockrap", err)

    def test_force_moves_a_folder_that_is_where_a_hook_should_be_aside(self):
        # the folder cannot be read as a hook, so it can never carry the marker
        repo = self.make_repo()
        folder = self.hook(repo)
        folder.mkdir(parents=True)
        (folder / "inside.txt").write_text("kept\n", encoding="utf-8")
        code, _, err = self.install(repo, "--force")
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(folder.is_file())
        self.assertIn(install_hooks.MARKER, folder.read_text(encoding="utf-8"))
        moved = self.hook(repo, "pre-commit" + install_hooks.BACKUP_SUFFIX)
        self.assertEqual((moved / "inside.txt").read_text(encoding="utf-8"), "kept\n")

    def test_a_link_where_a_hook_should_be_counts_as_something_else(self):
        repo = self.make_repo()
        target = self.hook(repo)
        try:
            os.symlink(str(self.tmp / "nowhere"), str(target))
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links cannot be created here")
        code, _, err = self.install(repo)
        self.assertEqual(code, 1)
        self.assertIn("pre-commit already exists", err)

    def test_a_folder_that_is_not_a_repository_is_refused(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        code, out, err = self.install(plain)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "This folder is not a git repository yet. Run scripts/publish.py to create a clean one.\n")

    def test_a_folder_inside_another_repository_is_refused(self):
        repo = self.make_repo()
        inner = repo / "sub"
        inner.mkdir()
        code, out, err = self.install(inner)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("inside another git repository", err)
        self.assertFalse(self.hook(repo).exists())

    def test_a_custom_hooks_folder_is_refused(self):
        repo = self.make_repo()
        self.git(repo, "config", "--local", "core.hooksPath", str(self.tmp / "elsewhere"))
        code, out, err = self.install(repo)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "git is set to use a custom hooks folder (core.hooksPath), so hooks in .git/hooks "
                              "would never run. Unset it with: git config --unset core.hooksPath\n")
        self.assertFalse(self.hook(repo).exists())

    def test_a_hooks_folder_setting_with_an_empty_value_is_refused_too(self):
        # git runs no hooks at all when core.hooksPath is set to nothing (tried with git 2.43), so installing
        # hooks in .git/hooks would only look as if it worked
        repo = self.make_repo()
        self.git(repo, "config", "--local", "core.hooksPath", "")
        code, out, err = self.install(repo)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("core.hooksPath", err)
        self.assertFalse(self.hook(repo).exists())

    def test_a_failure_message_loses_only_the_new_lines_at_its_end(self):
        # "box" ends in x: only new lines may be removed from the end, nothing else
        self.assertEqual(capture(install_hooks._fail, "box\n\n"), (1, "", "box\n"))
        self.assertEqual(capture(install_hooks._fail, "box"), (1, "", "box\n"))

    def test_the_terms_file_is_remembered_in_the_git_settings(self):
        repo = self.make_repo()
        terms = self.terms_file(TERM)
        code, out, err = self.install(repo, "--deny-file", str(terms))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Your private-terms file is remembered in this clone's git settings (the file itself is not "
                      "copied).", out)
        self.assertNotIn("No private-terms file was given", out)
        saved = self.git(repo, "config", "--local", "--get", precommit.CONFIG_KEY).stdout.strip()
        self.assertEqual(Path(saved), terms.resolve())

    def test_a_home_folder_mark_in_the_terms_path_is_expanded(self):
        repo = self.make_repo()
        (self.home / "terms.txt").write_text(TERM + "\n", encoding="utf-8")
        code, _, _ = self.install(repo, "--deny-file", "~/terms.txt")
        self.assertEqual(code, 0)
        saved = self.git(repo, "config", "--local", "--get", precommit.CONFIG_KEY).stdout.strip()
        self.assertEqual(Path(saved), (self.home / "terms.txt").resolve())

    def test_a_terms_file_that_cannot_be_used_stops_everything(self):
        repo = self.make_repo()
        code, out, err = self.install(repo, "--deny-file", str(self.tmp / "missing.txt"))
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "The private-terms file cannot be used:\n  1. the private-terms file does not exist. "
                              "Check the path you gave\n")
        self.assertFalse(self.hook(repo).exists())
        self.assertEqual(self.git(repo, "config", "--local", "--get", precommit.CONFIG_KEY, check=False).returncode, 1)

    def test_a_terms_file_inside_the_project_stops_everything(self):
        repo = self.make_repo()
        write_files(repo, {"terms.txt": TERM + "\n"})
        code, _, err = self.install(repo, "--deny-file", str(repo / "terms.txt"))
        self.assertEqual(code, 1)
        self.assertIn("is inside the project folder", err)
        self.assertFalse(self.hook(repo).exists())

    def test_nothing_is_written_when_only_one_of_two_hooks_conflicts(self):
        repo = self.make_repo()
        self.make_foreign_hooks(repo, ("commit-msg",))
        self.install(repo)
        self.assertFalse(self.hook(repo, "pre-commit").exists())

    def test_the_hooks_folder_is_found_with_a_relative_answer_from_git(self):
        repo = self.make_repo()
        with self.inside(repo):
            self.assertEqual(install_hooks.hooks_dir(repo).resolve(), (repo / ".git" / "hooks").resolve())

    def test_the_options_of_the_installer(self):
        args = install_hooks.build_parser().parse_args(["--force", "--deny-file", "x.txt"])
        self.assertTrue(args.force)
        self.assertEqual(args.deny_file, "x.txt")
        args = install_hooks.build_parser().parse_args([])
        self.assertFalse(args.force)
        self.assertIsNone(args.deny_file)


@needs_git
class HookEndToEndTests(GitCase):
    """Real commits, through hooks that the real installer put in place."""

    def setUp(self):
        super().setUp()
        self.project = self.make_repo("project")
        copy_tooling(self.project)

    def install(self, *argv):
        done = run([sys.executable, "-I", "scripts/install_hooks.py"] + list(argv), self.project, self.env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done

    def commit(self, message="Add a file", *flags, cwd=None):
        return common.git(["commit", "-q", "-m", message] + list(flags), cwd or self.project, self.env, check=False)

    def commits(self) -> int:
        done = common.git(["rev-list", "--count", "HEAD"], self.project, self.env, check=False)
        return int(done.stdout.strip()) if done.returncode == 0 else 0

    def add(self, files):
        write_files(self.project, files)
        self.git(self.project, "add", *sorted(files))

    def test_a_clean_commit_goes_through(self):
        self.install()
        self.add({"notes.txt": "hello\n"})
        done = self.commit()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.commits(), 1)
        self.assertIn("no private-terms file is set up", done.stderr)

    def test_a_commit_with_a_secret_is_stopped_and_the_secret_is_not_printed(self):
        self.install()
        self.add({"notes.txt": "token = %s\n" % fake_token()})
        done = self.commit()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(BLOCKED_COMMIT, done.stderr)
        self.assertIn("SEC-GITHUB", done.stderr)
        self.assertNotIn(fake_token(), done.stdout + done.stderr)
        self.assertEqual(self.commits(), 0)

    def test_a_commit_with_a_personal_address_is_stopped(self):
        self.install()
        self.git(self.project, "config", "user.email", REAL_EMAIL)
        self.add({"notes.txt": "hello\n"})
        done = self.commit()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("***@example.com", done.stderr)
        self.assertNotIn("real.person", done.stdout + done.stderr)
        self.assertEqual(self.commits(), 0)

    def test_a_message_with_a_link_to_a_private_chat_is_stopped(self):
        self.install()
        self.add({"notes.txt": "hello\n"})
        done = self.commit("Add notes\n\nhttps://claude.ai/code/session_01ABC")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(BLOCKED_MESSAGE, done.stderr)
        self.assertEqual(self.commits(), 0)

    def test_a_comment_line_in_the_message_does_not_hide_a_private_term(self):
        self.install("--deny-file", str(self.terms_file(TERM)))
        self.add({"notes.txt": "hello\n"})
        done = self.commit("Add notes\n\n# zorbo was here")
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(self.commits(), 0)
        self.assertNotIn(TERM, done.stdout + done.stderr)

    def test_a_private_term_is_stopped_and_never_printed(self):
        self.install("--deny-file", str(self.terms_file(TERM)))
        self.add({"notes.txt": "hello zorbo\n"})
        done = self.commit()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("<term #1>", done.stderr)
        self.assertNotIn(TERM, done.stdout + done.stderr)
        self.assertEqual(self.commits(), 0)

    def test_a_private_term_in_the_message_is_stopped_and_never_printed(self):
        self.install("--deny-file", str(self.terms_file(TERM)))
        self.add({"notes.txt": "hello\n"})
        done = self.commit("thanks to zorbo")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("private term #1", done.stderr)
        self.assertNotIn(TERM, done.stdout + done.stderr)

    def test_a_clean_commit_goes_through_with_a_terms_file_and_without_a_warning(self):
        self.install("--deny-file", str(self.terms_file(TERM)))
        self.add({"notes.txt": "hello\n"})
        done = self.commit()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("warning", done.stderr)

    def test_no_verify_skips_the_hooks_because_they_are_a_safety_net_and_not_a_lock(self):
        self.install()
        self.add({"notes.txt": "token = %s\n" % fake_token()})
        self.assertEqual(self.commit("Add notes", "--no-verify").returncode, 0)
        self.assertEqual(self.commits(), 1)

    def test_the_hook_works_when_git_is_started_in_a_subfolder(self):
        self.install()
        self.add({"sub/notes.txt": "token = %s\n" % fake_token()})
        done = self.commit(cwd=self.project / "sub")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(BLOCKED_COMMIT, done.stderr)

    def test_a_clone_without_the_check_script_can_still_commit_and_says_so(self):
        self.install()
        (self.project / "scripts" / "precommit.py").unlink()
        self.add({"notes.txt": "hello\n"})
        done = self.commit()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("blockrap hook: scripts/precommit.py is missing, so no privacy check was run.", done.stderr)

    @unittest.skipUnless(sys.platform.startswith("linux"), "the hook is run with a reduced PATH, checked on Linux only")
    def test_a_hook_that_finds_no_python_blocks_the_commit(self):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        os.symlink(shutil.which("git"), str(bin_dir / "git"))
        hook = self.project / ".git" / "hooks" / "pre-commit"
        hook.write_text(install_hooks.hook_text("pre-commit", "/nonexistent/python"), encoding="utf-8")
        done = run(["/bin/sh", str(hook)], self.project, dict(self.env, PATH=str(bin_dir)))
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("blockrap hook: Python was not found. The commit is blocked.", done.stderr)

    def test_the_check_script_can_also_be_started_by_hand(self):
        self.add({"notes.txt": "token = %s\n" % fake_token()})
        done = run([sys.executable, "-I", "scripts/precommit.py", "pre-commit"], self.project, self.env)
        self.assertEqual(done.returncode, 1)
        self.assertIn(BLOCKED_COMMIT, done.stderr)
        done = run([sys.executable, "-I", "scripts/precommit.py"], self.project, self.env)
        self.assertEqual(done.returncode, 2)

    def test_the_installer_can_be_started_by_hand_and_refuses_a_folder_inside_another_repository(self):
        inner = self.project / "inner"
        copy_tooling(inner)
        done = run([sys.executable, "-I", "scripts/install_hooks.py"], inner, self.env)
        self.assertEqual(done.returncode, 1)
        self.assertIn("inside another git repository", done.stderr)


if __name__ == "__main__":
    unittest.main()
