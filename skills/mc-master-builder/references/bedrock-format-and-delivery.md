# Bedrock formats, packs, loading and troubleshooting

Verified Nov 2026 against the Bedrock Wiki (`wiki.bedrock.dev/nbt/mcstructure`), Microsoft Learn (`/structure` command)
and minecraft.wiki. Current game line: Bedrock **26.x** (e.g. 26.30 / 26.40). Re-check these pages when something looks off.

## 1. The `.mcstructure` file (what `mcb` writes)

* Uncompressed **little-endian** NBT, unnamed root compound (NOT gzip, NOT big-endian Java `.nbt`).
* Required root tags: `format_version` (Int 1), `size` (List<Int> [sx,sy,sz]), `structure` (Compound),
  `structure_world_origin` (List<Int> [x,y,z]).
* `structure`: `block_indices` = **exactly two** lists of Int, each `sx*sy*sz` long (primary layer, secondary/waterlog layer),
  `entities` (List), `palette.default.block_palette` (List of `{name, states, version}`) and
  `palette.default.block_position_data` (Compound: block-entity data keyed by index).
* Index order: `x` outermost, then `y`, **`z` fastest** -> `i = (x*sy + y)*sz + z` (== numpy C-order of an `[x][y][z]` array).
* Index `-1` = **void**: the world block is kept. An index outside the palette places **air**. `minecraft:air` in the palette
  places air (clears). `mcb` exposes this as `save(..., air="clear")` (empty cells become air: the box is cleared) or
  `air="keep"` (empty cells void: terrain/other builds inside the box survive).
* Palette entry: `name` String, `states` Compound (bool -> **Byte**, int -> Int, str -> String), `version` Int. We write
  `18168865` (= 1.21.60.33, what Bedrock 1.26.30 itself saves). Older versions get upgraded by the game, so a lower number
  is safe for blocks whose states did not change; a *wrong state name* is not fixed by the version.
* Secondary layer: waterlogging. `mcb` writes it all `-1`; water is placed as ordinary `minecraft:water` blocks in layer 1.

## 2. Packaging: behavior pack with structures

```
<Name>_BP/
  manifest.json            format_version 2; header{name,description,uuid,version[3],min_engine_version[3]}; modules[{type:"data",uuid,version}]
  pack_icon.png            optional
  structures/<namespace>/<name>.mcstructure      ->  identifier  <namespace>:<name>
  functions/<namespace>/place_<name>.mcfunction  ->  /function <namespace>/place_<name>
```
* `structures/<name>.mcstructure` directly in the folder gets the default namespace `mystructure:` - always use a folder.
* Sub-folders extend the id: `structures/ns/castle/keep.mcstructure` -> `ns:castle/keep`.
* Names: lowercase `a-z 0-9 _` only. Keep them short (people type them on a phone).
* `.mcaddon` = zip containing pack folder(s); `.mcpack` = zip with `manifest.json` at its root. Both import by opening the file.
* Pack UUIDs from `make_pack` are deterministic per namespace+pack name, so re-importing an updated pack replaces the old
  one (bump `version=(1,0,1)` when you ship a changed build under the same name).
* The pack must be **activated on the world** (World settings -> Behavior packs). Structures in a pack are read when the
  world loads: after activating, leave and re-enter the world.

## 3. Loading in game (cheats must be on)

```
/structure load <name> <to: x y z> [rotation] [mirror] [animationMode] [animationSeconds] [includeEntities] [includeBlocks] [waterlogged] [integrity] [seed]
  rotation      0_degrees | 90_degrees | 180_degrees | 270_degrees
  mirror        none | x | z | xz
  animationMode block_by_block | layer_by_layer       (with animationSeconds, e.g. 20 - makes the build "grow")
```
* `to` is where the structure's **north-west-bottom corner** goes. `~ ~ ~` = the block at your feet; `~ ~-1 ~` = the block
  you stand on. If layer y=0 of the build is ground/foundation, use `~ ~-1 ~` (`make_pack(..., ground=1)` does this).
* Centre it on yourself: `~-W/2 ~ ~-D/2` (the pack's `place_<name>_centered` function does it).
* Example animated: `/structure load mcbuilder:watchtower ~-22 ~-1 ~-22 0_degrees none layer_by_layer 30`
* Structure Block alternative: Load mode -> Structure Name `ns:name` -> Load. The command is better: it prints an error
  ("structure does not exist" etc.) instead of silently doing nothing.
* The target chunks must be loaded (stay inside simulation distance of the area). Very large builds: stand in the middle.

## 4. Limits

* A Structure Block can save/edit about 64 wide x 64 deep (height 256-384). **`/structure load` of a file is not limited
  by that**, but keep single files reasonable for phones: up to ~1,000,000 cells is fine; beyond that use
  `Build.tiles(64, 64)` and load tiles from the same standing point with their offsets.
* `/fill` and `/clone` max 32,768 blocks per command (the `.mcfunction` exporter splits automatically).
* The Structure Block **Export** button exists only on Windows - that is why builds are generated as files externally.

## 5. Fallback: `.mcfunction` (when a pack is impossible)

`to_mcfunction(b, out_dir, ns, name)` / `make_function_pack(...)` emit run-length-merged `fill`/`setblock` commands, split in
files of <= 7,000 commands and chained by a master function. Run `/function ns/name` at the corner. If it stops half way:
`/gamerule maxcommandchainlength 100000`. Needs the same behavior-pack import, so it only helps where `/structure` is
unavailable; commands are relative (`~`), the build's corner lands at your feet.

## 6. Troubleshooting checklist (work through in order)

1. **"The structure ... does not exist"** -> pack not activated on THIS world / world not re-entered / typo or capital letters /
   wrong namespace. Run `python validate.py pack.mcaddon` and copy the printed `/structure load` line exactly.
2. **Pack will not import / shows as broken** -> manifest problem (invalid UUID, module uuid == header uuid, missing
   `version`). The validator checks this. Also bump `version` if an older copy exists.
3. **Command succeeds but nothing visible** -> placed underground/in the air (check `~ ~-1 ~` vs `~ ~ ~`), or outside loaded
   chunks, or the whole structure is void-only. Teleport up/down; try `animationMode layer_by_layer 10` to watch it.
4. **Purple/black "update" blocks or missing blocks** -> invalid block id or state. Compare against the official list (blocks-bedrock.md);
   validator flags Java names. Enable Settings -> Creator -> content log (GUI) to see loader errors.
5. **Stairs/doors face the wrong way** -> see blocks-bedrock.md (orientation). Quick global fix: rotate the whole build
   (`/structure load ... 180_degrees`) only if the footprint is symmetric; otherwise correct the helper argument.
6. **Leaves vanish** -> they were placed without `persistent_bit` (use `leaves()`).
7. **Fences/panes/walls not connected** -> walls are computed by `finalize()`; for fences/panes break+replace one neighbour, or
   export with `connect_states=True` if the current version stores `minecraft:connection_*` states.
8. **Terrain got deleted** -> exported with `air="clear"` (clears the whole box). Re-export with `air="keep"`.
9. **Lag/crash while loading** -> too large for the device: tile it (`Build.tiles`) and load tile by tile.
10. **Works on PC but not on phone (or vice versa)** -> same pack works everywhere; check storage permissions/import location and
    that the pack is active in *that* world copy.

## 7. What a structure file cannot do (set expectations)

* Signs with text, chests with loot, banners, beds (colour), heads, flower pots, command blocks need block-entity NBT
  (`Build.block_entities`, format changes between versions) - prefer placing these with a short `/setblock`/`/give` list in
  the reply, or by a `.mcfunction`.
* Entities (armor stands, mobs, paintings) are not generated; mention them as optional follow-up commands.
* Redstone logic can be built (blocks/states) but verify behaviour in game; say so.
