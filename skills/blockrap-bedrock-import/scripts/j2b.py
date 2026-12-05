"""Java block-state string -> Bedrock (name, states) translator + 90-degree rotation of Java states."""
import re
KNOWN = set()          # fill with set_known(names_from_the_target_world) - the world's own palettes are the safest source of valid Bedrock ids
# names I am confident exist in current Bedrock but never occur in this particular world
KNOWN |= set('''tuff tuff_bricks polished_tuff chiseled_tuff chiseled_tuff_bricks cut_copper exposed_cut_copper weathered_cut_copper oxidized_cut_copper
waxed_cut_copper waxed_exposed_cut_copper waxed_weathered_cut_copper waxed_oxidized_cut_copper exposed_copper weathered_copper waxed_exposed_copper
waxed_weathered_copper waxed_oxidized_copper copper_grate exposed_copper_grate weathered_copper_grate oxidized_copper_grate waxed_copper_grate
chiseled_copper exposed_chiseled_copper weathered_chiseled_copper oxidized_chiseled_copper waxed_chiseled_copper waxed_exposed_chiseled_copper waxed_weathered_chiseled_copper
cut_sandstone cut_red_sandstone smooth_red_sandstone red_sandstone sandstone smooth_sandstone stripped_birch_wood stripped_acacia_wood stripped_jungle_wood
stripped_dark_oak_wood stripped_spruce_wood stripped_oak_wood stripped_mangrove_wood stripped_warped_hyphae stripped_crimson_hyphae snow prismarine
prismarine_bricks dark_prismarine packed_ice blue_ice brown_carpet end_bricks nether_brick red_nether_brick brick_block'''.split())

DIR4 = {'east': 0, 'west': 1, 'south': 2, 'north': 3}
FACE6 = {'down': 0, 'up': 1, 'north': 2, 'south': 3, 'west': 4, 'east': 5}
WOODS = ['oak', 'spruce', 'birch', 'jungle', 'acacia', 'dark_oak', 'mangrove', 'cherry', 'pale_oak', 'bamboo', 'crimson', 'warped']
ROT = {'north': 'east', 'east': 'south', 'south': 'west', 'west': 'north', 'up': 'up', 'down': 'down'}

AIR = ('air', 'cave_air', 'void_air', 'structure_void')
VANILLA_NAME = re.compile(r'[a-z0-9_]+')    # a vanilla block name once "minecraft:" is cut off; modded (other namespace) and damaged names fail it

def parse(s):
    """'minecraft:oak_stairs[facing=east]' -> ('oak_stairs', {'facing': 'east'}). Raises ValueError for a damaged state string."""
    name, bracket, rest = s.partition('[')
    if name.startswith('minecraft:'): name = name[len('minecraft:'):]
    if not bracket: return name, {}
    if not rest.endswith(']'): raise ValueError('bad block state %r' % s)
    props = {}
    if rest[:-1]:
        for kv in rest[:-1].split(','):
            pair = kv.split('=')
            if len(pair) != 2 or not pair[0]: raise ValueError('bad block state %r' % s)
            props[pair[0]] = pair[1]
    return name, props

def fmt(n, p):
    return (n if ':' in n else 'minecraft:' + n) + ('[' + ','.join('%s=%s' % (k, p[k]) for k in sorted(p)) + ']' if p else '')

def rotate(s, k):
    """rotate a Java state string clockwise (seen from above) by k*90 degrees. A damaged state is returned unchanged (translate() skips it)."""
    k %= 4
    if k == 0: return s
    try:
        n, p = parse(s)
        for _ in range(k):
            q = {}
            for a, b in p.items():
                if a == 'facing' and b in ROT: q[a] = ROT[b]
                elif a == 'axis': q[a] = {'x': 'z', 'z': 'x', 'y': 'y'}[b]
                elif a in ('north', 'east', 'south', 'west'): q[ROT[a]] = b
                elif a == 'rotation': q[a] = str((int(b) + 4) % 16)
                else: q[a] = b
            p = q
    except (KeyError, ValueError):
        return s
    return fmt(n, p)

# ---------------------------------------------------------------- name tables
SKIP = re.compile(r'(_banner$|_wall_banner$|_hanging_sign$|^oak_sign$|^spruce_sign$|^dark_oak_sign$|^birch_sign$|_head$|_skull$|_bed$|^piston_head|^redstone_wire|^repeater|^comparator|_plant$|^big_dripleaf|^small_dripleaf|^pitcher_plant|^sunflower|^lilac|^rose_bush|^tall_grass|^potted_|^glow_lichen|^sweet_berry_bush|^cave_vines|^twisting_vines|^weeping_vines|^note_block|^stonecutter|^sticky_piston|^piston|^tripwire|^decorated_pot|^water|^lava|^bubble_column|_door$|^beehive|^chest|^trapped_chest|^ender_chest|^dispenser|^dropper|^amethyst_cluster|^large_amethyst|^medium_amethyst|^small_amethyst|^brown_mushroom$|^red_mushroom$|^fern|^grass$|^short_grass|^dead_bush|^azalea$|^flowering_azalea$|^spore_blossom|^hanging_roots|^lily_pad|^kelp|^seagrass|^bamboo$|^sugar_cane|^cobweb|^vine$|^ladder$|^redstone_torch|^redstone_wall_torch|^lightning_rod_x)')
RENAME = {
    'waxed_copper_block': 'waxed_copper', 'bricks': 'brick_block', 'rooted_dirt': 'dirt_with_roots', 'dirt_path': 'grass_path', 'end_stone_bricks': 'end_bricks',
    'snow_block': 'snow', 'slime_block': 'slime', 'infested_cracked_stone_bricks': 'cracked_stone_bricks', 'infested_stone_bricks': 'stone_bricks',
    'infested_deepslate': 'deepslate', 'infested_stone': 'stone', 'infested_cobblestone': 'cobblestone', 'cobweb': 'web', 'red_nether_bricks': 'red_nether_brick', 'nether_bricks': 'nether_brick',
    'oak_trapdoor': 'trapdoor', 'oak_fence_gate': 'fence_gate', 'oak_button': 'wooden_button', 'oak_pressure_plate': 'wooden_pressure_plate', 'flowering_azalea_leaves': 'azalea_leaves_flowered',
    'chain': 'iron_chain', 'mud_bricks': 'mud_bricks', 'smooth_stone_slab': 'smooth_stone_slab', 'stone_slab': 'normal_stone_slab', 'stone_stairs': 'normal_stone_stairs',
    'cobblestone_stairs': 'stone_stairs', 'end_stone_brick_stairs': 'end_brick_stairs', 'prismarine_brick_stairs': 'prismarine_bricks_stairs',
    'granite_slab': 'granite_slab', 'stone_brick_wall': 'stone_brick_wall', 'melon': 'melon_block', 'jack_o_lantern': 'lit_pumpkin',
}
COLORS = ['white', 'orange', 'magenta', 'light_blue', 'yellow', 'lime', 'pink', 'gray', 'light_gray', 'cyan', 'purple', 'blue', 'brown', 'green', 'red', 'black']
FULL_OF_SLAB = {
    'stone': 'stone', 'smooth_stone': 'smooth_stone', 'stone_brick': 'stone_bricks', 'mud_brick': 'mud_bricks', 'tuff_brick': 'tuff_bricks', 'polished_tuff': 'polished_tuff',
    'deepslate_tile': 'deepslate_tiles', 'deepslate_brick': 'deepslate_bricks', 'cobbled_deepslate': 'cobbled_deepslate', 'polished_deepslate': 'polished_deepslate',
    'quartz': 'quartz_block', 'smooth_quartz': 'smooth_quartz', 'end_stone_brick': 'end_bricks', 'prismarine': 'prismarine', 'prismarine_brick': 'prismarine_bricks',
    'dark_prismarine': 'dark_prismarine', 'blackstone': 'blackstone', 'polished_blackstone': 'polished_blackstone', 'polished_blackstone_brick': 'polished_blackstone_bricks',
    'purpur': 'purpur_block', 'nether_brick': 'nether_brick', 'red_nether_brick': 'red_nether_brick', 'sandstone': 'sandstone', 'smooth_sandstone': 'smooth_sandstone',
    'cut_sandstone': 'cut_sandstone', 'red_sandstone': 'red_sandstone', 'smooth_red_sandstone': 'smooth_red_sandstone', 'cut_red_sandstone': 'cut_red_sandstone', 'brick': 'brick_block',
    'cobblestone': 'cobblestone', 'mossy_cobblestone': 'mossy_cobblestone', 'mossy_stone_brick': 'mossy_stone_bricks', 'andesite': 'andesite', 'polished_andesite': 'polished_andesite',
    'diorite': 'diorite', 'polished_diorite': 'polished_diorite', 'granite': 'granite', 'polished_granite': 'polished_granite', 'cut_copper': 'cut_copper', 'exposed_cut_copper': 'exposed_cut_copper',
    'weathered_cut_copper': 'weathered_cut_copper', 'oxidized_cut_copper': 'oxidized_cut_copper', 'waxed_cut_copper': 'waxed_cut_copper', 'waxed_exposed_cut_copper': 'waxed_exposed_cut_copper',
    'waxed_weathered_cut_copper': 'waxed_weathered_cut_copper', 'waxed_oxidized_cut_copper': 'waxed_oxidized_cut_copper', 'bamboo': 'bamboo_planks', 'bamboo_mosaic': 'bamboo_mosaic',
}
for w in WOODS: FULL_OF_SLAB[w] = w + '_planks' if w not in ('crimson', 'warped') else w + '_planks'
for c in COLORS: FULL_OF_SLAB[c + '_concrete'] = c + '_concrete'

def b(v):
    """Java writes 'true' or 'false'; callers also pass the result of a comparison (a real bool)."""
    return 1 if v is True or str(v) == 'true' else 0
LIGHT_LEVELS = {str(i) for i in range(16)}

def translate(js):
    """Return (bedrock_name, states), or None when the block is not copied: air, a block that has no safe Bedrock twin,
    a modded block, or a damaged state string."""
    try:
        return _translate(js)
    except (KeyError, ValueError):
        return None

def _translate(js):
    n, p = parse(js)
    if n in AIR: return None
    if not VANILLA_NAME.fullmatch(n): return None
    if n == 'light':
        level = p.get('level', '15')
        if level not in LIGHT_LEVELS: return None
        return ('light_block_%s' % level, {})
    if n.endswith('_wall_sign'):
        wood = n[:-10]
        return ('wall_sign' if wood == 'oak' else n, {'facing_direction': FACE6.get(p.get('facing', 'north'), 2)})
    if n == 'moss_carpet': return ('moss_carpet', {})
    if n == 'pointed_dripstone':
        th = p.get('thickness', 'tip'); th = 'merge' if th == 'tip_merge' else th
        return ('pointed_dripstone', {'dripstone_thickness': th, 'hanging': b(p.get('vertical_direction') == 'down')})
    if n == 'beehive' or n == 'bee_nest': return ('spruce_planks', {})
    if n == 'chiseled_bookshelf': return ('bookshelf', {})
    if n == 'hopper': return ('iron_trapdoor', {'direction': 0, 'open_bit': 0, 'upside_down_bit': 1})
    if n == 'lectern': return ('spruce_slab', {'minecraft:vertical_half': 'bottom'})
    if n == 'barrel': return ('barrel', {'facing_direction': FACE6.get(p.get('facing', 'up'), 1), 'open_bit': 0})
    if n in ('smoker', 'blast_furnace', 'furnace'): return ('polished_blackstone_bricks', {})
    if n in ('cauldron', 'water_cauldron', 'lava_cauldron'): return ('cauldron', {'cauldron_liquid': 'water', 'fill_level': 0})
    if n == 'campfire': return ('spruce_slab', {'minecraft:vertical_half': 'bottom'})
    if n == 'bell': return ('gold_block', {})
    if n in ('torch', 'wall_torch', 'soul_torch', 'soul_wall_torch'):
        return ('sea_lantern' if 'soul' not in n else 'verdant_froglight', {})
    if n == 'scaffolding': return ('spruce_trapdoor', {'direction': 3, 'open_bit': 1, 'upside_down_bit': 0})
    if n.endswith('_door') and not n.startswith('iron'): return None
    if SKIP.search(n): return None
    # --- concrete powder -> concrete, gravity blocks -> solid
    m = re.fullmatch(r'(\w+)_concrete_powder', n)
    if m: return (m.group(1) + '_concrete', {})
    if n == 'sand': return ('sandstone', {})
    if n == 'gravel': return ('cobblestone', {})
    # --- stairs
    if n.endswith('_stairs'):
        base = RENAME.get(n, n)
        corner = {'straight': 'none'}.get(p.get('shape', 'straight'), p.get('shape', 'straight'))
        return (base, {'minecraft:corner': corner, 'upside_down_bit': b(p.get('half') == 'top'), 'weirdo_direction': DIR4[p.get('facing', 'east')]})
    # --- slabs
    if n.endswith('_slab'):
        t = p.get('type', 'bottom'); base = n[:-5]
        if t == 'double':
            full = FULL_OF_SLAB.get(base)
            return (full, {}) if full else None
        nm = RENAME.get(n, n)
        return (nm, {'minecraft:vertical_half': 'top' if t == 'top' else 'bottom'})
    # --- walls
    if n.endswith('_wall') and not n.endswith('_wall_banner'):
        st = {'wall_post_bit': b(p.get('up', 'true'))}
        for d in ('north', 'east', 'south', 'west'):
            v = p.get(d, 'none'); st['wall_connection_type_' + d] = {'none': 'none', 'low': 'short', 'tall': 'tall', 'false': 'none', 'true': 'short'}.get(v, 'none')
        return (n, st)
    # --- fences / gates
    if n.endswith('_fence_gate'):
        facing = p.get('facing', 'north')
        if facing not in DIR4: return None
        return (RENAME.get(n, n), {'minecraft:cardinal_direction': facing, 'open_bit': b(p.get('open')), 'in_wall_bit': b(p.get('in_wall'))})
    if n.endswith('_fence') and n != 'nether_brick_fence':
        return (n, {'minecraft:connection_' + d: b(p.get(d)) for d in ('north', 'east', 'south', 'west')})
    if n == 'nether_brick_fence':
        return ('nether_brick_fence', {})
    # --- panes / bars
    if n.endswith('_pane') or n == 'iron_bars':
        return (n, {'minecraft:connection_' + d: b(p.get(d)) for d in ('north', 'east', 'south', 'west')})
    # --- trapdoors
    if n.endswith('_trapdoor'):
        return (RENAME.get(n, n), {'direction': DIR4[p.get('facing', 'north')], 'open_bit': b(p.get('open')), 'upside_down_bit': b(p.get('half') == 'top')})
    # --- buttons / plates
    if n.endswith('_button'):
        face = p.get('face', 'wall')
        if face not in ('floor', 'ceiling', 'wall'): return None
        fd = 1 if face == 'floor' else 0 if face == 'ceiling' else FACE6[p.get('facing', 'north')]
        return (RENAME.get(n, n), {'facing_direction': fd, 'button_pressed_bit': b(p.get('powered'))})
    if n.endswith('_pressure_plate'):
        return (RENAME.get(n, n), {'redstone_signal': 0})
    # --- lever
    if n == 'lever':
        face = p.get('face', 'wall'); f = p.get('facing', 'north')
        if face not in ('floor', 'ceiling', 'wall') or f not in DIR4: return None
        if face == 'wall': d = f
        elif face == 'floor': d = 'up_north_south' if f in ('north', 'south') else 'up_east_west'
        else: d = 'down_north_south' if f in ('north', 'south') else 'down_east_west'
        return ('lever', {'lever_direction': d, 'open_bit': b(p.get('powered'))})
    # --- lighting / small decor
    if n in ('lantern', 'soul_lantern'): return (n, {'hanging': b(p.get('hanging'))})
    if n == 'end_rod': return ('end_rod', {'facing_direction': FACE6[p.get('facing', 'up')]})
    if n.endswith('lightning_rod'): return (n, {'facing_direction': FACE6[p.get('facing', 'up')], 'powered_bit': 0})
    if n == 'chain': return ('iron_chain', {'pillar_axis': p.get('axis', 'y')})
    if n.endswith('_candle') or n == 'candle':
        count = p.get('candles', '1')
        if count not in ('1', '2', '3', '4'): return None
        return (n, {'candles': int(count) - 1, 'lit': b(p.get('lit'))})
    if n.endswith('_leaves'):
        return (RENAME.get(n, n), {'persistent_bit': 1, 'update_bit': 0})
    if n == 'observer': return ('observer', {'facing_direction': FACE6[p.get('facing', 'north')], 'powered_bit': 0})
    if n.endswith('_glazed_terracotta'): return (n, {'facing_direction': FACE6.get(p.get('facing', 'north'), 2)})
    if n == 'anvil': return ('stone', {})
    if n == 'grindstone': return ('stone', {})
    if n in ('mushroom_stem', 'brown_mushroom_block', 'red_mushroom_block'):
        return ({'mushroom_stem': 'brown_mushroom_block', 'brown_mushroom_block': 'brown_mushroom_block', 'red_mushroom_block': 'red_mushroom_block'}[n], {'huge_mushroom_bits': 15 if n != 'mushroom_stem' else 10})
    # --- axis blocks (logs, wood, pillars...)
    if 'axis' in p:
        return (RENAME.get(n, n), {'pillar_axis': p['axis']})
    # --- full blocks
    nm = RENAME.get(n, n)
    return (nm, {})

# Java blocks that translate() answers with a look-alike, not with the same block (see references/translator-table.md).
# A double slab becomes the full block, which looks the same, so it is not in this list.
REPLACED = re.compile(r'^(torch|wall_torch|soul_torch|soul_wall_torch|hopper|lectern|campfire|bell|furnace|smoker|blast_furnace|anvil|grindstone|beehive|bee_nest|chiseled_bookshelf|scaffolding|cauldron|water_cauldron|lava_cauldron|sand|gravel|\w+_concrete_powder|mushroom_stem)$')

def replaced(js):
    """True when translate(js) gives a look-alike instead of the same block (torches, hoppers, gravity blocks, ...)."""
    name = js.split('[', 1)[0]
    if name.startswith('minecraft:'): name = name[len('minecraft:'):]
    return bool(REPLACED.match(name)) and translate(js) is not None

def set_known(names):
    KNOWN.update(n.replace('minecraft:', '') for n in names)

def name_ok(nm):
    return nm in KNOWN or nm.startswith('light_block_')
