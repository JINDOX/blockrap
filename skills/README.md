# Skills

A skill is a folder with a `SKILL.md` file (instructions for an AI assistant such as Claude) and, sometimes, helper scripts and reference pages. This folder holds twelve skills. Five were written for this project, and seven are earlier work of the maintainer that is kept here; see [PROVENANCE](../docs/PROVENANCE.md).

**Start with [blockrap](blockrap/SKILL.md).** It is the front door: it asks the questions that matter, routes the request to the right skill, and keeps one workflow and one set of safety rules across all of them.

## Front door

| Skill | Use it to | Origin |
|---|---|---|
| [blockrap](blockrap/SKILL.md) | Start here. Route a Minecraft request to the right skill, with one shared workflow and safety rules. | Written for this project |

## Design and build

| Skill | Use it to | Edition | Origin |
|---|---|---|---|
| [blockrap-design](blockrap-design/SKILL.md) | Make a build look good, not only valid: proportions, palettes, and ten ready-made step patterns. | Both | Written for this project |
| [blockrap-build](blockrap-build/SKILL.md) | Turn a build idea into a small JSON blueprint, check it, and compile it into a Java datapack or a Bedrock behavior pack. | Both | Written for this project |
| [blockrap-control](blockrap-control/SKILL.md) | Build live in your own Java Edition world over RCON, on localhost only, with a dry run first. | Java | Written for this project |
| [mc-master-builder](mc-master-builder/SKILL.md) | Build a large or picture-driven structure as a checked `.mcaddon`. | Bedrock | Earlier work |

## Bedrock add-ons, worlds and conversion

| Skill | Use it to | Edition | Origin |
|---|---|---|---|
| [minecraft-bedrock-addon](minecraft-bedrock-addon/SKILL.md) | Build a Bedrock add-on (`.mcaddon` / `.mcpack`) from a plain-language idea, or fix an existing one. | Bedrock | Earlier work |
| [bedrock-addon-merge-fps](bedrock-addon-merge-fps/SKILL.md) | Merge several Bedrock add-ons into one and study FPS and TPS tricks. | Bedrock | Earlier work |
| [bedrock-commandblocks-to-functions](bedrock-commandblocks-to-functions/SKILL.md) | Turn command blocks into `.mcfunction` files with a time-sliced scheduler. | Bedrock | Earlier work |
| [bedrock-organized-city-generator](bedrock-organized-city-generator/SKILL.md) | Plan and generate a large, organised city directly into Bedrock chunk data. | Bedrock | Earlier work |
| [bedrock-world-leveldb](bedrock-world-leveldb/SKILL.md) | Read, check and edit a Bedrock world file offline in pure Python. | Bedrock | Earlier work |
| [java-structures-to-bedrock](java-structures-to-bedrock/SKILL.md) | Import Java build files (`.litematic`, `.bp`) into a Bedrock world. | Java to Bedrock | Earlier work |

## Safety

| Skill | Use it to | Edition | Origin |
|---|---|---|---|
| [skill-audit](skill-audit/SKILL.md) | Check a skill, plugin or zip file for safety and privacy problems before you install it or publish it. | Any | Written for this project |

## Rules for every skill here

- The folder name equals the `name` in the frontmatter (lowercase letters, digits and hyphens).
- `SKILL.md` stays under 500 lines. Long material goes into `references/`.
- Every path and link written in a skill must exist. `python3 tools/check_skills.py` checks this, and so does the test suite.
- Helper files that are copied between skills (`bdb.py`) must stay byte-for-byte identical.
- Every skill is listed in the routing table of the `blockrap` skill and in the tables above and in the main README. The tests fail when they disagree.
- No secrets, no personal data, no caches. Run `blockrap audit skills` before you commit.

How to add a skill: [the extension guide](blockrap/references/extending.md).

## Using the skills

**As a Claude Code plugin** (all of them at once):

```bash
claude plugin marketplace add jindox/blockrap
claude plugin install blockrap@blockrap
```

**By hand.** Claude Code reads skills from `~/.claude/skills/` (every project) and from `.claude/skills/` (one project). Copy the folders you want there. Any other agent that reads `SKILL.md` folders can use them too, and `python3 scripts/package_skills.py` makes one `.skill` zip per skill.

Read a skill before you install it, the same as any other program.
