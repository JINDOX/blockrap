# API reference (auto-generated from the code - trust this over memory)

Coordinates: x east, y up, z south; build origin (0,0,0) = north-west-bottom corner. `spec` = block string (`'stone_bricks'`, `'oak_stairs[weirdo_direction=2]'`), a `Block` from the helpers, a `Mix`, `None` (void = leave world untouched) or `'air'` (clear).

## Build

### `Build.arch(self, x, y, z, w, h, depth, spec='air', axis='z', grow=0, keep=False)`
Round-topped opening (or border if grow>0 and you pass the trim block, then carve 'air' separately).
axis 'z': opening faces north/south, width along x: spans x..x+w-1, y..y+h-1, z..z+depth-1.
axis 'x': opening faces east/west, width along z: spans z..z+w-1, x..x+depth-1.

### `Build.bbox(self)`

### `Build.bezier(self, pts, spec, r=0, steps=None)`
Bezier curve through control points (2-4 points) - dragons' necks, vines, bridges, arches.

### `Build.clear(self, x1, y1, z1, x2, y2, z2)`

### `Build.cone(self, x, y, z, r, h, spec, hollow=False, t=1, keep=False)`
Cone / spire pointing up; base circle at y with radius r, h layers tall.

### `Build.cropped(self)`

### `Build.cylinder(self, x, y, z, r, h, spec, axis='y', hollow=False, t=1, caps=False, keep=False, inside=None)`
Cylinder whose base-circle centre is (x,y,z), extruded h blocks along +axis ('x'|'y'|'z').

### `Build.dome(self, cx, cy, cz, r, spec, hollow=True, t=1, **kw)`
Half sphere sitting on y=cy (open at the bottom when hollow).

### `Build.door(self, x, y, z, wood='oak', facing='south', hinge='left', open=False)`

### `Build.ellipsoid(self, cx, cy, cz, rx, ry, rz, spec, hollow=False, t=1, half=None, keep=False, inside=None, only=None)`
Ellipsoid centred on block (cx,cy,cz). half: 'top' | 'bottom' | None (dome = half 'top').

### `Build.erase(self, x1, y1, z1, x2, y2, z2)`
Set cells back to void (world untouched).

### `Build.fill(self, x1, y1, z1, x2, y2, z2, spec, mode='solid', t=1, inside=None, keep=False, only=None)`
Fill a box (inclusive corners, any order).
mode: 'solid' | 'hollow' (shell, all faces) | 'walls' (4 sides, open top/bottom) | 'frame' (edges only)
t: shell thickness; inside: block for the interior of hollow/walls (e.g. 'air');
keep: only replace void cells; only: only replace these existing blocks.

### `Build.finalize(self, connect_states=False)`
Compute states that depend on neighbours: wall connections (+ optional fence/pane/bars connection states).
Called automatically by save(); idempotent.

### `Build.get(self, x, y, z)`

### `Build.layer(self, y, rows, legend, x=0, z=0)`
Paint one horizontal layer from ASCII rows. rows[0] is the northern-most row (z), chars go west->east (x).
legend maps char -> block spec (None = void). Characters not in legend (e.g. ' ') are skipped.

### `Build.line(self, p1, p2, spec, r=0)`
3D line of blocks (optionally thick: r = radius).

### `Build.materials(self, include_air=False)`
[(block_name, count)] sorted by count desc (states merged).

### `Build.mirrored(self, axis='x')`

### `Build.paste(self, other, x=0, y=0, z=0, rot=0, mirror=None, include_void=False)`
Paste another Build. rot = 90-degree clockwise turns (viewed from above), mirror = 'x' | 'z'.
Orientation states (stairs, doors, logs, ...) are transformed too.

### `Build.replace(self, old, new, box=None)`

### `Build.report(self)`

### `Build.rotated(self, k=1)`

### `Build.save(self, path, air='clear', **kw)`

### `Build.set(self, x, y, z, spec)`

### `Build.sphere(self, cx, cy, cz, r, spec, **kw)`

### `Build.tiles(self, tx=64, tz=64)`
Split into tiles of at most tx x tz columns (full height) for builds too big for one structure.
Returns [(name, Build, (dx, dy, dz))]; load tile i with  /structure load <ns>:<name> ~dx ~dy ~dz  from the same
standing point (offsets are relative to this build's content corner).

## Mix

`Mix(self, *items)` - Weighted random texture: Mix(('stone_bricks', 6), ('cracked_stone_bricks', 2), ('mossy_stone_bricks', 2)).

## Block helpers (mcb.blocks)

### `block(spec, **states)`
Make a Block from: Block | 'oak_planks' | 'oak_stairs[weirdo_direction=2,upside_down_bit=true]' |
('name', {states}). Extra keyword args are added as states.

### `stairs(mat, ascend='north', upside_down=False)`
Stairs whose full-block back is on the `ascend` side (you climb TOWARD `ascend`).
mat: friendly name ('oak','stone','cobblestone','stone_brick','brick','sandstone','quartz','deepslate_brick',...)
Roof rule: lower edge of a slope is the outside; stairs ascend toward the ridge.

### `slab(mat, half='bottom')`

### `double_slab(mat)`

### `wall(mat)`
Wall post; connection states are computed by Build.finalize().

### `planks(w='oak')`

### `log(w='oak', axis='y', stripped=False)`

### `wood(w='oak', axis='y', stripped=False)`

### `leaves(w='oak', persistent=True)`
persistent=True stops decay of placed leaves (essential for built trees).

### `fence(w='oak')`

### `fence_gate(w='oak', facing='south', open=False)`

### `door(w='oak', facing='south', hinge='left', open=False)`
Returns (lower, upper). UNVERIFIED: `facing` = cardinal_direction state value; test one door in-game
(/setblock ~ ~ ~ wooden_door ["minecraft:cardinal_direction"="north"]) and flip with Build.door(..., facing=...).

### `trapdoor(w='oak', side='north', top=False, open=False)`
UNVERIFIED orientation: `direction` int cycles S,W,N,E (0..3); side = wall side it is attached to.

### `glass(color=None)`

### `pane(color=None, connect=None)`
connect: dict like {'north':True} to store minecraft:connection_* states (needed only if panes look unconnected).

### `bars()`

### `concrete(c='white')`

### `wool(c='white')`

### `carpet(c='white')`

### `terracotta(c=None)`

### `glazed(c='white', facing='north')`

### `lantern(hanging=False, soul=False)`

### `torch(soul=False)`
Standing torch.

### `candle(n=1, lit=True, color=None)`

### `chest(facing='south')`
UNVERIFIED: `facing` = cardinal_direction value (front faces that way).

### `furnace(facing='south')`

### `ladder(facing='south')`
UNVERIFIED: facing_direction int (2=N 3=S 4=W 5=E); ladder faces away from the wall it is attached to.

### `water()`

### `lava()`

## Generators (mcb.shapes)

### `gable_roof(b, x1, z1, x2, z2, y, mat='oak', ridge='x', overhang=1, gable=None, cap=True)`
Gable roof over the footprint (x1,z1)-(x2,z2); `y` = y of the first stair row (wall top + 1).
ridge: 'x' (ridge runs east-west, slopes face north/south) or 'z'.
gable: block to close the triangular end walls (inside the footprint), e.g. 'stone_bricks' or Mix.
cap: odd widths end in a slab ridge. Returns the roof height in layers.

### `hip_roof(b, x1, z1, x2, z2, y, mat='oak', overhang=1)`
Hip roof (four slopes). Corners rely on the game's automatic stair corner shaping.

### `cone_roof(b, cx, y, cz, r, h, mat='stone_bricks', trim=None)`
Round tower roof: stacked shrinking discs (pass a slab-friendly look by adding trim at the eaves).

### `battlements(b, x1, z1, x2, z2, y, mat='stone_bricks')`
Crenellations (every other block) around a rectangular wall top at height y.

### `round_battlements(b, cx, cz, r, y, mat='stone_bricks')`
Crenellations on a circular tower top (ring of radius r around cx,cz).

### `spiral_stairs(b, cx, y, cz, r, h, mat='stone_bricks', core=None)`
Wedge-step spiral staircase for a round shaft of inner radius r (1 block rise per step; each step is a
continuous ray from the centre to the rim, so nothing floats). core = block for a central pillar.

### `tree(b, x, y, z, kind='oak', height=None, seed=None)`
Plant a tree with its trunk base at (x,y,z). kind: oak|birch|spruce|cherry|dark_oak|palm.

### `fbm(shape, scale=24.0, octaves=4, persistence=0.5, seed=0)`
2D fractal noise in [0,1] with shape (sx, sz).

### `mountain_heightmap(size_xz, peaks, base=0.0, noise=3.0, scale=18.0, seed=0, power=1.4)`
peaks: [(cx, cz, height, radius), ...] -> float heightmap (sx, sz). Terrain = max of peaks + noise.

### `apply_heightmap(b, hm, surface='grass_block', sub='dirt', sub_depth=3, deep=None, base_y=0, rock=None, cliff_slope=2, snow_above=None, water_level=None, sand='sand')`
Turn a heightmap (sx, sz) into terrain columns: surface / sub / deep layers, rocky steep slopes,
optional snow caps and a water table. y of the top block = int(hm) + base_y.

## Export (mcb.export)

### `write_mcstructure(b, path, air='clear', version=18168865, connect_states=False)`

### `make_pack(structures, out_path, pack_name, namespace=None, description='', version=(1, 0, 0), min_engine=(1, 21, 0), kind='mcaddon', air='clear', functions=True, icon=True, connect_states=False, ground=0)`
Create an importable behavior pack containing the given structures.
structures: {name: Build | path to .mcstructure | raw bytes}.
kind: 'mcaddon' (zip with one pack folder) or 'mcpack' (zip with manifest at the root).
ground: number of layers of the build that should sit BELOW the player's feet when placed with the shortcut
commands/functions (use 1 when layer y=0 is the ground/foundation so it replaces the block you stand on).
Returns dict with the file path and the exact /structure load commands.

### `to_mcfunction(b, out_dir, namespace, name, origin=(0, 0, 0), max_cmds=7000, air='clear', connect_states=False)`
Write functions/<ns>/<name>.mcfunction (master) + functions/<ns>/<name>/part_NNN.mcfunction under out_dir.
Run with  /function <ns>/<name>  - the build's north-west-bottom corner lands at the player + origin offset.

### `make_function_pack(b, out_path, pack_name, namespace, name, origin=(0, 0, 0), kind='mcaddon', air='clear', version=(1, 0, 0), min_engine=(1, 21, 0), max_cmds=7000)`

## Preview

### `render_iso(b, path=None, rot=0, scale=None, max_px=1400, outline=True)`
Isometric render. Returns the PIL image (and saves it if path is given).

### `render_top(b, path=None, px=None, max_px=900)`

### `render_elev(b, path=None, side='south', px=None, max_px=900)`

### `render_sheet(b, path, tile=720)`

### `render_compare(b, ref_path, path, rot=0, height=760)`
Reference image (left) next to the isometric render of your build (right) - use it to iterate on image-driven builds.

### `materials_text(b, top=None)`

## QA

### `qa(b, min_island=12)`
Return a dict of findings: size, blocks, clipped ops, floating fragments, unsupported hanging lanterns.
Print it and FIX what is not intentional (floating islands/bridges are fine if you meant them).

## Images (mcb.imgtools)

### `analyze_image(path, k=8, group='all')`
Return {'size':(w,h),'aspect':w/h,'dominant':[{'rgb','share','nearest':{group:name}}...]}.

### `pixel_art(path, width=64, height=None, palette='concrete', dither=True, plane='wall', depth=1, alpha_cut=128, name='pixel_art')`
Mosaic from an image. plane='wall': upright, readable when you look at it from the SOUTH (x = left->right).
plane='floor': lying flat, top of the image = north. depth>1 extrudes it. Transparent pixels stay void.

### `relief(path, width=64, height=None, max_height=24, palette='natural', base=1, invert=False, dither=False, name='relief', fill_below='same')`
Brightness -> height, colour -> block. fill_below: 'same' (solid column of the top block) or a block spec.

