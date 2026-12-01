"""Built-in example blueprints. `blockrap example NAME` prints them as JSON.

They use only blocks that have the same id and the same default look on Java and Bedrock,
plus one per-edition palette entry (bricks) to show how differing ids are handled.
"""
from __future__ import annotations

import json
import re
from typing import Dict

COTTAGE: dict = {
    "schema": "blockrap/1",
    "name": "Cottage",
    "description": "A small 9 by 7 cottage with a stepped roof. Stand at its south-west corner.",
    "palette": {
        "floor": "minecraft:oak_planks",
        "wall": {"java": "minecraft:bricks", "bedrock": "minecraft:brick_block"},
        "post": "minecraft:oak_log",
        "roof": "minecraft:spruce_planks",
        "glass": "minecraft:glass",
        "light": "minecraft:glowstone",
    },
    "steps": [
        {"op": "box", "from": [0, 0, 0], "to": [8, 0, 6], "block": "floor"},
        {"op": "set", "at": [4, 0, 3], "block": "light"},
        {"op": "box", "from": [0, 1, 0], "to": [8, 4, 6], "block": "wall", "mode": "walls", "inside": "air"},
        {"op": "fill", "from": [0, 1, 0], "to": [0, 4, 0], "block": "post"},
        {"op": "fill", "from": [8, 1, 0], "to": [8, 4, 0], "block": "post"},
        {"op": "fill", "from": [0, 1, 6], "to": [0, 4, 6], "block": "post"},
        {"op": "fill", "from": [8, 1, 6], "to": [8, 4, 6], "block": "post"},
        {"op": "clear", "from": [4, 1, 0], "to": [4, 2, 0]},
        {"op": "set", "at": [2, 2, 0], "block": "glass"},
        {"op": "set", "at": [6, 2, 0], "block": "glass"},
        {"op": "set", "at": [2, 2, 6], "block": "glass"},
        {"op": "set", "at": [6, 2, 6], "block": "glass"},
        {"op": "set", "at": [0, 2, 3], "block": "glass"},
        {"op": "set", "at": [8, 2, 3], "block": "glass"},
        {"op": "pyramid", "from": [-1, 5, -1], "to": [9, 5, 7], "block": "roof"},
    ],
}

WATCHTOWER: dict = {
    "schema": "blockrap/1",
    "name": "Watchtower",
    "description": "A round stone tower with three floors and a parapet. Stand at its centre.",
    "palette": {
        "stone": "minecraft:stone_bricks",
        "base": "minecraft:cobblestone",
        "floor": "minecraft:oak_planks",
        "glass": "minecraft:glass",
    },
    "steps": [
        {"op": "cylinder", "base": [0, 0, 0], "radius": 4, "height": 1, "block": "base"},
        {"op": "cylinder", "base": [0, 1, 0], "radius": 3, "height": 14, "block": "stone",
         "hollow": True, "inside": "air"},
        {"op": "repeat", "count": 3, "offset": [0, 4, 0], "steps": [
            {"op": "cylinder", "base": [0, 4, 0], "radius": 2, "height": 1, "block": "floor"},
            {"op": "set", "at": [3, 6, 0], "block": "glass"},
            {"op": "set", "at": [-3, 6, 0], "block": "glass"},
            {"op": "set", "at": [0, 6, 3], "block": "glass"},
            {"op": "set", "at": [0, 6, -3], "block": "glass"},
        ]},
        {"op": "clear", "from": [0, 1, -3], "to": [0, 2, -3]},
        {"op": "cylinder", "base": [0, 15, 0], "radius": 4, "height": 1, "block": "stone"},
        {"op": "cylinder", "base": [0, 16, 0], "radius": 4, "height": 1, "block": "stone", "hollow": True},
    ],
}

DOME: dict = {
    "schema": "blockrap/1",
    "name": "Glass Dome",
    "description": "A glass dome with a radius of 12 blocks over a stone floor, with a doorway on the south side. Stand at its centre.",
    "palette": {"glass": "minecraft:glass", "floor": "minecraft:smooth_stone"},
    "steps": [
        {"op": "cylinder", "base": [0, -1, 0], "radius": 12, "height": 1, "block": "floor"},
        {"op": "sphere", "center": [0, 0, 0], "radius": 12, "block": "glass", "hollow": True, "half": "top"},
        {"op": "clear", "from": [-1, 0, 10], "to": [1, 2, 13]},
    ],
}

EXAMPLES: Dict[str, dict] = {"cottage": COTTAGE, "watchtower": WATCHTOWER, "dome": DOME}


_INT_TRIPLE = re.compile(r"\[\s+(-?\d+),\s+(-?\d+),\s+(-?\d+)\s+\]")


def example_json(name: str) -> str:
    """The example as readable JSON: one coordinate triple per line, not three."""
    text = json.dumps(EXAMPLES[name], indent=2)
    return _INT_TRIPLE.sub(r"[\1, \2, \3]", text) + "\n"
