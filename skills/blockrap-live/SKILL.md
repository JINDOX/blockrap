---
name: blockrap-live
license: MIT
description: Let Claude build live in the user's own Minecraft Java Edition world through RCON with the blockrap send command - safely, on localhost, with a dry run first. Use when the user says "build it now in my world", "place it live", "control my server", asks how to set up RCON, or wants Claude to run blockrap against a local server. Covers setup, the safety rules for passwords and remote hosts, what Claude may and may not send, undo options, and the Bedrock alternative (Bedrock has no RCON, so use packs).
---

# Build live with blockrap send

`blockrap send` compiles a blueprint to absolute-coordinate `fill` and `setblock` commands and sends them to a Java Edition server over RCON. It is built so that Claude can help without being able to do harm: there is no raw-command mode, no way to pick a command by hand, and nothing is sent without an explicit `--yes`.

## What this skill never does

- It never asks the user to paste the RCON password into the chat, never prints it, never writes it to a file, and never reads it out of `server.properties`. If the user pastes it anyway, say so kindly and tell them to change it.
- It never connects to a server that is not on the user's own computer. The tool refuses remote hosts unless `--allow-remote` is given, because RCON is not encrypted. If the server is on another machine, tell the user to tunnel (`ssh -L 25575:127.0.0.1:25575 host`) and connect to `127.0.0.1`.
- It never touches a public or shared server the user does not own or administer. That is griefing, and it breaks most server rules.
- It never sends anything without a dry run that the user has seen.

## Where Claude is running decides what Claude does

| Claude runs | What to do |
|---|---|
| In a cloud sandbox or chat (cannot reach the user's `localhost`) | Write and validate the blueprint, then give the user the exact `blockrap send` commands to run in their own terminal. |
| On the user's own computer (for example in a terminal session) | Run the dry run yourself. For the real send, the user must have set `BLOCKRAP_RCON_PASSWORD` in their terminal **before** starting the session, so the password never enters the conversation. |

## Steps

1. **RCON on.** Follow `references/rcon-setup.md` (once per server).
2. **Validate** the blueprint: `blockrap validate plan.json --target java`.
3. **Origin and dimension.** Ask the user for the block coordinates they want as the build's lowest corner (the F3 screen shows `XYZ`), and the dimension (`overworld`, `nether` or `end`). Never guess coordinates.
4. **Dry run** (this is the default, nothing is sent):
   `blockrap send plan.json --origin 100 64 -200 --dimension overworld`
   Show the user the command count and the first commands.
5. **Back up.** Ask the user to stop the server or run `/save-all`, then copy the world folder. Wait for a yes.
6. **Send:** `blockrap send plan.json --origin 100 64 -200 --dimension overworld --yes`
   The player should stand near the build area: `fill` and `setblock` only work in loaded chunks.
7. **Read the result.** The summary shows `ok`, `unchanged` and `errors` counts. Any error means stop, report the first lines, and do not retry blindly. A common cause is an unloaded chunk (the hint is printed).
8. **Look together.** Ask the user how it looks and offer to change the blueprint rather than patching the world by hand.

## Undo

Blockrap does not record what was there before. The only true undo is the backup from step 5. A blueprint made of one `clear` over the same region removes the build, but it also removes the terrain that was under it. Say so before offering it.

## Bedrock

Bedrock Edition servers have no RCON. Use the pack route instead: `blockrap compile --target bedrock --zip`, install the behavior pack, and run `/function`. See `skills/blockrap-build`. For editing an existing Bedrock world file offline, the `blockrap-bedrock-world` skill exists, with the same rule: back up first.

## Hand-offs

- **Before:** `blockrap-design`, then `blockrap-build`: the blueprint must be valid before anything is sent. `blockrap` for routing.
- **Alongside:** nothing runs next to it. A live send is always the last step, after the dry run and the backup.
- **After:** a Bedrock world has no RCON, so use `blockrap-build` with `--target bedrock` for a pack, or `blockrap-bedrock-world` to edit a copy of the world file.

## Related

- `references/rcon-setup.md`: enable RCON, firewall, password, first connection.
- `references/safety-model.md`: what the tool enforces in code, and which tests prove it.
- `skills/blockrap-build`: write the blueprint.
