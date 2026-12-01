# Audit notes

Before anything was merged into this project, every file the maintainer supplied was checked. This page records how, what was found, and what the checks cannot tell you.

## Method

1. **Fingerprints.** Every input got a SHA-256 hash first, so byte-identical copies could be recognised and the originals could be proved unchanged.
2. **Safe reading.** Archives were read **in memory**. Nothing was extracted into the project, imported or run. Absolute paths, `..`, symbolic links and zip bombs are refused by the scanner itself.
3. **Scan.** Each input was scanned with `blockrap audit` for secrets, pipe-to-shell installs, process and network use, credential locations, persistence tricks, prompt-injection phrases, hidden Unicode, native executables, risky GitHub workflow settings, and personal data. `blockrap audit --list-rules` prints every rule.
4. **Private terms.** A list of words that must never appear in a public project was kept **outside** the repository and used with `--deny-term`/`--deny-file`. The report shows a match as `<term #N>`, never the word itself.
5. **Reading by hand.** Every script that starts processes or uses the network, every `.mcp.json`, every install script and every workflow was read by a person (the assistant), not only matched by a pattern.
6. **Copied-text check.** `tools/similarity.py` compared this project with all the third-party material. See [PROVENANCE](PROVENANCE.md).
7. **Final self-scan.** The finished repository was scanned the same way before release.

## What was supplied

27 files: 12 zip archives, 9 `.skill` packages and 6 text files. Five were byte-identical copies of others, so there were 22 different inputs. No input had a critical or high finding.

| Input | Kind | Files | Findings | Licence seen | In this repository? |
|---|---|---|---|---|---|
| minecraft-agent-skills | zip | 262 | 11 low, 1 info: helper scripts start processes, a setup script uses `sudo`, one vendored file is minified | MIT, plus a vendored MIT library | No, reviewed only |
| codecraft | zip | 1,476 | 56 low, 71 info: email addresses and version-like numbers inside vendored data, a few network calls, unpinned GitHub actions | Apache-2.0 and others, with notices | No, reviewed only |
| minecraft-mcp-server (two different archives) | zip | 33 and 47 | 1 low, 3 to 8 info: an install-time `prepare` script, unpinned actions, workflows without a `permissions` block. The first archive ships a `.mcp.json` that starts the bot with a hard-coded public server address | Apache-2.0 | No, reviewed only |
| minecraft-builder-skill | zip | 27 | 2 low, 1 info: preview scripts start processes and make a network call | Apache-2.0 | No, reviewed only |
| minecraft-builder-agent | zip | 53 | none | MIT | No, reviewed only |
| skills-main | zip | 8 | 1 low: an email address in a marketplace file | Apache-2.0 | No, reviewed only |
| Promptcraft | zip | 11 | 1 low: an email address | none found | No, reviewed only |
| minecraft-build-design-skill | zip | 2 | none | none found | No, reviewed only |
| Five loose notes and skill files | text | 5 | One note recommends `npx` commands that always fetch the newest version, which runs unpinned remote code (3 medium) | various or none | No, reviewed only |
| A pasted video transcript | text | 1 | 12 low: a zero-width space at the start of each paragraph, which is normal for text copied from a transcript. No hidden instructions were found | n/a | No |
| Seven earlier skills of the maintainer | `.skill` | 3 to 22 each | 3 low and 2 info: three helper scripts in two skills start a process with fixed arguments (a Node syntax check, and two runs of the skill's own validator), and version numbers such as `1.21.60.33` look like IP addresses. The other five skills are clean | the maintainer's own | **Yes**, after the edits listed in [PROVENANCE](PROVENANCE.md) |

## Things worth knowing

- **A configuration that points at somebody's server.** One of the reviewed archives ships an MCP configuration that starts a Minecraft bot with a fixed public server address and port. Installing it as it is would make the bot connect to that server instead of yours. Check every host and address in a configuration before you install it.
- **Unpinned installs.** An `npx` command that asks for the newest version fetches and runs whatever is newest at that moment. Pin an exact version, or read the code first.
- **Version numbers look like IP addresses.** Minecraft versions such as `1.21.60.33` match the IPv4 rule. That rule is only informational, and these are false alarms.
- **Names from other people's fiction.** One of the maintainer's earlier skills used character, faction and place names from a third-party fictional setting. They were replaced with neutral wording. The list of such words stays outside the repository.
- **No secrets, no private keys, no native executables, no hidden instructions** were found in any input.

## What this does not tell you

- The scan matches **patterns**. It cannot prove that code is safe, and it cannot see a bug it has no rule for.
- Nothing was run, so run-time behaviour was not observed.
- Binary files are checked for type and size, not analysed.
- The scan does **not read git history**. A secret that was committed once and deleted later is still in history. That is why this project is published from a fresh repository with no history.

## Repeat it yourself

```bash
blockrap audit path/to/archive.zip --min-severity low
blockrap audit . --exclude "tests/*"
```

The first line scans one input. The second scans this repository and leaves out the test files, which contain fake personal data on purpose to test the scanner.
