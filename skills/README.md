# Skills

A skill is a folder with a `SKILL.md` file (instructions for an AI assistant such as Claude) and, sometimes, helper scripts and reference pages. This folder holds eleven of them. Four were written for this project. Seven are earlier work of the maintainer that is kept here; see [PROVENANCE](../docs/PROVENANCE.md).

## Written for this project

| Skill | Use it to |
|---|---|
| [blockrap-build](blockrap-build/SKILL.md) | Turn a build idea into a small JSON blueprint, check it, and compile it into a Java datapack or a Bedrock behavior pack. |
| [blockrap-design](blockrap-design/SKILL.md) | Make a build look good, not only valid: proportions, palettes, and ten ready-made step patterns. |
| [blockrap-control](blockrap-control/SKILL.md) | Build live in your own Java Edition world over RCON, on localhost only, with a dry run first. |
| [skill-audit](skill-audit/SKILL.md) | Check a skill, plugin or zip file for safety and privacy problems before you install it or publish it. |

## Earlier work, kept here

| Skill | Use it to |
|---|---|
| [minecraft-bedrock-addon](minecraft-bedrock-addon/SKILL.md) | Build a Bedrock add-on (`.mcaddon` / `.mcpack`) from a plain-language idea, or fix an existing one. |
| [bedrock-addon-merge-fps](bedrock-addon-merge-fps/SKILL.md) | Merge several Bedrock add-ons into one and study FPS and TPS tricks. |
| [bedrock-commandblocks-to-functions](bedrock-commandblocks-to-functions/SKILL.md) | Turn command blocks into `.mcfunction` files with a time-sliced scheduler. |
| [bedrock-organized-city-generator](bedrock-organized-city-generator/SKILL.md) | Plan and generate a large, organised city directly into Bedrock chunk data. |
| [bedrock-world-leveldb](bedrock-world-leveldb/SKILL.md) | Read, check and edit a Bedrock world file offline in pure Python. |
| [java-structures-to-bedrock](java-structures-to-bedrock/SKILL.md) | Import Java build files (`.litematic`, `.bp`) into a Bedrock world. |
| [mc-master-builder](mc-master-builder/SKILL.md) | Build a verified `.mcaddon` from a request or a reference image. |

## Rules for every skill here

- The folder name equals the `name` in the frontmatter (lowercase letters, digits and hyphens).
- `SKILL.md` stays under 500 lines. Long material goes into `references/`.
- Every path and link written in a skill must exist. `python3 tools/check_skills.py` checks this, and so does the test suite.
- Helper files that are copied between skills (`bdb.py`) must stay byte-for-byte identical.
- No secrets, no personal data, no caches. Run `blockrap audit skills` before you commit.

## Using a skill

Claude Code reads skills from a `skills` folder in a project or in your home folder. Copy the folders you want, or run `python3 scripts/package_skills.py` to make one `.skill` zip file per skill. Read a skill before you install it, the same as any other program.
