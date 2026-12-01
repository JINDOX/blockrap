# Blueprint format (schema `blockrap/1`)

A blueprint is one JSON file. Duplicate keys, unknown keys and wrong types are errors, and the tool lists every problem at once (up to 50) with a path such as `$.steps[3].to`.

## Top level

| Key | Required | Rule |
|---|---|---|
| `schema` | yes | exactly `"blockrap/1"` |
| `name` | no (default `blueprint`) | 1 to 64 characters: letters, digits, space, `_` `.` `-`. Used for file names. |
| `description` | no | one line, up to 300 characters, plain text (no control or invisible characters) |
| `palette` | no | role name to block id (see below) |
| `steps` | yes | non-empty list, at most 5,000 steps |

Any key that starts with an underscore (`_note`, `_comment`) is ignored, so you can leave notes in the file.

## Coordinates

`[x, y, z]` with whole numbers. **x grows east, y grows up, z grows south.** The origin `[0, 0, 0]` is where the player stands (relative mode) or the corner you give with `--origin` (absolute mode).

Numbers written in the file must be between -4096 and 4096. After `repeat` offsets are added, every coordinate must still be within +/- 20,000.

## Palette

```json blockrap-palette
"palette": {
  "floor": "minecraft:oak_planks",
  "wall":  { "java": "minecraft:bricks", "bedrock": "minecraft:brick_block" }
}
```

- A role name starts with a letter, uses only letters, digits, `_` or `-`, and is at most 40 characters long.
- A value is a block id, or an object with a `java` and/or `bedrock` id. If you compile for an edition that has no entry, the tool stops with an error.
- A step may use a role name or write a block id directly. Ids without a namespace give a warning because they are easy to mistype. The word `air` is accepted as `minecraft:air`.

## Block ids

Lower-case letters, digits, `_ . -`, an optional `namespace:` and optional `/` separators, then an optional state list in brackets. Java writes `minecraft:oak_stairs[facing=east,half=bottom]`. Bedrock writes `minecraft:oak_stairs ["weirdo_direction"=1]`. Anything else (spaces outside brackets, semicolons, braces, line breaks, `..`) is rejected. That is what stops a hostile blueprint from adding extra commands.

## Steps

Every step has an `op`.

| op | Required | Optional | What it does |
|---|---|---|---|
| `fill` | `from`, `to`, `block` | `replace`, `keep` | Fills the box between two corners (both included). `replace` changes only that block id. `keep: true` fills only empty (air) cells. Use one of them, not both. |
| `box` | `from`, `to`, `block` | `mode`, `inside` | A box with a style. `mode` is `solid` (default), `hollow` (closed shell), `walls` (four walls, open top and bottom) or `frame` (edges only). `inside` fills the inner space (hollow and walls only), usually `air`, so a room is clear in one step. |
| `set` | `at`, `block` | | One block. |
| `clear` | `from`, `to` | | Fills the box with air. |
| `cylinder` | `base`, `radius`, `height`, `block` | `hollow`, `inside` | Upright cylinder. `base` is the centre of the bottom layer. `radius` 0 to 128, `height` 1 to 512. `hollow` makes a one-block wall. `inside` needs `hollow` and radius 1 or more. |
| `sphere` | `center`, `radius`, `block` | `hollow`, `half`, `inside` | Sphere. `half` is `full` (default), `top` or `bottom`. A `top` half is a dome. |
| `pyramid` | `from`, `to`, `block` | | Stepped pyramid. The footprint is the box from `from` to `to`; it starts at the lower y of the two corners and each layer up is one block smaller on every side until nothing is left. |
| `repeat` | `count`, `offset`, `steps` | | Runs the inner steps `count` times (1 to 4,096), moving by `offset` each time. Up to 4 levels of nesting. Good for pillars, windows, floors, fences. |

Round shapes use an integer rule (a cell is inside when `4 * distance^2 <= (2r + 1)^2`), so they come out the same on every machine and are symmetric left to right.

Steps run in order. Later steps overwrite earlier ones, so place big volumes first and details last.

## Limits and errors

- File size 2 MB. A blueprint may expand to at most 200,000 placements.
- A fill larger than 32,768 blocks is split into several commands automatically.
- `repeat` stops at the first mistake inside its steps and reports it once, not once per turn.
- Error text names the path and the fix: `$.steps[2].mode: must be one of: solid, hollow, walls, frame`.

## Minimal example

```json
{
  "schema": "blockrap/1",
  "name": "Hut",
  "description": "A tiny hut. Stand at its south-west corner.",
  "palette": { "wall": "minecraft:oak_planks", "roof": "minecraft:spruce_planks" },
  "steps": [
    { "op": "box", "from": [0, 0, 0], "to": [4, 3, 4], "block": "wall", "mode": "hollow", "inside": "air" },
    { "op": "clear", "from": [2, 1, 0], "to": [2, 2, 0] },
    { "op": "pyramid", "from": [-1, 4, -1], "to": [5, 4, 5], "block": "roof" }
  ]
}
```
