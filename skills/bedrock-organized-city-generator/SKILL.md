---
name: bedrock-organized-city-generator
description: Plan and procedurally build a large, organised, fully furnished city (or any big multi-building scene) directly into Minecraft Bedrock chunk data, combining imported landmark structures with generated districts - terrain, street lattice, lots, building archetypes with real interiors, plazas, bridges, lighting - and prove it is free of overlaps and stray blocks. Use when the user asks for a huge themed city/world build (e.g. a fantasy city on a floating island in the End), says buildings overlap, are empty inside, are disorganised, mis-oriented or leave empty land, or wants a rebuild that is "organised and verified".
---

# Organised city generator (numpy voxel grid -> Bedrock subchunks)

## Method (extract -> analyse -> design -> build -> verify -> correct -> review)
1. **Extract & analyse** the supplied structures (java-structures-to-bedrock skill): sizes, ground level, front, open faces, tall/low.
2. **Master plan on a 2-D ownership map** `OWN[x,z]`: 0 free, 1 street, 2 anchor (supplied structure), 3 building, 4 garden, 5 reserved infrastructure.
   Claim in this order: anchors (their content bbox + margin; claim embedded cave volumes only where terrain is open), reservations (portal plaza,
   promenades, bridge heads, river), street lattice, then lots. Nothing may be built on a non-free cell.
3. **Lattice, not random packing**: N-S avenues at fixed centres (9 wide, main avenue 17), E-W streets per district, blocks between them
   subdivided into plots (~30 wide), buildings inset 2 so alleys are 4 wide, every entrance faces the street its plot borders.
   Random raster packing gave 58% coverage but read as chaos; the lattice reads as a planned city.
4. **Terrain first**: level floors (a planned city is flat), cliff profile `h = floor + (top-floor)*(1 - smoothstep(t)^0.9)`, banded strata with
   a sine warp (not x//k checkerboards), rounded floating-island underside `thickness = 16 + 112*(1-smoothstep((r-0.62)/0.38))^0.8`.
5. **Archetypes with interiors** (see references/interiors.md): shell + pilasters + windows + shutters + sills + cornice + roof, then
   `interior()`: stair core at the back with alternating switchback runs and floor holes, partition walls with doorways, 4 furnished room types per
   district, carpets, hanging lanterns, hidden `light_block_*`. Empty hollow towers were the #1 complaint.
6. **Fill leftovers by free squares** (integral-image search): K=18/14 -> small buildings with interiors, K=12/9 -> gardens (plateau) or yards.
7. **Dress**: street centre lines, lamp posts ONLY on street cells (ownership==1), fountains, parapet.
8. **Paste landmark structures last**; carve cut-away bboxes first.
9. **Verify** (print these numbers every run): stray non-structure blocks inside each anchor's own height range (target 0), overlapping building
   footprints (target 0), coverage % per district, palette names outside the verified set, DB round trip (bedrock-world-leveldb skill).
10. Render previews (top-down heightmap, N/S elevations, zoomed cross-sections through a building and its stair core) and LOOK at them.

## Lessons from user feedback (in order they appeared)
random scatter looked wrong -> orderly rows; huge voids -> infill + gardens; structures incomplete -> paste last + fidelity report; lamps inside
towers -> lamps only on street cells; overlaps -> ownership map + zero-overlap check; empty interiors -> interior generator; mis-oriented buildings ->
entrances face streets, front chosen from elevations; floating cave debris -> thick island under the core; bridge shorter than the gap -> size the
chasm to the structure, not the reverse; tall towers vs build height 255 -> stand them on the chasm floor, not the plateau.

## Files
- `scripts/bdb.py` LevelDB + subchunk library, `scripts/build_palette_library.py` harvest palette entries from a world.
- `references/interiors.md` the interior generator in detail (stair core, partitions, room kinds, lighting, verification).
