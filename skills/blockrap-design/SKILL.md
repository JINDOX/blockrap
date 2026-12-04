---
name: blockrap-design
license: MIT
description: Design guidance for Minecraft builds that look good, not just valid. Use it together with blockrap-build before writing the blueprint for a house, castle, tower, village piece, bridge, dome or any structure, and whenever the user cares how a build looks - when they say "make it nicer", "it looks flat", "better roof", "more detail", "pick materials", or when you must choose size, palette, proportions, windows, lighting or interiors. Also use it to review a finished blueprint before compiling.
---

# Design a build that reads well

A valid blueprint can still be an ugly box. Most of what makes a build look good is decided before any block is placed: shape, proportion, a small palette, rhythm and light. Work through the steps below, then hand the plan to `blockrap-build`.

## 1. Settle the brief (one short question at most)

Subject, rough footprint, mood or era, edition, and where it will stand (flat ground, hillside, water). If the user gave a reference picture, describe its silhouette in words first (two or three big shapes) and confirm it before building.

## 2. Silhouette first

Decide the three biggest shapes before details: the main volume, the crown (roof, dome, battlements) and one accent (tower, porch, chimney, bay). A build is recognised from far away by its outline. If the outline is a plain box with a flat lid, fix that first.

## 3. Choose a palette of five roles at most

Use roughly 60 percent of one main material, 30 percent of a second, and 10 percent of accents. Give each a role name in the blueprint palette: `wall`, `trim`, `roof`, `floor`, `glass`, `light`. Ready-made combinations are in `references/palettes.md`. More than five or six different blocks usually looks noisy rather than rich.

## 4. Scale cheat sheet

| Part | Comfortable size |
|---|---|
| Door | 1 wide, 2 high (2 wide, 3 high for a grand entrance) |
| Room, inside | 3 or 4 high, at least 3 x 3 |
| Floor to floor | 4 or 5 (one block of floor, 3 or 4 of air) |
| Window | 1 x 2, or 2 x 2 for a shop front |
| Wall without relief | no longer than about 7 blocks; break it with a pillar, a step in the wall, a window or a change of material |
| Roof overhang | 1 block past the wall |
| Round tower | radius 3 or more, or the circle looks like a lumpy square |

## 5. Add depth and rhythm

- Use `repeat` for the rhythm: windows every third block, pillars every fourth, lanterns every sixth.
- Frame the corners with a different block (`trim`) so the wall has an edge.
- Let something stick out or sink in: a one-block overhang, a recessed door, a ledge under the roof. Flat surfaces cast no shade and look empty.
- Put the base in a darker or rougher material than the walls (cobblestone under planks, stone bricks under sandstone).

## 6. Light and the inside

- Place light sources on purpose: lanterns or glowstone beside doors, in ceilings every 4 blocks, along paths. Dark corners also let monsters spawn indoors.
- Clear the interior in the same step as the shell (`box` with `mode: hollow` and `inside: air`). A shell without `inside` leaves the old terrain in the room.
- Interior furniture (beds, chests, stairs as chairs) needs states and entities that blockrap does not place. Leave the room clear and say so, or suggest the `blockrap-bedrock-architect` skill for Bedrock interiors.

## 7. Review before compiling

Go through this list, fix what fails, then run `blockrap validate` and `blockrap stats`:

1. Does the outline say what the build is, from 20 blocks away?
2. Five palette roles or fewer, and a clear main material?
3. A door and windows, and nothing longer than about 7 blocks that is blank?
4. A roof or crown that overhangs and does not float?
5. Light inside and outside?
6. Interior cleared?
7. Size matches the brief (check `stats`), and the standing spot is written in the description?
8. Block ids exist on the user's edition (`references/palettes.md` marks the risky ones)?

## Hand-offs

- **Before:** `blockrap` for routing and for the facts that change the answer (edition, version, size).
- **Alongside:** `blockrap-bedrock-architect` when the build is large, detailed or made from a picture: it uses the same proportion and palette rules.
- **After:** `blockrap-build` turns the plan into a blueprint and compiles it, and `blockrap-live` places it in a running Java world.

## Reading list

- `references/patterns.md`: ready-to-use step snippets for rooms, roofs, towers, domes, colonnades, lighting grids and bridges. Each one is validated by the repository tests.
- `references/palettes.md`: material combinations, with edition notes.
- `skills/blockrap-build`: format, compile and install.
