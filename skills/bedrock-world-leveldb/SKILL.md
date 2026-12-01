---
name: bedrock-world-leveldb
description: Read, audit, edit and rewrite Minecraft Bedrock Edition worlds (.mcworld or a world folder with a LevelDB `db/`) offline in pure Python, with no LevelDB library and no game running. Use it whenever a task touches Bedrock world data directly - removing or listing command blocks, replacing blocks, wiping or generating a whole dimension (End/Nether), injecting generated structures as subchunks, adding block entities (End Portal, chests), editing the scoreboard or level.dat, or verifying that a modified world is structurally sound. Trigger on mcworld, Bedrock world file, db folder, LevelDB, subchunk, chunk key, block entity, scoreboard, level.dat, "edit/clean/convert my world file", even when the user never says LevelDB.
---

# Editing Bedrock worlds offline (pure-Python LevelDB)

Bedrock stores a world as `level.dat` + `db/` (LevelDB, Mojang flavour: raw-zlib blocks). No library is needed: `scripts/bdb.py`
reads/writes the format, parses subchunks (v9) and Bedrock little-endian NBT. Everything below was verified by round-tripping a real
~70 000-key world: CRC32C of every block, exact reload equality, and full decode of every generated subchunk.

## Workflow
1. `unzip world.mcworld -d w/` (a .mcworld is a zip whose root is the world folder).
2. `python scripts/inspect_world.py w/` - key counts per dimension/tag, block-entity ids, command blocks, level.dat flags.
3. Load: `db, man = bdb.load_db('w/db')` -> dict key->value (latest sequence wins, deletions applied, log + tables merged).
4. Edit the dict in memory (see "Editing recipes"). Never mutate bytes you do not understand - copy them verbatim.
5. Write: `world_edit_helpers.write_world_db('out/db', db)` -> one level-0 table + MANIFEST-000002 + CURRENT + empty 000004.log.
6. Edit `level.dat` only through typed NBT (`NBTReader.typed_payload` -> `w_root`) and re-prefix the 8-byte header (`<ii storage_version, length>`).
7. `python scripts/verify_world_db.py out/ baseline/` - CRC+order, manifest, every subchunk decodes, and a categorised diff vs the baseline
   (confirm that ONLY the keys you meant to touch changed). Then zip the folder with `level.dat` first.
8. Say plainly that nothing can be loaded in-game from the sandbox: structural verification is strong, in-game behaviour is not tested.

## Key format (details in references/format-notes.md)
- Chunk key = `x:i32 z:i32 [dim:i32 if not overworld] tag:u8 [subchunk y:i8]` (little endian). Tags: 43 Data3D, 44 Version, 47 SubChunk,
  49 BlockEntity, 51 PendingTicks, 54 FinalizedState, 63 MetaDataHash, 64 BlendData, 65 ActorDigestVer. Dim 0/1/2 = overworld/nether/end.
- **Subchunk y index is a SIGNED byte** (-4..19 overworld). Reading it unsigned silently misplaces every block below y=0.
- v9 subchunk = `09, nStorages, yIndex, per storage: header(bits<<1), words, int32 paletteCount, palette NBT...`.
  A storage with `bits==0` is uniform: **no word array and no palette-count field**, a single NBT entry follows immediately.
  Valid widths: 1,2,3,4,5,6,8,16 (never 7). Block order inside is `(x*16+z)*16+y`.
- Palette entries are Bedrock-NBT compounds `{name, states, version:int}`; clone an entry that already exists in the world and change only the
  state VALUES - the tag types (byte vs int vs string) must match exactly.
- Data3D = 512-byte heightmap (**z-major: index = z*16+x**, value = highest solid y+1, 0 if empty) + biome storages.
- A finalized column also needs Version(44)=0x2a, FinalizedState(54)=int32 2, MetaDataHash(63), BlendData(64), ActorDigestVer(65).
  Copy these from an existing column of the same world. If a column is missing/not finalized the game regenerates vanilla terrain there.
- Entities live outside the chunk: `digp`+x+z[+dim] lists 8-byte ids, bodies are `actorprefix`+id. Delete both when you wipe an area.
- Block entities of a chunk = concatenated NBT compounds under tag 49. Edit by splitting (`split_entities`) so untouched ones stay byte-identical.
- `scoreboard` key: objectives can be added with a byte-level insert (`add_objective`) - Objectives is the last root tag; bump its count.

## Editing recipes (all in scripts/world_edit_helpers.py, all tested)
| goal | function |
|---|---|
| replace some blocks inside an existing subchunk | `edit_subchunk_blocks(raw, {(x,y,z): raw_palette_entry})` |
| build a subchunk from a numpy id grid | `encode_subchunk(grid_xyz, sy, raws)` |
| heightmap for a generated column | `heightmap_bytes(col_xyz)` |
| remove command-block entities only | `drop_block_entities(value, lambda c: c.get('id')=='CommandBlock')` |
| embed a helper objective (no per-tick `objectives add`) | `add_objective(scoreboard_bytes, 'cbx')` |
| exit portal of the End | `podium_roles(0, 61, 0)` + one `EndPortal` block entity per portal block |

## Hard-won gotchas
- Pending ticks (tag 51) of removed repeating command blocks must be removed too, otherwise ghosts keep ticking.
- When wiping the End keep columns finalized (empty subchunks, zeroed heightmap) instead of deleting them, or vanilla islands come back.
- `TheEnd` key holds the dragon-fight state (`ExitPortalLocation`, DragonKilled...). If the portal is missing the game rebuilds the podium at that
  location on top of whatever is there (it appeared on a rooftop once) - so build a proper podium + platform at the stored location yourself.
- 1.26-era worlds store connection states on iron bars/panes/fences/walls and `minecraft:corner` on stairs; copy templates, do not invent keys.
- Keep a baseline copy; always diff. A conversion that touches only the intended positions (e.g. exactly the command-block cells) is the goal.
- Compress a block only when it gets smaller (writer already does); checksums are CRC32C masked with the LevelDB rotation constant.
