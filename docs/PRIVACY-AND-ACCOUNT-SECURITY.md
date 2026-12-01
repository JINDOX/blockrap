# Privacy and account security

This project is public. Anything in a public repository, old commits included, can be copied by anyone in seconds and can almost never be taken back. So the rule is simple:

> **Do not put it in. Not having a piece of data in the project is better than protecting it.**

This page explains how the project keeps personal data out, what to set up on your GitHub account, and what to do if something leaks. It is written for the maintainer and for every contributor.

## What can leak

| Where | Example | How it is stopped here |
|---|---|---|
| Files | a real name, a phone number, a home-folder path, a token | The project holds no personal data. `blockrap audit` and the git hooks look for it before every commit. |
| Commit author | your personal e-mail address, saved in the history for ever | Commits use a GitHub no-reply address. The `pre-commit` hook blocks any other address. |
| Commit time | a time zone such as `+0300` shows roughly where you live | The first commit made by `scripts/publish.py` uses UTC. For later commits, see [Later commits](#later-commits). |
| Commit message | an e-mail address, or a link to a private chat with an AI assistant | The `commit-msg` hook blocks both. |
| File names | a file named after you | The audit also checks file names against your private words. |
| Your account | a stolen password or token | The checklist below. |
| This repository's automation | a workflow that exposes the repository's access token | Actions are pinned to full commit hashes and the token is read-only. |

## Your private-terms file (an optional safety net)

The audit can also look for words that only you know are private: your real name in every spelling, your city, your school or employer, a phone number, the user name of your computer.

1. Copy `.privacy-terms.example` to a place **outside** the project, for example your home folder.
2. Replace the three example lines with your own words. One word or phrase per line.
3. Give the copy to the scripts with `--deny-file`.

The checks never print your words. A hit is shown as `<term #N>`, where N is the number of the term in your file, so a pasted error message does not leak what it found. The scripts refuse a terms file that is inside the project folder or that still contains the example words. Without this file everything else still works, but your own words are not searched for.

## Set up your GitHub account

Menu names change from time to time. If you cannot find a setting, search GitHub Docs for the title in quotes.

| Do this | Why | GitHub Docs title |
|---|---|---|
| Turn on two-factor authentication with a **passkey** or an authenticator app. Keep the recovery codes offline. | A stolen password alone is then not enough. SMS is the weakest choice. | "Configuring two-factor authentication" |
| In the e-mail settings, turn on **Keep my email addresses private** and **Block command line pushes that expose my email**. | Web edits and pushes then use your no-reply address. GitHub can only block addresses that belong to your account. | [Blocking command line pushes that expose your personal email address](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/blocking-command-line-pushes-that-expose-your-personal-email-address) |
| Use the **numeric** no-reply address, `12345+YOUR-USERNAME@users.noreply.github.com`, in git. GitHub shows it on the same e-mail page. | The number stays the same if you change your username. | "Setting your commit email address" |
| Check what your public profile shows: name, bio, location, public e-mail, links, avatar. | Everything on it is public and is read together with your commits. | |
| Sign in to git through your credential manager or a **fine-grained token** for this one repository, with the shortest expiry that works. | A leaked token then can do little. Never write a token in a file, a URL, an issue, a commit message or a chat. | "Managing your personal access tokens" |
| Turn on **secret scanning** and **push protection** for the repository (they are free for public repositories). | GitHub stops a push that contains a known kind of token. | [About push protection](https://docs.github.com/en/code-security/concepts/secret-security/about-push-protection) |
| Turn on **private vulnerability reporting** for the repository. | [SECURITY.md](../SECURITY.md) tells people to report problems this way, so nobody has to use a public issue or your e-mail address. | "Privately reporting a security vulnerability" |
| Protect the `main` branch with a ruleset: block force pushes and deletion. | A mistake or a stolen session cannot rewrite the history quietly. | "About rulesets" |
| In the repository's Actions settings, set the default workflow token to **read-only** and require approval before workflows from first-time outside contributors run. | A pull request cannot use your automation to reach the token. | "Security hardening for GitHub Actions" |
| Look now and then at your active sessions, SSH keys and authorized apps. Remove what you do not know. | Old access is the usual way in. | |

### If you change your username

Rename the account **before** you create the repository, so that no address, link or commit ever contains the old name. GitHub describes the effects in [username changes](https://docs.github.com/en/account-and-profile/concepts/username-changes): links to the old profile page stop working, most repository links redirect, the old name becomes free for anyone to claim, and commits that use GitHub-provided e-mail addresses "may be affected". After a rename, copy the no-reply address again from the e-mail page and use that one.

## Later commits

`scripts/publish.py` makes the first commit for you. For every commit after that:

- Install the hooks once with `python3 scripts/install_hooks.py --deny-file /path/to/your-terms-file`. A clone does not bring hooks with it, so every clone needs this step. If your git is set to use another hooks folder (`core.hooksPath`), the script tells you and does not touch it.
- Check that git uses the no-reply address: `git config user.email`.
- Commit with the time zone set to UTC, because a commit stores the offset of your computer's clock:

  ```bash
  TZ=UTC git commit -m "Describe the change"
  git log -1 --format=%ad --date=raw
  ```

  The second line must end in `+0000`. This works on Linux and macOS. On Windows, set the `TZ` variable to `UTC0` first and make the same check; it has not been tested there.
- Do not put links to AI chat sessions in commit messages, issues or pull requests. A link ties your public work to a private conversation.

## Working with AI assistants

- Never paste a password, a token, a recovery code or the contents of your private-terms file into a chat, an issue or a file. If you did, revoke it now.
- Do not give an assistant more access than the task needs. A read-only token is enough for reading.
- Read every diff before you push. An assistant can copy a name, a path or a link from your files or from an earlier message into new text.
- This project is written with AI help, and says so in the [README](../README.md) and in [PROVENANCE.md](PROVENANCE.md).

## If something leaks

1. **A token or a password:** revoke it first, before anything else, then create a new one. Removing it from the repository is not enough: assume it has been copied.
2. **Personal data in a file or a message:** assume it has been copied too. A new commit that deletes it does not remove it from the history. The only real removal is to rewrite the history. This repository is small and starts with a single commit, so the practical fix is to delete the repository and publish a fresh one with `scripts/publish.py`. Forks and cached copies stay out of your reach; GitHub's page "Removing sensitive data from a repository" explains what to ask GitHub Support to remove.
3. **Your personal e-mail address in commits:** change the address in git, then publish a fresh repository in the same way.
4. **A hijacked account:** change the password, end all sessions, remove unknown tokens, SSH keys and apps, check the 2FA methods, and contact GitHub Support.

## What this cannot do

- The hooks run only on your computer, only after `scripts/install_hooks.py`, and `git commit --no-verify` skips them. They are a safety net, not a lock.
- The audit finds patterns. It cannot know a private word that is not in your terms file. It does not read inside images or most binary files, and it does not read file metadata such as the location stored in a photo. Do not add such files.
- A commit made in the GitHub web editor uses the e-mail settings of your account. Set them first (see above).
- Nothing here protects an account whose computer or phone is already compromised.
