# Provenance

Where everything in this repository comes from, what was kept out, and how that was checked.

## In short

- **Written for this project:** everything in `blockrap/`, `tools/`, `tests/`, `examples/`, `docs/`, `.claude-plugin/`, the files in the project root, and five skills: `blockrap` (the front door), `blockrap-build`, `blockrap-design`, `blockrap-control` and `skill-audit`.
- **Earlier work of the maintainer, kept here:** seven skills (`minecraft-bedrock-addon`, `bedrock-addon-merge-fps`, `bedrock-commandblocks-to-functions`, `bedrock-organized-city-generator`, `bedrock-world-leveldb`, `java-structures-to-bedrock`, `mc-master-builder`). They were written earlier in conversations with an AI assistant (Claude). They are included as they were, apart from the edits listed below.
- **Third-party code or text:** none. Other people's projects were reviewed to understand what such tools do, and nothing was copied from them.
- **Licence:** [MIT](../LICENSE), Copyright (c) 2026 jindox.

## Written from scratch

The goal was one integrated skill suite for Claude that does the same kind of work as the tools reviewed, but with its own code, structure and wording, so that the project is original and its rights are the maintainer's. In practice this means:

- The blueprint format, the geometry code, the command generator, the pack writer, the RCON client and the scanner were designed and written for this project. They share ideas with other tools, because the same game rules force the same commands. They do not share text or code.
- Documentation was written in new words. Facts about the game (limits, folder names, command syntax) are facts, and they are stated in this project's own sentences.
- The test suite was written for this code.

## How it was checked

`tools/similarity.py` cuts text into words, ignores case and punctuation, and looks for stretches of 25 or more words (using 8-word fingerprints) that also appear in the reference material. It reads archives in memory and runs nothing.

- **Result:** on 2 December 2026, the 134 text files of this repository were compared with 586 files from the 15 reviewed items listed below. No file was flagged: none shares a stretch of 25 words with them. The highest overlap of any file was 2.9 % (a Dependabot settings file, whose keys are fixed by GitHub).
- **Does it work?** Yes: as a control, a pasted copy of a reference file was found at 100 % overlap, and a paragraph taken from inside a zip archive was found at 93 %.
- **Limits:** it finds copied **words**. It cannot find a paraphrase, and it says nothing about copied ideas or structure. Licence texts and shared technical names can match without any copying. A clean result is evidence, not a proof. Anyone can run the same check on a fork: `python3 tools/similarity.py . --against SOMETHING.zip`.

## What was supplied, and how much of it is covered

The maintainer supplied this material so that the project would become one integrated skill suite for Claude. The rule was to write everything new, in new words. That rule has a cost: an area is covered only where a skill was really written. This table says where that stands, including the gaps.

| Supplied item | Main areas | Covered here today |
|---|---|---|
| minecraft-agent-skills | CI and releases, command writing, datapacks, EssentialsX, image assets, modding, multi-loader mods, Paper plugins, resource packs, server administration, mod testing, world generation, WorldEdit | **Not yet.** Only the `fill` and `setblock` side of commands is covered, by `blockrap-build`. Datapacks, resource packs, server administration and plugins are on the [roadmap](ROADMAP.md). |
| codecraft | Editor extension and datapack tooling | **Not covered.** |
| minecraft-mcp-server (two archives) | Letting an assistant control a game through a connection | **Partly.** `blockrap-control` builds live through RCON, on localhost only, with a dry run first. A game-connection route is on the roadmap. |
| minecraft-builder-skill and minecraft-builder-agent | Designing a structure and writing build files | **Covered** by `blockrap-design` and `blockrap-build` (new text and code) and by `mc-master-builder` (earlier work of the maintainer). |
| minecraft-build-design-skill | Design guidance | **Covered** by `blockrap-design`. |
| Promptcraft | Natural language to schematic files | **Not covered.** The front-door skill turns a request into a plan, but exporting structure files is on the roadmap. |
| skills-main | General-purpose skills, not about Minecraft | **Not covered.** Skills for other subjects are planned for later, each in its own plugin folder. |
| The maintainer's seven skill files | Bedrock add-ons, worlds, command blocks, cities and imports | **Kept** as the seven earlier skills listed above. |
| Notes and a pasted transcript | Background | Read for context only. |

"Covered" means that a skill exists for the area. It does not mean that the skill matches the original in depth: where a reviewed item had scripts, tests or large reference libraries, this project has no equal yet. If you need those areas today, use the original projects under their own licences, and consider writing a skill for this one.

## Reviewed but not included

These were supplied by the maintainer and reviewed. None of them is part of this repository. Names are the archive names as received. The licence column is what the scanner found in each archive; read the original before you rely on it.

| Reviewed item | What it is | Licence seen |
|---|---|---|
| minecraft-agent-skills | A collection of agent skills for Minecraft | MIT |
| codecraft | An editor extension and data pack tooling | Apache-2.0 and others, with notices |
| minecraft-mcp-server (two archives) | MCP servers that let an assistant control a game | Apache-2.0 |
| minecraft-builder-skill | A skill for building structures | Apache-2.0 |
| minecraft-builder-agent | An agent that writes build files | MIT |
| skills-main | A general collection of skills | Apache-2.0 |
| Promptcraft | Prompts and notes for Minecraft building | none found |
| minecraft-build-design-skill | A design skill | none found |
| Five notes and skill files, one pasted transcript | Notes and a video transcript | various or none |

Where no licence was found, the work is all rights reserved by its author, and it was read for understanding only.

## Prior art

Other people built tools in these areas, and some are probably better for your needs:

- Assistants that build in Minecraft, several of them with names close to the first working names of this project. That is why the name was changed.
- Scanners for agent skills, for example the projects named SkillScan and skillvet.
- Generators for datapacks and behavior packs.

No code from them was used. If you know a project that this one resembles too closely, please open an issue.

## Edits to the maintainer's earlier skills

- `bedrock-organized-city-generator`: names of characters, factions and places from a third-party fictional setting were replaced with neutral wording.
- No other change was made. The `bdb.py` file that three of the skills carry is identical in all three, and `tools/check_skills.py` keeps it that way.

## Names and trademarks

"Minecraft" is used only to describe what the files are for, with the disclaimer in [LEGAL](LEGAL.md). Block ids such as `minecraft:stone` are names used in game commands.

## About AI assistance

This project was written with the help of an AI assistant (Claude) under the direction of the maintainer. Whether and how copyright applies to AI-assisted work differs between countries and is still being settled. The maintainer releases whatever rights exist under the MIT licence. Please read the code before you trust it.
