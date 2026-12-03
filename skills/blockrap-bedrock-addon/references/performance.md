# Frame rate (FPS) and tick rate (TPS)

Two different problems need two different tools. Ask which one the user means before you change anything.

| Problem | Where it lives | What helps |
|---|---|---|
| Low frame rate on a device | The client: particles, shadows, fog, textures, UI | A resource pack |
| Low tick rate, lag, rubber-banding | The server: scripts, functions, command blocks, entities | Fewer and cheaper commands and scripts |

**A resource pack does not help the tick rate.** Do not offer one for server lag.

The notes below come from reading existing FPS-booster packs. They were not benchmarked in the game: say "should help" and ask the user to compare before and after.

## Frame rate: resource-pack techniques

| Technique | How it works | Advice |
|---|---|---|
| Fewer particles | Replace a particle file with a null emitter: `emitter_rate_manual` with `max_particles` 0 and an immediate lifetime, so nothing is ever emitted. Packs ship tiers (light, balanced, maximum). | Use the balanced tier. The maximum tier also removes particles that act as gameplay cues. |
| Simpler shadows | A `shadows/global.json` file with `minecraft:shadow_settings` and blocky shadows at a texel size of 16. | Harmless on older versions, which ignore it. |
| Plainer fog | Replace the fog definitions. | Visual change only. |
| Smaller textures | Tiny or blank textures lower video memory. | Skip: it ruins custom art. |
| Entity and animation tweaks | For example simpler experience orbs and shields. | Small gain. |
| UI edits | Crosshair and HUD changes. | Skip when a HUD pack is installed: they collide. |
| Materials and shaders | Replacement materials. | Risky. Skip. |

## Tick rate: server levers

- Run continuous logic as functions on a scheduler instead of hundreds of command blocks: use the `blockrap-bedrock-commandblocks` skill.
- Set `sendcommandfeedback` to false, so commands run by functions do not print to players.
- Lower `randomtickspeed` only if the user does not rely on crops or growth.
- In scripts, call `getEntities()` with a filter (type, location, `maxDistance`). Never read every entity of every dimension on every tick.
- Write a `nameTag` only when it changed.
- Throttle loops by a measured tick-rate level instead of running them at full rate when the server is already slow.
- Clean up dropped items in two passes: tag an item on the first pass and remove it on the second, so fresh drops are never removed.

**Cleanup safety rule.** Remove only items, experience orbs and projectiles. Never remove players, named or tagged entities, entities in a custom namespace, armor stands, NPCs or item frames.

## Hand over

Name what you changed, say what you could not measure, and keep the original packs so the user can switch back.
