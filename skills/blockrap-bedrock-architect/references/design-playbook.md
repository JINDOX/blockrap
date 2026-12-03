# Design playbook - how professional builders think

Read this before the blueprint step. Everything here is something you can do with `mcb` (see api.md, recipes in `mcb.recipes`).

## 1. Scale: Minecraft is oversized - build bigger than "realistic"

| Element | Minimum | Good | Grand |
|---|---|---|---|
| Door opening | 1x2 | 1x3 or arch 3x4 | gate arch 5x7+ |
| Room interior height | 3 | 4-5 | 8-25 (hall, nave) |
| Corridor / stair width | 2 | 3 | 5+ |
| Window | 1x2 | 2x3 | 3x6 arched |
| Cottage | 7x7 | 9-11 x 8-10 | - |
| Manor / inn | 15x11 | 21x15 + wings | 35x25 |
| Round tower (outer diameter) | 7 | 9-13 | 15-21, height 25-45 |
| Curtain wall | 6 high x 3 thick | 9-12 x 3-5 | 15+ |
| Castle (footprint) | 60x60 | 90-140 | 200+ (tile it) |
| Village / city district | 60x60 | 100-160 | 250+ (tile it) |
| Cathedral | 25x50x30 | 40x90x50 | - |

Use **odd** widths for anything with a centre line (towers, domes, gates, aisles). Pick the overall size FIRST and state it.

## 2. Massing and silhouette (the first thing anyone sees)

* Block out 3-5 masses (boxes, cylinders) of clearly different height before any detail: primary (largest), secondary
  (wings, towers), tertiary (porches, turrets, chimneys).
* The skyline must have rhythm: vary heights, add vertical accents (spires, chimneys, towers), avoid a flat top line.
* Never leave a flat wall longer than ~6 blocks: add a pilaster, recess, projecting bay, colour band or window group.
* Symmetry for formal buildings (castles, temples, palaces) with 1-2 deliberate asymmetries; organic for villages and ruins.
* Overhangs create shadow = depth: eaves 1-2 blocks, jettied upper floors 1 block, balconies, corbels (upside-down stairs).
* Every façade has three layers: **plinth** (darker/heavier, 1-2 high) - **body** - **cornice/eaves**.

## 3. Palette and texture (what separates "block" from "built")

* 1 primary (~60%), 1 secondary (~25%), 1 accent (~10%), 1 roof, 1 trim/wood. Use `blocks-bedrock.md` style palettes.
* Never use a single block over a large area. Use `Mix`: stone `6:2:2` (bricks : mossy : cracked), plaster `5:3:1`,
  roof `5:3:1` (two woods + a dark accent), ground `10:1:1`. Weathering gradient: more mossy/cracked low and near water,
  clean and bright high up (do two fills with different `Mix`).
* Contrast: warm wood vs cool stone; dark roof vs light walls; keep trim darker or lighter than the wall by one step.
* Avoid large pure white/black areas; prefer `calcite`, `diorite`, `smooth_quartz` / `deepslate`, `blackstone`.
* Colour accents belong in small doses (banners, doors, shutters, glass, roof tips).

## 4. Details that read as professional

* **Frames**: corner posts + horizontal beams in logs (`log(w, axis)` - beams must run along their wall axis).
* **Openings**: `b.arch(...)` for round tops; recess windows by 1 block; lintel/sill from upside-down stairs; shutters from slabs/trapdoors (test first).
* **Roofs** (section 5), **chimneys** (stone brick column 1x1 or 2x2 above the ridge), **dormers** (tiny gable with a window).
* **Corbels / cornices**: ring of top-half slabs or upside-down stairs under every overhang.
* **Railings**: `wall(...)`, fences, `iron_bars`; **chains/lamps**: lantern on a fence post, `lantern(hanging=True)` under beams.
* **Greebles** (tiny props): barrels, crates, flower pots, carts (stairs+fence), anvils, hay bales, ladders on walls.
* Every outdoor corner/gate: a light source. Every interior room: a light source every ~8 blocks (mobs spawn in the dark).

## 5. Roofs

* Steep 1:1 pitch = stairs only (`gable_roof`, `hip_roof`). Gentle 1:2 pitch = slab-stair-slab layers (build by hand with `slab` + `stairs`).
* Overhang 1 (cottage) to 2 (Japanese/pagoda). Close gable ends with the wall material (`gable=`), add a window or vent.
* Ridge: slab cap on odd widths. Add a trim course along the eave (upside-down stairs of a darker wood).
* Round towers: `cone_roof`/`b.cone` + eave ring; add a finial (`fence` pole + banner of `wool`).
* Domes: `b.dome(..., hollow=True)` + ring of windows below + lantern inside + finial (iron bars + `gold_block`).
* Flat roofs (Arabian/modern): parapet ring 1-2 high, corner posts, a water tank or a small kiosk for interest.

## 6. Lighting and interiors

* Hide light sources: lanterns under beams/ceiling, `candle`s on tables, `sea_lantern`/`glowstone` under carpets or behind
  slabs, `shroomlight` in ceilings, `end_rod` columns, torches only outdoors/rustic.
* Interior micro-recipes: **table** = fence post + pressure plate/carpet; **chair** = stairs (back against the wall);
  **bench** = slab row; **bookshelf wall** = `bookshelf` 2-3 high; **fireplace** = `stone_bricks` box + `campfire`
  (safe) or netherrack + fire; **rug** = carpet patterns; **kitchen** = `smoker`/`furnace` + `cauldron` + `barrel`;
  **chandelier** = fence pole + lanterns on a ring of `iron_bars`; **pillars** = stripped log + slab capitals.
* Floors: alternate two planks or a checker of `polished_andesite`/`diorite`; carpets for texture.

## 7. Landscaping and integration (buildings that sit in a place)

* Foundation: stone plinth, no floating corners; blend with terrain using a dirt/gravel skirt and `keep=True` fills.
* Paths: `grass_path` + `gravel` + `cobblestone` + `coarse_dirt` mixed; edge them with flowers or low walls.
* Gardens: fences, hedges (`leaves` persistent), flowers on grass (`poppy`, `dandelion`, `cornflower`, `azure_bluet`), crop rows.
* Trees: vary species and sizes, group in odd numbers, break grids (`tree(b,x,y,z,kind)`; kinds oak birch spruce cherry dark_oak palm).
* Water: ponds with sand/gravel rim + `waterlily`; moats 5-7 wide; waterfalls from cliffs.
* Terrain: `mountain_heightmap` + `apply_heightmap` (noise 3-8 for rolling hills, power 1.0-1.4 for craggy peaks; set `snow_above`,
  `water_level`). Cliffs appear automatically where slope >= `cliff_slope`.
* Backstory props: a ruined corner, vines on the shaded side (`vine` states are side-specific - skip unless verified), cracked bricks, a cart.

## 8. Style guides (palette in blocks-bedrock.md section 7)

| Style | Signature features |
|---|---|
| Medieval castle | thick walls, round/square towers of different heights, crenellations, gatehouse with arch + portcullis (`iron_bars`), moat, keep, banners, hoardings |
| Fairytale / village | timber frame, steep roofs, chimneys, flower boxes, crooked rooflines, winding paths, small bridges |
| Elven / fantasy | curved spires, leaf canopies merged into architecture, white + gold, glass, floating details, glowing accents |
| Gothic | pointed tall arches, flying buttresses, rose window (circle + spokes), pinnacles, stained glass bands |
| Japanese | low wide hip roofs with deep eaves, white walls, dark frames, torii gates, stone lanterns, gravel gardens, koi ponds |
| Arabian / Islamic | domes, minarets, horseshoe/pointed arches, courtyards with fountains, geometric lattice (`iron_bars`, stained glass), muqarnas from stairs, palms |
| Modern | flat roofs, cantilevers, glass walls, minimal 2-3 colours, hidden lighting, landscaped terraces |
| Viking / nordic | spruce + dark oak, long halls, turf/thatch roofs, carved prows, cobble foundations |
| Steampunk | copper + iron, gears (circles of blocks), pipes (lines), chimneys, glowing lamps |
| Ruins | broken walls (random erase: `b.fill(... None)` patches), moss, vines, rubble piles, trees growing through |

## 9. Recipes (formulas)

Ready-made, tested: `house`, `tower`, `wall_segment`, `minaret`, `dome_hall`, `pagoda`, `bridge`, `village`. Combine and alter them.

* **Castle layout**: curtain wall (`wall_segment`) with `tower` at every corner and every 20-30 blocks, gatehouse (two towers + arch through the wall +
  `iron_bars` portcullis), tallest keep inside, bailey buildings (`house`), moat (`water` ring 5 wide, 3 deep), drawbridge (planks).
* **Cathedral**: nave (long hall), aisles (lower, both sides), transept (cross), apse (half cylinder), flying buttresses (diagonal `line`s of stairs),
  rose window (`cylinder` axis z hollow + spokes of `iron_bars`/glass), twin western towers with spires.
* **Ship**: hull = stack of `ellipsoid` cross-sections shrinking toward bow/stern (`half="bottom"`), deck planks, masts = `line`/fences,
  sails = flat `wool` panels curved with `bezier`, lanterns on posts.
* **Dragon / creature**: spine = `bezier` (r 3 -> 1), body segments = `ellipsoid`, legs/tail = `bezier`, wings = fans of `line`s + membrane `fill`s,
  head = ellipsoid + horns (lines), scales = `Mix` of 2-3 colours, eyes = `sea_lantern`/`gold_block`.
* **Statue**: head height = 1/7.5 of the body; build from stacked `ellipsoid`/boxes, then carve; stand it on a stepped plinth.
* **Tree house / organic**: `bezier` trunks with `r=2-3`, canopy = merged `ellipsoid`s with `Mix(leaves, None)` holes.
* **Bridge / aqueduct**: `bridge` or repeat `b.arch` carvings through a solid span; piers every 9 blocks.
* **City**: roads (3-5 wide) on a grid with random jitter; blocks 18-26; templates (`house`, shops, towers) placed with `paste(rot=...)`;
  height rises toward the centre; landmarks (cathedral, castle) at focal points; walls/river as boundaries; vary styles per district.

## 10. Self-review rubric (answer honestly after every render)

1. Is the silhouette interesting from all four iso angles (not a box with a roof)?
2. Any wall longer than ~6 blocks without depth/colour/rhythm change?
3. Does every large surface use a `Mix` (texture) instead of one block?
4. Roofs: overhang, closed gables, ridge detail, chimney/dormer? Orientation of stairs correct (they climb toward the ridge)?
5. Is it grounded (plinth, terrain blend, path, planting) - nothing floating (run `qa`)?
6. Windows/doors aligned and evenly rhythmed? Door reachable, door height >= 2?
7. Lighting outside and inside? 8. Scale consistent (door vs window vs room height)?
9. Are 3-5 materials used with one accent, no random noise blocks? 10. Is there a focal point and at least one surprising detail?
11. Did the clipped-ops counter stay at 0? 12. Does the file validate and does the pack contain the right load commands?

Fix the worst 2-3 items, re-render, repeat once more. Mention in the reply what you'd improve next if asked.
