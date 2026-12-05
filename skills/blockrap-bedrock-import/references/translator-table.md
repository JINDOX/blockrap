# What the translator does with each block family

`scripts/j2b.py` is a starting point, not a finished converter. This page says exactly what it does, so that nobody is surprised by a result. The tests read the two tables below and check every row against the code, so the page cannot drift away from the script.

## Replaced by a look-alike

These blocks carry data that cannot be copied (block entities) or use a state schema that has not been verified for Bedrock. A simple block with a similar look takes their place. Tell the user, and count them as replaced, not as exact copies: `analyze_structure.py` reports them on their own.

| Java block | Becomes in Bedrock |
|---|---|
| `torch`, `wall_torch` | `sea_lantern` |
| `soul_torch`, `soul_wall_torch` | `verdant_froglight` |
| `hopper` | `iron_trapdoor`, upside down |
| `lectern`, `campfire` | `spruce_slab`, bottom half |
| `bell` | `gold_block` |
| `furnace`, `smoker`, `blast_furnace` | `polished_blackstone_bricks` |
| `anvil`, `grindstone` | `stone` |
| `beehive`, `bee_nest` | `spruce_planks` |
| `chiseled_bookshelf` | `bookshelf` |
| `scaffolding` | `spruce_trapdoor`, open |
| `cauldron`, `water_cauldron`, `lava_cauldron` | `cauldron`, empty |
| `sand` | `sandstone` |
| `gravel` | `cobblestone` |
| `red_concrete_powder` (every colour) | `red_concrete` |
| `mushroom_stem` | `brown_mushroom_block` |

Gravity blocks (sand, gravel, concrete powder) become solid blocks on purpose, because they would fall in the game. A Java double slab becomes the full block of the same material (`oak_slab` with `type=double` becomes `oak_planks`). That looks the same, so it is not counted as replaced.

## Not copied

The block is left out, and `analyze_structure.py` lists it as skipped. Say so to the user.

| Family | Examples |
|---|---|
| Doors | `oak_door`, `iron_door` |
| Beds, banners, heads, hanging signs | `red_bed`, `white_banner`, `skeleton_skull`, `oak_hanging_sign` |
| Containers with contents | `chest`, `trapped_chest`, `ender_chest`, `dispenser`, `dropper` |
| Pistons and redstone parts | `piston`, `sticky_piston`, `redstone_wire`, `repeater`, `comparator`, `tripwire`, `redstone_torch` |
| Plants and vines | `tall_grass`, `fern`, `sugar_cane`, `kelp`, `vine`, `lily_pad`, `big_dripleaf`, `potted_oak_sapling` |
| Fluids | `water`, `lava`, `bubble_column` |
| Other | `ladder`, `cobweb`, `note_block`, `stonecutter`, `decorated_pot` |
