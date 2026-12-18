---
name: blockrap-bedrock-import
description: Import Java Edition build files (Litematica .litematic, Axiom .bp blueprints, Sponge .schem schematics and vanilla .nbt structure files) into a Minecraft Bedrock world with high fidelity - parse them, translate every block state to the Bedrock schema, rotate them, decide which side is the front, measure what was lost, and place them without overlaps. Use it whenever the user supplies .litematic, .bp, .schem or .nbt builds (for example "copy these buildings into my Bedrock world as they are"), asks to convert Java block states to Bedrock, or complains that imported structures are incomplete, rotated wrongly or inaccurate. It is not for designing a new build (use blockrap-design with blockrap-build, or blockrap-bedrock-architect).
license: MIT
---

# Java structures to Bedrock

Part of Blockrap. Start with the `blockrap` skill when the request is broad. Java and Bedrock describe blocks differently, so a build cannot just be copied across: the file formats differ, the block names differ, and the state schemas differ. This skill parses a Java build, translates it block by block, measures what could not be carried over, and places the result in a Bedrock world.

## Before you start

- **Whose builds are these?** A build keeps its author's rights. Ask whether the user made it or may use and share it, and mention that when the result will be published.
- **Which file?** `.litematic`, `.bp`, `.schem` (Sponge schematic versions 1, 2 and 3, as WorldEdit saves them) and `.nbt` (a vanilla structure file, as a structure block saves it) are read. A `.litematic` must hold a single region. Old MCEdit `.schematic` files and Bedrock `.mcstructure` files are not read: say so, and ask for one of the four. A damaged file, or one that claims more than 250 million blocks, stops with a one-line error: report it and ask for a fresh copy. Nothing is written.
- **Tools.** Reading the files needs Python 3 with numpy, and the PNG sheet needs Pillow. The block translator `j2b.py` uses only the standard library.
- **Which world?** The target world's own palettes are the only authoritative list of valid block ids. You need the world (or a copy) before you translate.
- **Back up** the target world before anything is placed in it.

## Pipeline (the order matters)

1. **Parse** with `scripts/loadstruct.py`: `load_any(path)` returns `(arr[x][y][z] of palette ids, palette strings, meta)`. It raises `ValueError` with a plain message for a damaged file, a `.litematic` with several regions, or any other extension. A cell with no block is `-1`.
   - `.litematic` is gzip NBT. The palette bit width is `max(2, ceil(log2 n))`. Entries are packed contiguously across 64-bit longs (they span), in the index order `(y*|sz|+z)*|sx|+x`. A negative region size still starts at the minimum corner: there is no mirroring.
   - Axiom `.bp` starts with the magic `0A E5 BB 36`, then a big-endian u32 header length and a Java-NBT header (`Name`, `BlockCount`, `ThumbnailYaw`, ...), then a big-endian u32 and a PNG thumbnail, then a big-endian u32 and a gzip payload. The payload is NBT `{DataVersion, BlockRegion:[16-cube sections with X, Y, Z, palette and data], BlockEntities, Entities}`. Section data is the vanilla paletted container: bits of at least 4, **not** spanning, YZX order. `structure_void` means "no block".
   - Sponge `.schem` is gzip NBT. Versions 1 and 2 keep `Width`, `Height`, `Length` (unsigned shorts), `Palette` (block-state string to number) and `BlockData` at the top. Version 3 wraps them in a `Schematic` compound and moves the palette and data into `Blocks`. The data holds one unsigned varint per cell (7 bits per byte, low bits first) in the index order `(y*Length+z)*Width+x`. Every cell has a block, so the empty space is air.
   - Vanilla `.nbt` is gzip NBT with `size`, `palette` (or `palettes`, a list of variants: the first is read, and `meta["palettes"]` says how many there are), and `blocks`, a list of `pos` and `state`. A cell that is not listed holds no block: it is `-1`, and a structure block leaves the world as it is there. Block entities stay in `meta["tiles"]` and are not translated.
2. **Analyse before you place** with `python scripts/analyze_structure.py FILE --png sheet.png`: content bounding box, y range, fidelity (exact, replaced by look-alikes, skipped), solidity of the six faces, and north, south, west and east elevations. Low face solidity means an open cut-away face. Identical north and south elevations mean symmetry, so rotation does not matter. Look at the PNG.
3. **Translate** with `scripts/j2b.py`. Call `set_known(names_in_target_world)` first, then `translate(java_state_string)`, which returns `(bedrock_name, states)` or `None`. `None` also means a modded block (another namespace) or a damaged state: it is skipped, never guessed. Build entries by cloning an existing palette entry of the same family and changing the state values (see `blockrap-bedrock-world`).
4. **Rotate** with `j2b.rotate(state, k)` for the palette, and with `arr[:, :, ::-1].transpose(2, 1, 0)` for the array, once per clockwise quarter turn.
5. **Place as an anchor.** Reserve the content bounding box plus a margin of 3 in an ownership map first, build everything else around it, and paste the structure last (only non-air source voxels overwrite). Keep a `STRUCT_MASK`. A cut-away such as a cave needs its whole box carved to air first (non-structure voxels only), or the cave fills with terrain.
6. **Verify.** (a) A fidelity table per structure: blocks reproduced exactly, replaced by look-alikes and skipped, out of the source blocks. (b) No non-structure block inside any anchor's box above the terrain. (c) The elevations of the placed result. (d) The y range fits the build height of the target dimension.

## Verified semantics

Details are in `references/verified-semantics.md`. They were checked during development against real builds.

- **Stairs.** Java `facing` equals Bedrock `weirdo_direction`, which names the direction the stair climbs toward: east 0, west 1, south 2, north 3. Corner handedness is the same (`minecraft:corner` inner and outer, left and right, follows the Java rule). No contradiction was found in about 4,000 real stairs. `half=top` (stairs and trapdoors) sets `upside_down_bit` to 1: this follows the Bedrock state schema and is unit-tested, but it has not been compared with real upside-down stairs in a world.
- **Trapdoors.** `direction` is east 0, west 1, south 2, north 3 from the Java facing. An open trapdoor sits on the side opposite the Java facing.
- **Wall torches.** `torch_facing_direction` is the side that holds the supporting block. **Ladders, wall signs, buttons:** `facing_direction` is the direction faced, away from the wall: down 0, up 1, north 2, south 3, west 4, east 5. These are the Bedrock facts, for when you write palette entries yourself: `j2b.translate` replaces torches and skips ladders (see the table below).
- **Slabs.** `minecraft:vertical_half`. A Java `double` slab has no Bedrock slab id: map it to the full block.
- **Walls, fences, panes, bars** carry explicit connection states in recent Bedrock. Java already gives north, east, south and west, so copy them.
- **Names differ.** Oak special ids (`trapdoor`, `fence_gate`, `wooden_button`, `wall_sign`), `cobblestone_stairs` to `stone_stairs`, `stone_stairs` to `normal_stone_stairs`, `bricks` to `brick_block`, `end_stone_bricks` to `end_bricks`, `chain` to `iron_chain`, `light` to `light_block_N`.

## What cannot be copied

Say so; do not hide it. Block-entity data (banner patterns, sign text, heads, chest contents), entities (armor stands, frames, paintings), vines, dripleaf and cave vines, doors (the state schema is unverified) and water. Replace gravity blocks (sand, gravel, concrete powder) with solid equivalents. Give the user three numbers for every build: the share reproduced exactly, the share replaced by look-alikes, and the skipped list. `references/translator-table.md` lists exactly which blocks `j2b.translate` replaces and which it skips; its tables are checked against the code by the tests.

## Placement rules

- Paste structures **last**. Streets, lamps and infill placed afterwards overwrite them.
- Place lamps by ownership (street cells only), never by scanning for empty air: they end up inside towers.
- Claim a structure's footprint only at the heights where it has content. A footprint claimed at every height blocks buildings that could stand on top of an underground cave.
- Pack buildings in an orderly lattice, not at random. Fill interiors. Choose a structure's front by looking at its elevations, never by guessing.

## Hand-offs

- **Before:** `blockrap` for routing. Run the analysis step on every file first.
- **Alongside:** `blockrap-bedrock-world` for reading palettes and writing the placed result into the world file.
- **After:** `blockrap-bedrock-city` when many structures become a city; `blockrap-bedrock-architect` when new builds should stand around the imported ones.
