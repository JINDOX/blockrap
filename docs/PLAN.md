# Plan and decisions

The working plan of the project: what it is for, the decisions taken and why, what is done, and what comes next. It is written for maintainers and contributors, and it holds no private data.

## What this project is

A skill repository for Claude. Today it teaches Claude to build in Minecraft, and it is meant to take more areas later. **The skills are the product.** The Python toolkit is the engine behind some of them, and the audit tool is a helper, not the headline.

## Decisions

| # | Decision | Why |
|---|---|---|
| D1 | Write the code and the text new. Other projects were reviewed, not copied. | Original work, with rights that belong to the maintainer. See [PROVENANCE](PROVENANCE.md). |
| D2 | MIT licence, "Copyright (c) 2026 jindox". | Simple and permissive, and it uses the public name only. |
| D3 | The project is called Blockrap. "Minecraft" appears only to say what the skills are for, with a disclaimer. | Trademark: the project is not affiliated with Mojang or Microsoft. See [LEGAL](LEGAL.md). |
| D4 | No personal data anywhere in the repository. Commits use the GitHub `noreply` address. | Privacy. See [PRIVACY-AND-ACCOUNT-SECURITY](PRIVACY-AND-ACCOUNT-SECURITY.md). |
| D5 | The toolkit has no dependencies and supports Python 3.9 to 3.13. | Easy to install, small attack surface. |
| D6 | A blueprint is data and never runs. Live building is localhost only, a dry run first, and has no raw-command mode. | Safety for the player's world. |
| D7 | Publish early, edit while published, and take a backup before each stage. | The maintainer's priority is a working public project that improves in the open. |
| D8 | The skills lead everywhere: the README starts with them, a front-door skill (`blockrap`) routes between them, and the repository installs as a Claude Code plugin. | The maintainer's correction: this is a skill repository for Claude, not a security tool. |
| D9 | The plugin files carry no `version`. | Claude Code then uses the commit as the version, so users who update get every push. A version can be added when releases are tagged. |
| D10 | The seven earlier skills are kept as they were written, apart from the edits listed in [PROVENANCE](PROVENANCE.md). | They are the maintainer's own work and they cover areas that the new skills do not. |
| D11 | Skills that are not written yet are named in the [roadmap](ROADMAP.md), and the README does not claim them. | Honest scope: the suite covers less than the material that was reviewed. |
| D12 | The macOS test jobs run Python 3.9 and 3.13 only. | GitHub's macOS machines are scarce, and jobs were cancelled while waiting for one. |

Decisions D8 to D12 were taken on 2 December 2026.

## Done

- The toolkit: blueprint format, geometry, command generation, Java and Bedrock packs, RCON client, audit scanner. Unit tests for all of it, and tests that check the documentation against the code.
- Twelve skills: five written for this project and seven earlier ones. A front-door skill with workflows, a toolkit guide and an extension guide.
- Plugin and marketplace files, checked with `claude plugin validate`.
- English and Arabic README, with the real output of the tool shown and tested.
- Tests on Linux, Windows and macOS in GitHub Actions, and a check that nothing was copied from the reviewed material.

## Next

1. Run the three examples in the game on Java and on Bedrock, and record the results in the [verification log](VERIFIED.md).
2. Choose the next skills from the [roadmap](ROADMAP.md) and write them, one at a time, each with its own checks.
3. Try the suite on many real requests, and fix the skills where Claude gets it wrong.

## How a change is checked

```bash
python3 -m unittest discover -s tests -t .
python3 tools/check_skills.py
blockrap audit . --exclude "tests/*"
```

If the Claude Code command line is installed, `claude plugin validate .` checks the plugin files as well. A change to a skill also needs its row in the routing table of the `blockrap` skill, in `skills/README.md` and in the two READMEs: `tests/test_suite.py` checks that they agree.
