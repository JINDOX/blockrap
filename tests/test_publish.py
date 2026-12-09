"""Tests for scripts/publish.py, the one-command, private-by-construction first publish.

main() runs in-process on small throw-away projects. git runs with no global or system settings, and the push
goes to a bare repository on disk, never to the network. All names, addresses and terms are made up ("zorbo" is the
private term).
"""
from __future__ import annotations

import argparse
import contextlib
import io
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from scripts import _common as common
from scripts import install_hooks, publish
from tests.quickfail import QuickFailureCase
from tests.scripthelp import (HAVE_GIT, NOREPLY, REAL_EMAIL, ROOT, GitCase, capture, copy_tooling, fake_token, run,
                              write_files)

needs_git = unittest.skipUnless(HAVE_GIT, "git is not installed")
TERM = "zorbo"
OWNER = "example-owner"
REPO = "demo"
FILES = {"README.md": "# Demo\n", "LICENSE": "MIT\n", "src/a.py": "x = 1\n"}
NO_CHECKS = lambda root: []  # noqa: E731 - stands in for the unit tests and the skill checks


def namespace(**values):
    base = {"owner": OWNER, "repo": REPO, "email": NOREPLY}
    base.update(values)
    return argparse.Namespace(**base)


def validate(name=OWNER, message="Initial commit", terms=(), words=(), **values):
    return publish.validate_arguments(namespace(**values), name, message, common.deny_patterns(list(terms), list(words)))


class ValidateArgumentsTests(QuickFailureCase):
    def test_good_arguments_have_no_problems(self):
        self.assertEqual(validate(), [])

    def test_a_good_owner_is_accepted(self):
        for owner in ("a", "A1", "a-b", "a" * 39):
            with self.subTest(owner=owner):
                self.assertEqual(validate(owner=owner), [])

    def test_a_bad_owner_is_refused(self):
        for owner in ("", "-a", "a-", "a b", "a" * 40, "a/b", "café", "a\n"):
            with self.subTest(owner=owner):
                self.assertEqual(validate(owner=owner), ["--owner is not a valid GitHub username"])

    def test_a_good_repository_name_is_accepted(self):
        for repo in (".github", "my_repo.v2", "a-b", "x" * 100, "..."):
            with self.subTest(repo=repo):
                self.assertEqual(validate(repo=repo), [])

    def test_a_bad_repository_name_is_refused(self):
        for repo in ("", ".", "..", "a b", "a/b", "x" * 101, "café", "a\n"):
            with self.subTest(repo=repo):
                self.assertEqual(validate(repo=repo), ["--repo is not a valid repository name"])

    def test_only_a_numeric_no_reply_address_is_accepted(self):
        for email in (REAL_EMAIL, "example-user@users.noreply.github.com", NOREPLY + "\n", "", NOREPLY + " ",
                      NOREPLY + ".example.org", "noreply@anthropic.com"):
            with self.subTest(email=email):
                problems = validate(email=email)
                self.assertEqual(len(problems), 1)
                self.assertTrue(problems[0].startswith("--email must be your GitHub no-reply address in the numeric "
                                                       "form, for example 12345+YOUR-USERNAME@users.noreply.github.com."))
                self.assertNotIn("real.person", problems[0])

    def test_a_good_name_is_accepted(self):
        for name in ("Example Maker", "a", "x" * 100, "Jürgen"):
            with self.subTest(name=name):
                self.assertEqual(validate(name=name), [])

    def test_a_bad_name_is_refused(self):
        for name in ("", "   ", "x" * 101, "<x>", "a>b", "a<b", "a\nb", "a\rb", "a\0b"):
            with self.subTest(name=name):
                self.assertEqual(validate(name=name), ["--name is not a valid name"])

    def test_a_name_with_an_address_is_refused(self):
        self.assertEqual(validate(name="me@example.com"), ["--name must not contain an e-mail address"])
        self.assertEqual(validate(name="user@home"), ["--name must not contain an e-mail address"])

    def test_a_name_with_a_private_term_is_refused(self):
        self.assertEqual(validate(name="Zorbo Smith", terms=[TERM]), ["--name contains private term #1"])
        self.assertEqual(validate(name="Zorbo Ann", terms=[TERM], words=["ann"]),
                         ["--name contains private term #1", "--name contains private term #2"])
        self.assertEqual(validate(name="Joanne", words=["ann"]), [])

    def test_a_message_must_not_be_empty_or_too_long(self):
        for message in ("", "  \n ", "x" * 5001):
            with self.subTest(length=len(message)):
                self.assertEqual(validate(message=message),
                                 ["--message must not be empty or longer than 5000 characters"])
        self.assertEqual(validate(message="x" * 5000), [])

    def test_a_message_with_an_address_is_refused(self):
        problems = validate(message="mail real.person@example.com")
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("--message: line 1 of the message has an e-mail address "
                                               "(***@example.com)."))

    def test_a_message_with_a_link_to_a_private_chat_is_refused(self):
        problems = validate(message="see https://claude.ai/code/session_01ABC")
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("--message: line 1 of the message links to a private AI chat."))

    def test_a_message_with_a_private_term_is_refused_also_in_a_comment_line(self):
        self.assertEqual(validate(message="hello zorbo", terms=[TERM]),
                         ["--message: line 1 of the message contains private term #1"])
        self.assertEqual(validate(message="Title\n\n# zorbo", terms=[TERM]),
                         ["--message: line 3 of the message contains private term #1"])

    def test_the_claude_trailer_is_allowed_in_a_message(self):
        self.assertEqual(validate(message="Initial commit\n\n" + publish.CO_AUTHOR_TRAILER), [])

    def test_every_problem_is_listed_in_a_fixed_order(self):
        problems = validate(name="a@b<c>", message="", terms=[TERM], owner="-", repo="..", email="x")
        self.assertEqual(len(problems), 6)
        self.assertTrue(problems[0].startswith("--owner"))
        self.assertTrue(problems[1].startswith("--repo"))
        self.assertTrue(problems[2].startswith("--email"))
        self.assertTrue(problems[3].startswith("--name is not a valid name"))
        self.assertTrue(problems[4].startswith("--name must not contain an e-mail"))
        self.assertTrue(problems[5].startswith("--message"))


class ConstantsAndParserTests(QuickFailureCase):
    def test_the_defaults_are_valid(self):
        self.assertTrue(publish.OWNER_RE.fullmatch(publish.DEFAULT_OWNER))
        self.assertTrue(publish.REPO_RE.fullmatch(publish.DEFAULT_REPO))
        self.assertEqual(publish.DEFAULT_MESSAGE, "Initial commit")

    def test_without_options_the_script_publishes_this_project(self):
        # written out in full: a wrong default would send the first push to the wrong repository
        self.assertEqual(publish.remote_url(publish.DEFAULT_OWNER, publish.DEFAULT_REPO),
                         "https://github.com/jindox/blockrap.git")

    def test_the_remote_address_is_a_https_address(self):
        self.assertEqual(publish.remote_url("o", "r"), "https://github.com/o/r.git")

    def test_a_failure_message_loses_only_the_new_lines_at_its_end(self):
        # "box" ends in x: only new lines may be removed from the end, nothing else
        self.assertEqual(capture(publish._fail, "box\n\n"), (1, "", "box\n"))
        self.assertEqual(capture(publish._fail, "box"), (1, "", "box\n"))

    def test_the_trailer_is_safe_in_a_public_message(self):
        self.assertEqual(common.check_message(publish.CO_AUTHOR_TRAILER, ()), [])

    def test_the_defaults_of_the_options(self):
        args = publish.build_parser().parse_args(["--email", NOREPLY])
        self.assertEqual((args.owner, args.repo, args.message), (publish.DEFAULT_OWNER, publish.DEFAULT_REPO,
                                                                 publish.DEFAULT_MESSAGE))
        self.assertEqual((args.name, args.deny_file), (None, None))
        self.assertEqual((args.co_author_claude, args.skip_checks, args.check_only, args.push),
                         (False, False, False, False))

    def test_an_address_is_required(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                publish.build_parser().parse_args([])
        self.assertEqual(caught.exception.code, 2)

    def test_check_only_and_push_exclude_each_other(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                publish.build_parser().parse_args(["--email", NOREPLY, "--check-only", "--push"])
        self.assertEqual(caught.exception.code, 2)


class PublishCase(GitCase):
    def project(self, files=None, name="proj") -> Path:
        path = self.tmp / name
        write_files(path, FILES if files is None else files)
        return path

    def args(self, *extra):
        return ["--email", NOREPLY, "--owner", OWNER, "--repo", REPO] + list(extra)

    def publish(self, project, *extra, checks=None):
        return capture(publish.main, self.args(*extra), project, checks if checks is not None else NO_CHECKS)

    def read(self, project, *args) -> str:
        return self.git(project, *args).stdout.strip()

    def facts(self, project):
        fields = self.read(project, "log", "-1", "--format=%an|%ae|%cn|%ce|%ad|%cd", "--date=raw").split("|")
        return tuple(fields)

    def body(self, project) -> str:
        return self.git(project, "log", "-1", "--format=%B").stdout.rstrip("\n")


@needs_git
class MainTests(PublishCase):
    def test_a_folder_that_has_a_git_folder_is_refused(self):
        project = self.project()
        (project / ".git").mkdir()
        code, out, err = self.publish(project)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "This folder already has a .git folder. Publish from a fresh copy without it, so that "
                              "no old history, settings or identities come along.\n")

    def test_a_git_file_or_a_link_counts_as_a_git_folder_too(self):
        project = self.project()
        (project / ".git").write_text("gitdir: ../elsewhere\n", encoding="utf-8")
        self.assertEqual(self.publish(project)[0], 1)
        (project / ".git").unlink()
        try:
            os.symlink(str(self.tmp / "nowhere"), str(project / ".git"))
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links cannot be created here")
        self.assertEqual(self.publish(project)[0], 1)

    def test_check_only_runs_every_check_and_creates_nothing(self):
        project = self.project()
        checks = mock.Mock(return_value=[])
        code, out, err = self.publish(project, "--check-only", checks=checks)
        self.assertEqual((code, err), (0, ""))
        checks.assert_called_once_with(project.resolve())
        self.assertTrue(out.startswith("Note: no --deny-file, so your private words are not searched for."))
        self.assertTrue(out.endswith(
            "Running the unit tests and the skill checks (this can take a minute)...\n"
            "The unit tests and the skill checks passed.\n"
            "The privacy audit passed: 3 files, no finding at medium or above.\n"
            "Check only: nothing was created.\n"))
        self.assertFalse((project / ".git").exists())

    def test_with_a_terms_file_the_report_says_so_and_there_is_no_note(self):
        project = self.project()
        code, out, _ = self.publish(project, "--check-only", "--deny-file", str(self.terms_file("plugh")))
        self.assertEqual(code, 0)
        self.assertNotIn("Note: no --deny-file", out)
        self.assertIn("The privacy audit passed: 3 files, no finding at medium or above, no private terms.\n", out)

    def test_a_full_run_creates_one_clean_commit(self):
        project = self.project()
        before = int(time.time())
        code, out, err = self.publish(project)
        after = int(time.time())
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.read(project, "rev-list", "--count", "HEAD"), "1")
        self.assertEqual(self.read(project, "symbolic-ref", "--short", "HEAD"), "main")
        facts = self.facts(project)
        self.assertEqual(facts[:4], (OWNER, NOREPLY, OWNER, NOREPLY))
        for stamp in facts[4:]:
            seconds, zone = stamp.split(" ")
            self.assertEqual(zone, "+0000")
            self.assertTrue(before - 1 <= int(seconds) <= after + 1)
        self.assertEqual(self.read(project, "remote"), "")
        self.assertEqual(self.read(project, "config", "--local", "user.email"), NOREPLY)
        self.assertEqual(self.read(project, "config", "--local", "user.name"), OWNER)
        self.assertEqual(self.read(project, "ls-tree", "-r", "--name-only", "HEAD").splitlines(), sorted(FILES))
        self.assertIn("Created a repository with one commit on the main branch (author %s, time in UTC).\n" % NOREPLY, out)
        self.assertIn("Installed the pre-commit and commit-msg hooks.\n", out)

    def test_the_next_steps_name_the_repository_and_the_address(self):
        _, out, _ = self.publish(self.project())
        self.assertIn("\nNext steps:\n  1. On GitHub, create an EMPTY repository named example-owner/demo (no README, "
                      "no license, no .gitignore).\n  2. git remote add origin https://github.com/example-owner/demo.git\n"
                      "  3. git push -u origin main\n", out)

    def test_the_name_is_the_owner_unless_one_is_given(self):
        project = self.project()
        self.assertEqual(self.publish(project, "--name", "Example Maker")[0], 0)
        self.assertEqual(self.facts(project)[:4], ("Example Maker", NOREPLY, "Example Maker", NOREPLY))

    def test_the_default_message_has_no_trailer(self):
        project = self.project()
        self.publish(project)
        self.assertEqual(self.body(project), "Initial commit")

    def test_a_message_and_the_trailer_for_claude(self):
        project = self.project()
        self.assertEqual(self.publish(project, "--message", "First version", "--co-author-claude")[0], 0)
        self.assertEqual(self.body(project), "First version\n\nCo-Authored-By: Claude <noreply@anthropic.com>")

    def test_the_end_of_the_message_is_cleaned_up(self):
        project = self.project()
        self.publish(project, "--message", "Hello  \n\n\n")
        self.assertEqual(self.body(project), "Hello")

    def test_the_hooks_are_installed_in_the_new_repository(self):
        project = self.project()
        self.publish(project)
        for name in install_hooks.HOOK_NAMES:
            with self.subTest(name=name):
                text = (project / ".git" / "hooks" / name).read_text(encoding="utf-8")
                self.assertIn(install_hooks.MARKER, text)

    def test_the_terms_file_is_remembered_by_the_new_repository(self):
        project = self.project()
        terms = self.terms_file("plugh")
        self.assertEqual(self.publish(project, "--deny-file", str(terms))[0], 0)
        saved = self.read(project, "config", "--local", "--get", "blockrap.privacyTerms")
        self.assertEqual(Path(saved), terms.resolve())

    def test_nothing_from_the_global_git_setup_gets_into_the_repository(self):
        real_home = self.tmp / "real-home"
        real_home.mkdir()
        # forward slashes: in a git config file a backslash starts an escape, so a Windows path would not parse
        (real_home / ".gitconfig").write_text(
            "[user]\n\tname = Real Person\n\temail = %s\n[commit]\n\tgpgsign = true\n"
            "[core]\n\thooksPath = %s\n[init]\n\tdefaultBranch = trunk\n" % (REAL_EMAIL, (self.tmp / "other-hooks").as_posix()),
            encoding="utf-8")
        leaking = {"HOME": str(real_home), "USERPROFILE": str(real_home), "XDG_CONFIG_HOME": str(real_home),
                   "GIT_AUTHOR_NAME": "Real Person", "GIT_AUTHOR_EMAIL": REAL_EMAIL,
                   "GIT_COMMITTER_NAME": "Real Person", "GIT_COMMITTER_EMAIL": REAL_EMAIL,
                   "GIT_DIR": str(self.tmp / "elsewhere")}
        project = self.project()
        with mock.patch.dict(os.environ, leaking):
            code, out, err = self.publish(project)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.facts(project)[:4], (OWNER, NOREPLY, OWNER, NOREPLY))
        self.assertEqual(self.read(project, "symbolic-ref", "--short", "HEAD"), "main")
        self.assertEqual(self.read(project, "log", "-1", "--format=%G?"), "N")
        config = (project / ".git" / "config").read_text(encoding="utf-8")
        self.assertNotIn("Real Person", config)
        self.assertNotIn("real.person", config)
        self.assertNotIn("other-hooks", config)
        self.assertNotIn("real.person", self.git(project, "cat-file", "commit", "HEAD").stdout)
        self.assertTrue((project / ".git" / "hooks" / "pre-commit").is_file())

    def test_hooks_installed_by_publish_stop_a_bad_commit_afterwards(self):
        project = self.project()
        copy_tooling(project)
        self.assertEqual(self.publish(project)[0], 0)
        write_files(project, {"fine.txt": "hello\n"})
        self.git(project, "add", "fine.txt")
        self.assertEqual(common.git(["commit", "-q", "-m", "A fine file"], project, self.env, check=False).returncode, 0)
        write_files(project, {"notes.txt": "token = %s\n" % fake_token()})
        self.git(project, "add", "notes.txt")
        done = common.git(["commit", "-q", "-m", "A bad file"], project, self.env, check=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("Blocked: this commit would not be private enough.", done.stderr)
        self.assertEqual(self.read(project, "rev-list", "--count", "HEAD"), "2")

    def test_wrong_arguments_stop_before_anything_happens(self):
        project = self.project()
        checks = mock.Mock(side_effect=AssertionError("the checks must not run"))
        code, out, err = capture(publish.main, ["--email", REAL_EMAIL], project, checks)
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("Nothing was created. Fix these first:\n  1. --email must be your GitHub "
                                       "no-reply address in the numeric form"))
        self.assertNotIn("real.person", out + err)
        self.assertFalse((project / ".git").exists())

    def test_an_address_with_a_line_break_at_the_end_is_refused(self):
        project = self.project()
        code, _, err = capture(publish.main, ["--email", NOREPLY + "\n"], project, NO_CHECKS)
        self.assertEqual(code, 1)
        self.assertIn("--email must be your GitHub no-reply address", err)
        self.assertFalse((project / ".git").exists())

    def test_a_private_term_in_the_message_is_refused_and_never_printed(self):
        project = self.project()
        code, out, err = self.publish(project, "--message", "# thanks, zorbo", "--deny-file",
                                      str(self.terms_file(TERM)))
        self.assertEqual(code, 1)
        self.assertIn("--message: line 1 of the message contains private term #1", err)
        self.assertNotIn(TERM, out + err)

    def test_a_secret_stops_the_publish_and_is_not_printed(self):
        project = self.project({**FILES, "config.txt": "token = %s\n" % fake_token()})
        code, out, err = self.publish(project)
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("The privacy audit found problems. Nothing was created.\n  1. 1 finding(s) at "
                                       "medium or above in the files that would be committed:"))
        self.assertIn("SEC-GITHUB  config.txt:1", err)
        self.assertNotIn(fake_token(), out + err)
        self.assertFalse((project / ".git").exists())

    def test_a_personal_path_stops_the_publish(self):
        project = self.project({**FILES, "notes.txt": "see /home/janedoe/project/x\n"})
        code, _, err = self.publish(project)
        self.assertEqual(code, 1)
        self.assertIn("PII-LOCAL-PATH", err)

    def test_a_private_term_in_a_file_stops_the_publish_and_is_never_printed(self):
        project = self.project({**FILES, "notes.md": "hello zorbo\n"})
        code, out, err = self.publish(project, "--deny-file", str(self.terms_file(TERM)))
        self.assertEqual(code, 1)
        self.assertIn("PII-DENY-TERM  notes.md:1  hello <term #1>", err)
        self.assertNotIn(TERM, out + err)
        self.assertFalse((project / ".git").exists())

    def test_a_private_term_in_a_file_name_stops_the_publish_and_is_never_printed(self):
        project = self.project({**FILES, "zorbo.txt": "nothing\n"})
        code, out, err = self.publish(project, "--deny-file", str(self.terms_file(TERM)))
        self.assertEqual(code, 1)
        self.assertIn("a file name contains private term #1", err)
        self.assertNotIn(TERM, out + err)

    def test_a_file_the_project_ignores_is_neither_audited_nor_committed(self):
        project = self.project({**FILES, ".gitignore": "secret.txt\n", "secret.txt": "token = %s\n" % fake_token()})
        self.assertEqual(self.publish(project)[0], 0)
        self.assertNotIn("secret.txt", self.read(project, "ls-tree", "-r", "--name-only", "HEAD"))

    def test_fake_secrets_in_the_tests_folder_do_not_stop_the_publish(self):
        # the same rule as the CI: test files hold fake secrets on purpose
        project = self.project({**FILES, "tests/test_a.py": "TOKEN = '%s'\n" % fake_token()})
        self.assertEqual(self.publish(project, "--check-only")[0], 0)

    def test_a_private_term_in_the_tests_folder_does_stop_the_publish(self):
        project = self.project({**FILES, "tests/test_a.py": "NAME = 'zorbo'\n"})
        code, out, err = self.publish(project, "--deny-file", str(self.terms_file(TERM)))
        self.assertEqual(code, 1)
        self.assertNotIn(TERM, out + err)

    def test_skipping_the_checks_still_runs_the_audit(self):
        checks = mock.Mock(side_effect=AssertionError("the checks must not run"))
        project = self.project()
        code, out, err = self.publish(project, "--skip-checks", "--check-only", checks=checks)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Warning: the unit tests and the skill checks were skipped.\n", out)
        self.assertNotIn("Running the unit tests", out)
        bad = self.project({**FILES, "config.txt": "token = %s\n" % fake_token()}, name="bad")
        self.assertEqual(self.publish(bad, "--skip-checks", checks=checks)[0], 1)

    def test_failing_checks_stop_everything_before_the_audit(self):
        project = self.project()
        failing = lambda root: ["the unit tests failed:\nFAILED (failures=1)"]  # noqa: E731
        code, out, err = self.publish(project, checks=failing)
        self.assertEqual(code, 1)
        self.assertEqual(err, "The project checks failed. Nothing was created.\n  1. the unit tests failed:\n"
                              "     FAILED (failures=1)\n")
        self.assertNotIn("privacy audit", out)
        self.assertFalse((project / ".git").exists())

    def test_a_terms_file_that_cannot_be_used_stops_everything(self):
        project = self.project()
        code, out, err = self.publish(project, "--deny-file", str(self.tmp / "missing.txt"))
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "The private-terms file cannot be used:\n  1. the private-terms file does not exist. "
                              "Check the path you gave\n")

    def test_a_terms_file_inside_the_project_stops_everything(self):
        project = self.project({**FILES, "terms.txt": "plugh\n"})
        code, _, err = self.publish(project, "--deny-file", str(project / "terms.txt"))
        self.assertEqual(code, 1)
        self.assertIn("is inside the project folder", err)

    def test_the_unedited_template_stops_everything(self):
        project = self.project({**FILES, common.TEMPLATE_NAME: "example-one\nw:example-two\n"})
        code, _, err = self.publish(project, "--deny-file", str(self.terms_file("example-one")))
        self.assertEqual(code, 1)
        self.assertIn("still has 1 example word(s)", err)

    def test_a_computer_without_git_gets_a_clear_message(self):
        project = self.project()
        with mock.patch.object(publish, "git", side_effect=common.GitError("git was not found. Install git and try again.")):
            code, out, err = self.publish(project)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "git was not found. Install git and try again.\n")

    def test_a_failure_while_staging_is_reported_without_private_terms(self):
        project = self.project()
        problem = common.GitError("git add failed: cannot read zorbo.txt")
        with mock.patch.object(publish, "stage_and_audit", side_effect=problem):
            code, _, err = self.publish(project, "--deny-file", str(self.terms_file(TERM)))
        self.assertEqual(code, 1)
        self.assertEqual(err, "Staging the files failed: git add failed: cannot read <term #1>.txt\n")

    def test_a_failure_while_creating_is_reported_without_private_terms(self):
        project = self.project()
        problem = common.GitError("git commit failed: zorbo")
        with mock.patch.object(publish, "create_repository", side_effect=problem):
            code, _, err = self.publish(project, "--deny-file", str(self.terms_file(TERM)))
        self.assertEqual(code, 1)
        self.assertEqual(err, "The repository was not created: git commit failed: <term #1>\n")

    def test_an_empty_project_cannot_be_published_and_leaves_nothing_behind(self):
        project = self.tmp / "empty"
        project.mkdir()
        code, out, err = self.publish(project)
        self.assertEqual(code, 1)
        self.assertIn("The privacy audit passed: 0 files", out)
        self.assertTrue(err.startswith("The repository was not created: git commit failed:"))
        self.assertFalse((project / ".git").exists())

    def test_hooks_that_cannot_be_installed_are_reported_and_the_exit_code_says_so(self):
        project = self.project()
        with mock.patch.object(install_hooks, "main", return_value=1):
            code, out, err = self.publish(project)
        self.assertEqual(code, 1)
        self.assertIn("The repository is ready, but the hooks were not installed. Run scripts/install_hooks.py later.\n", err)
        self.assertIn("Next steps:", out)

    def test_pushing_replaces_the_next_steps(self):
        project = self.project()
        with mock.patch.object(publish, "push", return_value=0) as pushed:
            code, out, err = self.publish(project, "--push")
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("Next steps", out)
        self.assertEqual(pushed.call_args[0][:3], (project.resolve(), OWNER, REPO))

    def test_the_exit_code_of_a_failed_push_is_passed_on(self):
        with mock.patch.object(publish, "push", return_value=1):
            self.assertEqual(self.publish(self.project(), "--push")[0], 1)

    def test_a_push_that_cannot_start_is_reported_without_private_terms(self):
        project = self.project()
        with mock.patch.object(publish, "push", side_effect=common.GitError("git remote failed: zorbo")):
            code, _, err = self.publish(project, "--push", "--deny-file", str(self.terms_file(TERM)))
        self.assertEqual(code, 1)
        self.assertEqual(err, "The push could not start: git remote failed: <term #1>\n")

    def test_the_temporary_folder_is_removed_in_every_case(self):
        used = []
        real = publish.scratch_dir

        @contextlib.contextmanager
        def spy(prefix="blockrap-"):
            with real(prefix) as path:
                used.append(path)
                yield path

        with mock.patch.object(publish, "scratch_dir", spy):
            self.publish(self.project(name="ok"), "--check-only")
            self.publish(self.project({**FILES, "c.txt": "token = %s\n" % fake_token()}, name="bad"))
            self.publish(self.project(name="full"))
        self.assertEqual(len(used), 3)
        for path in used:
            with self.subTest(path=path.name):
                self.assertTrue(path.name.startswith("blockrap-publish-"))
                self.assertFalse(path.exists())


@needs_git
class StageAndAuditTests(PublishCase):
    def audit(self, project, terms=(), words=()):
        return publish.stage_and_audit(project, self.home, self.env, list(terms), list(words))

    def test_the_result_has_a_tree_a_list_of_problems_and_a_count(self):
        tree, problems, count = self.audit(self.project())
        self.assertRegex(tree, r"^[0-9a-f]{40,64}$")
        self.assertEqual((problems, count), ([], 3))

    def test_the_project_itself_is_not_touched(self):
        project = self.project()
        self.audit(project)
        self.assertFalse((project / ".git").exists())
        self.assertEqual(sorted(p.name for p in project.iterdir()), ["LICENSE", "README.md", "src"])
        self.assertTrue((self.home / "stage" / ".git").is_dir())

    def test_the_tree_is_the_tree_that_a_real_repository_would_commit(self):
        project = self.project()
        tree = self.audit(project)[0]
        twin = self.tmp / "twin"
        write_files(twin, FILES)
        self.git(twin, "init", "-q")
        self.git(twin, "add", "--all")
        self.assertEqual(self.read(twin, "write-tree"), tree)

    def test_the_same_files_give_the_same_tree(self):
        project = self.project()
        self.assertEqual(self.audit(project)[0], self.audit(project)[0])

    def test_a_change_gives_another_tree(self):
        project = self.project()
        first = self.audit(project)[0]
        write_files(project, {"src/a.py": "x = 2\n"})
        self.assertNotEqual(self.audit(project)[0], first)

    def test_a_secret_is_found(self):
        project = self.project({**FILES, "config.txt": "token = %s\n" % fake_token()})
        _, problems, count = self.audit(project)
        self.assertEqual(len(problems), 1)
        self.assertEqual(count, 4)
        self.assertNotIn(fake_token(), "\n".join(problems))

    def test_a_private_term_is_found_and_hidden(self):
        project = self.project({**FILES, "notes.md": "hello zorbo\n"})
        problems = self.audit(project, [TERM])[1]
        self.assertEqual(len(problems), 1)
        self.assertNotIn(TERM, "\n".join(problems))

    def test_ignored_files_are_left_out(self):
        project = self.project({**FILES, ".gitignore": "secret.txt\n", "secret.txt": "token = %s\n" % fake_token()})
        _, problems, count = self.audit(project)
        self.assertEqual((problems, count), ([], 4))

    def test_an_empty_folder_has_the_empty_tree(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        tree, problems, count = self.audit(empty)
        self.assertEqual((problems, count), ([], 0))
        nothing = self.git(self.tmp, "hash-object", "-t", "tree", "--stdin", input_text="").stdout.strip()
        self.assertEqual(tree, nothing)


@needs_git
class VerifyCommitTests(PublishCase):
    def commit(self, repo, files=None, name=OWNER, email=NOREPLY, date="1700000000 +0000", committer_email=None,
               committer_date=None):
        self.stage_files(repo, files or FILES)
        env = dict(self.env, GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=email, GIT_AUTHOR_DATE=date,
                   GIT_COMMITTER_NAME=name, GIT_COMMITTER_EMAIL=committer_email or email,
                   GIT_COMMITTER_DATE=committer_date or date)
        common.git(["commit", "-q", "-m", "x"], repo, env)
        return self.read(repo, "rev-parse", "HEAD^{tree}")

    def stage_files(self, repo, files):
        write_files(repo, files)
        self.git(repo, "add", "--all")

    def verify(self, repo, tree, name=OWNER, email=NOREPLY):
        return publish.verify_commit(repo, self.env, name, email, tree)

    def test_a_good_repository_has_no_problems(self):
        repo = self.make_repo()
        self.assertEqual(self.verify(repo, self.commit(repo)), [])

    def test_a_second_commit_is_reported(self):
        repo = self.make_repo()
        self.commit(repo)
        tree = self.commit(repo, {"more.txt": "more\n"})
        self.assertEqual(self.verify(repo, tree), ["the new repository has 2 commits instead of 1"])

    def test_another_author_or_committer_is_reported(self):
        for label, options in (("author name", {"name": "Someone Else"}),
                               ("author address", {"email": REAL_EMAIL}),
                               ("committer address", {"committer_email": REAL_EMAIL})):
            with self.subTest(label=label):
                repo = self.make_repo("r-" + label.replace(" ", "-"))
                tree = self.commit(repo, **options)
                self.assertEqual(self.verify(repo, tree),
                                 ["the author or committer of the commit is not the identity you gave"])

    def test_a_time_that_is_not_in_utc_is_reported(self):
        for label, options in (("author", {"date": "1700000000 +0200"}),
                               ("committer", {"committer_date": "1700000000 -0500"})):
            with self.subTest(label=label):
                repo = self.make_repo("r-" + label)
                tree = self.commit(repo, **options)
                self.assertEqual(self.verify(repo, tree), ["the commit time is not in UTC"])

    def test_another_branch_name_is_reported(self):
        repo = self.make_repo()
        tree = self.commit(repo)
        self.git(repo, "checkout", "-q", "-b", "other")
        self.assertEqual(self.verify(repo, tree), ["the branch is not called main"])

    def test_files_that_are_not_the_audited_files_are_reported(self):
        repo = self.make_repo()
        self.commit(repo)
        self.assertEqual(self.verify(repo, "0" * 40), ["the committed files are not the files that were audited"])

    def test_a_remote_is_reported(self):
        repo = self.make_repo()
        tree = self.commit(repo)
        self.git(repo, "remote", "add", "origin", "https://example.invalid/x.git")
        self.assertEqual(self.verify(repo, tree), ["the new repository already has a remote"])

    def test_problems_come_in_a_fixed_order(self):
        repo = self.make_repo()
        self.commit(repo)
        self.commit(repo, {"more.txt": "more\n"}, name="Someone Else", date="1700000000 +0100")
        self.git(repo, "checkout", "-q", "-b", "other")
        self.git(repo, "remote", "add", "origin", "https://example.invalid/x.git")
        problems = self.verify(repo, "0" * 40)
        self.assertEqual([p.split(" ")[1] for p in problems],
                         ["new", "author", "commit", "branch", "committed", "new"])
        self.assertEqual(len(problems), 6)


@needs_git
class CreateRepositoryTests(PublishCase):
    def setUp(self):
        super().setUp()
        self.proj = self.project()
        self.tree = publish.stage_and_audit(self.proj, self.home, self.env, [], [])[0]

    def create(self, message="Initial commit", tree=None, name=OWNER):
        publish.create_repository(self.proj, self.env, name, NOREPLY, message, tree or self.tree)

    def test_a_repository_with_one_commit_is_created(self):
        self.create()
        self.assertEqual(self.read(self.proj, "rev-list", "--count", "HEAD"), "1")
        self.assertEqual(self.read(self.proj, "symbolic-ref", "--short", "HEAD"), "main")
        self.assertEqual(self.read(self.proj, "rev-parse", "HEAD^{tree}"), self.tree)
        self.assertEqual(self.read(self.proj, "remote"), "")

    def test_the_identity_is_stored_in_the_repository(self):
        self.create()
        self.assertEqual(self.read(self.proj, "config", "--local", "user.name"), OWNER)
        self.assertEqual(self.read(self.proj, "config", "--local", "user.email"), NOREPLY)

    def test_the_commit_has_the_given_identity_and_a_utc_time(self):
        with mock.patch.object(publish, "time", mock.Mock(time=lambda: 1700000000.9)):
            self.create()
        self.assertEqual(self.facts(self.proj), (OWNER, NOREPLY, OWNER, NOREPLY, "1700000000 +0000",
                                                 "1700000000 +0000"))

    def test_the_message_ends_with_one_line_break(self):
        self.create("Hello  \n\n\n")
        self.assertTrue(self.git(self.proj, "cat-file", "commit", "HEAD").stdout.endswith("\n\nHello\n"))

    def test_files_that_changed_after_the_audit_stop_the_creation_and_nothing_is_left(self):
        with self.assertRaises(common.GitError) as caught:
            self.create(tree="0" * 40)
        self.assertEqual(str(caught.exception), "the files changed while the repository was being created. Run the "
                                                "script again")
        self.assertFalse((self.proj / ".git").exists())

    def test_a_failed_check_of_the_new_commit_removes_the_repository(self):
        with mock.patch.object(publish, "verify_commit", return_value=["first problem", "second problem"]):
            with self.assertRaises(common.GitError) as caught:
                self.create()
        self.assertEqual(str(caught.exception), "first problem; second problem")
        self.assertFalse((self.proj / ".git").exists())

    def test_an_interruption_removes_the_repository_and_is_not_swallowed(self):
        real = publish.git

        def interrupted(args, *more, **options):
            if args and args[0] == "commit":
                raise KeyboardInterrupt
            return real(args, *more, **options)

        with mock.patch.object(publish, "git", side_effect=interrupted):
            with self.assertRaises(KeyboardInterrupt):
                self.create()
        self.assertFalse((self.proj / ".git").exists())

    def test_a_commit_that_git_refuses_removes_the_repository(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        tree = publish.stage_and_audit(empty, self.home, self.env, [], [])[0]
        with self.assertRaises(common.GitError) as caught:
            publish.create_repository(empty, self.env, OWNER, NOREPLY, "Initial commit", tree)
        self.assertTrue(str(caught.exception).startswith("git commit failed:"))
        self.assertFalse((empty / ".git").exists())


class RunProjectChecksTests(GitCase):
    def fake_project(self, test_body="pass", skills_exit=0, skills_text="") -> Path:
        project = self.tmp / "fake"
        write_files(project, {
            "tests/__init__.py": "",
            "tests/test_a.py": "import sys\nimport unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n"
                               + "".join("        %s\n" % line for line in test_body.splitlines()),
            "tools/check_skills.py": "import sys\nsys.stderr.write(%r)\nsys.exit(%d)\n" % (skills_text, skills_exit)})
        return project

    def test_two_passing_steps_give_no_problems(self):
        self.assertEqual(publish.run_project_checks(self.fake_project()), [])

    def test_a_failing_test_is_reported_with_the_end_of_the_output(self):
        problems = publish.run_project_checks(self.fake_project("self.fail('boom')"))
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("the unit tests failed:\n"))
        self.assertIn("boom", problems[0])
        self.assertIn("FAILED (failures=1)", problems[0])

    def test_failing_skill_checks_are_reported(self):
        problems = publish.run_project_checks(self.fake_project(skills_exit=1, skills_text="skills are broken"))
        self.assertEqual(len(problems), 1)
        self.assertEqual(problems[0], "the skill checks failed:\nskills are broken")

    def test_both_steps_are_reported_unit_tests_first(self):
        problems = publish.run_project_checks(self.fake_project("self.fail('boom')", 1, "skills are broken"))
        self.assertEqual(len(problems), 2)
        self.assertTrue(problems[0].startswith("the unit tests failed:"))
        self.assertTrue(problems[1].startswith("the skill checks failed:"))

    def test_only_the_last_15_lines_are_kept(self):
        body = "for i in range(40):\n    print('output line', i, file=sys.stderr)\nself.fail('boom')"
        problem = publish.run_project_checks(self.fake_project(body))[0]
        lines = problem.splitlines()
        self.assertEqual(len(lines), 1 + 15)
        self.assertNotIn("output line 0", problem)

    def test_the_checks_leave_no_cache_folder_in_the_project(self):
        project = self.fake_project()
        publish.run_project_checks(project)
        self.assertEqual(sorted(str(p) for p in project.rglob("__pycache__")), [])

    def test_the_programs_are_started_in_isolated_mode_without_bytecode_in_the_project_folder(self):
        done = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        with mock.patch.dict(os.environ):
            os.environ.pop("PYTHONDONTWRITEBYTECODE", None)  # a person who runs the tests may have set it
            with mock.patch.object(publish.subprocess, "run", return_value=done) as started:
                self.assertEqual(publish.run_project_checks(self.tmp), [])
        self.assertEqual(started.call_count, 2)
        first, second = started.call_args_list
        self.assertEqual(first[0][0], [sys.executable, "-I", "-B", "-m", "unittest", "discover", "-s", "tests", "-t", "."])
        self.assertEqual(second[0][0], [sys.executable, "-I", "-B", "tools/check_skills.py"])
        for call in (first, second):
            self.assertEqual(call[1]["cwd"], str(self.tmp))
            self.assertEqual(call[1]["env"]["PYTHONDONTWRITEBYTECODE"], "1")
            self.assertEqual(call[1]["timeout"], publish.CHECK_TIMEOUT)

    def test_a_step_that_takes_too_long_is_reported(self):
        timeout = subprocess.TimeoutExpired(["python"], 7)
        with mock.patch.object(publish, "CHECK_TIMEOUT", 7):
            with mock.patch.object(publish.subprocess, "run", side_effect=timeout):
                problems = publish.run_project_checks(self.tmp)
        self.assertEqual(problems, ["the unit tests took longer than 7 seconds",
                                    "the skill checks took longer than 7 seconds"])


class RunAsAProgramTests(GitCase):
    """The scripts are started as programs (python scripts/NAME.py). Isolated mode adds no folder to the import
    path, so each script has to add the project folder itself, and it must work from any current folder."""

    def test_each_script_starts_from_a_folder_that_is_not_the_project(self):
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        for name in ("publish.py", "install_hooks.py", "precommit.py"):
            with self.subTest(script=name):
                done = run([sys.executable, "-I", "-B", str(ROOT / "scripts" / name), "--help"], elsewhere)
                self.assertEqual((done.returncode, done.stderr), (0, ""))
                self.assertTrue(done.stdout.startswith("usage: " + name), done.stdout[:80])


@needs_git
class PushTests(PublishCase):
    def setUp(self):
        super().setUp()
        self.remotes = self.tmp / "remotes"
        self.bare = self.remotes / OWNER / (REPO + ".git")
        self.bare.mkdir(parents=True)
        self.git(self.bare, "init", "-q", "--bare")
        self.project = self.make_repo("proj")
        write_files(self.project, FILES)
        self.git(self.project, "add", "--all")
        self.git(self.project, "commit", "-q", "-m", "first")

    def set_remote_base(self, base: Path) -> None:
        (self.home / ".gitconfig").write_text('[url "%s/"]\n\tinsteadOf = https://github.com/\n' % base.as_uri(),
                                              encoding="utf-8")

    def push(self, deny=()):
        # Every setting that decides which git configuration is read is fixed here, so that the caller's
        # environment (GIT_CONFIG_GLOBAL, GIT_CONFIG_COUNT) cannot hide the .gitconfig written by set_remote_base.
        settings = {"HOME": str(self.home), "USERPROFILE": str(self.home), "XDG_CONFIG_HOME": str(self.home),
                    "GIT_CONFIG_GLOBAL": str(self.home / ".gitconfig"), "GIT_CONFIG_COUNT": "0",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
        with mock.patch.dict(os.environ, settings):
            return capture(publish.push, self.project, OWNER, REPO, list(deny))

    def test_the_commit_arrives_in_the_remote_repository(self):
        self.set_remote_base(self.remotes)
        code, out, err = self.push()
        self.assertEqual((code, out), (0, ""))
        sent = self.git(self.bare, "rev-parse", "--verify", "refs/heads/main").stdout.strip()
        self.assertEqual(sent, self.read(self.project, "rev-parse", "HEAD"))

    def test_git_settings_in_the_callers_environment_do_not_change_the_result(self):
        # A contributor may export GIT_CONFIG_GLOBAL to isolate git, or the machine may add settings with
        # GIT_CONFIG_COUNT. Neither may hide the rewrite of the address that this class sets up.
        self.set_remote_base(self.remotes)
        hostile = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_COUNT": "1",
                   "GIT_CONFIG_KEY_0": "url.https://example.invalid/.insteadOf", "GIT_CONFIG_VALUE_0": "https://github.com/"}
        with mock.patch.dict(os.environ, hostile):
            code, out, err = self.push()
        self.assertEqual((code, out), (0, ""))
        sent = self.git(self.bare, "rev-parse", "--verify", "refs/heads/main").stdout.strip()
        self.assertEqual(sent, self.read(self.project, "rev-parse", "HEAD"))

    def test_the_remote_is_called_origin_and_main_tracks_it(self):
        self.set_remote_base(self.remotes)
        self.push()
        # "git remote get-url" would show the rewritten address, so the stored setting is read instead
        self.assertEqual(self.read(self.project, "config", "--get", "remote.origin.url"), publish.remote_url(OWNER, REPO))
        self.assertEqual(self.read(self.project, "config", "branch.main.remote"), "origin")

    def test_a_remote_that_does_not_exist_gives_advice_and_a_nonzero_code(self):
        self.set_remote_base(self.tmp / "missing")
        code, out, err = self.push()
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith("The push did not work. The repository is ready on this computer.\ngit said: "))
        self.assertIn("Usual reasons: the empty repository example-owner/demo does not exist on GitHub yet, git is "
                      "not signed in\nto GitHub, or your GitHub username is not example-owner yet. Fix that and run:  "
                      "git push -u origin main\n", err)

    def push_with_answer(self, answer, deny=()):
        calls = []

        def fake(args, cwd, env=None, **options):
            calls.append(list(args))
            if args[0] == "push":
                return answer
            return subprocess.CompletedProcess(["git"] + list(args), 0, stdout="", stderr="")

        with mock.patch.object(publish, "git", side_effect=fake):
            result = capture(publish.push, self.project, OWNER, REPO, list(deny))
        return result, calls

    def test_the_last_line_of_the_answer_of_git_is_shown_with_private_terms_hidden(self):
        answer = subprocess.CompletedProcess(["git"], 1, stdout="", stderr="first line\nremote: problem with zorbo\n\n")
        (code, out, err), _ = self.push_with_answer(answer, common.deny_patterns([TERM], []))
        self.assertEqual(code, 1)
        self.assertIn("git said: remote: problem with <term #1>\n", err)
        self.assertNotIn(TERM, err)
        self.assertNotIn("first line", err)

    def test_the_standard_output_is_used_when_git_wrote_nothing_to_stderr(self):
        answer = subprocess.CompletedProcess(["git"], 1, stdout="rejected: no luck\n", stderr="")
        (code, _, err), _ = self.push_with_answer(answer)
        self.assertIn("git said: rejected: no luck\n", err)

    def test_no_answer_at_all_means_no_git_said_line(self):
        answer = subprocess.CompletedProcess(["git"], 1, stdout="", stderr=" \n")
        (code, _, err), _ = self.push_with_answer(answer)
        self.assertEqual(code, 1)
        self.assertNotIn("git said", err)
        self.assertTrue(err.startswith("The push did not work."))

    def test_the_commands_are_the_expected_ones(self):
        answer = subprocess.CompletedProcess(["git"], 0, stdout="", stderr="")
        (code, _, _), calls = self.push_with_answer(answer)
        self.assertEqual(code, 0)
        self.assertEqual(calls, [["remote", "add", "origin", publish.remote_url(OWNER, REPO)],
                                 ["push", "-u", "origin", "main"]])

    def test_the_remote_cannot_be_added_twice(self):
        self.set_remote_base(self.remotes)
        self.push()
        settings = {"HOME": str(self.home), "USERPROFILE": str(self.home), "GIT_CONFIG_NOSYSTEM": "1"}
        with mock.patch.dict(os.environ, settings):
            with self.assertRaises(common.GitError):
                publish.push(self.project, OWNER, REPO, [])


if __name__ == "__main__":
    unittest.main()
