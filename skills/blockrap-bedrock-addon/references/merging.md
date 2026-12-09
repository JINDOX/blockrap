# Merging add-ons and moving them to a newer Script API

Use this page when several packs must work together in one world, or when scripts stop working after a game update. A merged pack is more fragile than the originals, so keep the original pack set as a fallback until the merged one has been played.

**Status.** The two scripts named here have unit tests that run on packs and worlds the tests build themselves. They have not been tried on a real world since they were rewritten, and a complete merged build was not tested in the game. Say so when you hand a merge over.

## 1. Take an inventory first

```text
python scripts/inventory_packs.py EXTRACTED_DIR --collisions
python scripts/check_pack_merge.py WORLD_DIR
```

- `inventory_packs.py` prints, for every pack, its version, module types, Script API versions, dependencies, file counts and the resource paths that more than one pack provides. It exits with 1 when it finds no pack.
- `check_pack_merge.py` reports duplicate activations, mismatched versions, dangling dependencies, relative imports that do not resolve, syntax errors (when Node is installed) and Script API 2.0 removal patterns. A pack version may be written as a list (`[1, 0, 0]`) or as a string (`"1.0.0"`); both mean the same. A `getEntities()` call without a filter is only a note, because it reads every entity (see `references/performance.md`). The syntax check runs on a `.mjs` copy of each file, so `import` works on an older Node too. The exit code is 0 when nothing was reported, 1 when problems were reported, and 2 when the folder cannot be read.

Typical findings: the same resource pack active twice with two versions, a manifest that depends on a pack that is not installed, a pack that is installed but never activated, and JSON with trailing commas (the game tolerates them, other tools do not).

## 2. Decide what may be merged

| Question | Rule |
|---|---|
| Whose add-ons are they? | Merge only add-ons the user wrote, or has permission to change and redistribute. A licence or a missing licence decides this, not convenience. |
| Do you trust them? | Audit third-party packs before you open them in a merge: use the `blockrap-audit` skill. A script pack runs code inside the world. |
| Do they fight over the same screen or files? | HUD packs and FPS packs both override UI files. Keep the HUD files and drop the FPS pack's UI overrides. |
| Is a merge needed at all? | Two packs that do not collide can stay two packs. Merge for fewer moving parts, not for fewer files. |

## 3. Script versions and architecture

- All script packs share one runtime per pack, and a merged pack declares one version per module. Use the highest version that any of the parts needs. A `-beta` module version needs the world's **Beta APIs** toggle; read the world's experiments with the `blockrap-bedrock-world` skill when you must know them.
- Make `scripts/main.js` the only entry. It imports each add-on's own entry from that add-on's sub-folder, so every relative import stays valid.
- Import the most fragile part last (usually the HUD). An exception while one module is evaluated stops the modules that come after it.
- Do not share globals between the merged parts. One namespaced flag on `globalThis` for a shared level (for example a performance level) is the only exception.
- Prefix every item id, dynamic-property key and scoreboard objective with the merged add-on's own namespace, so that nothing collides with another add-on that is active at the same time.

## 4. Resource packs

1. Find the active subpack in `world_resource_packs.json`, then flatten it over the pack root and drop the subpacks that are not used.
2. Merge, never overwrite, the files that several packs provide. The usual collisions are `texts/en_US.lang`, `texts/languages.json`, `textures/item_texture.json` and `sounds/sound_definitions.json`.
3. Delete dependencies that point to packs that no longer exist.
4. Activate exactly one resource pack for the merged result.

## 5. Moving scripts from Script API 1.x to 2.x

Source: Microsoft's [Script API 2.0.0 overview](https://learn.microsoft.com/en-us/minecraft/creator/documents/scriptingv2.0.0overview). When it was read, version 2 was in experimental preview and needed the **Beta APIs** experiment, and scripts that target a 1.x level kept running with the 1.x behaviour. Check that page and the [versioning page](https://learn.microsoft.com/en-us/minecraft/creator/documents/scriptversioning) for the current state before you promise anything.

| Version 1 | Version 2 |
|---|---|
| `world.beforeEvents.worldInitialize` | `system.beforeEvents.startup` |
| `world.afterEvents.worldInitialize` | `world.afterEvents.worldLoad` |
| `Dimension.runCommandAsync` (removed: most commands did not run asynchronously) | Use `runCommand` for commands and wrap it in try and catch. Use `system.runJob` to spread long work over several ticks. |
| Missing `minecraft:` prefixes in some type ids | The prefix is always present, for example in `Effect.typeId`. |
| `getComponent` and `hasComponent` on an invalid entity do not throw | They throw. `isValid` is now a property, so check `entity.isValid` first. |

Also, most `world` calls throw while the script is still in early execution (before the first tick). Subscribe to events there, and touch players, entities and blocks only after `worldLoad`. Promises now resolve at the end of the tick, so code that depends on promise timing can behave differently. Test the form handling in `@minecraft/server-ui` again after the move.

The `runCommand` advice is practical guidance, not a statement of the page. Everything else in the table is from it.

## 6. Definition of done

- `check_pack_merge.py` reports no problems.
- The world's pack lists name exactly the packs that you intend, and the old pack folders are gone.
- You gave the user the list of every file you changed.
- You named the risks that were not tested in the game: Beta API changes and entity identifiers.
