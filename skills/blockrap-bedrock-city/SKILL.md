---
name: blockrap-bedrock-city
description: Plan and procedurally build a large, organised, furnished city, or any big multi-building scene, directly into Minecraft Bedrock chunk data - imported landmark structures combined with generated districts, terrain, a street lattice, lots, building archetypes with real interiors, plazas, bridges and lighting - and prove that it has no overlaps and no stray blocks. Use it when the user asks for a huge themed city or world build (for example a fantasy city on a floating island in the End), says that buildings overlap, are empty inside, are disorganised, face the wrong way or leave empty land, or wants a rebuild that is organised and verified. For a single building use blockrap-bedrock-architect. It writes its result through blockrap-bedrock-world.
license: MIT
---

# Organised city generator

Part of Blockrap. Start with the `blockrap` skill when the request is broad. A city is generated on a numpy voxel grid that is planned in two dimensions first, then written into Bedrock subchunks, then checked with numbers and with pictures. The method is: extract, analyse, design, build, verify, correct, review.

## Method

1. **Extract and analyse** the supplied structures with the `blockrap-bedrock-import` skill: sizes, ground level, front, open faces, tall or low.
2. **Plan on a 2-D ownership map** `OWN[x,z]`: 0 free, 1 street, 2 anchor (a supplied structure), 3 building, 4 garden, 5 reserved infrastructure. Claim in this order: anchors (their content box plus a margin; claim an embedded cave volume only where the terrain is open), reservations (plaza, promenades, bridge heads, river), the street lattice, then the lots. Nothing may be built on a cell that is not free.
3. **Use a lattice, not random packing.** North-south avenues at fixed centres (9 wide, the main avenue 17), east-west streets per district, blocks between them cut into plots of about 30, buildings inset by 2 so that alleys are 4 wide, and every entrance facing the street its plot borders. Random packing can reach good coverage and still read as chaos. A lattice reads as a planned city.
4. **Terrain first.** Level floors (a planned city is flat). Cliff profile `h = floor + (top-floor)*(1 - smoothstep(t)^0.9)`. Banded strata with a sine warp, not `x//k` checkerboards. A rounded floating-island underside: `thickness = 16 + 112*(1-smoothstep((r-0.62)/0.38))^0.8`.
5. **Archetypes with interiors** (`references/interiors.md`): shell, pilasters, windows, shutters, sills, cornice and roof, then `interior()`: a stair core at the back with alternating switchback runs and floor holes, partition walls with doorways, four furnished room types per district, carpets, hanging lanterns and hidden `light_block_*`. Empty hollow towers are the most common flaw, so always generate interiors.
6. **Fill the leftovers** by searching free squares (an integral image): K=18 or 14 gives small buildings with interiors, K=12 or 9 gives gardens (on a plateau) or yards.
7. **Dress the city.** Street centre lines, lamp posts only on street cells (ownership 1), fountains, a parapet.
8. **Paste the landmark structures last.** Carve their cut-away boxes first.
9. **Verify** and print these numbers on every run: stray non-structure blocks inside each anchor's own height range (target 0), overlapping building footprints (target 0), coverage percent per district, palette names outside the verified set, and the database round trip (`blockrap-bedrock-world`).
10. **Render** previews (a top-down heightmap, north and south elevations, zoomed cross-sections through a building and its stair core), and look at them.

## Failure modes, and the rule that prevents each

| What goes wrong | The rule |
|---|---|
| Random scatter looks wrong | Orderly rows on the lattice |
| Huge voids | Infill with small buildings and gardens (step 6) |
| Imported structures look incomplete | Paste them last and report their fidelity |
| Lamps end up inside towers | Lamps only on street cells |
| Buildings overlap | The ownership map and a zero-overlap check |
| Buildings are empty inside | The interior generator |
| Buildings face the wrong way | Entrances face the street; the front comes from the elevations |
| Floating cave debris | A thick island underside under the core |
| A bridge is shorter than the gap | Size the chasm to the structure, not the structure to the chasm |
| Tall towers exceed the build height (255) | Stand them on the chasm floor, not on the plateau |

## Files

- `scripts/bdb.py`: the world-file library. It is the same file as in `blockrap-bedrock-world`, and a test keeps all copies identical.
- `scripts/build_palette_library.py`: harvests palette entries from a world into a JSON file.
- `references/interiors.md`: the interior generator in detail (stair core, partitions, room kinds, lighting, verification).

## Hand-offs

- **Before:** `blockrap-bedrock-import` for the landmark structures; `blockrap-design` for scale, palette and silhouette; `blockrap` for routing.
- **Alongside:** `blockrap-bedrock-world` for writing the result and for the round-trip check.
- **After:** `blockrap-bedrock-commandblocks` or `blockrap-bedrock-addon` when the finished world needs scripted or scheduled behaviour.

Everything above is checked structurally. Ask the user to open a copy of the world in the game and report what they see.
