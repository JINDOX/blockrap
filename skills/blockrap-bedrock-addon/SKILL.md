---
name: blockrap-bedrock-addon
description: Build, fix, merge and tune Minecraft Bedrock Edition add-ons (.mcaddon, .mcpack) - behavior and resource pack structure, manifest.json and UUID identity, the Script API (@minecraft/server, @minecraft/server-ui), custom HUD, menu and item systems, a verified list of silent-failure pitfalls, merging several add-ons into one, moving Script API 1.x code to 2.x, and FPS and TPS tuning. Use it whenever the user wants a new add-on, has one that does nothing or shows nothing, wants add-ons combined or a pack list untangled, or has a Bedrock world that lags because of add-ons, scripts or packs (lag from hundreds of command blocks goes to blockrap-bedrock-commandblocks), even if they only say add-on, behavior pack, resource pack, script, menu, HUD or rank system. Not for building structures (use blockrap-bedrock-architect or blockrap-build) or for editing a world file (use blockrap-bedrock-world).
license: MIT
---

# Bedrock add-ons: build, fix, merge, tune

Part of Blockrap. Start with the `blockrap` skill when the request is broad. This skill covers everything that lives in a Bedrock behavior pack or resource pack: a new add-on from an idea, an add-on that silently fails, several add-ons that must work together, and an add-on that costs too many frames or ticks.

Every entry in `references/pitfalls.md` is a real failure, and each one says why it broke. The reason matters more than the fix, because it lets you spot the next variant of the same mistake before it ships.

## Use it when, and when not

| The request | Use |
|---|---|
| A new add-on, or a feature for one: items, menus, a HUD, ranks, a shop, settings per player | This skill, workflow A |
| An add-on that does nothing, shows nothing, or broke after a game update | This skill, workflow B |
| Several add-ons that must become one, or a world with a messy pack list | This skill, workflow C |
| A laggy world or low frame rate | This skill, workflow D |
| A building, a village or a pixel-art build | `blockrap-bedrock-architect` or `blockrap-build` |
| Command blocks that should become functions | `blockrap-bedrock-commandblocks` |
| Reading or editing a world file | `blockrap-bedrock-world` |

## Read first

For anything beyond a one-line change, read these before you touch code. Do not skip them because the task sounds simple: a one-item add-on with a custom icon already meets pitfall 2, and that failure is silent.

- `references/pitfalls.md`: the verified list of silent failures. Read it first, always.
- `references/architecture.md`: file layout, module separation, persistent settings, per-player state.
- `references/verified-apis.md`: call shapes that were confirmed for forms, events, effects, inventory and dynamic properties.
- `references/merging.md`: only for workflow C, and for moving scripts to Script API 2.x.
- `references/performance.md`: only for workflow D.

## The five pitfalls that cause a total, silent failure

Each one has made a whole add-on look broken with no error message. The full text and the fix are in `references/pitfalls.md`.

1. **Beta APIs.** A `-beta` module version needs the world's Beta APIs toggle. So does a beta-gated API used with a stable module version: `world.beforeEvents.chatSend` and custom command registration are experimental whatever the module version is. Wrap anything you are not sure about in the `safeStartup()` pattern (pitfalls section 8), so a missing toggle cannot take the whole script down.
2. **The icon shape.** `"minecraft:icon"` as `{"texture": "name"}` is a deprecated shape that resolves to nothing: the item is invisible. Use the plain string form. The string must be a key that you define in your own `item_texture.json`; it never matches a vanilla item because the name looks like one.
3. **A JSON UI anchor that does not exist.** Only nine anchors are real: `top_left`, `top_middle`, `top_right`, `left_middle`, `center`, `right_middle`, `bottom_left`, `bottom_middle`, `bottom_right`. `center_middle` looks right and fails without a warning.
4. **Form fields out of order.** `response.formValues` is a bare array with no names. A field that you forgot to destructure, or destructured in the wrong order, puts the wrong value in the wrong variable without any error. Count the fields that the form builds and the variables that you read.
5. **One throw at startup.** One unguarded `throw` in a synchronous top-level call can cancel every registration after it in the same file. If a menu stops opening right after you added an unrelated feature, look for something earlier in the startup sequence that now throws.

## Workflow A: from an idea to a working add-on

1. **State the mechanic in one or two sentences**, even from a vague prompt: "a shop where players buy items with in-game money". Pick a reasonable reading and say it back; do not interrogate the user.
2. **Fix the identity before any feature code.** A unique namespace prefix (for example `myaddon:`) for every item id, dynamic-property key and scoreboard objective. Four fresh UUIDs from a real generator (behavior header, behavior module, resource header, resource module), cross-referenced in the `dependencies` of both manifests. The header and the module never share a UUID. Same UUIDs with a higher version update an add-on the user already has; new UUIDs make a separate add-on that can live beside it. See `references/architecture.md`.
3. **Choose module versions on purpose.** `@minecraft/server-ui` 2.x changed several form signatures. A 2.x dependency with 1.x-style calls, or the reverse, breaks silently. `references/verified-apis.md` names the safe pairing and shows how to tell which version a snippet targets.
4. **Data layer first.** Constants (ids and keys), then settings persistence (load and save with dynamic properties, merged with defaults so old saved data never crashes a new field), then the storage for the feature.
5. **Feature logic, then menus, then the resource pack.** Menus built before the logic they call get their fields in the wrong order, because nothing real exists to check them against.
6. **One entry file.** Wrap every top-level registration in `safeStartup(name, fn)`. One missing toggle then disables one feature, logged clearly, instead of everything.
7. **Check mechanically before anyone opens the game, every time:**
   - every `.json` file parses (the game tolerates comments and trailing commas, other tools do not);
   - every `.js` file passes `node --check`;
   - every `import { x } from "./y.js"` has a matching `export` in `y.js`, and there are no circular imports. Script this across all files once there are more than three or four;
   - every form's field count equals the destructuring count of its `formValues`;
   - every button-index `switch` matches the real button count, including buttons that are added conditionally.
8. **Package.** Zip the behavior and resource folders together as `NAME.mcaddon`, with each pack's `manifest.json` at the root of its folder. Run `unzip -l` and read the list before you say it is done.
9. **Say how to get a real error.** Tell the user to turn on Settings, Creator, Content Log GUI **before** they load the world. One log line that names a file and a line ends the guessing. Recommend it at the start, not after several wrong guesses.

## Workflow B: it still does not work

Do not assume that the newest change is the cause. Pitfall 5 means a failure can look like it comes from something unrelated.

- Ask for the Content Log output before you make another guess.
- Run every check of workflow A step 7 again, including the files you did not touch. A rename can break a file two folders away.
- If one player sees something and another does not (a chat line, a name tag), suspect client-side display before you suspect the logic. Ask a second player.
- When you update an add-on the user already has, keep the same UUIDs and raise the version. A new UUID creates a second add-on.

## Workflow C: merge several add-ons

Read `references/merging.md`. In short: take an inventory (`scripts/inventory_packs.py`), check the packs inside the world (`scripts/check_pack_merge.py`), merge only add-ons the user may change, audit third-party ones with `blockrap-audit` first, declare one version per script module, keep the most fragile module last, merge the colliding resource files instead of overwriting them, and keep the original set as a fallback. The merge was exercised on a real world but never completed in the game: say so.

## Workflow D: frame rate and tick rate

Read `references/performance.md`. First ask which one is meant. A resource pack can raise the frame rate and does nothing for the tick rate. Tick lag comes from scripts, functions, command blocks and entities.

## Hand-offs

- **Before:** `blockrap` (routing, edition and version), and `blockrap-audit` when the packs came from someone else.
- **Alongside:** `blockrap-bedrock-commandblocks` for scheduled functions and `functions/tick.json`; `blockrap-bedrock-architect` when the add-on should ship a structure with it.
- **After:** `blockrap-bedrock-world` to read which experiments a world has or to check the pack lists inside a world file.

## Honest status

The checks above are mechanical. Nothing here was played in the game from this sandbox, so ask the user to report what the Content Log says and what they see.
