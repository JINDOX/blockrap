---
name: bedrock-commandblocks-to-functions
description: Convert Minecraft Bedrock command blocks (impulse, repeating, chain, conditional, redstone-powered) into .mcfunction files with a time-sliced tick scheduler, safely and verifiably. Use when a Bedrock world is laggy because of hundreds of command blocks, when the user wants command blocks "as functions", wants only the continuous ones converted, wants to improve TPS, or needs to audit an earlier conversion (dormant/missing/duplicated logic, chunk-gate mistakes, spammy feedback). Also use to extract and classify all command blocks of a world.
---

# Command blocks -> functions (and what NOT to convert)

## Decide scope first
Ask or infer which blocks the user wants as functions. In the project this skill comes from the final answer was: **only blocks that run
continuously** (repeating + Always Active, and repeating blocks permanently powered by a redstone block - e.g. "haste event", "clear lag",
effect/tag/fill loops) become functions; **button / pressure-plate / redstone triggered impulse blocks and their chains stay as command blocks**
(restored from the ORIGINAL world, not re-created). Converting everything first and restoring later cost many iterations - extract and classify before touching the world.

## Workflow
1. `python scripts/extract_command_blocks.py world/ cb.json` -> rows, heads, chains, classes
   (`continuous`, `continuous-static-powered`, `impulse-always-on`, `redstone-triggered`) and a summary. Sanity numbers from the sample world:
   1105 blocks = 540 heads + 565 chains, 0 orphan chains, every chain block conditional. The REAL mode is the block type, not `LPCommandMode`.
2. Write each head's function body (see references/conditional-emulation.md). One function per head; chain steps in order.
3. Schedule: `python scripts/wheel_scheduler.py jobs.json out/functions` (20-tick wheel, balanced slots, optional player-gated cells, join fallback).
4. World edit (use the bedrock-world-leveldb skill): start from the ORIGINAL db, replace only the converted positions with the replacement block
   (air, or a matching solid block if something is attached to it), delete their CommandBlock entities and their pending ticks, embed the
   `cbx` objective in `scoreboard`. Leave everything else byte-identical and prove it with a diff.
5. Pack: BP manifest with a data module, `functions/tick.json` = `{"values":["cb/tick"]}`; keep pack version in sync in `world_behavior_packs.json`.
6. Verify: every `function x` reference exists, no leading `/`, command-line count, number of command blocks left = original - converted.

## Scheduler design (why it is fast)
Old naive design: every head gated and evaluated every tick = ~2000 commands/tick. New: 20-slot wheel; each head has an interval dividing 20
(tp pads 2, banned-item `clear` 5, `effect` refresh 10, fill/setblock restores 10, ender-pearl kill 1, delayed repeaters decrement by their interval).
Rate-sensitive loops (score add/remove, give, clear, summon) keep their original rate by running the body `interval` times per sample.
Player-triggered devices live in "cells" and are only evaluated while an `@a[x,y,z,dx,dy,dz]` box around them contains a player.
Result in the sample world: 2076 -> ~233 commands/tick idle.

## Gotchas
- Gate every job with `execute positioned X.5 Y.5 Z.5 if block ~ ~ ~ <replacement block> run function ...`: it only runs while the chunk is loaded
  and the replacement is still there.
- Never create the objective every tick (`scoreboard objectives add` fails and spams): embed it in the world, keep a once-per-player fallback.
- `sendcommandfeedback true` makes `execute as @p run ...` inside functions print feedback to players - set it false when converting.
- Bedrock has no `execute store`, so command success must be emulated (pre-check the condition, then run).
- Normalise glued syntax from old command blocks (`setblock~~2~anvil`, `clone~~1~ ...`, leading `/`) before writing .mcfunction lines.
- tick.json functions run in the overworld context; other dimensions need `execute in <dim>`.
- A function file may not exceed the `functioncommandlimit` (10000) per run; keep bodies small.
- Dormant blocks (no power source anywhere) were dormant in the original too: report them instead of "fixing" them.
