---
name: blockrap-audit
license: MIT
description: Audit an AI agent skill, plugin, MCP configuration, Minecraft datapack or zip file for safety and privacy problems before installing, sharing or publishing it, using the blockrap audit tool (a static scan - nothing is run). Use when the user shares a skill, zip, repository or folder and asks "is this safe", before installing third-party skills or plugins, before publishing their own project to catch secrets, personal data and private paths, or when reviewing a pull request that adds scripts, hooks or skill files.
---

# Audit a skill before you trust it

A skill is instructions plus, often, scripts that run with the user's permissions. Third-party skills deserve the same care as any downloaded program. `blockrap audit` reads them without running anything, and this skill is the method around it.

## Ground rules

- **Never run, import, install or `cd` into what you are auditing.** Reading is enough. Give the tool the zip itself: it reads archives in memory and rejects path traversal, symlinks and zip bombs. If you must extract, use a new empty folder, keep your own scripts elsewhere, and run Python with `-I`.
- **A clean report is not proof of safety.** The scan is pattern-based. Use it to find what to read, then read it.
- **Never copy a found secret into the chat.** The report masks them; keep it that way.

## Steps

1. **Scan:** `blockrap audit PATH` where PATH is a folder, a file, a `.zip` or a `.skill` file. Useful options: `--format markdown` for a shareable report, `-o report.md` to save it, `--min-severity medium` to cut noise, `--exclude "tests/*"` to skip test fixtures, `--fail-on high` (the default) for the exit code in CI.
2. **Triage by severity.** Critical and high: read the exact file and line yourself, decide if it is a real risk or an example in documentation. Medium: usually worth a look. Low and info: skim.
3. **Read what the scanner cannot judge.** Use `references/manual-checklist.md`. The most important question: does the code do what the `SKILL.md` description says, and nothing else?
4. **Decide**: install as is, install after changes (list them), or reject. Write the reason in one sentence per finding.
5. **Report** with the template below.

## What the scan looks for

Secrets (masked in output), pipe-to-shell installs, `eval`/`exec`/subprocess, network calls, reads of credential files, persistence tricks (cron, shell profiles, startup entries), privileged game commands, prompt-injection phrases in documentation, invisible or direction-changing Unicode, obfuscation, personal data (home paths, emails, IP addresses, your own private words), npm lifecycle scripts and risky GitHub workflow settings. `blockrap audit --list-rules` prints the full table.

## Before you publish your own project

Add the words that must not appear: your real name, your city, an old username, the name of an unrelated private project. Keep them in a file **outside** the repository.

```bash
blockrap audit . --deny-file ../private-terms.txt --min-severity low
```

Lines in that file are plain words. A `w:` prefix matches whole words only (good for short words); `#` starts a comment. Matches are shown as `<term #N>`, so the report never repeats the private word.

The audit does not read git history. If a secret was ever committed, deleting it now is not enough: rotate it, and publish from a fresh repository with no history.

## Report template

```markdown
## Audit of NAME (date)
Scope: files scanned, archives opened. Method: blockrap audit VERSION plus manual reading of FILES.

| # | Severity | File:line | Finding | Verdict | Action |
|---|---|---|---|---|---|
| 1 | high | install.sh:12 | pipes a download into sh | real risk | remove, or pin and verify a checksum |

Overall: install / install after changes / do not install. One paragraph of reasoning.
Limits: static scan only; nothing was executed.
```

## Hand-offs

- **Before:** `blockrap` for routing, when the user only asks "is this safe?".
- **Alongside:** every other skill in the suite. Run the audit on a pack, skill or zip before it is installed, shared or published, whoever wrote it.
- **After:** `blockrap-bedrock-addon` or `blockrap-build` to fix what the report found, then audit again.

## Related

- `references/manual-checklist.md`: what to read by hand.
- `blockrap audit --help`: all options.
