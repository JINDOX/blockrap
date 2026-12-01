---
name: bedrock-addon-merge-fps
description: Analyse, merge and optimise Minecraft Bedrock add-ons for a world - combine several behavior/resource packs (script add-ons with different @minecraft/server versions, HUDs, floating text, waypoints) into one add-on, migrate Script API 1.x code to 2.x, fix pack-list bugs (duplicate activation, dangling dependencies), and harvest FPS-booster resource packs (particle null emitters, shadows, fog, texture tricks) plus a TPS governor script. Use when the user wants "all add-ons merged into one", asks why scripts break after a game update, supplies many .mcpack/.mcaddon FPS boosters to study/merge, or wants better FPS/TPS in a Bedrock world.
---

# Merging add-ons and FPS/TPS tuning

Status note: the analysis and the validators below were exercised on a real world; the final merged build was NOT completed or tested in-game.
State that clearly when you reuse this, and keep the unmerged pack set as a fallback.

## 1. Inventory
`python scripts/inventory_packs.py <extracted_dir> --collisions` -> versions, module types, script API versions, dependencies, file counts and
colliding resource paths (typical collisions: `texts/en_US.lang`, `texts/languages.json`, `textures/item_texture.json`, `sounds/sound_definitions.json`
- merge them, never overwrite). `python scripts/check_pack_merge.py <world>` -> duplicate activations, mismatched versions, dangling dependencies,
unresolved imports, `node --check` syntax, Script API 2.0 removal patterns.
Bugs found this way in a real world: the same resource pack activated twice with two versions, two manifests depending on packs that did not exist,
an installed-but-never-activated pack, one JSON font file with trailing commas (tolerated by the game).

## 2. Script API versions
All script packs share ONE runtime per pack; a merged pack declares one version per module. Use the highest needed (e.g. 2.11.0-beta needs the
"Beta APIs" experiment; check `level.dat experiments`). Migrating 1.x code to 2.x (verified against Microsoft's 2.0.0 overview):
- `runCommandAsync` removed -> `runCommand` (synchronous, wrap in try/catch).
- `world.beforeEvents.worldInitialize` -> `system.beforeEvents.startup`; `world.afterEvents.worldInitialize` -> `world.afterEvents.worldLoad`.
- type ids are always `minecraft:`-prefixed; promise/async changes - re-test form handling (`@minecraft/server-ui`).
Architecture: `scripts/main.js` imports each add-on's entry from its own sub-folder (relative imports stay valid), put the most fragile (HUD)
last: an exception while evaluating one module stops the modules after it. Never share globals; `globalThis.__sg_perf` is fine for a level flag.

## 3. Resource packs
Flatten the ACTIVE subpack over the pack root (subpack selection lives in `world_resource_packs.json`), drop unused subpacks, merge the colliding
JSON/lang files, delete dangling dependencies, activate exactly one RP. Do not copy UI overrides from FPS packs over a HUD pack (they collide).

## 4. FPS-booster techniques found in 15 packs (all resource-pack only)
- **Particles** (7 packs, up to 186 files): replace a particle JSON with a null emitter - `emitter_rate_manual max_particles 0` plus an immediate
  lifetime expression - so the effect is never emitted. "No Particles FPS" ships tiers: lite 47 files, balanced 103, max 187 (gameplay cues removed).
  Use balanced by default.
- **Shadows**: `shadows/global.json` with `minecraft:shadow_settings` `blocky_shadows`, texel size 16 (new client feature, harmless on old versions).
- **Fogs**: replaced fog definitions (visual only). **Textures**: tiny/blank textures lower VRAM but ruin custom art - skip. **Entity/animation/model
  tweaks**: xp orb and shield simplifications, tiny gain. **UI**: crosshair/HUD edits - conflicts with HUD packs. **Materials/shaders**: risky - skip.
- Server TPS is not helped by resource packs. TPS levers: functions scheduler (bedrock-commandblocks-to-functions), `sendcommandfeedback false`,
  `randomtickspeed`, fewer scripted `getEntities()` calls (filter by type/location/maxDistance; never every entity of every dimension every tick),
  write `nameTag` only when it changed, throttle loops by a measured TPS level, cull dropped items with a two-pass age tag (tag on pass 1, remove on pass 2).
  Janitor safety rule: only items/xp orbs/projectiles; never players, named, tagged, custom-namespace, armor stands, NPCs, frames.

## 5. Definition of done
check_pack_merge.py reports 0 problems; exactly the intended packs are listed in `world_*_packs.json`; the old pack folders are gone;
every changed file is listed for the user; untested-in-game risks (beta API drift, entity identifiers) are stated.
