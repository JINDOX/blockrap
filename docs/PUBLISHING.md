# Publishing the project on GitHub

You can publish in about ten minutes. Publishing first and improving the project afterwards in the open is fine: nothing in this folder is personal, and the script checks that again before it creates anything.

## What you need

- a GitHub account (a free one is enough);
- [git](https://git-scm.com/) and Python 3.9 or newer on your computer;
- this folder, unpacked. It must **not** contain a `.git` folder.

## The fast path

1. **Rename your account first, if you want to.** Use the GitHub page "Changing your GitHub username". Do this before step 3, so that no link or commit ever contains the old name. The effects are listed in [PRIVACY-AND-ACCOUNT-SECURITY.md](PRIVACY-AND-ACCOUNT-SECURITY.md#if-you-change-your-username).
2. **Find your no-reply address and turn on e-mail privacy.** On the e-mail page of your GitHub account settings, turn on *Keep my email addresses private* and *Block command line pushes that expose my email*. Copy the address that looks like `12345+YOUR-USERNAME@users.noreply.github.com`.
3. **Create an empty repository** named `blockrap` on your account: public, with no README, no `.gitignore` and no licence (this folder already has them).
4. **Optional, recommended:** make your private-terms file as described in [the privacy page](PRIVACY-AND-ACCOUNT-SECURITY.md#your-private-terms-file-an-optional-safety-net). Keep it outside this folder.
5. **Open a terminal in this folder and run:**

   ```bash
   python3 scripts/publish.py --email 12345+YOUR-USERNAME@users.noreply.github.com --push
   ```

   Add `--deny-file /path/to/your-terms-file` if you made one. On Windows, use `py` or `python` instead of `python3`. If your account is not called `jindox`, add `--owner YOUR-USERNAME`.

   The first push asks you to sign in to GitHub in the usual way. Never paste a password or a token into a chat or a file.
6. **Open the repository page** and look at it as a stranger would. Then work through the settings in [the privacy page](PRIVACY-AND-ACCOUNT-SECURITY.md#set-up-your-github-account).

To try everything without creating anything, use `--check-only` instead of `--push`.

## What the script does

| Step | What happens | If it fails |
|---|---|---|
| 1 | Stops if a `.git` folder exists. | Use a fresh copy of the folder. |
| 2 | Checks the e-mail address, the name and the message. Only a numeric GitHub no-reply address is accepted. | Fix the argument. |
| 3 | Runs the unit tests and the skill checks. | See below. |
| 4 | Puts every file in a temporary git folder and audits exactly those files: secrets, personal paths, hidden characters, links, and your private words. | Fix the files. Nothing was created. |
| 5 | Creates the repository: **one commit** on `main`, author and committer set to the no-reply address, time in UTC. Git runs in an isolated environment, so your own git settings are never read. | The `.git` folder is removed again. |
| 6 | Installs the privacy hooks for later commits. | Run `scripts/install_hooks.py` yourself. |
| 7 | With `--push`: adds the remote `origin` and pushes. | The repository stays on your computer. Fix the cause and run `git push -u origin main`. |

### If the tests fail on your computer

Publishing has priority, and the tests check quality, not privacy. You can publish with `--skip-checks` and report the failure as an issue afterwards. The privacy audit in step 4 can **not** be skipped. If it blocks you, it found something that should not be public: fix that file and run the script again.

## Without Python

You can still publish with plain git. This path does not run the audit, so run `python3 -m blockrap audit . --exclude "tests/*" --fail-on medium` first if you can, or read the files yourself.

```bash
git init
git symbolic-ref HEAD refs/heads/main
git config user.name YOUR-USERNAME
git config user.email 12345+YOUR-USERNAME@users.noreply.github.com
git add --all
TZ=UTC git commit -m "Initial commit"
git remote add origin https://github.com/YOUR-USERNAME/blockrap.git
git push -u origin main
```

Uploading the files in the GitHub web page also works on a computer, but a commit made there uses your account's e-mail settings, so turn on e-mail privacy first (step 2).

## After you have published

- Keep working in the open: make a branch, commit, push, open a pull request. The hooks check every commit on your computer, and the GitHub workflow runs the unit tests and the audit again.
- Before a push, run the same two checks that the workflow runs: `python3 -m unittest discover -s tests -t .` and `python3 -m blockrap audit . --exclude "tests/*" --fail-on medium`.
- Read [LEGAL.md](LEGAL.md) before you announce the project. It explains how the name Blockrap relates to Mojang's rules.
- To hand the skills to someone else, run `python3 scripts/package_skills.py`. It writes one `.skill` file per skill to `dist/skills/`, and prints a SHA-256 for each so that people can check what they downloaded.
