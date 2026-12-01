# Troubleshooting

Work from the top: the first rows fix most problems.

| Symptom | Likely cause | What to do |
|---|---|---|
| `/function` says the function does not exist (Java) | the datapack is not loaded | Put the folder or zip directly inside `<world>/datapacks/`, run `/reload`, then `/datapack list` and look for the pack. The pack folder must contain `pack.mcmeta` at its top level, not inside another folder. |
| The pack is listed as incompatible (Java) | the format numbers do not match your game version | Compile again with `--pack-format`, `--min-format` and `--max-format` set to what your version expects. For 1.20.x use `--legacy-folder`. |
| `/function` says the function does not exist (Bedrock) | the behavior pack is not active in this world | Open the world settings, add the pack under Behavior Packs, turn it on, and make sure cheats are enabled. The run command has a slash, not a colon: `/function namespace/name`. |
| The pack will not import (Bedrock) | two packs share a UUID, or the manifest is invalid | Use `--uuid-seed` to give this pack its own identity, then import again. |
| "Unknown block type" or air appears where a block should be | the block id belongs to the other edition, or has a typo | Run `blockrap validate`; read the warnings. Use a per-edition palette entry for blocks that differ. |
| Part of the build is missing, or "that position is not loaded" (live build) | the chunks were not loaded when the command ran | Stand next to the build area so the chunks are loaded, then send again. |
| The build appears in the wrong place | relative mode builds from where you stand | Stand on the spot named in the blueprint description, or compile with `--coords absolute --origin X Y Z`. |
| The build is mirrored or turned | x is east and z is south, so a blueprint drawn "north up" flips | Swap the signs of the z values, or stand at the other corner. |
| The server freezes for a moment, or the game reports a command chain limit | too many commands in one tick | Compile with `--spread 500` (Java; needs absolute coordinates). Or split the blueprint into two smaller builds. |
| The build deleted something next to it | steps overwrite whatever is in the box | Use `keep: true` on fills that should only touch air, or `replace` to change only one block type. Back up first. |
| The compile step says `not empty` | the output folder already has files | Choose a new folder, or add `--force` to write into it. |
| `error: this needs more than N commands` | a safety limit on build size | Make the build smaller, or raise `--max-commands` on purpose. |

## Reading a validation error

```
error: $.steps[2].block: 'stone;op Steve' is not a valid block id (use a-z, 0-9, _ : . / - and an optional [state list])
```

`$` is the file, `.steps[2]` is the third step (counting from zero), `.block` is the field. The fix is almost always in that step. Block ids may not contain spaces (outside a state list), semicolons or line breaks on purpose: those are how extra commands would be smuggled in.

## Checking a pack without the game

- Open the `.mcfunction` file. Every line is a `fill` or `setblock`, or a comment that starts with `#`. Nothing else should be there.
- Run `blockrap audit <pack folder>`. A clean result means no privileged commands (`op`, `ban`, `stop`) and no private data inside the pack.
- Count: the number printed by `compile` should match `blockrap stats`.
