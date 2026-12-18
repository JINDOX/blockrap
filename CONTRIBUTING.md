# Contributing

Thank you for helping. This is a small project, so the rules are few. They exist to keep the project safe and original.

## Your first contribution, in 10 minutes

You do not need to write code to help. Pick what you enjoy:

| You like | You can | Start here |
|---|---|---|
| Building in the game | Add a blueprint of your own design | [examples/community](examples/community/README.md) |
| Playing and testing | Add a row to the in-game verification log | [docs/VERIFIED.md](docs/VERIFIED.md) |
| Languages | Translate the README | [docs/TRANSLATING.md](docs/TRANSLATING.md) |
| Code | Take an issue labelled [good first issue](https://github.com/jindox/blockrap/labels/good%20first%20issue) | The issue list |

You do not need to ask first. Open a pull request, or comment on an issue to say that you are working on it, so that two people do not do the same work. The checks (tests, skill checks and the self-audit) run on every pull request and must pass. The maintainer reads every pull request as time allows, and small, focused changes are merged faster. Your commit keeps your name in the project history.

## Ground rules

1. **Original work only.** Write your own code and your own words. Do not paste code, documentation or skill text from other projects, not even a few lines. If an idea comes from somewhere else, say so in the pull request and write it in your own words and structure. If a file from another project must be included, open an issue first: it needs a compatible licence, its licence and copyright notice must stay with it, and it must be listed in [docs/PROVENANCE.md](docs/PROVENANCE.md).
2. **Say if an AI helped.** AI-assisted contributions are welcome. Mention it in the pull request, and read and understand everything you submit.
3. **No secrets and no personal data.** No tokens, passwords, real names, home-folder paths or private server addresses, not even in test files. Commit with your GitHub `noreply` email address (see [docs/PRIVACY-AND-ACCOUNT-SECURITY.md](docs/PRIVACY-AND-ACCOUNT-SECURITY.md)).
4. **A test for every change.** New behaviour needs a test that fails without it. A bug fix needs a test that reproduces the bug.
5. **Be kind.** See the [code of conduct](CODE_OF_CONDUCT.md).

## Set up

You need Python 3.9 or newer. The toolkit and most tests need nothing else. The tests of the scripts inside the Bedrock skills use numpy, Pillow and scipy when they are installed (`python3 -m pip install numpy pillow scipy`), and skip with a message when they are not. The `scripts` job in GitHub Actions installs them, so every pull request is checked with them.

```bash
git clone https://github.com/jindox/blockrap
cd blockrap
python3 -m unittest discover -s tests -t .
python3 tools/check_skills.py
blockrap audit . --exclude "tests/*"
```

Before you open a pull request, all three checks must pass. Keep your code working on Python 3.9: no `match` statements, and no `X | Y` type syntax outside annotations.

## Where things are

| Folder | What is in it |
|---|---|
| `blockrap/` | The package: `blueprint` (checks the JSON), `geometry` (shapes), `emit` (commands), `packs` (datapack and behavior pack), `structure` (Java structure files), `rcon` (live build), `cli`, and `audit/` (the scanner) |
| `skills/` | Eleven skills for AI assistants. Start with `blockrap`, the front door that routes a request to the right skill |
| `.claude-plugin/` | The plugin and marketplace files that let Claude Code install the skills |
| `examples/` | Three blueprints, and `community/` with blueprints from other people |
| `tests/` | Unit tests, including tests that check the documentation, the scripts, and the repository itself (`test_repo.py`) |
| `tools/` | `check_skills.py` (skill structure) and `similarity.py` (copied-text finder) |
| `scripts/` | Maintainer scripts: the privacy hooks (`install_hooks.py`, `precommit.py`), the first publish (`publish.py`), the skill packer (`package_skills.py`), and the code they share (`_common.py`). They use only the Python standard library |
| `docs/` | Plan, roadmap, audit notes, provenance, compatibility, in-game verification log, translation guide, privacy and legal pages |

## Adding a blueprint operation

1. Write the geometry in `blockrap/geometry.py` and test it in `tests/test_geometry.py`.
2. Add the operation to the table in `blockrap/blueprint.py`, with every limit checked, and test the good and the bad inputs in `tests/test_blueprint.py`.
3. Make `blockrap/emit.py` produce its commands, and test both editions in `tests/test_emit.py`.
4. Document it in [the blueprint reference](skills/blockrap-build/references/blueprint-format.md). `tests/test_docs.py` builds every `blockrap-steps` example in the docs, so a wrong example fails the tests.

## Adding a skill

Make a folder in `skills/` named like the skill, with a `SKILL.md` that starts with a frontmatter block holding `name` (the same as the folder) and `description` (what it does and when to use it, at most 1,024 characters, no angle brackets). Keep `SKILL.md` under 500 lines and put long material in `references/`. A skill must do what its description says and nothing else, and must not ask for or store secrets.

Then register it, so that the suite stays one product and not a pile of folders: add a row to the routing table of the `blockrap` skill, to the catalog in `skills/README.md`, and to the skills tables in `README.md` and `README.ar.md`. The tests in `tests/test_suite.py` fail until all of them agree. Run `python3 tools/check_skills.py` and the full test suite before you open the pull request. The full guide is [the extension guide](skills/blockrap/references/extending.md), and ideas for new skills are in the [roadmap](docs/ROADMAP.md).

## Writing documentation

- Use simple, direct English. One idea per sentence. Many readers are beginners, and many read English as a second language.
- Commands in fenced `bash` blocks are checked by `tests/test_docs.py` against the real command-line parser. Write them in full, with real options.
- Tag JSON examples: `json blockrap-steps` for a list of steps, `json blockrap-palette` for a palette, or a full blueprint with a `"schema"` key.
- Numbers in the blueprint reference must match the constants in the code. The tests compare them.
- Arabic pages: put the text in `<div dir="rtl" lang="ar">` blocks and keep code blocks outside them, so code stays left-to-right.

## Writing tests

- Build the files a test needs inside the test. Do not commit world files, structure files or screenshots.
- Make a test fail for the right reason: assert the message or the value that names the problem, not only that something was raised.
- A test class that compares long lists should extend `QuickFailureCase` from `tests/quickfail.py`. With a plain `unittest.TestCase`, a failed comparison of a long list can take a minute to explain, and the run looks like a hang.
- A test that needs numpy or Pillow must skip with a clear message when the package is missing, and must fail instead when `BLOCKRAP_REQUIRE_NUMPY=1` or `BLOCKRAP_REQUIRE_PILLOW=1` is set (the `scripts` job sets both).
- A test that runs git extends `GitCase` from `tests/scripthelp.py`. It gives every test its own folder, repository and home folder, and keeps your own git settings out, so the result is the same on every computer.
- Write a sample email address at an `example` domain (`name@example.com`), or build it while the test runs, as `tests/scripthelp.py` does. `tests/test_repo.py` fails when any tracked file holds another address.
- When a document, a hook or git itself relies on a value (the name of an environment variable, the marker line in a hook, the scissors line of git), write the value out in full in a test as well. A test that only reads the constant from the code cannot notice when the constant changes.
- `tests/test_repo.py` checks the repository itself: which files are tracked, hidden characters, trailing spaces, file sizes, and whether the documents agree with the code and with the CI workflow. Its messages name the file and the rule.

## Reporting what you saw in the game

The packs are unit-tested but have not been run in the game by the maintainers, so your report is valuable. Add a row to [the verification log](docs/VERIFIED.md) with a pull request, or open an issue with the game edition and exact version, the blueprint (or example name), the command you ran, what you expected, and what happened. Do not include your world files, server address or passwords.

## Pull requests

Keep them small and say what and why. By contributing you agree that your work is released under the [MIT licence](LICENSE), and that you wrote it or have the right to share it.
