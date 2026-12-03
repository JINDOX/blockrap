# File Structure and Manifest Pattern

## Pack folder layout

A two-pack add-on (behavior pack driving logic + resource pack driving appearance) looks like this on disk, zipped together as `YourAddonName.mcaddon`:

```
YourAddonName_BP/
  manifest.json
  pack_icon.png
  items/
    your_item.item.json
  scripts/
    main.js           - wiring only: imports, startup registration, the tick loop
    constants.js       - shared ids, dynamic-property keys, small static data (colors, labels)
    config.js           - settings persistence: load/save via dynamic properties, merged with defaults
    <feature>.js         - one file per independent subsystem (see below)
    hud.js                - builds and pushes on-screen display text, if applicable
    menu.js                - every settings-menu / UI screen
    leaderboard.js           - read-only lookups over scoreboard data, if applicable

YourAddonName_RP/
  manifest.json
  pack_icon.png
  textures/
    items/
      your_item_icon.png
    item_texture.json     - shortname -> file path mapping (see pitfalls.md §2)
    ui/
      hud_tip_text_background.png / .json   - if using the HUD-panel technique
  ui/
    hud_screen.json         - custom HUD override, if applicable (see pitfalls.md §3)
  texts/
    en_US.lang, languages.json, etc.
```

## Why split scripts this way

The value isn't the specific file names - it's keeping **data/persistence**, **feature logic**, **display**, and **UI** in separate files with a clear one-directional dependency flow:

```
constants.js  (no imports from other project files)
     ^
config.js  (imports constants.js)
     ^
<feature files>  (import constants.js, config.js; e.g. ranks.js, stats.js, economy.js)
     ^
hud.js, presence.js  (import constants.js, config.js, feature files)
     ^
menu.js  (imports everything above - it's the UI layer on top of all of it)
     ^
main.js  (imports menu.js and whatever needs top-level event registration)
```

Keeping this direction one-way avoids circular imports, which are easy to introduce by accident once a feature file needs to call something in what's nominally a "higher" layer (e.g. a stats file wanting to refresh a nametag after an event - the fix is usually that the *display* layer function gets called from `main.js`'s wiring, or the specific narrow function it needs gets passed in, rather than the low-level file importing the high-level one directly).

**Mechanical check:** once there are more than 3-4 files, script a circular-import check (walk each file's `import ... from "./x.js"` lines, build a dependency graph, detect cycles) rather than trusting a manual read - it's a five-minute script and it catches real mistakes.

## Data model conventions that held up well

- **A settings object, not scattered dynamic properties.** One `loadConfig()`/`saveConfig()` pair, serializing a single object to one dynamic property as JSON, with `loadConfig()` merging the parsed result over a `DEFAULT_CONFIG` object (so a new field added in a later version gets its default value for existing saved data instead of being `undefined` and breaking something). Feature-specific lists (custom stats, shop items, ranks) each get their own dynamic property and their own `load*/save*` pair, same merge-with-defaults principle.
- **One shared "how does this display right now" function per cross-cutting concept**, called from every place that concept shows up. For example, if a "current rank" needs to appear on a HUD line, a nametag, and a chat prefix, write ONE function that decides what a player's rank text currently is, and have all three call sites use it - never three separate re-derivations that can silently drift out of sync with each other over time as the logic evolves.
- **Cache what a `*Leave`-style event won't give you.** If a system needs a player's state at leave time but the leave event only provides an id/name (see pitfalls.md §5), keep a small in-memory `Map` updated by whatever code already runs on state changes, and read+clear it once when the player leaves.

## Manifest shape (both packs)

```jsonc
{
  "format_version": 2,
  "header": {
    "name": "YourAddonName",
    "description": "One line describing what it does.",
    "min_engine_version": [1, 21, 80],
    "uuid": "<fresh-uuid-1>",
    "version": [1, 0, 0]
  },
  "modules": [
    {
      "type": "script",              // or "resources" for the RP, or "data"
      "language": "javascript",       // script modules only
      "uuid": "<fresh-uuid-2>",
      "entry": "scripts/main.js",     // script modules only
      "version": [1, 0, 0]
    }
  ],
  "dependencies": [
    { "module_name": "@minecraft/server", "version": "1.19.0" },
    { "module_name": "@minecraft/server-ui", "version": "1.3.0" },
    { "uuid": "<the OTHER pack's header uuid>", "version": [1, 0, 0] }
  ]
}
```

The RP's manifest mirrors this with `"type": "resources"` (no `language`/`entry`) and no `@minecraft/server*` dependencies - just the cross-reference back to the BP's header uuid.

**Generating UUIDs:** use a real UUID v4 generator (e.g. Python's `uuid.uuid4()`), never hand-typed or reused placeholder values. Need exactly 4 for a two-pack add-on: BP header, BP module, RP header, RP module.

**Namespace prefix:** pick a short, unique lowercase string (no spaces) and use it consistently for every item identifier (`yourprefix:menu`), dynamic-property key (`yourprefix:config`), and scoreboard objective name (`yourprefix_kills`). This is what actually prevents data collisions if two related-but-distinct add-ons ever end up active in the same world together - fresh UUIDs alone only change the *pack's* identity, not the *data's*.

## Validation checklist (script all of these, run every time)

1. Every `.json` file under both pack folders parses without error.
2. Every `.js` file passes `node --check`.
3. Every named import has a matching export in the file it's imported from.
4. No circular import chains.
5. Every `ModalFormData` chain's built-field-count matches its destructured-variable-count.
6. Every button-index `switch`/`if` chain matches the actual (including conditional) button count.
7. Both manifests' `header.uuid` values are unique from each other and cross-referenced correctly in `dependencies`.
8. `unzip -l` on the final `.mcaddon` shows the expected files, nothing missing, nothing stray.

None of this needs Minecraft running. Do it before every delivery, not just when something seems broken.
