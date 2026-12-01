# Interior generator (works for floor height fh=6..8, footprint >= 11x11)
Shell first (facade + floor slabs at `ya + k*fh`), then per floor k with fy = ya + k*fh:
- Stair core: 3 wide x (fh+1) long at the back wall (opposite the entrance). Run j=0..fh-1 puts a stair at (x, fy+1+j, z0+j) ascending toward +z
  (`weirdo_direction` 2) on even floors, toward -z (3) on odd floors starting at the other end; fill the wedge below with planks; carve a hole of
  4 cells in the slab of the next floor at the run's far end and re-place the last stair inside the hole.
- Partition walls: one N-S wall (if width east of the core >= 13) and one E-W wall (if depth >= 15), 2-wide x 3-high doorways; a separator wall
  between the core strip and the rooms with doorways at the entrance end and the middle.
- Room kinds by hash(seed, floor, room): upper-district rooms = library (bookshelves + table + chairs from stairs), salon (carpet, stair sofa,
  chain+lantern chandelier), dining (slab table + stair chairs), office (desk, lanterns, shelves); lower-district rooms = workshop
  (crafting/smithing tables, barrels, iron bench, cauldron), storage (barrels/crates), bar (counter, barrels, soul lanterns),
  living (carpet, sofa, shelf).
- Every room gets an invisible `light_block_12`; a runner carpet along the corridor strip; keep-out zone = stair core.
- Use only blocks without fragile states: bookshelf, crafting/smithing table, barrel, carpets, planks, slabs, stairs, lantern, iron_chain, cauldron.
Verify with a cross-section render through the core column (x = building x0+2) and one through the rooms.
