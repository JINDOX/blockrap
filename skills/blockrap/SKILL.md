---
name: blockrap
license: MIT
description: Start here for anything Minecraft that Claude should build, convert, fix or check - houses, towers, domes and cities, Java datapacks, Bedrock packs and add-ons (.mcpack, .mcaddon), command blocks, world files, imported .litematic builds, live building on the player's own server. Routes the request to the right Blockrap skill, sets the shared workflow (edition and version first, design, build, check, hand over, back up) and the safety rules. Use it when the request is broad or unclear ("build me something in Minecraft", "improve my world"), when several skills are needed, or when the user asks what these skills can do.
---

# Blockrap: Minecraft skills for Claude

Blockrap is a set of skills that help Claude build in Minecraft. This skill is the front door. It decides which specialised skill a request needs, keeps the workflow the same across all of them, and says plainly what has and has not been checked.

Why a front door: the specialised skills are narrow on purpose (one writes JSON blueprints, another edits Bedrock world files). A request such as "make me a castle" can need two or three of them in a row, and the order matters. Choose the route here, then load only the skills you need.

## 1. Ask for the facts that change the answer

Ask one short question at most, and never guess the first two facts.

1. **Edition**: Java or Bedrock. Block ids, pack folders and tools differ.
2. **Game version**: the defaults target 1.21 and newer. Older versions need flags.
3. **What exists already**: a world, a pack, a blueprint, a screenshot. A file the user attached beats a description of it.
4. **Where Claude runs**: with a shell you build and check the files yourself. Without one, you write the files and give the user the exact commands to run.

## 2. Route the request

Load a skill with the Skill tool (in the plugin its name starts with `blockrap:`). An agent without that tool reads the skill's own `SKILL.md` file from the `skills` folder of this repository instead.

| The user wants | Load, in this order | You hand back |
|---|---|---|
| A house, tower, wall, dome, bridge or arena that they can repeat and change | `blockrap-design`, then `blockrap-build` | A pack (`.zip`) and the command that runs it |
| An existing blueprint to look better, or a review before building | `blockrap-design` | A revised blueprint |
| The build placed in their own Java world right now | `blockrap-build`, then `blockrap-live` | A dry run, then the live send after a backup |
| A large or detailed Bedrock build, or one made from a picture (castle, village, pixel art) | `blockrap-bedrock-architect` | A checked `.mcaddon` and a preview image |
| A new Bedrock add-on, or one to fix or extend; several add-ons merged into one; FPS or TPS trouble; scripts broken by an update | `blockrap-bedrock-addon` | The add-on, or one merged add-on, with the known pitfalls checked |
| A laggy world full of command blocks | `blockrap-bedrock-commandblocks` | `.mcfunction` files with a scheduler |
| A very large, organised city or multi-building scene in Bedrock | `blockrap-bedrock-city` | A world change with its checks |
| To read, clean or edit a Bedrock world file (`.mcworld`, LevelDB) | `blockrap-bedrock-world` | An edited copy and a structural check |
| Java build files (`.litematic`, `.bp`) brought into Bedrock | `blockrap-bedrock-import` | The placed structures and a loss report |
| To know whether a skill, zip or their own project is safe to install or publish | `blockrap-audit` | An audit report |

Two rules of thumb for the first rows:

- **Java** builds go through `blockrap-build`. `blockrap-bedrock-architect` is Bedrock only.
- **Bedrock** builds the player wants to read and tweak as small JSON go through `blockrap-build`. Large, detailed or picture-driven builds go to `blockrap-bedrock-architect`, which needs Python with numpy and Pillow.

More than one row can apply. Say which route you chose and why, in one sentence, before you start.

**How the names work.** Every skill is `blockrap` or starts with `blockrap-`, and the next word is its type. `blockrap-design`, `blockrap-build` and `blockrap-live` are the everyday route for new builds. Every `blockrap-bedrock-*` skill is for Bedrock Edition (architect, city, addon, commandblocks, world, import). `blockrap-audit` checks other people's skills before they are installed.

## 3. What is not covered yet

No checked skill exists for these. You may still help from general knowledge, but say that it does not come from a checked skill, and point to `docs/ROADMAP.md` so the user can ask for one:

- hand-written datapacks beyond `fill` and `setblock` (advancements, loot tables, predicates, custom logic);
- resource packs, models and textures;
- Java mods and server plugins;
- structure-file export (`.schem`, `.nbt`) and bots that build through a game connection.

## 4. The shared workflow

1. **Brief.** Edition, version, subject, size, mood and where the player will stand.
2. **Design first** for structures. Silhouette, palette and scale come before blocks (`blockrap-design`).
3. **Keep the source as data.** A blueprint, or the user's own files. Never hand-edit generated output: change the source and build again.
4. **Check before you hand over.** Run `blockrap validate` and `blockrap stats` for blueprints, and the checks named in each skill for add-ons and worlds.
5. **Hand over.** The files, the exact commands, three or four install steps and a reminder to back up the world.
6. **Say what was verified.** Unit tests and structure checks are not a game test. Ask the player to report what they saw (`docs/VERIFIED.md`).
7. **Iterate** with small edits to the source, then build again.

## 5. Running the toolkit

The build skills call the `blockrap` command. It is plain Python with nothing to install (Python 3.9 or newer). Check which of these works, then keep using it:

1. `blockrap --version` prints a version: it is installed. Use `blockrap` directly.
2. Otherwise the toolkit is the `blockrap/` folder at the root of the repository that holds these skills, two folders above this skill. From the user's working folder run `PYTHONPATH=REPO_ROOT python3 -m blockrap` and the sub-command, where REPO_ROOT is that root. On Windows PowerShell set `$env:PYTHONPATH` first.
3. If neither works because only some skill folders were copied, ask the user to clone https://github.com/jindox/blockrap and run `python3 -m pip install .` there. Never fetch and run code from anywhere else.

Write generated files into the user's working folder, never into the installed skill or plugin folder: updates replace those. More in `references/running-the-toolkit.md`.

## 6. Rules for every skill here

- **Back up first.** Any change to a world, a server or a pack folder starts with a copy. If the user has no backup, stop and ask.
- **Own worlds only.** Touch only worlds and servers that the user owns or administers.
- **Secrets stay out of the chat.** Never ask for, print or store passwords, tokens or server addresses. If the user pastes one, say so kindly and tell them to change it.
- **Read before you run.** A third-party skill, script or zip runs with the user's permissions. Audit it with `blockrap-audit` first.
- **No personal data in what you build.** Pack names, descriptions and file paths end up in the player's world and may be shared.
- **Be exact about what was checked.** Say "checked by tests, not run in the game" unless the player reports a result.
- **Stay unofficial.** Blockrap is not made by or connected to Mojang or Microsoft. Do not use their logos or names as a brand for what you build.

## Hand-offs

- **Before:** nothing. This is the first skill to load when a request is broad or unclear.
- **Alongside:** `blockrap-audit` whenever the user brings a skill, pack or zip that someone else wrote.
- **After:** the skill that the table in section 2 names. When it finishes and a second skill is needed, come back to the table (`references/workflows.md` has the chains).

## Reading list

- `references/workflows.md`: end-to-end recipes that chain the skills.
- `references/running-the-toolkit.md`: the three ways to run the toolkit, and what to do when none works.
- `references/extending.md`: how to add a new skill and keep the suite consistent.
- `docs/COMPATIBILITY.md`: what is verified and what is not.
- `docs/ROADMAP.md`: what is planned next.
