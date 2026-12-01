# Palettes

Every block id here is written without a namespace for readability. In a blueprint write `minecraft:oak_planks`.

## How safe is an id?

- **Same on both editions (current versions):** planks, logs, `cobblestone`, `mossy_cobblestone`, `stone`, `stone_bricks`, `smooth_stone`, `sandstone`, `smooth_sandstone`, `quartz_block`, `glass`, `glowstone`, `bookshelf`, `iron_block`, `gold_block`, `coal_block`. The examples in this repository use several of them.
- **Differs:** `bricks` (Java) is `brick_block` (Bedrock). Use a per-edition palette entry. See `skills/blockrap-build/references/editions.md` for the known list.
- **Check in your game first:** colored blocks (wool, concrete, terracotta, stained glass) and anything added recently. Older Bedrock versions store the color as a block state, and the id spelling changed between versions. Test one block with `/setblock` before using it in a big build.

Nothing here was run inside the game by the author. The checks are the tool's own warnings and the unit tests.

## Combinations

| Style | wall | trim | roof | floor | glass | light |
|---|---|---|---|---|---|---|
| Cosy cottage | `oak_planks` | `oak_log` | `spruce_planks` | `spruce_planks` | `glass` | `glowstone` |
| Brick house | `bricks` / `brick_block` | `stone_bricks` | `dark_oak_planks` | `oak_planks` | `glass` | `glowstone` |
| Stone keep | `stone_bricks` | `cobblestone` | `cobblestone` | `stone` | `glass` | `glowstone` |
| Mossy ruin | `mossy_cobblestone` | `stone_bricks` | `mossy_cobblestone` | `cobblestone` | `glass` | `glowstone` |
| Desert house | `sandstone` | `smooth_sandstone` | `smooth_sandstone` | `smooth_sandstone` | `glass` | `glowstone` |
| Modern white | `quartz_block` | `smooth_stone` | `smooth_stone` | `smooth_stone` | `glass` | `glowstone` |
| Library | `dark_oak_planks` | `oak_log` | `spruce_planks` | `oak_planks` | `glass` | `glowstone` |
| Dome garden | `glass` | `iron_block` | `glass` | `smooth_stone` | `glass` | `glowstone` |

## Mixing rules

1. One material carries the build (the main wall). The second frames it (corners, base, beams). The third is the roof.
2. Contrast in value, not just in hue: a light wall with a dark roof, or the reverse.
3. Keep the base slightly rougher than the wall (cobblestone below planks).
4. Use the accent (gold, glowstone, a different log) in small, repeated amounts.
5. Make the floor different from the wall, or the room looks like a block of one material.
