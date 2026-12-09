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
| D10 | The skills are one suite: one structure for every `SKILL.md` (when to use it and when not, workflow, checks, rules, hand-offs), one front door, and one naming rule. | A request moves from skill to skill, so the skills have to fit together. A pile of separate files is not a suite. |
| D11 | Skills that are not written yet are named in the [roadmap](ROADMAP.md), and the README does not claim them. | Honest scope: the suite covers less than the material that was reviewed. |
| D12 | The macOS test jobs run Python 3.9 and 3.13 only. | GitHub's macOS machines are scarce, and jobs were cancelled while waiting for one. |
| D13 | Every skill is named `blockrap` or `blockrap-` plus its type, and all Bedrock skills are `blockrap-bedrock-…`. | The name tells the type, and the skills sort together in every list. |
| D14 | Every skill ends with a `## Hand-offs` section (before, alongside, after) and carries `license: MIT`. | The suite is one product: a request moves from skill to skill, and a skill copied alone still says what it needs and under which licence it is shared. |
| D15 | The documentation tests cover every skill page. | A skill is only as trustworthy as the commands, paths and examples in it, so they are checked like the code. |
| D16 | Skills with overlapping subjects name each other in their descriptions, the hub routes a multi-skill request in a fixed order, and no description or page promises a file type or a feature that no skill handles. | A fresh agent that had only the descriptions chose the wrong skill for lag, for RCON setup and for `.schem` files. Tests now protect each of those routes. |
| D17 | The scripts inside the Bedrock skills get unit tests like the toolkit. A separate CI job installs the packages they need (numpy, Pillow and scipy, pinned), so the tests that need those packages run there. Where such a package is missing on a developer's machine, those tests skip and say why. | Before this, those scripts had no tests. Writing them found real bugs: upside-down stairs, top-half trapdoors and hanging dripstone were translated as if they were normal; loaders crashed with unhelpful errors or used too much memory on damaged or oversized files; and a command-block gate used the wrong position for negative coordinates. The two add-on scripts were rewritten after the same kind of tests: they crashed on a manifest without a header, on a pack list that was not a list, and on a dangling link; they called a version a mismatch when it was written as a string in one place and as a list in another; they did not read imports that run over several lines; they showed a `getEntities()` call as a removed API; they said there were no problems for a folder that is not a world; they always exited with 0; and the inventory skipped every pack below a folder called `subpacks`. The tests of those two scripts were checked in the same way as in D18: all 246 small changes to the code were caught. |
| D18 | The maintainer scripts (the privacy hooks and the first publish) and the repository itself get tests too. The repository tests check every tracked file: only expected email addresses, no hidden characters, no stray spaces, no cache or private files, and documents that agree with the code, with this plan and with the CI workflow. Sample addresses in tests are written at `example` domains or built while the test runs. | These scripts exist to protect the maintainer's privacy, so a silent bug in them is worse than a failing test. Writing the tests found real problems: a commit-message check that skipped lines starting with `#`, an address check that accepted a trailing new line, project checks that left a cache folder in the project, and a hook installer that reported success when git was set to run no hooks at all. The continuous checks then showed one more, a rare clash on one Linux job: after a commit git starts a clean-up in the background, and it could still hold a file in the temporary repository at the moment a test removed it. The scripts now switch that background work off in their isolated git environment. The tests were then checked by changing the code in 605 small ways (an operator, a constant, a dropped statement), with a script that the maintainer runs by hand and that is not part of the repository: the tests failed for 586 of the changes, and the other 19 do not change what the code does. |

Decisions D8 to D12 were taken on 2 December 2026, D13 to D15 on 3 December 2026, D16 on 4 December 2026, D17 on 5 December 2026, and D18 on 6 December 2026.

## Done

- The toolkit: blueprint format, geometry, command generation, Java and Bedrock packs, RCON client, audit scanner. Unit tests for all of it, and tests that check the documentation against the code.
- Eleven skills, with a front-door skill that has workflows, a toolkit guide and an extension guide, and hand-offs that link every skill to the others.
- Unit tests for the scripts inside the Bedrock skills (add-on, import, world, command blocks, city, and the self-test of the architect skill). They run on files that the tests write themselves, and a separate CI job runs the tests that need numpy, Pillow and scipy.
- Tests for the maintainer scripts (the privacy hooks and the first publish) with real git, and for the repository itself: every tracked file, and the documents against the code and the CI workflow.
- Plugin and marketplace files, checked with `claude plugin validate`.
- English and Arabic README, with the real output of the tool shown and tested.
- Tests on Linux, Windows and macOS in GitHub Actions, and a check that nothing was copied from the reviewed material.

## Next

1. Run the three examples in the game on Java and on Bedrock, and record the results in the [verification log](VERIFIED.md).
2. Try the import and world scripts on files made by the real tools (Litematica, Axiom) and on real Bedrock worlds, and write down what differs from the files the tests build.
3. Choose the next skills from the [roadmap](ROADMAP.md) and write them, one at a time, each with its own checks.
4. Try the suite on many real requests, and fix the skills where Claude gets it wrong.

## How a change is checked

```bash
python3 -m unittest discover -s tests -t .
python3 tools/check_skills.py
blockrap audit . --exclude "tests/*"
```

If the Claude Code command line is installed, `claude plugin validate .` checks the plugin files as well. A change to a skill also needs its row in the routing table of the `blockrap` skill, in `skills/README.md` and in the two READMEs, and a `## Hand-offs` section that names real skills: `tests/test_suite.py` checks that they agree.
