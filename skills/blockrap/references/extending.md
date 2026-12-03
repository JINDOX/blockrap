# Adding a skill to the suite

This page is for the maintainer and for contributors. The suite grows one skill at a time, and a few small checks keep it consistent.

## 1. Decide if it is a new skill

A skill does one job for one kind of request. Add a new skill when the request, the steps and the checks differ from the existing ones. Add a section or a reference page to an existing skill when only a detail is new. If a `SKILL.md` grows past 500 lines, move the long material into `references/` or split the skill.

## 2. Write it

1. Make a new folder named `NAME` inside the `skills` folder. `NAME` is `blockrap-` followed by the type of the skill, in lowercase words joined by single hyphens (`blockrap-bedrock-world`: Bedrock Edition, world files). Every skill for Bedrock Edition starts with `blockrap-bedrock-`. `NAME` equals the `name` in the frontmatter.
2. Start `SKILL.md` with a frontmatter block that holds `name`, `license: MIT` and `description`. The description says what the skill does and when to use it, in the words a user would say, in at most 1,024 characters, without angle brackets. Models tend to under-use skills, so name the situations clearly.
3. Write the body in the imperative and explain why a rule matters. Put long material in `references/`, and deterministic work in `scripts/`.
4. State what the skill never does, and what it checked and did not check. Say "not tested in the game" where that is true.
5. End with a `## Hand-offs` section of three lines, **Before:**, **Alongside:** and **After:**, that name existing skills in backticks. Name `blockrap` (the front door) in it, so that a reader who landed here by accident can find the way back.
6. Keep secrets and personal data out of every file, including examples and test data.

## 3. Register it in four places

The tests in `tests/test_suite.py` fail until all four agree:

1. The routing table in the main `SKILL.md` of the `blockrap` skill, with what the skill hands back.
2. The catalog in `skills/README.md`.
3. The skills tables in `README.md` and `README.ar.md`, and the count in their first paragraph.
4. The `## Hand-offs` section of at least one existing skill, so that a request can reach the new skill from another one.

## 4. Check it

```bash
python3 tools/check_skills.py
python3 -m unittest discover -s tests -t .
blockrap audit . --exclude "tests/*"
```

A script needs its own tests in `tests/`. If the Claude Code command line is installed, `claude plugin validate .` checks the plugin files too. The `.claude-plugin/` folder needs no change for a new skill inside `skills/`: Claude Code finds it by itself.

## 5. Say where it came from

Add the skill to `docs/PROVENANCE.md`. If you wrote it for this project, say so. If any text, code or data comes from another project, it needs a compatible licence, its licence and copyright notice stay with it, and the file is listed there. Never remove another author's notice.

## 6. A different area, not only Minecraft

If the repository later holds skills for another subject, keep each subject in its own plugin: a folder `plugins/NAME/` with its own `.claude-plugin/plugin.json` and `skills/`, listed in `.claude-plugin/marketplace.json`. The Minecraft skills stay where they are.
