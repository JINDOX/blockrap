---
name: minecraft-bedrock-addon
description: Build a Minecraft Bedrock Edition add-on (.mcaddon/.mcpack) from a plain-language idea, a short sentence, or a request to fix/extend an existing add-on. Covers behavior pack + resource pack structure, manifest.json and UUID identity, the Scripting API (@minecraft/server, @minecraft/server-ui), custom HUD/sidebar techniques, item/menu systems, and - critically - a large set of specific, verified pitfalls that silently break add-ons (deprecated component shapes, invalid JSON UI values, APIs that need the world's Beta toggle regardless of module version, form field ordering, per-tick performance traps). Use this any time the person wants a new Bedrock add-on built, an existing one debugged or extended, or asks "why doesn't my add-on work" - even if they don't say "Bedrock," "manifest," or ".mcaddon" by name; phrases like "add-on," "behavior pack," "resource pack," or a Minecraft item/HUD/rank/menu system that should persist and have a settings menu are enough to trigger this.
---

# Minecraft Bedrock Add-on Development

Everything here comes from actually shipping add-ons and hitting real, silent failures - not from guessing at what "should" work. Every pitfall in `references/pitfalls.md` caused a genuine broken build at some point; each one is written with *why* it broke, not just what to do instead, because the *why* is what lets you spot the next variant of the same mistake before it ships.

## Before writing anything: read the references

For any non-trivial add-on, read these before touching code:
- `references/pitfalls.md` - the verified gotcha list. Read this FIRST, always. Most add-on bugs are one of these, not a new mystery.
- `references/architecture.md` - the file layout and module-separation pattern for script-driven add-ons (menus, persistent settings, per-player state).
- `references/verified-apis.md` - exact, confirmed-correct call shapes for the Scripting API surfaces that come up constantly (forms, events, effects, inventory, dynamic properties).

Don't skip this because the task "sounds simple." A one-item add-on with a custom icon still hits pitfall #1 below if you get the icon component wrong, and that failure is completely silent - no error, no crash, just an invisible item - which is exactly the kind of thing this file exists to prevent.

## The five pitfalls that cause total, silent failure

These aren't edge cases - each one has independently caused an entire add-on to appear "completely broken" with no error message. Full detail and the fix for each is in `references/pitfalls.md`; the headline version:

1. **A `"-beta"` module version, OR a beta-gated API used with a non-beta module version, both require the world's "Beta APIs" toggle.** These are two *different* traps. Pinning `@minecraft/server` to a plain (non-`-beta`) stable version does NOT make every API in it beta-free - `world.beforeEvents.chatSend` and custom command registration are experimental-only regardless of module version. Check `references/pitfalls.md` §1 before assuming a stable module pin is sufficient, and always wrap anything you're not 100% sure about in the `safeStartup()` pattern from §8 so one missing toggle can't take the whole script down.
2. **`"minecraft:icon"` as `{"texture": "name"}` is a deprecated shape that silently resolves to nothing.** An item with this looks invisible/blank in inventory and in hand - not an error, just nothing. Use the plain string form, and know that the string must be a key YOU define in your own `item_texture.json` - it does not automatically match a vanilla item just because the name looks like one.
3. **A custom JSON UI anchor value that isn't one of the 9 real ones (`top_left`, `top_middle`, `top_right`, `left_middle`, `center`, `right_middle`, `bottom_left`, `bottom_middle`, `bottom_right`) fails with no warning.** `"center_middle"` is a plausible-looking string that doesn't exist.
4. **A `ModalFormData` field you forgot to destructure, or destructured out of order, doesn't crash - it silently puts the wrong value in the wrong variable.** `response.formValues` is a bare positional array with no field names. Always verify field-count-built equals variables-destructured before trusting a form handler.
5. **One unguarded `throw` in a top-level, synchronous startup call can silently cancel every registration after it in the same file** - not just the one that failed. If your menu item stops opening the menu right after you added an unrelated feature, check whether something earlier in `main.js`'s startup sequence started throwing.

## Workflow: idea → working add-on

1. **Clarify the mechanic in one or two sentences**, even from a vague prompt - "a shop where players buy items with in-game money," "ranks that show above a player's head." Pick a reasonable interpretation and state it back briefly rather than interrogating the person; this mirrors how proactive scoping already happens in general, just applied to add-on features.

2. **Establish identity first, before any feature code**: a unique namespace prefix (e.g. `myaddon:`) for every item ID, dynamic-property key, and scoreboard objective, and 4 fresh UUIDs (BP header, BP module, RP header, RP module) generated with a real UUID generator, cross-referenced correctly in both manifests' `dependencies`. Getting this right up front avoids two classes of pain later: item/data collisions if this add-on is ever active alongside another with the same names, and Minecraft treating a genuinely new add-on as a duplicate/update of something else. See `references/architecture.md` for the exact manifest shape and the update-vs-fresh-identity decision (same UUIDs + higher version = updates something the person already has; new UUIDs = a distinct add-on that can coexist).

3. **Pick the module versions deliberately, not by copying the newest example you find.** `@minecraft/server-ui` 2.x changed several form call signatures from the classic positional style; mixing a 2.x dependency with 1.x-style form calls (or vice versa) breaks silently. `references/verified-apis.md` has the current confirmed-safe pairing and how to tell whether a snippet you're reading targets 1.x or 2.x.

4. **Build the data layer before the feature logic**: constants (ids/keys), then settings persistence (load/save via dynamic properties, merged with sane defaults so old saved data never crashes a new field), then the specific feature's storage functions. Getting persistence right early means every later feature just calls existing load/save functions instead of reinventing storage.

5. **Build the feature logic**, then the menu/UI on top of it, then the resource-pack side (items, any custom HUD/UI JSON) last. Building UI before the logic it calls tends to produce forms with the wrong field order, because there's nothing real to check them against yet.

6. **Wire it all together in one entry file**, with every top-level registration wrapped in the same `safeStartup(name, fn)` helper (see `references/pitfalls.md` §8) - this single pattern is what turns "one experimental API silently breaks everything" into "one feature gracefully doesn't activate, logged clearly, everything else fine."

7. **Validate mechanically before ever touching the actual game**, every time, not just when something seems wrong:
   - Every `.json` file parses (`python3 -c "import json; json.load(open(f))"` per file, or equivalent).
   - Every `.js` file passes a syntax check (`node --check file.js`).
   - Every `import { x } from "./y.js"` has a matching `export` in `y.js` - write a small script that greps exports and imports across all files and diffs them; don't eyeball it once the file count grows past 3-4.
   - No circular imports.
   - Every `ModalFormData` chain's field count (count of `.textField`/`.toggle`/`.dropdown`/`.slider` calls) matches its `response.formValues` destructuring count - script this check the same way, across the whole file, not just the form you just wrote.
   - Every button-index-driven `switch`/`if` chain in `ActionFormData` handlers matches the actual button count, including any conditionally-added buttons.

   None of these require Minecraft running. All of them catch real, common mistakes before they become a mysterious "doesn't work" report.

8. **Package**: zip the BP and RP folders together (top-level folders in the zip, `manifest.json` at each pack's root) into `name.mcaddon`. Verify the zip actually contains what you think with `unzip -l` before calling it done.

9. **Tell the person how to get a real error if something still doesn't work**: Settings > Creator > Content Log GUI, enabled *before* loading the world. This shows live script errors on screen. It is dramatically more reliable than continuing to guess from a symptom description like "it doesn't work" - a Content Log line pointing at a specific file and line ends speculation immediately. Recommend this proactively, don't wait until several guesses have failed.

## When something "doesn't work" and you already shipped it once

Resist the pull to assume the most recent change is the cause just because it's freshest in mind - re-verify the WHOLE startup sequence, not just the new part, since pitfall #5 above means a failure can look like it's coming from something unrelated to what actually broke. Concretely:
- Ask for (or ask the person to check) the Content Log output before making another guess. A specific error line is worth more than another hour of static review.
- Re-run every check in workflow step 7 above, even on files you didn't just touch - a rename or refactor can silently break something two files away.
- If the report is "I don't see X but someone else does" (or vice versa) for something client-rendered per-player (chat, nametag), consider whether it's a client-side display quirk rather than a server-side logic bug, and ask for a second player's confirmation before assuming the code is wrong.
- When updating an add-on the person already has installed, keep the same UUIDs and bump the version - a fresh UUID makes Minecraft treat it as a different, coexisting add-on, which is almost never what "fix my add-on" means.
