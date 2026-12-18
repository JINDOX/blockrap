---
name: blockrap-build
license: MIT
description: Plan a Minecraft build as a small JSON blueprint and compile it into a Java datapack or a Bedrock behavior pack with the blockrap tool, or save it as a Java structure file (.nbt for structure blocks, .schem for WorldEdit). Use this whenever the user wants Claude to design or generate a build for Minecraft (a house, tower, wall, dome, bridge, arena), asks for a datapack that builds something, a .mcfunction file, a .mcpack, a structure file or schematic of a new build, "a function that builds X", or wants a repeatable build they can review instead of typing commands by hand. Also use it to fix, resize or re-style a build that was made with blockrap. Not for hand-written datapack features such as advancements, loot tables, recipes or predicates, which no Blockrap skill covers yet.
---

# Build with blockrap

Blockrap turns a short JSON blueprint into plain `fill` and `setblock` commands and wraps them in a Java datapack or a Bedrock behavior pack. A blueprint is data, never code: every field is checked against a fixed schema, so the result is safe to read, review and share.

Why this approach: typing hundreds of commands by hand is slow and error-prone, and asking a model to emit raw commands directly tends to produce typos, wrong block names for the player's edition, and fills that are too large. A blueprint keeps the idea in one small file that is easy to change.

## 1. Pin down four facts first

Ask at most one short question if something is missing. Never guess the first one.

1. **Edition**: Java or Bedrock. Block names and pack folders differ between them.
2. **Game version**: the pack defaults target Minecraft 1.21 and newer. Older versions need `--legacy-folder` (Java) or a lower `--min-engine` (Bedrock).
3. **What to build**: subject, rough size, materials or mood.
4. **Where the player will stand**: builds are placed relative to the player. State the standing spot in the blueprint `description`, for example "Stand at the south-west corner".

## 2. Draft, check, compile

1. Write the blueprint (format in `references/blueprint-format.md`). Give every material a role name in the palette (`wall`, `floor`, `roof`, `glass`) and map each to a block id. Use a per-edition entry when the ids differ (`references/editions.md`).
2. `blockrap validate plan.json` and fix every error. Read the warnings too: they flag block names that probably belong to the other edition.
3. `blockrap stats plan.json` and compare the size and block counts with what you intended. A cottage should not come out 40 blocks tall.
4. `blockrap compile plan.json -o out --target java --zip` (or `--target bedrock --zip`).
5. Give the user the pack, the run command printed by the tool, and the short install steps from the `README.txt` inside the pack.
6. To change the build, edit the JSON and compile again. Do not hand-edit generated `.mcfunction` files.

When no shell is available, write the blueprint, then give the user these exact commands to run on their own computer. Run it from a clone of the repository with `python -m blockrap`, or install it with `pip install .` from the repository folder.

## 2b. A structure file instead of a pack (Java only)

Some players would rather load a build with a structure block, the `/place template` command or WorldEdit than run a function. For them, write a structure file from the same blueprint:

```bash
blockrap structure plan.json -o out
blockrap structure plan.json -o out --format schem
```

- **`.nbt`** (the default) is the vanilla structure file. The tool prints where it goes (`<world>/generated/blockrap/structures/`) and the `/place template` command that puts the build where the pack would put it. A structure block loads at most 48 blocks along each side; the tool warns when the build is larger.
- **`.schem`** is a Sponge schematic (version 2) for WorldEdit: copy it to `config/worldedit/schematics`, then run `//schem load NAME` and `//paste`. The blueprint point `[0, 0, 0]` lands where you stand.
- The steps run in order on an **empty area**: `keep` and `replace` see air where no step has put a block. In an `.nbt` file, a cell that no step touched is left out, so loading it keeps the blocks that are already there. A `.schem` file stores air there instead (WorldEdit's `//paste -a` skips air).
- Only Java ids and Java state syntax (`[facing=east]`) are accepted. Give per-edition palette entries a `java` value. The file says it was made for Java 1.21 (data version 3953); newer games upgrade it. Use `--data-version` for another version.
- These files hold blocks only: no entities, no chest contents. They are unit-tested and read back by the tests, but **not loaded in the game yet**.

## 3. Rules that protect the player

- Tell the player to **back up the world** before running any build.
- Say plainly what has been checked: the tool's output is covered by unit tests for geometry and command syntax. Do not say it was tested in the game unless the player confirms it.
- Blockrap only emits `fill` and `setblock`. If the user wants entities, redstone logic, signs, books, chests with loot or NBT data, say that blockrap does not do that and suggest the add-on route (`blockrap-bedrock-addon` skill) or a hand-written datapack.
- Keep personal data out of blueprint names, descriptions and file paths. They end up inside the pack.
- Do not run `blockrap send` (live build over RCON) unless the user asked for a live build. That has its own rules in the `blockrap-live` skill.

## 3b. Sizing guide

Measured from the three bundled examples (`blockrap stats`):

| Example | Size (x, y, z) | Commands |
|---|---|---|
| `cottage` | 11 x 10 x 9 | 23 |
| `watchtower` (round tower, three floors) | 9 x 17 x 9 | 55 |
| `dome` (glass dome, radius 12) | 25 x 14 x 26 | 285 |

Very large builds (tens of thousands of commands) are better compiled with `--spread N` (Java, absolute coordinates), so the server runs N commands per tick instead of freezing for a moment. See `references/troubleshooting.md`.

## Hand-offs

- **Before:** `blockrap-design` for the silhouette, palette and scale; `blockrap` for routing.
- **Alongside:** `blockrap-bedrock-architect` is the other route for Bedrock builds that are large, detailed or made from a picture.
- **After:** `blockrap-live` places the build in a running Java world; `blockrap-bedrock-addon` takes over when a Bedrock pack needs scripts, entities or UI beyond functions.

## Where to read next

- `references/blueprint-format.md`: every field, limit and error message.
- `references/editions.md`: Java and Bedrock differences, pack folders, limits.
- `references/troubleshooting.md`: "nothing happened", "unknown block", "wrong place".
- `skills/blockrap-design`: how to make the build look good, not just valid.
- `examples/` in the repository: three complete blueprints (`cottage`, `watchtower`, `dome`). `blockrap example NAME` prints them.
