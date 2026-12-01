# Step patterns

Each snippet below is a list of blockrap steps. Paste it into the `steps` list of a blueprint, then change the numbers. They assume these palette roles (any block ids will do):

`wall`, `trim`, `roof`, `floor`, `glass`, `light`.

Coordinates: x east, y up, z south. The repository tests check that every snippet here is valid.

## 1. Room with a door and two windows

A 9 x 5 x 7 shell, cleared inside, a door in the north face (z = 0), and windows on the north wall.

```json blockrap-steps
[
  { "op": "box", "from": [0, 0, 0], "to": [8, 4, 6], "block": "wall", "mode": "hollow", "inside": "air" },
  { "op": "fill", "from": [0, 0, 0], "to": [8, 0, 6], "block": "floor" },
  { "op": "clear", "from": [4, 1, 0], "to": [4, 2, 0] },
  { "op": "repeat", "count": 2, "offset": [4, 0, 0], "steps": [
    { "op": "fill", "from": [1, 2, 0], "to": [2, 3, 0], "block": "glass" }
  ] }
]
```

## 2. Corner posts and a plinth

Draw the posts after the walls so they sit on top of them.

```json blockrap-steps
[
  { "op": "fill", "from": [0, 0, 0], "to": [0, 4, 0], "block": "trim" },
  { "op": "fill", "from": [8, 0, 0], "to": [8, 4, 0], "block": "trim" },
  { "op": "fill", "from": [0, 0, 6], "to": [0, 4, 6], "block": "trim" },
  { "op": "fill", "from": [8, 0, 6], "to": [8, 4, 6], "block": "trim" },
  { "op": "box", "from": [-1, 0, -1], "to": [9, 0, 7], "block": "trim", "mode": "frame" }
]
```

## 3. Stepped hip roof with overhang

`pyramid` shrinks by one block per side for each layer. Start one block outside the walls for the overhang.

```json blockrap-steps
[
  { "op": "pyramid", "from": [-1, 5, -1], "to": [9, 5, 7], "block": "roof" }
]
```

## 4. Stepped gable roof

Two slopes that meet in a ridge. The ridge runs along x. Each `repeat` moves one block up and one block towards the middle.

```json blockrap-steps
[
  { "op": "repeat", "count": 5, "offset": [0, 1, 1], "steps": [
    { "op": "fill", "from": [-1, 5, -1], "to": [9, 5, -1], "block": "roof" }
  ] },
  { "op": "repeat", "count": 5, "offset": [0, 1, -1], "steps": [
    { "op": "fill", "from": [-1, 5, 7], "to": [9, 5, 7], "block": "roof" }
  ] }
]
```

## 5. Round tower with three floors and a door

Hollow wall, cleared inside, a disc floor every four blocks, a doorway to the south.

```json blockrap-steps
[
  { "op": "cylinder", "base": [0, 0, 0], "radius": 4, "height": 13, "block": "wall", "hollow": true, "inside": "air" },
  { "op": "repeat", "count": 3, "offset": [0, 4, 0], "steps": [
    { "op": "cylinder", "base": [0, 0, 0], "radius": 3, "height": 1, "block": "floor" }
  ] },
  { "op": "clear", "from": [0, 1, 3], "to": [0, 2, 4] }
]
```

## 6. Battlements (a crenellated parapet)

Every second block of the top ring is left open.

```json blockrap-steps
[
  { "op": "box", "from": [0, 6, 0], "to": [10, 6, 10], "block": "wall", "mode": "frame" },
  { "op": "repeat", "count": 5, "offset": [2, 0, 0], "steps": [
    { "op": "set", "at": [0, 7, 0], "block": "wall" },
    { "op": "set", "at": [0, 7, 10], "block": "wall" }
  ] },
  { "op": "repeat", "count": 4, "offset": [0, 0, 2], "steps": [
    { "op": "set", "at": [0, 7, 2], "block": "wall" },
    { "op": "set", "at": [10, 7, 2], "block": "wall" }
  ] }
]
```

## 7. Glass dome with a doorway

The top half of a hollow sphere on a floor disc.

```json blockrap-steps
[
  { "op": "cylinder", "base": [0, -1, 0], "radius": 8, "height": 1, "block": "floor" },
  { "op": "sphere", "center": [0, 0, 0], "radius": 8, "block": "glass", "hollow": true, "half": "top" },
  { "op": "clear", "from": [-1, 0, 6], "to": [1, 2, 9] }
]
```

## 8. Colonnade

Pillars every fourth block with a beam on top.

```json blockrap-steps
[
  { "op": "repeat", "count": 5, "offset": [4, 0, 0], "steps": [
    { "op": "fill", "from": [0, 0, 0], "to": [0, 5, 0], "block": "trim" }
  ] },
  { "op": "fill", "from": [0, 6, 0], "to": [16, 6, 0], "block": "wall" }
]
```

## 9. Light grid in a ceiling

A light every fourth block in both directions. The inner `repeat` runs along x, the outer along z.

```json blockrap-steps
[
  { "op": "repeat", "count": 2, "offset": [0, 0, 4], "steps": [
    { "op": "repeat", "count": 2, "offset": [4, 0, 0], "steps": [
      { "op": "set", "at": [2, 4, 2], "block": "light" }
    ] }
  ] }
]
```

## 10. Bridge with rails

A deck, posts every third block, and a rail line on both sides.

```json blockrap-steps
[
  { "op": "fill", "from": [0, 0, 0], "to": [20, 0, 2], "block": "floor" },
  { "op": "repeat", "count": 7, "offset": [3, 0, 0], "steps": [
    { "op": "set", "at": [0, 1, 0], "block": "trim" },
    { "op": "set", "at": [0, 1, 2], "block": "trim" }
  ] },
  { "op": "fill", "from": [0, 2, 0], "to": [20, 2, 0], "block": "trim" },
  { "op": "fill", "from": [0, 2, 2], "to": [20, 2, 2], "block": "trim" }
]
```

## Common mistakes

- Placing details before the big volumes: later steps overwrite earlier ones, so a wall drawn after the windows removes them.
- Forgetting `inside: "air"`, which leaves stone or dirt inside the room.
- A roof that starts exactly at the wall line: start one block outside for the overhang.
- A tower with radius 1 or 2: the circle is not round at that size. Use 3 or more.
- Mixing Java and Bedrock block-state text in one palette entry. Use a per-edition entry.
