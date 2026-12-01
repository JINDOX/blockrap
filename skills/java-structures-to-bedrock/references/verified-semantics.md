# How the Bedrock semantics were verified (reuse the method, not just the table)
Questions about orientation can be answered from the target world's own builds: scan subchunks and compare a block's state with its neighbours.
- **Stairs ascend direction**: for every stair with value d, look for a stair with the same d one block up in +f vs -f. Result over ~2300 stairs:
  100% in +f -> value d names the direction of ascent (east0 west1 south2 north3).
- **Corner chirality**: Java rule - outer_left <=> the stair in FRONT (pos+facing) faces ccw(facing); inner_left <=> the stair behind faces ccw(facing).
  Measured: outer_left 2418/2418, outer_right 1303/1303, inner_left 185/185, inner_right 202/202 -> Bedrock matches Java exactly.
- **Open trapdoors**: count which horizontal neighbour is solid per `direction` value: 0->west, 1->east, 2->north, 3->south is the ATTACHED side,
  so Java facing f maps to the direction whose attached side is opposite(f): east0 west1 south2 north3.
- **Torches**: `torch_facing_direction` north/east/west/south -> the solid neighbour is on that same side (7/7, 7/7, 3/4, 12/15 samples).
- **Levers**: `lever_direction` east/west/north/south = side the lever faces (away from the wall); `up_*`/`down_*` = floor/ceiling with an axis.
- **Heightmap axis**: compare Data3D heights against heights computed from subchunks on columns where x-major and z-major differ -> z-major.
Write the same kind of probe for any family you are unsure about before translating thousands of blocks.

# Family schemas seen in 1.26-era palettes (keys only)
stairs {minecraft:corner:str, upside_down_bit:byte, weirdo_direction:int} | slab {minecraft:vertical_half:str} |
wall {wall_post_bit:byte, wall_connection_type_{north,east,south,west}:str none/short/tall} | fence/pane/bars {minecraft:connection_{n,e,s,w}:byte} |
fence_gate {minecraft:cardinal_direction:str, open_bit, in_wall_bit} | trapdoor {direction:int, open_bit, upside_down_bit} |
button {facing_direction:int, button_pressed_bit} | lantern {hanging} | candle {candles:int 0-3, lit} | leaves {persistent_bit, update_bit} |
log/pillar {pillar_axis:str} | iron_chain {pillar_axis} | end_rod {facing_direction} | lightning_rod {facing_direction, powered_bit}.
