---
name: blockrap-bedrock-world
description: Read, audit, edit and rewrite Minecraft Bedrock Edition worlds (.mcworld, or a world folder with a LevelDB db folder) offline in pure Python, with no LevelDB library and no game running. Use it whenever a task touches Bedrock world data directly - listing or removing command blocks, replacing blocks, wiping or generating a whole dimension (End or Nether), injecting generated structures as subchunks, adding block entities (End portal, chests), editing the scoreboard or level.dat, reading a world's experiments, or checking that a modified world is structurally sound. Trigger on mcworld, Bedrock world file, db folder, LevelDB, subchunk, chunk key, block entity, scoreboard or level.dat, even when the user never says LevelDB. Not for add-on code (use blockrap-bedrock-addon), and not for converting command blocks into functions (use blockrap-bedrock-commandblocks, which calls this skill).
license: MIT
---

# Editing Bedrock worlds offline

Part of Blockrap. Start with the `blockrap` skill when the request is broad. Bedrock stores a world as `level.dat` plus `db/`, a LevelDB in Mojang's flavour with raw-zlib blocks. No library is needed: `scripts/bdb.py` reads and writes the format, parses subchunks (version 9) and reads Bedrock's little-endian NBT. The format notes were checked during development by round-tripping a real world of about 70,000 keys: the CRC32C of every block, exact equality after reload, and a full decode of every generated subchunk. Run the same verification on every world you touch.

## Before anything else

Work on a copy, and keep the untouched original as the baseline. The goal of every edit is that **only the keys you meant to change are different**, and the diff proves it.

## Workflow

1. `unzip world.mcworld -d w/`. A `.mcworld` is a zip whose root is the world folder.
2. `python scripts/inspect_world.py w/` prints key counts per dimension and tag, block-entity ids, command blocks and the `level.dat` flags.
3. Load: `db, man = bdb.load_db('w/db')` gives a dict of key to value. The latest sequence wins, deletions are applied, and the log and tables are merged.
4. Edit the dict in memory (recipes below). Never change bytes you do not understand: copy them verbatim.
5. Write: `world_edit_helpers.write_world_db('out/db', db)` writes one level-0 table, `MANIFEST-000002`, `CURRENT` and an empty `000004.log`.
6. Edit `level.dat` only through typed NBT (`NBTReader.typed_payload`, then `w_root`), and put the 8-byte header (`<ii storage_version, length>`) back in front.
7. `python scripts/verify_world_db.py out/ baseline/` checks CRC and order, the manifest, that every subchunk decodes, and a categorised diff against the baseline. Confirm that only the intended keys changed. Then zip the folder with `level.dat` first.
8. Say plainly that nothing can be loaded in the game from here. The structural verification is strong; the in-game behaviour is untested. Ask the user to open a copy first.

## Key format (details in `references/format-notes.md`)

- A chunk key is `x:i32 z:i32 [dim:i32 if not overworld] tag:u8 [subchunk y:i8]`, little endian. Tags: 43 Data3D, 44 Version, 47 SubChunk, 49 BlockEntity, 51 PendingTicks, 54 FinalizedState, 63 MetaDataHash, 64 BlendData, 65 ActorDigestVer. Dimensions 0, 1, 2 are overworld, nether and end.
- **The subchunk y index is a signed byte** (-4 to 19 in the overworld). Reading it unsigned silently misplaces every block below y=0.
- A version 9 subchunk is `09, nStorages, yIndex`, then per storage a header (`bits<<1`), the words, an int32 palette count and the palette NBT. A storage with `bits==0` is uniform: it has **no word array and no palette-count field**, and a single NBT entry follows at once. Valid widths are 1, 2, 3, 4, 5, 6, 8 and 16, never 7. The block order inside is `(x*16+z)*16+y`.
- Palette entries are Bedrock-NBT compounds `{name, states, version:int}`. Clone an entry that already exists in the world and change only the state values. The tag types (byte, int, string) must match exactly.
- Data3D is a 512-byte heightmap (**z-major, index `z*16+x`**, value highest solid y plus 1, or 0 if empty) followed by the biome storages.
- A finished column also needs Version (44) `0x2a`, FinalizedState (54) int32 2, MetaDataHash (63), BlendData (64) and ActorDigestVer (65). Copy them from an existing column of the same world. A column that is missing or not finalized is generated again as vanilla terrain.
- Entities live outside the chunk: `digp` plus x, z (and the dimension) lists 8-byte ids, and the bodies are `actorprefix` plus the id. Delete both when you wipe an area.
- The block entities of a chunk are concatenated NBT compounds under tag 49. Split them (`split_entities`) so the untouched ones stay byte-identical.
- In the `scoreboard` key an objective can be added with a byte-level insert (`add_objective`): Objectives is the last root tag, and its count goes up by one.

## Editing recipes

All of them are in `scripts/world_edit_helpers.py` and are covered by unit tests. They need numpy. `bdb.py`, `inspect_world.py` and `verify_world_db.py` need only Python 3.

| Goal | Function |
|---|---|
| Replace some blocks inside an existing subchunk | `edit_subchunk_blocks(raw, {(x,y,z): raw_palette_entry})` |
| Build a subchunk from a numpy id grid | `encode_subchunk(grid_xyz, sy, raws)` |
| Heightmap for a generated column | `heightmap_bytes(col_xyz)` |
| Remove command-block entities only | `drop_block_entities(value, lambda c: c.get('id')=='CommandBlock')` |
| Embed a helper objective (no `objectives add` on every tick) | `add_objective(scoreboard_bytes, 'cbx')` |
| The exit portal of the End | `podium_roles(0, 61, 0)` and one `EndPortal` block entity per portal block |

## Rules that bite

- The pending ticks (tag 51) of removed repeating command blocks must be removed too, or ghosts keep ticking.
- When you wipe the End, keep the columns finalized (empty subchunks, a zeroed heightmap) instead of deleting them, or the vanilla islands come back.
- The `TheEnd` key holds the dragon-fight state (`ExitPortalLocation`, `DragonKilled`). If the portal is missing, the game rebuilds the podium at that location on top of whatever is there. Build a proper podium and platform at the stored location yourself.
- Recent worlds store connection states on iron bars, panes, fences and walls, and `minecraft:corner` on stairs. Copy templates; do not invent keys.
- Compress a block only when it gets smaller (the writer does this). Checksums are CRC32C masked with the LevelDB rotation constant.

## Files

- `scripts/bdb.py`: the library. The same file lives in `blockrap-bedrock-commandblocks` and `blockrap-bedrock-city`, and a test keeps all copies identical.
- `scripts/inspect_world.py`, `scripts/verify_world_db.py`, `scripts/world_edit_helpers.py`, `scripts/world_blocks.py`: the tools named above.

## Hand-offs

- **Before:** the skill that produces the change: `blockrap-bedrock-import`, `blockrap-bedrock-city`, `blockrap-bedrock-architect` or `blockrap-bedrock-commandblocks`. Start at `blockrap` when you are not sure which.
- **Alongside:** `blockrap-bedrock-addon` when the world also needs pack changes.
- **After:** hand the verified copy back with the diff summary, and a reminder to back up before the user replaces their world.
