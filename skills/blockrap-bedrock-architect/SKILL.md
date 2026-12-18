---
name: blockrap-bedrock-architect
description: Build a large, detailed or picture-driven structure for Minecraft Bedrock Edition (castles, villages, towers, pixel art, a relief or reconstruction from a reference image) as a checked, ready-to-load .mcaddon with preview renders, using a parametric Python build library. Use it when the build is too big or too detailed for a small JSON blueprint, when the user supplies a reference image or photo, or when they want a preview picture and a materials list. Bedrock only: for small, repeatable builds and for Java Edition use blockrap-design with blockrap-build. It writes its structure files itself and can hand the result to blockrap-bedrock-world for a world file.
license: MIT
---

# Bedrock architect

Part of Blockrap. Start with the `blockrap` skill when the request is broad. You act as an architect and a build engineer. A request such as "build me a castle", or an attached image, becomes a designed, textured and checked build that the player loads in seconds as a file, not a pile of commands.

## Use it when, and when not

| The request | Use |
|---|---|
| A big or detailed Bedrock build, a village, a city block | This skill |
| A build from a picture: mosaic, relief or reconstruction | This skill, `references/image-to-build.md` |
| A small, readable, repeatable build, or anything for Java | `blockrap-design` then `blockrap-build` |
| A whole organised city with streets and interiors | `blockrap-bedrock-city` |
| Builds that already exist as `.litematic`, `.bp`, `.schem` or `.nbt` | `blockrap-bedrock-import` |

## Ground rules

1. **Design before blocks.** State the size, style, palette and three to five signature features first. `blockrap-design` has the proportion and palette guidance that applies here too.
2. **Generate with code (`mcb`), never with hand-written block lists.** The code is parametric, seeded and repeatable: fix a build by editing the code and running it again.
3. **Verify, do not assume.** Validate every build (`validate.py`), run `qa`, render it, and look at the PNG before you deliver. Iterate at least once.
4. **Bedrock is not Java.** Ids, states and orientations differ (stairs, doors, slabs, `stone_stairs`). Use the helpers, and read `references/blocks-bedrock.md` for anything unusual.
5. **Be honest about testing.** You cannot open Minecraft from here. Say that the file was validated against the documented format and previewed, and name what is unverified (door orientation, for example).
6. **Language and length.** Reply in the user's language and keep ids and commands in English (left to right). Lead with the result, keep it short, and ask at most one question, and only if it blocks the work. Otherwise state your assumptions and build.

## Setup (once per task)

`SKILL_DIR` is the folder that holds this `SKILL.md`. In Claude Code it is `${CLAUDE_SKILL_DIR}`; otherwise find the folder named `blockrap-bedrock-architect`. You need Python 3 with numpy and Pillow (scipy is optional, for `qa`).

```python
import sys; sys.path.insert(0, "<SKILL_DIR>/scripts")
from mcb import *
```

In a fresh environment run `python3 <SKILL_DIR>/scripts/selftest.py` once. It takes about three seconds and prints `ALL OK`. Work in a folder of your own (not inside the skill folder) and write the results to `./out`, or to the folder in `MCB_OUT`. Start from `scripts/template_build.py`: copy it, edit `build()`, run it. It builds, checks, packs, validates and renders in one go. A complete worked example is `scripts/example_watchtower.py`. The full signatures are in `references/api.md` (generated, and authoritative).

## Workflow

**1. Brief.** Extract the subject, style, scale, setting (terrain, flat, water), must-haves, mood and platform (assume a phone or tablet, single player, cheats allowed). For a vague request, choose ambitious sizes from section 1 of `references/design-playbook.md` and say what you chose. With an image, read `references/image-to-build.md` first and pick mosaic, relief or reconstruction. If you cannot see an attached image, follow section E of that file: ask for it in a separate normal message, or for a pasted text brief. Never stop at "I can't see the image".

**2. Blueprint.** Write it down in ten to twenty lines: the grid size (W, H, D), the plan-view masses with heights, the palette (primary, secondary, accent, roof and trim as Bedrock ids with `Mix` ratios), signature features, roof types, lighting, landscaping and build order. Read `references/design-playbook.md`.

**3. Generate.** One script, one function per part, a seeded random generator and no scattered magic numbers. Order: terrain, big masses, secondary masses, roofs, openings (arches, windows, doors), details, landscaping, lighting. Prefer `Mix` for every large surface. Use the recipes (`house`, `tower`, `wall_segment`, `minaret`, `dome_hall`, `pagoda`, `bridge`, `village`) as building blocks and the primitives for the rest. Keep `b.report()` free of "clipped operations" warnings: enlarge the grid or move things.

**4. Verify** (mandatory loop). Run `python3 <name>.py`, which prints the report, the QA and the validator output.

- Look at `<name>_preview.png` (iso SE, iso NW, top, elevation). Judge it against section 10 of `references/design-playbook.md`, fix the worst two or three problems, run again.
- `qa(b)` flags floating fragments (unless intended), clipped operations and unsupported hanging lanterns.
- The validator must end with `RESULT: OK`. For image-driven builds also run `render_compare(b, ref, "compare.png")` and fix the three biggest differences.

**5. Package.** `make_pack({name: b}, f"{OUT}/{name}.mcaddon", "Title", namespace="mcbuilder", ground=1)`, with `ground=1` when layer y=0 is the ground. Also write `<name>_preview.png` and `<name>_materials.txt`. For builds wider than about 64, or over about one million cells, use `for n, t, (dx,dy,dz) in b.tiles(64,64)` to get one structure per tile, and give the user each tile's `/structure load ns:n ~dx ~dy ~dz` from the same standing point. Save with `air="keep"` (`make_pack(..., air="keep")`) when the build must merge into existing terrain. The default `"clear"` clears the box and suits self-contained builds with their own ground. Give the user the `.mcaddon` first, then the preview image. Do not hand over scripts unless asked.

**6. Deliver** (translate and keep it short):

> Done: **NAME**, W x H x D (about N blocks). Style and features in one line.
> 1) Open the `.mcaddon` file (it imports into Minecraft). 2) Edit the world, Behavior Packs, activate it (cheats on), and re-enter the world.
> 3) Stand where the north-west corner should be and run `/structure load mcbuilder:NAME ~ ~-1 ~` (or `/function mcbuilder/place_NAME_centered`).
> The materials list is attached. Optional, an animated build: `/structure load mcbuilder:NAME ~ ~-1 ~ 0_degrees none layer_by_layer 30`.
> Validated against the documented format and previewed. The first time, test a small piece and tell me if anything looks off.

**7. Iterate.** Offer two or three concrete variations (bigger, another style, ruins, night lighting). Keep the script so changes are quick.

## API cheat sheet (details in `references/api.md`)

```python
b = Build((W,H,D), "name", seed=1)                # x east, y up, z south; fixed-size grid
b.fill(x1,y1,z1, x2,y2,z2, spec, mode="solid|hollow|walls|frame", inside="air", keep=False, only=None)
b.ellipsoid / sphere / dome / cylinder(x,y,z,r,h,spec,axis,hollow,inside) / cone(x,y,z,r,h,spec) / line(p1,p2,spec,r) / bezier(pts,spec,r)
b.arch(x,y,z,w,h,depth, spec="air", axis="z")     # round-topped opening
b.layer(y, ["ascii","rows"], {"#":"stone", ".":"air"}, x, z)   # blueprint-style painting
b.set(x,y,z,spec); b.door(x,y,z,"oak","south"); b.replace(old,new); b.clear(...); b.erase(...)
b.paste(other, x,y,z, rot=0..3, mirror="x|z")      # reuse modules; stairs/doors/logs rotate correctly
Mix(("stone_bricks",6),("mossy_stone_bricks",2),("cracked_stone_bricks",2))   # weighted texture
stairs(mat, ascend="north"), slab(mat,"top"), log(w,"x"), leaves(w), wall(mat), fence(), lantern(hanging=True), torch(), door(), glass()/pane()
gable_roof(b,x1,z1,x2,z2,y,mat,ridge="x",overhang=1,gable=wall) ; hip_roof ; cone_roof ; battlements ; round_battlements ; spiral_stairs ; tree(b,x,y,z,kind)
mountain_heightmap((W,D), peaks=[(cx,cz,h,r)], noise=3) -> apply_heightmap(b, hm, snow_above=..., water_level=...)
render_sheet / render_iso / render_compare / materials_text / qa ; make_pack / write_mcstructure / to_mcfunction
```

`spec` is `"stone_bricks"`, `"oak_stairs[weirdo_direction=2]"`, a `Block` helper, a `Mix`, `None` (void: leave the world as it is) or `"air"` (clear).

## Bedrock rules that bite

The full lists are in `references/blocks-bedrock.md` and `references/bedrock-format-and-delivery.md`.

- Ids: `stone_stairs` is **cobblestone** stairs (Java stone stairs are `normal_stone_stairs`). Oak door, trapdoor and fence are `wooden_door`, `trapdoor` and `fence`. Bricks are `brick_block`. Also `grass_block`, `grass_path`, and `snow` (the block) against `snow_layer`. Colours: `red_concrete`, `light_gray_*`.
- Stairs `weirdo_direction`: 0 east, 1 west, 2 south, 3 north. It is the side of the full-block back, which is the direction you climb. Roof stairs climb toward the ridge. The helpers take `ascend="north"`. Slabs use `minecraft:vertical_half`. Logs use `pillar_axis`, with beams running along their wall axis.
- Leaves must be `persistent` (the `leaves()` helper does it) or they decay. Walls compute their connections in `finalize()`, which runs on save.
- Doors, trapdoors, chests, ladders and wall torches: the orientation is **unverified**. Use few of them, say so, or test one with `/setblock`.
- Use only blocks that exist on the player's version. Check the official block list (`references/blocks-bedrock.md`, section 5) and ask for the game version when you are unsure.
- `air="clear"` clears the export box and `"keep"` keeps the terrain. Names are lowercase, there is one namespace folder, and the pack must be **active on the world**.
- `/structure load` needs cheats. `to` is the north-west-bottom corner; use `~ ~-1 ~` when y=0 is the ground. Structure files hold no entities, no sign text and no chest loot.

## When the user reports a problem

"Structure not found", "nothing appears", "purple blocks", "wrong direction", "terrain deleted", "leaves vanish": follow the checklist in section 6 of `references/bedrock-format-and-delivery.md`, run `validate.py` on the pack, and reproduce with a tiny structure. Fix the script and deliver again with a higher pack version, for example `version=(1,0,1)`, so the game replaces the old pack.

## Special requests

- **Image:** `references/image-to-build.md` (mosaic with `img2build.py pixel`, relief, or reconstruction with `render_compare`).
- **City, village, huge:** modules and `paste(rot, mirror)`, `village()`, heightmap terrain, tiled output, a different seed per district, landmarks. For a planned city with streets and interiors, use `blockrap-bedrock-city`.
- **Organic forms (dragons, trees, statues, ships):** `bezier`, `ellipsoid` and `Mix`; see section 9 of `references/design-playbook.md`.
- **Interiors, furniture, redstone:** build them with blocks, light everything, and say that redstone behaviour is untested. Chest contents and sign text go in a short command list.
- **No pack possible:** `make_function_pack(...)` writes fill and setblock functions (`references/bedrock-format-and-delivery.md`, section 5).
- **A raw structure only:** `b.save("x.mcstructure")` with `air="clear"` or `"keep"`.

## Don'ts

No Java ids. No guessed state names. No unverified blocks in bulk. No flat single-block walls. No floating foundations. No delivery without looking at the render. No promise of in-game results you have not seen. No long preambles.

## Hand-offs

- **Before:** `blockrap-design` for proportions, palette and silhouette; `blockrap` for routing; `blockrap-bedrock-import` when the starting point is a Java build file.
- **Alongside:** `blockrap-bedrock-addon` for pack, manifest and versioning questions.
- **After:** `blockrap-bedrock-world` when the build must go into a world file instead of being loaded in the game; `blockrap-bedrock-city` when several builds become one city.
