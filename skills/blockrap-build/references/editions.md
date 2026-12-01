# Java and Bedrock: what differs and what blockrap does about it

Blockrap is tested by unit tests (geometry, validation, command text, pack files, RCON framing). It has **not** been run inside the game by the author. The facts below come from the game's documentation and from what the tool does. If something here disagrees with your game version, trust the game and tell us.

## The pack that gets written

| | Java datapack | Bedrock behavior pack |
|---|---|---|
| Output | folder, plus `.zip` with `--zip` | folder, plus `.mcpack` with `--zip` |
| Metadata | `pack.mcmeta` | `manifest.json` (format 2, two UUIDs, module type `data`) |
| Function file | `data/<namespace>/function/<name>.mcfunction` | `functions/<namespace>/<name>.mcfunction` |
| Install | put the folder or zip in `<world>/datapacks/`, then `/reload` | double-click the `.mcpack`, or add the folder to the world's behavior packs and turn it on |
| Run | `/function <namespace>:<name>` | `/function <namespace>/<name>` |
| Cheats | required | required |

- Java 1.21 and newer use the folder name `function` (singular). Older versions use `functions`; compile with `--legacy-folder --pack-format 41 --min-format 18 --max-format 47` style options, or set them yourself.
- The Java `pack.mcmeta` carries `pack_format` plus a wide `min_format` / `max_format` range, because the datapack format numbers change with game versions and could not be confirmed for every release. If the game says the pack is incompatible, override `--pack-format`, `--min-format` and `--max-format` with the numbers your version expects.
- Bedrock UUIDs are derived from the namespace and function name, so compiling the same blueprint twice gives the same pack identity (the game then updates the pack instead of adding a duplicate). Use `--uuid-seed` to separate two packs that share a name, or `--random-uuids` if you want a fresh identity every time.

## Command limits the tool respects

| Limit | Value | What the tool does |
|---|---|---|
| Blocks per `fill` | 32,768 | splits bigger regions into several fills (`--max-volume` lowers it) |
| Commands in one function chain | about 65,536 by default (`maxCommandChainLength`) | warns above 64,536 commands (the limit minus 1,000); `--spread N` (Java) runs N commands per tick instead |
| Commands per Bedrock function file | about 10,000 | writes several part files and a main file that calls them (`--part-size`) |

`--spread` uses the `schedule` command, which needs absolute coordinates (`--coords absolute --origin X Y Z`) and exists on Java only.

## Block ids that differ

The tool warns when a bare id looks like it belongs to the other edition. The pairs it knows:

| Java | Bedrock |
|---|---|
| `bricks` | `brick_block` |
| `oak_door` | `wooden_door` |
| `oak_trapdoor` | `trapdoor` |
| `oak_fence` | `fence` |
| `oak_fence_gate` | `fence_gate` |
| `oak_button` | `wooden_button` |
| `oak_pressure_plate` | `wooden_pressure_plate` |
| `dirt_path` | `grass_path` |
| `cobweb` | `web` |
| `lily_pad` | `waterlily` |
| `jack_o_lantern` | `lit_pumpkin` |
| `nether_bricks` | `nether_brick` |
| `red_nether_bricks` | `red_nether_brick` |
| `end_stone_bricks` | `end_bricks` |
| `end_stone_brick_stairs` | `end_brick_stairs` |

Another trap: on Bedrock, `stone_stairs` is the **cobblestone** stairs; stone stairs are `normal_stone_stairs`.

Everything not listed is not necessarily identical. The list holds only pairs that are well known. When you are unsure, use a per-edition palette entry and check the id in your own game.

## Block states

- Java: `minecraft:oak_stairs[facing=east,half=bottom]`.
- Bedrock: `minecraft:oak_stairs ["weirdo_direction"=0,"upside_down_bit"=false]`.

Stair, door, bed and log directions use different state names and values on the two editions. For a blueprint that must work on both, prefer blocks without states (planks, bricks, glass, slabs placed as full blocks) and add the oriented pieces through per-edition palette entries.

## Coordinates

Both editions use x = east, y = up, z = south. Relative mode writes `~` coordinates, so the build is placed from where the player stands when the function runs. Absolute mode writes plain numbers from `--origin`. Java can also name a dimension (`blockrap send --dimension nether`), which adds `execute in <dimension> run` to each command.
