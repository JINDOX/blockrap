# Blockrap

> **Skills that teach Claude to build in Minecraft.** Eleven skills for Claude Code and for any agent that reads `SKILL.md` files: design a build, compile it into a Java datapack or a Bedrock pack, place it live on your own server, and fix, merge or convert Bedrock add-ons and worlds. A small Python toolkit with no dependencies does the exact work, so builds are checked and repeatable instead of improvised. MIT licence.

[![CI](https://github.com/jindox/blockrap/actions/workflows/ci.yml/badge.svg)](https://github.com/jindox/blockrap/actions/workflows/ci.yml)

**Why you might like it**

- **One front door.** The `blockrap` skill asks the questions that matter (edition, version, what exists), picks the right specialised skill, and keeps the same workflow everywhere: design, build, check, hand over, back up.
- **Checked, not improvised.** A build starts as a small JSON blueprint that code validates and compiles into plain `fill` and `setblock` commands that you can read. No typos in hundreds of hand-typed commands, and no block names from the wrong edition.
- **Both editions.** Java datapacks and Bedrock behavior packs from one blueprint, plus skills for Bedrock add-ons, worlds and command blocks.
- **Safe by design.** A blueprint is data and never runs. Live building is localhost-only, with a dry run first. The `blockrap-audit` skill checks third-party skills before you install them.
- **Plain Python.** The toolkit uses only the standard library, runs on Python 3.9 to 3.13, and is tested on Linux, Windows and macOS by GitHub Actions. A few scripts inside the Bedrock skills need numpy or Pillow, and each skill page says so.
- **Easy to join.** Small first issues and a ten-minute path to a first contribution: see [CONTRIBUTING](CONTRIBUTING.md).

> **Status: alpha (0.1.0).** The toolkit has a full unit-test suite and passes it on Python 3.9 to 3.13, and most scripts inside the Bedrock skills have unit tests too. The packs it writes have **not been run inside the game yet**, the scripts have not been tried on files from the real tools or on real worlds, and the skills have been checked for structure but not tested on a wide range of real requests. [What is verified, and what is not](docs/COMPATIBILITY.md).
>
> **Not an official Minecraft product. Not approved by or associated with Mojang or Microsoft.** See [LEGAL](docs/LEGAL.md).
>
> Written with the help of an AI assistant (Claude). Read the code before you trust it. See [PROVENANCE](docs/PROVENANCE.md) for where everything comes from.

Available languages: [العربية](README.ar.md) · [简体中文](README.zh-CN.md)

## Install the skills

**As a Claude Code plugin** (all eleven skills at once):

```bash
claude plugin marketplace add jindox/blockrap
claude plugin install blockrap@blockrap
```

Inside a session the same steps are `/plugin marketplace add jindox/blockrap` and `/plugin install blockrap@blockrap`. The skills then appear as `blockrap:blockrap`, `blockrap:blockrap-build` and so on. Read a skill before you install it, the same as any other program.

**By hand.** Copy the folders you want from [skills/](skills/README.md) into `~/.claude/skills/` (every project) or `.claude/skills/` (one project). Any other agent that reads `SKILL.md` folders can use them too, and `python3 scripts/package_skills.py` makes one `.skill` zip per skill.

The build skills call the `blockrap` command. It needs no installation: the front-door skill explains how Claude runs it from a clone, and the section "The toolkit behind the skills" below shows how to install it.

## What you can ask Claude

Once the skills are installed, plain requests are enough. For example:

| You say | What happens |
|---|---|
| "Build me a small stone watchtower for my Java world." | The front door routes to design and build. You get a datapack and the command that runs it. |
| "Put it in my world at 100 64 -200, but show me first." | `blockrap-live` makes a dry run, asks you to back up, then sends the build over RCON on your own computer. |
| "Make a big castle from this picture for my Bedrock world." | `blockrap-bedrock-architect` builds a checked `.mcaddon` with a preview image. |
| "My Bedrock world lags: it has hundreds of command blocks." | `blockrap-bedrock-commandblocks` sorts them and converts the continuous ones into functions. |
| "Is this skill safe to install?" | `blockrap-audit` scans it without running anything. |

## The eleven skills

The name of a skill tells you its type. Every name starts with `blockrap`, and the next word says what the skill is for. All the `blockrap-bedrock-…` skills are for Bedrock Edition.

**Start here, design and build**

| Skill | Use it to | Edition |
|---|---|---|
| [blockrap](skills/blockrap/SKILL.md) | Start here: route a request to the right skill, with one shared workflow and safety rules | Both |
| [blockrap-design](skills/blockrap-design/SKILL.md) | Make a build look good, not only valid: proportions, palettes and ready-made step patterns | Both |
| [blockrap-build](skills/blockrap-build/SKILL.md) | Turn a build idea into a JSON blueprint, check it, and compile a Java datapack or a Bedrock behavior pack | Both |
| [blockrap-live](skills/blockrap-live/SKILL.md) | Build live in your own Java world over RCON, on localhost only, with a dry run first | Java |

**Bedrock specialists**

| Skill | Use it to | Edition |
|---|---|---|
| [blockrap-bedrock-architect](skills/blockrap-bedrock-architect/SKILL.md) | Build a large or picture-driven structure as a checked `.mcaddon` with a preview image | Bedrock |
| [blockrap-bedrock-addon](skills/blockrap-bedrock-addon/SKILL.md) | Build, fix, merge and tune Bedrock add-ons, including FPS and TPS | Bedrock |
| [blockrap-bedrock-commandblocks](skills/blockrap-bedrock-commandblocks/SKILL.md) | Turn command blocks into `.mcfunction` files with a time-sliced scheduler | Bedrock |
| [blockrap-bedrock-city](skills/blockrap-bedrock-city/SKILL.md) | Plan and generate a large, organised city directly into Bedrock chunk data | Bedrock |
| [blockrap-bedrock-world](skills/blockrap-bedrock-world/SKILL.md) | Read, check and edit a Bedrock world file offline in pure Python | Bedrock |
| [blockrap-bedrock-import](skills/blockrap-bedrock-import/SKILL.md) | Import Java build files (`.litematic`, `.bp`, `.schem`, `.nbt`) into a Bedrock world | Java to Bedrock |

**Safety**

| Skill | Use it to | Edition |
|---|---|---|
| [blockrap-audit](skills/blockrap-audit/SKILL.md) | Check a skill, plugin or zip for safety and privacy problems before you install or publish it | Any |

The skills hand work to each other. Each one ends with a short list of what to use before it, beside it and after it, so a request such as "a castle in my Bedrock world" moves from design to build to world file without you naming the steps. [PROVENANCE](docs/PROVENANCE.md) says where everything in the project comes from. Ideas for the next skills are in the [roadmap](docs/ROADMAP.md), and you can ask for one there.

## The toolkit behind the skills

The build skills use one small command, `blockrap`. It is made of three parts, and there are no dependencies: you need Python 3.9 or newer.

| Part | What it does | Command |
|---|---|---|
| Blueprint compiler | Checks a JSON blueprint and writes a datapack (Java), a behavior pack (Bedrock) or a Java structure file (`.nbt`, `.schem`) | `blockrap validate`, `stats`, `compile`, `structure` |
| Live build | Sends the build to your own Java server through RCON, on localhost only | `blockrap send` |
| Skill audit | Scans skills, plugins and zip files without running them | `blockrap audit` |

### Install the command

```bash
git clone https://github.com/jindox/blockrap
cd blockrap
python3 -m pip install .
```

You can also run it without installing: `python3 -m blockrap --help` from the project folder.

### Quick start

```bash
blockrap example cottage > cottage.json
blockrap validate cottage.json
blockrap compile cottage.json -o out --target java --zip
```

1. **Back up your world.**
2. Put the folder `out/cottage_datapack` (or the `.zip`) into your world's `datapacks` folder and run `/reload`.
3. Stand where the build should start, on flat ground, with cheats on.
4. Run `/function blockrap:cottage`.

For Bedrock use `--target bedrock --zip`, open the `.mcpack` file, turn the pack on for your world, and run `/function blockrap/cottage`. The build appears relative to where you stand: x grows east, y grows up, z grows south.

The pack is plain text. Open `out/cottage_datapack/data/blockrap/function/cottage.mcfunction` and you can read the commands that the game runs. After two comment lines, it starts like this:

```text blockrap-output cottage
fill ~ ~ ~ ~8 ~ ~6 minecraft:oak_planks
setblock ~4 ~ ~3 minecraft:glowstone
fill ~1 ~1 ~1 ~7 ~4 ~5 minecraft:air
```

A `~` means "relative to where you stand". Besides this file, the pack holds only a short `README.txt` and a `pack.mcmeta`.

### A blueprint

A blueprint is plain data. Nothing in it is ever run. This one is a tiny hut:

```json
{
  "schema": "blockrap/1",
  "name": "Hut",
  "description": "A tiny hut. Stand at its south-west corner.",
  "palette": { "wall": "minecraft:oak_planks", "roof": "minecraft:spruce_planks" },
  "steps": [
    { "op": "box", "from": [0, 0, 0], "to": [4, 3, 4], "block": "wall", "mode": "hollow", "inside": "air" },
    { "op": "clear", "from": [2, 1, 0], "to": [2, 2, 0] },
    { "op": "pyramid", "from": [-1, 4, -1], "to": [5, 4, 5], "block": "roof" }
  ]
}
```

The steps are `fill`, `box`, `set`, `clear`, `cylinder`, `sphere`, `pyramid` and `repeat`. If something is wrong, `blockrap validate` lists every problem at once with a path such as `$.steps[2].to`. The full format is in the [blueprint reference](skills/blockrap-build/references/blueprint-format.md), and [`examples/`](examples/README.md) has three complete builds.

### A structure file instead of a pack (Java only)

```bash
blockrap structure cottage.json -o out
blockrap structure cottage.json -o out --format schem
```

The first command writes `out/cottage.nbt`, a vanilla structure file for structure blocks and the `/place template` command. The second writes `out/cottage.schem`, a schematic for WorldEdit. The tool prints where to copy the file and the command that loads it, so the build lands where the pack would put it. These files are checked by unit tests but have **not been loaded in the game yet**. Details are in [the build skill](skills/blockrap-build/SKILL.md).

### Build live on your own server (Java only)

```bash
blockrap send cottage.json --origin 100 64 -200
```

This is a **dry run**: it prints what it would do and sends nothing. Add `--yes` to really send. The tool:

- talks only to your own computer (`127.0.0.1`), because RCON is not encrypted;
- reads the password from the `BLOCKRAP_RCON_PASSWORD` environment variable or a hidden prompt, never from the command line;
- has no raw-command mode: it can only send `fill` and `setblock` commands built from a validated blueprint (in the Nether or the End they are wrapped in `execute in <dimension> run`).

Setup steps and the full safety model are in [`skills/blockrap-live`](skills/blockrap-live/SKILL.md). Bedrock servers have no RCON, so use the pack route there.

### Check a skill before you install it

```bash
blockrap audit path/to/skill-or-zip --min-severity medium
```

The audit reads files and archives **without running or extracting them**. It looks for secrets, pipe-to-shell installs, hidden Unicode, prompt-injection phrases, risky GitHub workflow settings, personal data such as home paths, and words you list yourself (for example your real name). A clean report is **not** proof that something is safe: it finds patterns, and you still have to read what you install. How it was used on this project: [docs/AUDIT.md](docs/AUDIT.md).

## Safe by design

| Risk | What Blockrap does |
|---|---|
| A blueprint smuggles extra commands into a pack | Block ids must match a strict pattern. Spaces, semicolons, braces, `..` and invisible characters are rejected. |
| A blueprint is huge or deeply nested | Hard limits on file size, steps, repeat depth, coordinates and total placements. |
| A pack overwrites files outside its folder | File names are checked before anything is written. Absolute paths, `..` and symbolic links that lead outside are refused, and a folder that already has files needs `--force`. |
| An archive attacks the scanner | Archives are read in memory. Path traversal, symbolic links and zip bombs are refused. |
| A live build goes wrong | Dry run by default, a command cap, remote hosts refused, and a back-up reminder at every step. |

Every row has tests. Details: [SECURITY.md](SECURITY.md).

## Project layout

```text
skills/          eleven skills for AI assistants (start with skills/blockrap)
.claude-plugin/  plugin and marketplace files, so Claude Code can install the skills
blockrap/        the Python toolkit (blueprint, geometry, emit, packs, rcon, cli, audit/)
examples/        three blueprints, and community/ for builds shared by other people
tests/           unit tests
tools/           developer checks (skill structure, copied-text finder)
docs/            roadmap, audit notes, provenance, compatibility, privacy, legal
```

## Develop

```bash
python3 -m unittest discover -s tests -t .
python3 tools/check_skills.py
blockrap audit . --exclude "tests/*"
```

Please read [CONTRIBUTING.md](CONTRIBUTING.md) first. It starts with ways to help that need no code: share a build, log what you saw in the game, or translate this page. Security problems go through the private route in [SECURITY.md](SECURITY.md), not a public issue.

## Licence

[MIT](LICENSE). Copyright (c) 2026 jindox. Minecraft is a trademark of Mojang Synergies AB. This project is not affiliated with it.
