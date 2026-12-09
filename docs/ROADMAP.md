# Roadmap

What the suite covers today, what could come next, and how to ask for a skill. The next items are ideas, not promises. Nothing here is started unless it says so.

## Where the project is

Blockrap is an alpha (0.1.0) suite of eleven skills for Claude, with a small Python toolkit behind some of them. The toolkit has unit tests, and so do most of the scripts inside the Bedrock skills (on files that the tests write themselves). **No generated pack has been run inside the game yet, and the scripts have not been tried on files from the real tools or on real worlds**: see [COMPATIBILITY](COMPATIBILITY.md) and the [verification log](VERIFIED.md).

## Covered today

| Area | Skills | State |
|---|---|---|
| Front door and shared workflow | `blockrap` | Routing and links checked by the repository tests |
| Structures from JSON blueprints, Java and Bedrock | `blockrap-design`, `blockrap-build` | Toolkit tested by unit tests, not run in the game |
| Live building in a Java world | `blockrap-live` | Tested against a fake server only |
| Large or picture-driven Bedrock builds | `blockrap-bedrock-architect` | Its self-test runs in CI (with numpy, Pillow and scipy), not run in the game |
| Bedrock add-ons: build, fix, merge, tune | `blockrap-bedrock-addon` | Skill text checked for structure; its two scripts are unit-tested on packs and worlds the tests build, not tried on a real world; not run in the game |
| Bedrock worlds and command blocks | `blockrap-bedrock-world`, `blockrap-bedrock-commandblocks`, `blockrap-bedrock-city` | Scripts unit-tested on worlds and files the tests build; skill text checked for structure; not run in the game or on a real world |
| Importing Java builds into Bedrock | `blockrap-bedrock-import` | Scripts unit-tested on `.litematic` and `.bp` files the tests build; skill text checked for structure; not tried on files from Litematica or Axiom, not run in the game |
| Safety check for third-party skills | `blockrap-audit` | Toolkit tested by unit tests |

## Ideas for what comes next

In rough order of how useful they look today.

1. **Try it in the game.** Run the three examples on Java and on Bedrock and add rows to the [verification log](VERIFIED.md). This is the most valuable help, and it needs players, not code.
2. **A skill for datapacks written by hand.** Functions beyond `fill` and `setblock`: load and tick tags, advancements, loot tables and predicates, with a checker script.
3. **A skill for "my pack does nothing".** A step-by-step diagnosis for beginners. It would grow out of the existing [troubleshooting page](../skills/blockrap-build/references/troubleshooting.md).
4. **Structure files.** Read `.schem` and `.nbt` builds into the import skill, and write `.nbt` or `.schem` files from a blueprint, so that structure blocks and editors can load a build. It needs a reader, a writer and tests that read the files back.
5. **Resource packs.** Textures, models and sounds.
6. **Server administration.** Setup, backups, permissions and performance, with the same safety rules as live building.
7. **Plugins and mods.** One skill per platform, each with its own checks.
8. **A game-connection route.** Building through a bot instead of RCON, under the same rules: own server only, dry run first, no raw commands.
9. **Other subjects.** The maintainer plans to add skills for other subjects later. Each subject gets its own plugin folder, as described in [the extension guide](../skills/blockrap/references/extending.md).

## How to ask for a skill

Open an issue titled "Skill request: NAME" and write four things: what you would ask Claude, what a good answer looks like, what could go wrong, and how a reviewer could check the result. A request with a real example is worth more than a long description.

## How to write one

Read [the extension guide](../skills/blockrap/references/extending.md) and [CONTRIBUTING](../CONTRIBUTING.md). You do not need to ask first. Write your own text and code, and say in the pull request if an AI helped.

## Not planned

- A raw-command mode for live building, or any way to act on a server without its owner knowing.
- Connecting to remote servers by default. RCON is not encrypted.
- Skills that copy text or code from other projects without their licence and notice.
