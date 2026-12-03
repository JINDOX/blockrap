"""mcb - Minecraft Bedrock build toolkit (blockrap-bedrock-architect skill).

    import sys; sys.path.insert(0, "<skill>/scripts")
    from mcb import *

    b = Build((40, 30, 40), "tower", seed=7)                      # x east, y up, z south
    b.fill(0,0,0, 39,0,39, Mix(("grass_block",8),("dirt",1)))     # textured ground
    b.fill(10,1,10, 29,12,29, Mix(("stone_bricks",6),("mossy_stone_bricks",2),("cracked_stone_bricks",2)), mode="hollow", inside="air")
    b.arch(18, 1, 10, 5, 7, 1)                                    # carve a 5x7 round-topped doorway in the north wall
    gable_roof(b, 10,10, 29,29, 13, "stone_brick", ridge="x", gable="stone_bricks")
    b.save("out/tower.mcstructure")                               # Build.save -> .mcstructure
    make_pack({"tower": b}, "out/tower.mcaddon", "Tower", namespace="mybuilds")
    render_sheet(b, "out/tower_preview.png"); print(materials_text(b)); print(b.report())

Build methods : set get fill(mode=solid|hollow|walls|frame) clear erase replace ellipsoid sphere dome cylinder cone line
                bezier arch layer(ascii) door paste(rot,mirror) rotated mirrored cropped materials report finalize save
Block helpers : stairs slab double_slab wall planks log wood leaves fence fence_gate door trapdoor glass pane bars
                concrete wool carpet terracotta glazed lantern torch candle chest furnace ladder water lava  (module B)
Recipes       : house tower wall_segment minaret dome_hall pagoda bridge village (mcb.recipes, tested)
Generators    : gable_roof hip_roof cone_roof battlements round_battlements spiral_stairs tree fbm mountain_heightmap apply_heightmap
Export        : write_mcstructure make_pack to_mcfunction make_function_pack
Preview / QA  : render_iso render_top render_elev render_sheet render_compare materials_text qa
Images        : analyze_image pixel_art relief
"""
from .build import Build, Mix
from . import blocks as B
from .blocks import block, Block, AIR, DYES, WOODS
from .blocks import (stairs, slab, double_slab, wall, planks, log, wood, leaves, fence, fence_gate, door, trapdoor,
                     glass, pane, bars, concrete, wool, carpet, terracotta, glazed, lantern, torch, candle, chest,
                     furnace, ladder, water, lava)
from .shapes import (gable_roof, hip_roof, cone_roof, battlements, round_battlements, spiral_stairs, tree, fbm,
                     mountain_heightmap, apply_heightmap)
from .export import write_mcstructure, make_pack, to_mcfunction, make_function_pack, BLOCK_VERSION
from .preview import render_iso, render_top, render_elev, render_sheet, render_compare, materials_text
from .qa import qa
from .imgtools import analyze_image, pixel_art, relief
from .recipes import house, tower, wall_segment, minaret, dome_hall, pagoda, bridge, village, STYLES
