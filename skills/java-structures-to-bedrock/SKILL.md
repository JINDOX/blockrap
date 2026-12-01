---
name: java-structures-to-bedrock
description: Import Java-edition build files (Litematica .litematic and Axiom .bp blueprints) into a Minecraft Bedrock world with full fidelity - parse them, translate every block state to the Bedrock schema, rotate them, decide which side is the front, measure what was lost, and place them without overlaps. Use whenever the user supplies .litematic/.bp/.schem builds (e.g. "copy these buildings into my Bedrock world/city as they are"), or asks to convert Java block states to Bedrock, or complains that imported structures are incomplete, rotated wrongly or inaccurate.
---

# Java structures -> Bedrock world

## Pipeline (what worked, and the order matters)
1. **Parse** (`scripts/loadstruct.py`): `load_any(path)` -> `(arr[x][y][z] of palette ids, palette strings, meta)`.
   - .litematic: gzip NBT, one region per file in all samples; palette bit width `max(2, ceil(log2 n))`, entries are packed CONTIGUOUSLY across
     64-bit longs (spanning), index order `(y*|sz|+z)*|sx|+x`; negative region sizes still start at the min corner (no mirroring).
   - Axiom .bp: magic `0A E5 BB 36`, BE u32 header length, Java-NBT header (Name, BlockCount, ThumbnailYaw...), BE u32 + PNG thumbnail,
     BE u32 + gzip payload = NBT `{DataVersion, BlockRegion:[16^3 sections X,Y,Z + palette + data], BlockEntities, Entities}`; section data is the
     vanilla paletted container (bits>=4, NOT spanning, YZX order). `structure_void` = "no block".
2. **Analyse before placing** (`scripts/analyze_structure.py file --png sheet.png`): content bbox, y-range, fidelity %, 6-face solidity, and
   N/S/W/E elevations. Low face solidity = open cut-away face; identical N/S elevations = symmetric (rotation irrelevant). Look at the PNG.
3. **Translate** (`scripts/j2b.py`): `set_known(names_in_target_world)` first (the world's own palettes are the only authoritative list of valid
   ids), then `translate(java_state_string) -> (bedrock_name, states) | None`. Build entries by cloning an existing palette entry of the same
   family and changing state values (see the bedrock-world-leveldb skill; `build_palette_library.py` in the city skill).
4. **Rotate** with `j2b.rotate(state, k)` for the palette AND `arr[:, :, ::-1].transpose(2, 1, 0)` per clockwise quarter turn for the array.
5. **Place as an ANCHOR**: reserve the content bbox (+3 margin) in an ownership map first, build everything else around it, paste the structure
   LAST (only non-air source voxels overwrite) and keep a `STRUCT_MASK`. Cut-aways (caves) need their whole bbox carved to air first
   (non-structure voxels only) or the cave interior fills with terrain.
6. **Verify**: (a) fidelity table per structure (blocks reproduced / source blocks), (b) no non-structure block inside any anchor's bbox
   above the terrain, (c) elevations of the placed result, (d) y-range within the target dimension's build height.

## Verified semantics (details: references/verified-semantics.md)
- Stairs: Java `facing` == Bedrock `weirdo_direction` naming the direction the stair ASCENDS toward: east0 west1 south2 north3.
  Corner chirality is identical (`minecraft:corner` inner/outer_left/right follow the Java rule) - 0 contradictions in 4000 real stairs.
- Trapdoors: `direction` east0 west1 south2 north3 using the Java facing; open trapdoors sit on the side OPPOSITE the Java facing.
- Wall torches: `torch_facing_direction` = the side that holds the supporting block. Ladders/wall signs/buttons: `facing_direction` = direction faced
  (away from the wall): down0 up1 north2 south3 west4 east5.
- Slabs: `minecraft:vertical_half`; Java `double` slabs have no Bedrock slab id here - map to the full block.
- Walls/fences/panes/bars carry explicit connection states in 1.26-era Bedrock; Java already provides north/east/south/west -> copy them.
- Names differ: oak special ids (`trapdoor`, `fence_gate`, `wooden_button`, `wall_sign`), `cobblestone_stairs`->`stone_stairs`, `stone_stairs`->
  `normal_stone_stairs`, `bricks`->`brick_block`, `end_stone_bricks`->`end_bricks`, `chain`->`iron_chain`, `light`->`light_block_N`.

## What cannot be copied (tell the user instead of hiding it)
Block-entity data (banner patterns, sign text, heads, chest contents), entities (armor stands, frames, paintings), vines/dripleaf/cave vines,
doors (state schema unverified) and water. Replace gravity blocks (sand, gravel, concrete powder) with solid equivalents. Report the skipped list
and percentage: the last project reproduced 99.65% of 691k blocks across ten builds.

## Mistakes that earned user complaints (avoid them)
Pasting structures first and letting streets/lamps/infill overwrite them; placing lamps by scanning for empty air (they ended up inside towers);
claiming a structure's footprint at every height (blocked buildings that could stand on top of an underground cave); packing buildings randomly
(looks disorganised); leaving interiors empty; guessing a structure's front instead of looking at its elevations.
