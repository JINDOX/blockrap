# Blockrap

> **Blueprint in, build out.** Describe a build in a small JSON file and compile it into a Minecraft **Java datapack** or a **Bedrock behavior pack**. The same toolkit **audits AI skills and zip files** for secrets, prompt injection and privacy leaks, without running them. Pure Python, no dependencies, MIT licence.

[![CI](https://github.com/jindox/blockrap/actions/workflows/ci.yml/badge.svg)](https://github.com/jindox/blockrap/actions/workflows/ci.yml)

**Why you might like it**

- **No dependencies.** Python's standard library only. Python 3.9 to 3.13.
- **Plain output you can read.** A pack is a text file of `fill` and `setblock` commands (see the quick start below). No binary files and no hidden steps.
- **Safe by design.** A blueprint is data and is never run. Block ids, sizes and file names are checked. The audit reads files and archives without running them. Every safety rule has a test.
- **Tested on Linux, Windows and macOS** by GitHub Actions.
- **Easy to join.** Small first issues, and a ten-minute path to a first contribution: see [CONTRIBUTING](CONTRIBUTING.md).

> **Status: alpha (0.1.0).** The code has a full unit-test suite and passes it on Python 3.9 to 3.13. The packs it writes have **not been run inside the game yet**. [What is verified, and what is not](docs/COMPATIBILITY.md).
>
> **Not an official Minecraft product. Not approved by or associated with Mojang or Microsoft.** See [LEGAL](docs/LEGAL.md).
>
> Written with the help of an AI assistant (Claude). Read the code before you trust it. See [PROVENANCE](docs/PROVENANCE.md) for where everything comes from.

Read this in Arabic: [README.ar.md](README.ar.md).

## What is in the box

| Part | What it does | Command |
|---|---|---|
| Blueprint compiler | Checks a JSON blueprint and writes a datapack (Java) or behavior pack (Bedrock) | `blockrap validate`, `stats`, `compile` |
| Live build | Sends the build to your own Java server through RCON, on localhost only | `blockrap send` |
| Skill audit | Scans skills, plugins and zip files without running them | `blockrap audit` |
| Skills for AI assistants | Eleven skills that teach an assistant to use all of the above | [skills/](skills/README.md) |

There are no dependencies. You need Python 3.9 or newer.

## Install

```bash
git clone https://github.com/jindox/blockrap
cd blockrap
python3 -m pip install .
```

You can also run it without installing: `python3 -m blockrap --help` from the project folder.

## Quick start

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

## A blueprint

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

## Build live on your own server (Java only)

```bash
blockrap send cottage.json --origin 100 64 -200
```

This is a **dry run**: it prints what it would do and sends nothing. Add `--yes` to really send. The tool:

- talks only to your own computer (`127.0.0.1`), because RCON is not encrypted;
- reads the password from the `BLOCKRAP_RCON_PASSWORD` environment variable or a hidden prompt, never from the command line;
- has no raw-command mode: it can only send `fill` and `setblock` commands built from a validated blueprint (in the Nether or the End they are wrapped in `execute in <dimension> run`).

Setup steps and the full safety model are in [`skills/blockrap-control`](skills/blockrap-control/SKILL.md). Bedrock servers have no RCON, so use the pack route there.

## Check a skill before you install it

```bash
blockrap audit path/to/skill-or-zip --min-severity medium
```

The audit reads files and archives **without running or extracting them**. It looks for secrets, pipe-to-shell installs, hidden Unicode, prompt-injection phrases, risky GitHub workflow settings, personal data such as home paths, and words you list yourself (for example your real name). A clean report is **not** proof that something is safe: it finds patterns, and you still have to read what you install. How it was used on this project: [docs/AUDIT.md](docs/AUDIT.md).

## Safety by design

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
blockrap/        the Python package (blueprint, geometry, emit, packs, rcon, cli, audit/)
skills/          eleven skills for AI assistants
examples/        three blueprints, and community/ for builds shared by other people
tests/           unit tests
tools/           developer checks (skill structure, copied-text finder)
docs/            plan, audit notes, provenance, compatibility, privacy, legal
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
