"""Approximate average colours of common blocks (for previews and image->block matching).

Values are rough texture averages, good enough for matching and previews, not for pixel-perfect art.
"""
import colorsys
import hashlib
import numpy as np

# dye: (concrete, wool, terracotta)
DYE_RGB = {
    "white": ((207, 213, 214), (233, 236, 236), (209, 178, 161)),
    "orange": ((224, 97, 1), (240, 118, 19), (161, 83, 37)),
    "magenta": ((169, 48, 159), (189, 68, 179), (149, 88, 108)),
    "light_blue": ((36, 137, 199), (58, 175, 217), (113, 108, 137)),
    "yellow": ((240, 175, 21), (248, 197, 39), (186, 133, 35)),
    "lime": ((94, 168, 24), (112, 185, 25), (103, 117, 52)),
    "pink": ((213, 101, 142), (237, 141, 172), (161, 78, 78)),
    "gray": ((55, 58, 62), (62, 68, 71), (57, 42, 35)),
    "light_gray": ((125, 125, 115), (142, 142, 134), (135, 106, 97)),
    "cyan": ((21, 119, 136), (21, 137, 145), (86, 91, 91)),
    "purple": ((100, 32, 156), (121, 42, 172), (118, 70, 86)),
    "blue": ((45, 47, 143), (53, 57, 157), (74, 59, 91)),
    "brown": ((96, 60, 32), (114, 71, 40), (77, 51, 35)),
    "green": ((73, 91, 36), (84, 109, 27), (76, 83, 42)),
    "red": ((142, 33, 33), (160, 39, 34), (143, 61, 46)),
    "black": ((8, 10, 15), (20, 21, 25), (37, 22, 16)),
}

WOOD_PLANKS = {
    "oak": (162, 130, 78), "spruce": (114, 84, 48), "birch": (192, 175, 121), "jungle": (160, 115, 81),
    "acacia": (168, 90, 50), "dark_oak": (66, 43, 20), "mangrove": (117, 54, 48), "cherry": (226, 178, 172),
    "bamboo": (193, 173, 80), "crimson": (101, 48, 70), "warped": (43, 104, 99), "pale_oak": (227, 212, 208),
}
WOOD_LOG = {
    "oak": (109, 85, 50), "spruce": (58, 37, 16), "birch": (216, 215, 210), "jungle": (85, 67, 25),
    "acacia": (103, 96, 86), "dark_oak": (60, 46, 26), "mangrove": (84, 66, 36), "cherry": (54, 33, 44),
    "bamboo": (193, 173, 80), "crimson": (92, 25, 29), "warped": (58, 142, 140), "pale_oak": (210, 200, 196),
}
LEAVES = {
    "oak": (60, 120, 40), "spruce": (45, 80, 45), "birch": (100, 130, 60), "jungle": (50, 130, 30),
    "acacia": (90, 120, 40), "dark_oak": (45, 90, 30), "mangrove": (90, 120, 50), "cherry": (232, 160, 190),
    "azalea": (95, 130, 60), "pale_oak": (170, 180, 160),
}

BASE_RGB = {
    "stone": (125, 125, 125), "cobblestone": (127, 127, 127), "mossy_cobblestone": (110, 127, 100),
    "stone_bricks": (122, 121, 122), "mossy_stone_bricks": (115, 121, 105), "cracked_stone_bricks": (118, 117, 118),
    "chiseled_stone_bricks": (119, 118, 119), "smooth_stone": (158, 158, 158),
    "andesite": (136, 136, 137), "polished_andesite": (132, 135, 134), "diorite": (188, 188, 188),
    "polished_diorite": (193, 193, 195), "granite": (149, 103, 86), "polished_granite": (154, 107, 89),
    "deepslate": (80, 80, 83), "cobbled_deepslate": (77, 77, 80), "polished_deepslate": (72, 72, 73),
    "deepslate_bricks": (70, 70, 71), "deepslate_tiles": (54, 54, 55), "chiseled_deepslate": (54, 54, 56),
    "blackstone": (42, 36, 41), "polished_blackstone": (53, 48, 56), "polished_blackstone_bricks": (48, 43, 50),
    "gilded_blackstone": (55, 42, 38), "chiseled_polished_blackstone": (54, 49, 57),
    "sandstone": (216, 203, 155), "smooth_sandstone": (223, 214, 170), "cut_sandstone": (218, 206, 160),
    "chiseled_sandstone": (216, 202, 157), "red_sandstone": (186, 99, 29), "smooth_red_sandstone": (181, 97, 31),
    "cut_red_sandstone": (189, 101, 31), "sand": (219, 207, 163), "red_sand": (190, 102, 33),
    "gravel": (131, 127, 126), "dirt": (134, 96, 67), "coarse_dirt": (119, 85, 59), "grass_block": (95, 159, 53),
    "grass_path": (148, 122, 65), "podzol": (91, 63, 24), "mycelium": (111, 99, 105), "clay": (160, 166, 179),
    "snow": (249, 254, 254), "ice": (145, 183, 253), "packed_ice": (141, 180, 250), "blue_ice": (116, 167, 253),
    "water": (50, 90, 220), "lava": (230, 100, 20), "obsidian": (15, 11, 25), "crying_obsidian": (32, 10, 60),
    "netherrack": (97, 38, 38), "nether_brick": (44, 21, 26), "red_nether_brick": (69, 7, 9),
    "quartz_block": (236, 230, 223), "smooth_quartz": (236, 230, 223), "quartz_bricks": (234, 229, 222),
    "quartz_pillar": (235, 229, 222), "chiseled_quartz_block": (231, 226, 218), "brick_block": (150, 97, 83),
    "end_bricks": (218, 224, 162), "end_stone": (219, 222, 158), "purpur_block": (169, 125, 169),
    "purpur_pillar": (171, 129, 171), "prismarine": (99, 171, 158), "prismarine_bricks": (99, 171, 158),
    "dark_prismarine": (51, 91, 75), "sea_lantern": (172, 199, 190), "glowstone": (171, 131, 84),
    "shroomlight": (240, 146, 70), "redstone_lamp": (95, 54, 30), "magma": (142, 63, 31),
    "bone_block": (229, 225, 207), "hay_block": (166, 139, 12), "melon_block": (111, 145, 30),
    "pumpkin": (198, 118, 24), "moss_block": (89, 109, 45), "mud": (60, 57, 60), "mud_bricks": (137, 104, 79),
    "packed_mud": (142, 106, 79), "terracotta": (152, 94, 67), "glass": (200, 225, 230),
    "tinted_glass": (45, 40, 45), "glass_pane": (200, 225, 230), "iron_bars": (110, 110, 110),
    "iron_block": (220, 220, 220), "gold_block": (249, 236, 79), "diamond_block": (98, 237, 228),
    "emerald_block": (42, 203, 87), "lapis_block": (31, 67, 140), "redstone_block": (171, 27, 9),
    "coal_block": (16, 16, 16), "copper_block": (192, 107, 79), "exposed_copper": (161, 125, 103),
    "weathered_copper": (108, 153, 110), "oxidized_copper": (82, 162, 132), "cut_copper": (191, 106, 80),
    "amethyst_block": (133, 97, 191), "calcite": (223, 224, 220), "tuff": (108, 109, 102),
    "dripstone_block": (134, 107, 92), "basalt": (73, 72, 77), "smooth_basalt": (72, 72, 78),
    "bookshelf": (116, 93, 60), "crafting_table": (119, 73, 42), "barrel": (110, 80, 45), "chest": (150, 105, 40),
    "furnace": (110, 110, 110), "lantern": (225, 170, 70), "soul_lantern": (90, 190, 200), "torch": (255, 200, 80),
    "soul_torch": (90, 200, 220), "ladder": (150, 110, 60), "web": (230, 230, 230), "vine": (50, 110, 30),
    "waterlily": (40, 120, 40), "snow_layer": (249, 254, 254), "short_grass": (90, 150, 50), "fern": (80, 140, 50),
    "flower_pot": (120, 70, 55), "candle": (225, 205, 170), "campfire": (230, 120, 40), "air": (0, 0, 0),
    "bedrock": (80, 80, 80), "iron_ore": (136, 129, 122), "gold_ore": (143, 140, 125), "diamond_ore": (121, 141, 140),
    "coal_ore": (115, 115, 115), "end_rod": (240, 235, 240), "chain": (70, 80, 100), "pointed_dripstone": (130, 105, 90),
}

_STRIP = ("_double_slab", "_slab", "_stairs", "_wall", "_fence_gate", "_fence", "_pressure_plate", "_button",
          "_trapdoor", "_door", "_sign", "_hanging_sign", "_shelf")
_ALIAS = {  # Bedrock ids whose name does not match their colour source
    "normal_stone": "stone", "stone": "cobblestone", "brick": "brick_block", "end_brick": "end_bricks",
    "end_stone_brick": "end_bricks", "stone_brick": "stone_bricks", "mossy_stone_brick": "mossy_stone_bricks",
    "nether_brick": "nether_brick", "fence": "oak", "wooden": "oak", "trapdoor": "oak", "deepslate_brick": "deepslate_bricks",
    "deepslate_tile": "deepslate_tiles", "polished_blackstone_brick": "polished_blackstone_bricks",
    "prismarine_brick": "prismarine_bricks", "mud_brick": "mud_bricks", "cut_sandstone": "cut_sandstone",
    "quartz": "quartz_block", "purpur": "purpur_block", "smooth_stone": "smooth_stone", "petrified_oak": "oak",
    "snow": "snow", "standing": "oak", "wall": "oak", "cobbled_deepslate": "cobbled_deepslate",
}


def _hash_rgb(name):
    h = int(hashlib.md5(name.encode()).hexdigest()[:8], 16)
    r, g, b = colorsys.hsv_to_rgb((h % 360) / 360.0, 0.35 + (h >> 9) % 40 / 100.0, 0.55 + (h >> 17) % 35 / 100.0)
    return (int(r * 255), int(g * 255), int(b * 255))


def rgb_for(name):
    """Best-effort RGB for a Bedrock block id (with or without 'minecraft:')."""
    n = name.split(":", 1)[-1]
    if n in BASE_RGB:
        return BASE_RGB[n]
    for suf in ("_concrete_powder", "_concrete", "_wool", "_terracotta", "_stained_glass_pane", "_stained_glass",
                "_carpet", "_glazed_terracotta", "_candle", "_shulker_box"):
        if n.endswith(suf):
            dye = n[: -len(suf)]
            if dye in DYE_RGB:
                c, w, t = DYE_RGB[dye]
                if suf.startswith("_wool") or suf == "_carpet":
                    return w
                if "terracotta" in suf:
                    return t
                if "glass" in suf:
                    return tuple(int(v * 0.6 + 90) for v in c)
                return c
    base = n
    for suf in _STRIP:
        if base.endswith(suf):
            base = base[: -len(suf)]
            break
    base = _ALIAS.get(base, base)
    if base in BASE_RGB:
        return BASE_RGB[base]
    for kind, table in (("_planks", WOOD_PLANKS), ("_log", WOOD_LOG), ("_wood", WOOD_LOG), ("_stem", WOOD_LOG),
                        ("_leaves", LEAVES)):
        if base.endswith(kind) and base[: -len(kind)] in table:
            return table[base[: -len(kind)]]
    if base in WOOD_PLANKS:
        return WOOD_PLANKS[base]
    if base.startswith("stripped_") and base[9:].rsplit("_", 1)[0] in WOOD_PLANKS:
        return WOOD_PLANKS[base[9:].rsplit("_", 1)[0]]
    for kind in ("_ore", "_block"):
        if base.endswith(kind) and base[: -len(kind)] + "_block" in BASE_RGB:
            return BASE_RGB[base[: -len(kind)] + "_block"]
    return _hash_rgb(n)


# ---- palettes for image matching -------------------------------------------------------------
def _group(suffix, idx):
    return {f"{d}{suffix}": v[idx] for d, v in DYE_RGB.items()}


PALETTE_GROUPS = {
    "concrete": _group("_concrete", 0),
    "wool": _group("_wool", 1),
    "terracotta": {**_group("_terracotta", 2), "terracotta": BASE_RGB["terracotta"]},
    "planks": {f"{w}_planks": c for w, c in WOOD_PLANKS.items()},
    "natural": {k: BASE_RGB[k] for k in (
        "stone", "cobblestone", "andesite", "diorite", "granite", "deepslate", "blackstone", "sandstone", "red_sandstone",
        "sand", "red_sand", "gravel", "dirt", "coarse_dirt", "podzol", "clay", "snow", "ice", "packed_ice", "obsidian",
        "netherrack", "end_stone", "moss_block", "mud", "bone_block", "basalt", "tuff", "calcite", "dripstone_block")},
    "metals_gems": {k: BASE_RGB[k] for k in (
        "iron_block", "gold_block", "diamond_block", "emerald_block", "lapis_block", "redstone_block", "coal_block",
        "copper_block", "exposed_copper", "weathered_copper", "oxidized_copper", "amethyst_block", "quartz_block")},
}
PALETTE_GROUPS["all"] = {}
for _g in ("concrete", "wool", "terracotta", "planks", "natural", "metals_gems"):
    PALETTE_GROUPS["all"].update(PALETTE_GROUPS[_g])
PALETTE_GROUPS["colorful"] = {**PALETTE_GROUPS["concrete"], **PALETTE_GROUPS["wool"], **PALETTE_GROUPS["terracotta"]}


def rgb_to_lab(rgb):
    """rgb: (...,3) array 0..255 -> CIE Lab (D65)."""
    a = np.asarray(rgb, dtype=np.float64) / 255.0
    a = np.where(a > 0.04045, ((a + 0.055) / 1.055) ** 2.4, a / 12.92)
    m = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
    xyz = a @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


class Matcher:
    """Nearest-block lookup in Lab space for a palette group (or custom {name: rgb} dict)."""

    def __init__(self, group="concrete"):
        table = PALETTE_GROUPS[group] if isinstance(group, str) else dict(group)
        self.names = list(table)
        self.rgb = np.array([table[n] for n in self.names], dtype=np.float64)
        self.lab = rgb_to_lab(self.rgb)

    def nearest(self, rgb_array):
        """rgb_array (...,3) -> indices into self.names."""
        lab = rgb_to_lab(rgb_array)
        d = ((lab[..., None, :] - self.lab) ** 2).sum(-1)
        return d.argmin(-1)
