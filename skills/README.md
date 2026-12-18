# Skills

A skill is a folder with a `SKILL.md` file (instructions for an AI assistant such as Claude) and, sometimes, helper scripts and reference pages. This folder holds eleven skills, and they work as one suite: a request moves from skill to skill. See [PROVENANCE](../docs/PROVENANCE.md) for where everything comes from.

**Start with [blockrap](blockrap/SKILL.md).** It is the front door: it asks the questions that matter, routes the request to the right skill, and keeps one workflow and one set of safety rules across all of them.

**The name tells the type.** Every name is `blockrap` or starts with `blockrap-`. The next word says what the skill is for: `design`, `build`, `live` and `audit` are the general ones, and every `blockrap-bedrock-…` skill is for Bedrock Edition.

## Front door

| Skill | Use it to |
|---|---|
| [blockrap](blockrap/SKILL.md) | Start here. Route a Minecraft request to the right skill, with one shared workflow and safety rules. |

## Design and build

| Skill | Use it to | Edition |
|---|---|---|
| [blockrap-design](blockrap-design/SKILL.md) | Make a build look good, not only valid: proportions, palettes, and ten ready-made step patterns. | Both |
| [blockrap-build](blockrap-build/SKILL.md) | Turn a build idea into a small JSON blueprint, check it, and compile it into a Java datapack or a Bedrock behavior pack. | Both |
| [blockrap-live](blockrap-live/SKILL.md) | Build live in your own Java Edition world over RCON, on localhost only, with a dry run first. | Java |

## Bedrock specialists

| Skill | Use it to | Edition |
|---|---|---|
| [blockrap-bedrock-architect](blockrap-bedrock-architect/SKILL.md) | Build a large or picture-driven structure as a checked `.mcaddon` with a preview image. | Bedrock |
| [blockrap-bedrock-addon](blockrap-bedrock-addon/SKILL.md) | Build, fix, merge and tune Bedrock add-ons (`.mcaddon` / `.mcpack`), including FPS and TPS. | Bedrock |
| [blockrap-bedrock-commandblocks](blockrap-bedrock-commandblocks/SKILL.md) | Turn command blocks into `.mcfunction` files with a time-sliced scheduler. | Bedrock |
| [blockrap-bedrock-city](blockrap-bedrock-city/SKILL.md) | Plan and generate a large, organised city directly into Bedrock chunk data. | Bedrock |
| [blockrap-bedrock-world](blockrap-bedrock-world/SKILL.md) | Read, check and edit a Bedrock world file offline in pure Python. | Bedrock |
| [blockrap-bedrock-import](blockrap-bedrock-import/SKILL.md) | Import Java build files (`.litematic`, `.bp`, `.schem`, `.nbt`) into a Bedrock world. | Java to Bedrock |

## Safety

| Skill | Use it to | Edition |
|---|---|---|
| [blockrap-audit](blockrap-audit/SKILL.md) | Check a skill, plugin or zip file for safety and privacy problems before you install it or publish it. | Any |

## Rules for every skill here

- The folder name equals the `name` in the frontmatter (lowercase letters, digits and hyphens), and it is `blockrap` or starts with `blockrap-`.
- The frontmatter carries `license: MIT`.
- `SKILL.md` stays under 500 lines. Long material goes into `references/`.
- Every skill ends with a `## Hand-offs` section that names the skills to use before it, beside it and after it. Only skills that exist may be named, and every skill except `blockrap` also points back to `blockrap`.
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
