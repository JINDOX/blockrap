---
name: blockrap-bedrock-commandblocks
description: Convert Minecraft Bedrock command blocks (impulse, repeating, chain, conditional, redstone-powered) into .mcfunction files with a time-sliced tick scheduler, safely and verifiably, and decide which blocks should not be converted. Use it when a Bedrock world lags because of hundreds of command blocks, when the user wants command blocks as functions, wants only the continuous ones converted, wants a better tick rate, wants an earlier conversion audited (dormant, missing or duplicated logic, chunk-gate mistakes, spammy feedback), or wants every command block of a world extracted and classified. It needs the world file, and it edits it through blockrap-bedrock-world. To only list or delete command blocks without converting them, use blockrap-bedrock-world.
license: MIT
---

# Command blocks to functions

Part of Blockrap. Start with the `blockrap` skill when the request is broad. Hundreds of command blocks cost server time on every tick. Functions on a scheduler cost far less, but converting the wrong blocks breaks a world. This skill extracts and classifies the blocks, converts the ones that should change, and proves that nothing else did.

## Decide the scope first

Ask which blocks the user wants as functions. The default that works best:

- **Convert** the blocks that run continuously: repeating blocks set to Always Active, and repeating blocks that a redstone block keeps powered (event timers, lag clearers, effect, tag and fill loops).
- **Keep as command blocks** the impulse blocks that a button, a pressure plate or other redstone triggers, and their chains. Restore them from the original world; never recreate them.

Converting everything and restoring part of it later costs many rounds. Extract and classify before you touch the world.

## Workflow

1. `python scripts/extract_command_blocks.py WORLD_DIR cb.json` writes rows, heads, chains, the classes (`continuous`, `continuous-static-powered`, `impulse-always-on`, `redstone-triggered`) and a summary. The real mode of a block is its block type, not the `LPCommandMode` field. Sanity checks: heads plus chains equal the total, no chain is an orphan, and every chain block is conditional.
2. Write the body of each head as a function, one function per head and the chain steps in order. See `references/conditional-emulation.md`.
3. Schedule the jobs: `python scripts/wheel_scheduler.py jobs.json out/functions` builds a 20-tick wheel with balanced slots, optional player-gated cells and a join fallback.
4. Edit the world with the `blockrap-bedrock-world` skill. Start from the original `db`, replace only the converted positions with the replacement block (air, or a matching solid block when something is attached to it), delete their command block entities and their pending ticks, and embed the `cbx` objective in `scoreboard`. Leave everything else byte-identical and prove it with a diff.
5. Pack it: a behavior pack manifest with a data module, and `functions/tick.json` set to `{"values":["cb/tick"]}`. Keep the pack version in sync in `world_behavior_packs.json`. The `blockrap-bedrock-addon` skill covers manifests and versions.
6. Check, then hand over (next section).

## Why the scheduler is fast

A naive design gates every head and evaluates it on every tick. In the world this skill was developed on, that meant about 2,000 commands per tick. The wheel has 20 slots, and each head gets an interval that divides 20: teleport pads every 2 ticks, a banned-item `clear` every 5, effect refreshes every 10, fill and setblock restores every 10, an ender-pearl kill every tick. Delayed repeaters count down by their interval. Loops whose rate matters (scores, `give`, `clear`, `summon`) keep their rate by running the body `interval` times per sample. Player-triggered devices live in cells that are evaluated only while a player stands inside an `@a[x,y,z,dx,dy,dz]` box around them. On that world the idle cost fell to about 230 commands per tick. Measure your own world; do not promise a number.

## Checks before hand-over

- Every `function x` reference points to a file that exists, and no line starts with `/`.
- The number of command blocks left equals the original count minus the converted count.
- The diff shows that only the intended positions changed.
- The command-line count per function is small enough for the `functioncommandlimit` (10000 per run).
- Dormant blocks (no power source anywhere) were dormant in the original. Report them; do not "fix" them.
- Say that these are structural checks. Ask the user to open a copy of the converted world in the game and report what they see.

## Rules that bite

- Gate every job with `execute positioned CX CY CZ if block ~ ~ ~ REPLACEMENT run function ...`, where each C value is the block coordinate plus 0.5 (block -5 is centred on -4.5, not -5.5). It then runs only while the chunk is loaded and the replacement block is still there.
- Never create the objective on every tick: `scoreboard objectives add` fails and spams. Embed it in the world and keep a once-per-player fallback.
- `sendcommandfeedback true` makes `execute as @p run ...` inside a function print to players. Set it to false when you convert.
- Bedrock has no `execute store`, so command success has to be emulated: check the condition first, then run.
- Old command blocks may hold glued syntax such as `setblock~~2~anvil` or `clone~~1~ ...`, or a leading `/`. Normalise them before you write `.mcfunction` lines.
- `tick.json` functions run in the overworld context. Other dimensions need `execute in DIMENSION`.

## Files

- `scripts/extract_command_blocks.py` and `scripts/wheel_scheduler.py`: the two tools above.
- `scripts/bdb.py`: the world-file library. It is the same file as in `blockrap-bedrock-world`, and a test keeps all copies identical.
- `references/conditional-emulation.md`: how conditional and chained blocks become functions.

## Hand-offs

- **Before:** `blockrap-bedrock-world` reads and writes the world. Run its inspection first to see how many command blocks there are.
- **Alongside:** `blockrap-bedrock-addon` for the pack, the manifest and the version bump.
- **After:** `blockrap-bedrock-addon` (workflow D, performance) for the tick-rate levers that remain. Back to `blockrap` for the next step.
