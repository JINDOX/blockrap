# Compatibility

This page says what has been checked and what has not. When it says "not verified", please believe it, and please report what you see.

## Summary

| Area | Status | How it was checked |
|---|---|---|
| Blueprint format and validation | Verified | Unit tests for every operation and every limit |
| Command generation (`fill`, `setblock`, splitting at the fill limit, relative and absolute coordinates) | Verified against the written rules | Unit tests |
| Java datapack layout | Checked against public documentation, **not run in the game** | Unit tests of the files written |
| Bedrock behavior pack layout | Checked against public documentation, **not run in the game** | Unit tests of the files written |
| Java structure files (`.nbt` and Sponge `.schem` version 2) | Written from the published formats, **not loaded in the game or in WorldEdit** | Unit tests; the files are read back with a separate NBT reader and with the import skill's loaders |
| RCON client | Tested against a fake server written separately from the client, **not against a real Minecraft server** | Unit tests with a threaded fake server |
| Skill audit | Verified on the inputs listed in [AUDIT](AUDIT.md) | Unit tests and a real scan |
| Scripts inside the Bedrock skills (add-on, import, world, command blocks, city, architect) | Unit-tested on files that the tests build themselves. **Not tried on files made by Litematica or Axiom, not tried on a real world, and not run in the game.** | Unit tests, plus a separate GitHub job that installs numpy, Pillow and scipy so that the tests that need them run |
| Maintainer scripts (privacy hooks, first publish) and the repository checks | Unit-tested, with end-to-end tests that run real git: a commit through the hook, a push to a local folder. **The first publish script has not been run against a real GitHub account.** | Unit tests, run in GitHub Actions on Linux, Windows and macOS |
| Python 3.9, 3.10, 3.11, 3.12, 3.13 | The full test suite passed on all five on Linux | Run by hand before release |
| Windows and macOS | The full test suite passes in the GitHub workflow: on Windows with Python 3.9 to 3.13, on macOS with Python 3.9 and 3.13. **Not tried by hand.** The first run found one test that could not start Python 3.9 and 3.10 on Windows; it is fixed. GitHub's macOS machines are scarce, so the macOS runs for 3.10, 3.11 and 3.12 were dropped from the workflow after some of them were cancelled while waiting for a machine. They had passed before that. | GitHub Actions, on every push |

## Java Edition

- **Folder name.** Java 1.21 and newer read functions from a folder called `function` (singular). Older versions use `functions`. Pass `--legacy-folder` for 1.20.x.
- **Pack format.** `pack.mcmeta` gets a `pack_format`, a wide `supported_formats` range, and `min_format` and `max_format` (fields that some newer versions use instead). The defaults are a best effort. **The numbers for the newest game versions have not been verified.** If your game says the pack is out of date, set the numbers yourself with `--pack-format`, `--min-format` and `--max-format`. The Minecraft Wiki page "Pack format" lists them.
- **Chunks.** `fill` and `setblock` only work in loaded chunks. Stand next to the build area.
- **Structure files.** `blockrap structure` writes a `.nbt` file (structure blocks and `/place template`) or a `.schem` file (WorldEdit). The file says it was made for Java 1.21 (data version 3953). Newer games upgrade it; an older game may refuse it, so pass `--data-version` for that version. A structure block loads at most 48 blocks along each side. The tool holds at most 4,000,000 cells (the box around the build) and 16,000,000 painted blocks.
- **Limits.** One `fill` is at most 32,768 blocks, and a function stops after the game's command chain limit. See [editions](../skills/blockrap-build/references/editions.md) for the numbers and for `--part-size` and `--spread`.

## Bedrock Edition

- The behavior pack has a `manifest.json` (format version 2) with one `data` module, and the commands live in `functions/blockrap/NAME.mcfunction`. Run them with `/function blockrap/NAME`.
- `min_engine_version` defaults to 1.21.0. Change it with `--min-engine`.
- **UUIDs.** The two pack UUIDs are derived from the namespace and the build name. Two different builds never share a UUID, and rebuilding the same build gives the same UUIDs. Use `--uuid-seed` or `--random-uuids` to change that.
- **Block ids.** A few ids differ between the editions (for example Java `bricks` and Bedrock `brick_block`). Blockrap maps only pairs that are unambiguous and warns when it sees a bare id that looks like it is for the other edition.
- **Block states.** They are passed through as you write them. Java and Bedrock use different state names, so write states for the edition you compile for.
- Bedrock servers have no RCON, so `blockrap send` is for Java only.

## Skill scripts

- **Packages.** The toolkit needs nothing but Python. Some scripts inside the Bedrock skills need more: the import scripts and the world-editing helpers need numpy, the architect skill needs numpy and Pillow (scipy is optional and used for one check), and the picture sheet of the import skill needs Pillow. Each skill page says which. A test that needs a missing package is skipped with a message. The `scripts` job in GitHub Actions installs all three packages, so those tests do run there.
- **Import skill.** It reads single-region `.litematic` files, Axiom `.bp` blueprints, Sponge `.schem` schematics (versions 1, 2 and 3) and vanilla `.nbt` structure files. A `.litematic` with several regions, and any other file type, are refused with a plain message. Of an `.nbt` file with several palettes (variants), only the first is read. A damaged, cut-off or oversized file stops with a one-line error and nothing is written. The limits are about one gigabyte of unpacked data and 250 million blocks.
- **Add-on checkers.** `check_pack_merge.py` and `inventory_packs.py` are unit-tested on world and pack folders that the tests build. The checker reads the scripts as text, not as JavaScript: it skips comments that fill a whole line, so a comment at the end of a code line, or a string that looks like an import, can be reported by mistake. Its syntax check needs Node and runs on a `.mjs` copy of each file, because an older Node reads a `.js` file as a CommonJS script and refuses `import`. That step is tested with a fake Node, and with the real Node when one is installed. It was not tried on an old Node. A pack version may be a list (`[1, 0, 0]`) or a string (`"1.0.0"`).
- **Look-alikes.** Some Java blocks have no exact Bedrock twin and are replaced by a look-alike (torches by sea lanterns, for example). The list is in [the translator table](../skills/blockrap-bedrock-import/references/translator-table.md), and the report counts these blocks apart from exact matches. Modded blocks are skipped.
- **Stairs, trapdoors and dripstone.** Upside-down stairs, top-half trapdoors and hanging pointed dripstone are covered by unit tests. They have not been compared with the real blocks in a world.

## Not verified yet

1. Running the generated packs in the game, on any version. [The verification log](VERIFIED.md) is where results are collected.
2. Pack-format numbers for the newest Java versions.
3. Behaviour of very large builds on slow servers.
4. Windows and macOS runs by hand. (The automatic runs pass.)
5. The import and world scripts on files from the real tools (Litematica, Axiom, WorldEdit, structure blocks) and on real Bedrock worlds.
6. Loading the `.nbt` and `.schem` files that `blockrap structure` writes, in the game and in WorldEdit.

## Tell us what you saw

Open an issue with the game edition and exact version, the blueprint (or the example name), the command you ran, what you expected, and what happened. Please do not include world files, server addresses or passwords.
