# Bedrock blocks: ids, states, traps, palettes

Bedrock ids are NOT Java ids. A wrong id loads as a purple "update" block or air. Prefer the helpers in `mcb.blocks`
(they emit correct ids/states); for anything else verify against the official list (section 5).
Verified Nov 2026 (Microsoft Learn vanilla block listing, Bedrock Wiki, minecraft.wiki) unless marked **UNVERIFIED**.

## 1. Naming traps (Java -> Bedrock)

| You think (Java) | Bedrock id | Note |
|---|---|---|
| stone stairs | `normal_stone_stairs` | **`stone_stairs` is COBBLESTONE stairs in Bedrock** |
| cobblestone stairs | `stone_stairs` | |
| end stone brick stairs | `end_brick_stairs` | slab/wall are `end_stone_brick_slab/_wall` |
| stone slab | `normal_stone_slab` (**UNVERIFIED** - check) | `smooth_stone_slab`, `cobblestone_slab`, `stone_brick_slab` regular |
| bricks | `brick_block` | stairs/slab/wall: `brick_stairs`, `brick_slab`, `brick_wall` |
| end stone bricks | `end_bricks` | |
| oak door / trapdoor / fence / fence gate | `wooden_door` / `trapdoor` / `fence` / `fence_gate` | other woods: `spruce_door`, `spruce_trapdoor`, `spruce_fence`... |
| oak button / pressure plate | `wooden_button` / `wooden_pressure_plate` | |
| grass block | `grass_block` | `short_grass`, `tall_grass` are plants |
| dirt path | `grass_path` | |
| cobweb / lily pad / jack o'lantern | `web` / `waterlily` / `lit_pumpkin` | |
| snow block / snow (layer) | `snow` / `snow_layer` | Java `snow` (layer) != Bedrock `snow` (block) |
| nether bricks / red nether bricks | `nether_brick` / `red_nether_brick` | stairs `nether_brick_stairs` |
| stone bricks family | `stone_bricks`, `mossy_stone_bricks`, `cracked_stone_bricks`, `chiseled_stone_bricks` | stairs `stone_brick_stairs` |

`mcb` auto-translates the unambiguous Java names (`oak_door`, `bricks`, `end_stone_bricks`, `dirt_path`, `cobweb`, ...) and
the validator errors on any left over. It does NOT translate `stone_stairs`/`stone_slab` (ambiguous) - use the helper:
`stairs("stone")` -> `normal_stone_stairs`, `stairs("cobblestone")` -> `stone_stairs`.

Colour families are flattened ids: `red_concrete`, `red_wool`, `red_terracotta`, `red_stained_glass`, `red_stained_glass_pane`,
`red_carpet`, `red_glazed_terracotta`, `red_concrete_powder`, `red_candle`. Dyes: white orange magenta light_blue yellow lime
pink gray **light_gray** cyan purple blue brown green red black. Woods: oak spruce birch jungle acacia dark_oak mangrove cherry
bamboo crimson warped pale_oak (`*_planks`, `*_log` / nether `*_stem`, `*_leaves`, `stripped_*_log`).
Plain `terracotta` = undyed. Copper: `copper_block`, `cut_copper`, `exposed_*`, `weathered_*`, `oxidized_*`, `waxed_*`.

## 2. States that are verified (use the helper, or write exactly this)

| Block | State(s) | Values |
|---|---|---|
| stairs `*_stairs` | `weirdo_direction` | **0 east, 1 west, 2 south, 3 north = the side of the full-block back = direction you climb toward** |
| | `upside_down_bit` | bool (true = upside-down, for ceilings/corbels) |
| slabs `*_slab` | `minecraft:vertical_half` | `"bottom"` / `"top"` |
| double slab `*_double_slab` | (same state, ignored) | full block look |
| logs / stems / bamboo block / pillars (quartz_pillar, purpur_pillar, basalt, deepslate, bone_block, hay_block) | `pillar_axis` | `"x"` `"y"` `"z"` |
| leaves `*_leaves` | `persistent_bit`, `update_bit` | bool - **set persistent true** or they decay |
| walls `*_wall` | `wall_connection_type_north/east/south/west`, `wall_post_bit` | `"none"` `"short"` `"tall"`; bool (computed by `finalize`) |
| torch / soul_torch | `torch_facing_direction` | `"top"` = standing; `west/east/north/south` = wall-mounted |
| lantern / soul_lantern | `hanging` | bool |
| candle | `candles` 0-3 (= count-1), `lit` bool | |
| water / lava | `liquid_depth` | 0 = source |
| glazed terracotta | `facing_direction` | int 2 N, 3 S, 4 W, 5 E |

Stairs corner shapes are computed by the game from neighbouring stairs - place a corner stair with either neighbour's orientation.
`minecraft:corner` (stored stair corners) is announced for 26.50 - **do not write it** unless the target version has it.

## 3. States that are less certain (**UNVERIFIED** - test one in game before using in bulk)

* Doors (`wooden_door`, `*_door`): `minecraft:cardinal_direction`, `door_hinge_bit`, `open_bit`, `upper_block_bit` (two blocks: lower
  false / upper true). Which cardinal value means "front faces outside" is not confirmed.
* Trapdoors (`trapdoor`, `*_trapdoor`): `direction` 0-3 (S,W,N,E cycle), `open_bit`, `upside_down_bit`.
* Chests/furnaces/anvils/fence gates: `minecraft:cardinal_direction`. Ladders: `facing_direction` 2-5.
* Fences / glass panes / iron bars: older versions need no states (they connect at runtime); 26.x may store
  `minecraft:connection_north|east|south|west` (bool). `finalize(connect_states=True)` / `save(..., connect_states=True)` writes them.

Quick in-game test (mobile friendly) before building 40 doors:
`/setblock ~ ~ ~ wooden_door ["minecraft:cardinal_direction"="north","upper_block_bit"=false]` and look at which way it faces.

## 4. Version notes

* Targeted: Bedrock 26.x, block-state version `18168865`. New 2026 content exists (shelves, copper golem statue, coloured
  concrete/wool stairs+slabs, ...). **Only use blocks you are sure exist on the player's version**; the safe core below has existed for years.
* Vanilla states are inconsistent on purpose (`weirdo_direction` for stairs, `minecraft:vertical_half` for slabs, `direction` for
  trapdoors, `minecraft:cardinal_direction` for doors/chests, `facing_direction` for pistons/ladders, `pillar_axis` for logs).
  Never guess a state name; copy it from the table or the official list.

## 5. Verify an id/state you are not sure about

1. Official list (all vanilla ids + states): Microsoft Learn "Default Minecraft Block Listings"
   (`learn.microsoft.com/en-us/minecraft/creator/reference/content/vanillalistingsreference/blocks`) - `web_search` it, then `web_fetch`.
2. Block states reference: Microsoft Learn "Block States List"; Bedrock Wiki block pages; minecraft.wiki block pages (Bedrock section).
3. In game: `/give @s minecraft:<id>` (autocomplete lists valid ids) or `/setblock ~ ~ ~ <id> [<states>]`.
4. The validator (`validate.py`) flags Java names and malformed ids; it cannot know every valid id - unfamiliar ids deserve step 1-3.

## 6. Safe core palette (exists on every recent version)

Stone family: `stone`, `cobblestone`, `mossy_cobblestone`, `stone_bricks`, `mossy_stone_bricks`, `cracked_stone_bricks`, `chiseled_stone_bricks`,
`smooth_stone`, `andesite`, `polished_andesite`, `diorite`, `polished_diorite`, `granite`, `polished_granite`, `deepslate`, `cobbled_deepslate`,
`polished_deepslate`, `deepslate_bricks`, `deepslate_tiles`, `blackstone`, `polished_blackstone`, `polished_blackstone_bricks`, `tuff`, `calcite`.
Sand family: `sandstone`, `smooth_sandstone`, `cut_sandstone`, `chiseled_sandstone`, `red_sandstone`, `smooth_red_sandstone`, `sand`, `red_sand`.
Bright: `quartz_block`, `smooth_quartz`, `quartz_bricks`, `quartz_pillar`, `chiseled_quartz_block`, `white_concrete`, `purpur_block`, `prismarine_bricks`.
Warm: `brick_block`, `terracotta` + 16 dyed terracottas, `mud_bricks`, `nether_brick`, `red_nether_brick`.
Wood: all `*_planks`, `*_log`, `stripped_*_log`, fences, stairs, slabs. Metal/accent: `iron_block`, `gold_block`, `copper_block`,
`cut_copper`, `oxidized_copper`, `weathered_copper`, `amethyst_block`, `lapis_block`, `emerald_block`.
Light: `lantern`, `soul_lantern`, `torch`, `sea_lantern`, `glowstone`, `shroomlight`, `redstone_lamp`, `end_rod`, `candle`.
Glass: `glass`, `glass_pane`, `tinted_glass`, 16 `*_stained_glass(_pane)`, `iron_bars`.
Nature: `grass_block`, `dirt`, `coarse_dirt`, `podzol`, `gravel`, `moss_block`, `mud`, `snow`, `ice`, `packed_ice`, `water`, `lava`,
all `*_leaves` (persistent), `short_grass`, flowers (`poppy`, `dandelion`, `cornflower`, `azure_bluet`, `allium`), `vine`, `waterlily`.

## 7. Material palettes by style (primary / secondary / accent / roof / trim)

* **Medieval castle**: stone_bricks 60 + mossy 20 + cracked 15 + cobblestone 5 / spruce or dark_oak timber / blackstone, deepslate_tiles roof / oak accents, iron_bars, lanterns.
* **Fairytale cottage**: white/ smooth_stone plaster (`diorite`+`calcite`) / dark_oak beams / oak planks / spruce or `red_terracotta` roof / flowers, hedges.
* **Elven / fantasy**: `birch_planks`, `quartz_block`, `smooth_quartz`, stripped_birch_log, `cherry_planks`, `amethyst_block`, gold/`cut_copper` trim, `end_rod`, glass; curves, spires, leaf canopies.
* **Gothic cathedral**: `stone_bricks`, `deepslate_bricks`, `chiseled_stone_bricks`, `polished_andesite`, stained glass (all colours), `blackstone` roof, tall pointed arches.
* **Japanese**: `white_concrete`/`calcite` walls, `dark_oak_planks`/`stripped_dark_oak_log` frames, `deepslate_tile`/`stone_brick` curved roofs, `red_concrete`/`red_terracotta` torii, gravel + water + cherry trees, lanterns.
* **Arabian / Islamic**: `sandstone`, `smooth_sandstone`, `cut_sandstone`, `white_terracotta`, `orange_terracotta`, `light_blue_glazed_terracotta` / `cyan_terracotta` / `blue_terracotta` accents, `oxidized_copper` or `weathered_copper` domes, `quartz_block` trim, `iron_bars` mashrabiya, `jungle`/`palm` trees, courtyards with fountains (`water` + `sea_lantern` under).
* **Modern**: `white_concrete`, `light_gray_concrete`, `gray_concrete`, black accents, large `glass`, `smooth_stone` slabs, `sea_lantern`, flat roofs, cantilevers.
* **Viking / rustic**: `spruce_planks`, `stripped_spruce_log`, `dark_oak_log`, `cobblestone`, `hay_block` thatch, `stone_bricks` base, `lantern`.
* **Steampunk**: `copper_block`/`oxidized_copper`, `iron_block`, `polished_andesite`, `deepslate_tiles`, `redstone_lamp`, `iron_bars`, chimneys.
* **Desert village**: `smooth_sandstone`, `cut_sandstone`, `terracotta` roofs, `acacia`, `jungle_log` palms, `hay_block`.
* **Ruins**: everything in `Mix` with `cracked`, `mossy`, `vine`, partial walls, rubble `cobblestone`, grass/moss creeping in.
