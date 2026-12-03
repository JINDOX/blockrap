# Verified Pitfalls

Every item here caused an actual broken build during real add-on development - not a hypothetical. Each includes *why* it breaks, not just the fix, because the why is what generalizes to variants you haven't hit yet.

## §1. Beta-gated APIs: two different traps, easy to conflate

**Trap A - the module version itself.** A manifest dependency like `"@minecraft/server": "2.9.0-beta"` requires the world's "Beta APIs" (Additional Modding Capabilities) experimental toggle to be on, full stop, regardless of whether the underlying capability has since stabilized. If you see `-beta` in a dependency version string anywhere - your own manifest or a reference add-on you're comparing against - that add-on needs the toggle.

Fix: pin to the plain (non-`-beta`) stable line, e.g. `"@minecraft/server": "1.19.0"` paired with `"@minecraft/server-ui": "1.3.0"` (confirmed compatible peers - server-ui 1.3.0 declares a peer requirement of server >= 1.3.0, and 1.19.0 satisfies that). This lets an add-on load and its script run with zero experimental toggles required.

**Trap B - the sneaky one: a stable module version doesn't make every API in it beta-free.** Specific classes/events can be experimental-only independent of the module's own version number. Confirmed examples:
- `world.beforeEvents.chatSend` - requesting the official docs' *stable* view for `ChatSendBeforeEvent` redirects to the *experimental* view. There is no stable variant. This is true even with `@minecraft/server` pinned to a plain stable version like 1.19.0.
- Custom command registration (`system.beforeEvents.startup` + `customCommandRegistry.registerCommand`) - same situation.

If a capability touches chat interception or registers a new slash command, assume it needs the toggle and verify before you build a feature that depends on it working unconditionally.

**The consequence that matters most:** calling a beta-gated API when the toggle is off doesn't fail gracefully - `world.beforeEvents.chatSend` is simply `undefined`, so `.subscribe(...)` throws a TypeError. If that call sits unguarded in a file's top-level, synchronous startup code, the exception can stop *every registration after it in that file* - not just the beta-gated feature. A menu item that stops opening the menu, or a HUD that stops updating, can both be downstream symptoms of an unrelated beta-gated call failing earlier in the same startup sequence. See §8 for the fix.

## §2. `minecraft:icon` deprecated shape - the invisible item trap

`"minecraft:icon": {"texture": "some_name"}` is a deprecated component shape. Officially deprecated does not mean "still works with a warning" here - it silently fails to resolve to any texture, so the item renders with no icon at all: not a placeholder, not an error, just blank/invisible in inventory and in hand.

The current, correct shapes are either the bare string `"minecraft:icon": "shortname"` or the nested `"minecraft:icon": {"textures": {"default": "shortname"}}` (note plural `textures`).

**A second, easy-to-miss mistake compounds this one:** the shortname string is NOT automatically matched to any vanilla item's texture just because it sounds like one - `"golden_sword"` looks like it should obviously resolve to the vanilla golden sword texture, but it does not unless that exact key happens to also be defined in a currently-active pack's `item_texture.json`. Since you generally can't verify or rely on exactly what shortname keys vanilla's own resource pack internally uses, the reliable fix is to make the icon fully self-contained: draw or source your own small texture, place it in your resource pack, define its shortname explicitly in your own `item_texture.json`, and reference that. This removes any dependency on an assumption about vanilla's internals.

```jsonc
// item_texture.json
{
  "resource_pack_name": "your_pack_name",
  "texture_name": "atlas.items",
  "texture_data": {
    "your_namespace_icon": { "textures": "textures/items/your_icon_file" }
  }
}
```
```jsonc
// the item's component
"minecraft:icon": "your_namespace_icon"
```

Related deprecated component: `minecraft:render_offsets` (controls held-item pose/transform) is also deprecated, historically also toggle-gated, and its real schema is a nested per-hand/per-perspective rotation-position-scale object - not a simple vanilla-item-name string some tutorials suggest. Skip it; `minecraft:hand_equipped: true` alone still gives a reasonable 3D held-item render without it.

## §3. Custom JSON UI: anchor values, and where the anchor has to live

**Invalid anchor value.** The complete, real set of `anchor_from`/`anchor_to` values is exactly these 9: `top_left`, `top_middle`, `top_right`, `left_middle`, `center`, `right_middle`, `bottom_left`, `bottom_middle`, `bottom_right`. `"center_middle"` is a plausible-sounding string that isn't one of them and fails with no warning - whatever visual result you get from that failure mode looks like a positioning bug, not a typo, so it's easy to chase the wrong cause.

**Anchor placement matters more than the value.** When overriding a named vanilla UI control (to build a persistent on-screen HUD panel, for example), the anchor MUST be set directly on the outermost control you're overriding - not on some inner child wrapped inside it. A structure like:
```
"hud_actionbar_text": {           // <- anchor goes HERE
  "type": "panel",
  "controls": [{ "my_inner_panel": { "anchor_from": "right_middle", ... } }]  // <- NOT here
}
```
positions incorrectly (typically ending up wherever the *un-anchored outer control's* default/inherited slot happens to be, which for a control that vanilla normally centers - like a title or action bar - tends to visually land near the center of the screen) even though the inner child's own anchor value is completely correct. The fix is to put the anchor directly on the control whose *name* you're overriding, not on a nested child.

**Persistent HUD panel technique and its channel choice.** Bedrock has no scripted equivalent of Java's scoreboard sidebar. The common technique is overriding a vanilla HUD text control's position/background via resource-pack JSON UI, then repeatedly setting its text via script. Two controls are commonly hijacked for this: `hud_title_text` (driven by `onScreenDisplay.setTitle()`) and `hud_actionbar_text` (driven by `onScreenDisplay.setActionBar()`). Whichever one you override is unavailable for its normal purpose while your HUD is showing - overriding `hud_title_text` means any other `/title` usage gets overwritten by your refresh cycle; overriding `hud_actionbar_text` instead leaves `/title` free but costs you the action bar. Pick based on what the add-on actually needs freed up, and say so explicitly in a comment, because it's a real trade-off either way, not a bug to "solve."

**Alpha/visibility on a hijacked action-bar control.** A static `"alpha": 1` on an overridden `hud_actionbar_text` can prevent it from rendering at all rather than just changing its opacity - the vanilla fade-in/out animation bindings (`@hud.anim_actionbar_text_alpha_out` and `@hud.anim_actionbar_text_background_alpha_out` for the label and its background respectively) appear to be part of what actually triggers the control to become visible when new text arrives, not merely a cosmetic fade. Keep those animation bindings rather than replacing them with a fixed number; if flicker between refreshes is a concern, solve it by refreshing more often (comfortably faster than the vanilla fade-out completes) rather than by removing the binding.

## §4. Form field ordering (`ModalFormData`)

`response.formValues` is a plain positional array - it has no field names. The N-th value corresponds to the N-th `.textField()`/`.toggle()`/`.dropdown()`/`.slider()` call in the chain that built the form, full stop. Two failure patterns:

- **Destructuring the wrong count or wrong order.** `const [a, b, c] = response.formValues` when the form actually built 4 fields silently drops one value and shifts everything after the mismatch by one slot - a slider's number can land in a boolean variable with no error, just wrong (and often not obviously wrong) behavior afterward.
- **Conditionally adding a field** (e.g. an extra `.textField()` only `if` some condition is true) makes the total field count vary, which makes `formValues` indices mean different things depending on runtime state - very easy to get wrong and hard to notice in testing if you don't happen to trigger the conditional branch. Prefer a fixed field count; if you need to show conditional context to the user, put it in the form's title/description text instead, or precede the `ModalFormData` with an `ActionFormData` confirmation step.

The classic positional call style (`.textField(label, placeholder, defaultValue)`, `.toggle(label, defaultValue)`, `.dropdown(label, options, defaultIndex)`, `.slider(label, min, max, step, defaultValue)`) is still shown working in current official documentation examples - don't assume you must migrate to a newer object-parameter style; verify against `references/verified-apis.md` and the actual module version you're targeting before changing a working pattern.

**Mechanical check, every time:** for every `ModalFormData` in the codebase, count the field-building calls and count the destructured variables, and confirm they match. Do this with a script across the whole file once there's more than a couple of forms - it's cheap to check and expensive to debug after the fact, since a mismatch produces silently wrong data, not a crash.

`ActionFormData` button-driven `switch`/`if` chains are a different, safer situation - `response.selection` is just an index, so a *conditionally-added button* is fine as long as the handler logic accounts for the actual current button count (e.g. checking a boolean before interpreting a specific index as "the conditional button" rather than assuming a fixed index always means the same thing).

## §5. Verified event/property names (don't re-derive these from memory)

Cross-checked against official documentation and/or official example code during real development:

| Event | Key properties | Notes |
|---|---|---|
| `world.beforeEvents.chatSend` | `sender` (Player), `message` (string), `cancel` (writable bool) | No stable variant - see §1. `event.cancel = true` and `world.sendMessage()`/`player.sendMessage()` both work called directly inside this handler per official examples - no `system.run()` wrapping needed for those two calls specifically (unlike e.g. `runCommand`, which does need deferring inside a before-event). |
| `world.afterEvents.playerBreakBlock` / `playerPlaceBlock` | `.player` | |
| `world.afterEvents.itemUse` | `.source` (not `.player`) | |
| `world.afterEvents.buttonPush` | `.source` (Entity, optional - may not be a player) | |
| `world.afterEvents.leverAction` | `.player` | |
| `world.afterEvents.entityDie` | `.deadEntity`, `.damageSource.damagingEntity` (optional) | |
| `world.afterEvents.entityHitEntity` / `entityHitBlock` | `.damagingEntity` | |
| `world.afterEvents.playerSpawn` | `.player`, `.initialSpawn` (bool - true only on the very first spawn after joining) | |
| `world.afterEvents.playerLeave` | `.playerId`, `.playerName` ONLY - no live `Player` object | The Player is already invalid by the time this fires; you cannot call `.hasTag()`, read dynamic properties, etc. on anything here. If you need per-player data at leave time, cache it (a plain in-memory `Map`, updated whenever it changes while the player is still valid) and read the cache once here. |
| `world.beforeEvents.itemUse` | `.source`, `.itemStack` | Runs in a restricted context - UI-opening calls like `ActionFormData().show()` should be deferred with `system.run(() => ...)` from inside this handler. |

`world.scoreboard`'s `addScore`/`setScore`/`getScore` accept either an `Entity`/`Player` object directly OR a `ScoreboardIdentity` as the participant argument - both are valid per official examples; passing the `Player` directly is not a mistake.

`player.getComponent("inventory")` (no `minecraft:` namespace prefix on this specific string) returns the inventory component; `.container.addItem(new ItemStack(itemId, amount))` adds an item and returns the *leftover* `ItemStack` if it didn't fully fit (not `undefined` on success and something-truthy on total failure - check for `undefined` specifically to mean "fully added," and handle a non-undefined return by refunding/not charging rather than silently losing the difference).

`player.addEffect(effectType, durationInTicks, { amplifier, showParticles })` - duration is TICKS, not seconds (20 ticks/sec). For an effect that should feel continuous while some condition holds (e.g. "granted by a rank"), re-apply periodically with a duration comfortably longer than the refresh gap, rather than either a one-shot short duration or unnecessarily reapplying every tick.

## §6. Performance patterns that look fine in a code review and cause real stutter

**Per-tick writes for data that rarely changes.** Rewriting a value - a nametag is the concrete example that's bitten this before - inside `system.runInterval(fn, 1)` (every single tick, forever, for the whole session) when the underlying data only actually changes occasionally (a rank being assigned) is pure waste at 20 writes/second/player for the entire lifetime of the world. Make this event-driven instead: update only when the source data actually changes (an assignment, a settings save, a spawn event), never on an unconditional timer. If something must be periodic (an expiring status effect, entity counts), pick the coarsest interval that still looks correct, not the tightest one you can get away with.

**Redundant per-player work inside a per-player loop.** If a HUD/status refresh loop iterates online players and calls a per-player builder function, anything inside that function whose value is identical for every player in the same refresh cycle (the total online count, a shared settings/list read from a dynamic property) should be computed *once outside the loop* and passed in, not recomputed inside the per-player function every single time. This scales linearly with player count for zero benefit - cheap to fix, and the fix (compute once, pass down) doesn't change behavior at all, just cost.

## §7. Manifest and packaging

- `format_version: 2` for `manifest.json` remains current and correct for typical add-ons; there's no need to chase a newer format version without a specific reason.
- Both packs' `header.uuid` must be unique from each other and from anything else that might be installed at the same time; the BP's `dependencies` array must list the RP's `header.uuid` (and vice versa) so the game pairs them, with matching `version` arrays.
- **Updating something the person already has vs. shipping something new that should coexist are different operations with different UUID handling.** Same UUIDs + a higher `version` array = a normal in-place update (what "fix my add-on" almost always means). Fresh UUIDs on all 4 (BP header, BP module, RP header, RP module) = a genuinely distinct add-on that can be installed alongside the old one without conflict (what "make this a new one that won't clash" means) - but note that fresh pack UUIDs alone don't prevent data collisions if the *item identifiers, dynamic-property keys, and scoreboard objective names* are unchanged and both add-ons end up active in the same world at once; rename the namespace prefix too if true independence is the goal.
- A `.mcaddon` is a zip with the BP and RP folders (each containing its own `manifest.json` at that folder's root) at the top level of the archive. Verify the actual zip contents with `unzip -l` before considering packaging done - a build script bug that zips the wrong directory, or leaves a stray empty folder in, is easy to miss otherwise.
- Dynamic properties (`world.setDynamicProperty`/`player.setDynamicProperty` and their `get` counterparts) need no pre-registration step in current versions - call them directly. (Older tutorials describing a `DynamicPropertiesDefinition`/`registerWorldDynamicProperties` registration step are describing a since-removed requirement from early API versions.)

## §8. The `safeStartup` defensive pattern

Given §1's consequence (one unguarded throw in top-level synchronous startup code can silently cancel every registration after it in that file), wrap every top-level registration call in a shared helper:

```js
function safeStartup(name, fn) {
  try {
    fn();
  } catch (error) {
    console.warn(`[YourAddonName] ${name} failed to start: ${error}`);
  }
}

safeStartup("stat tracking", registerStatTracking);
safeStartup("chat formatting", registerChatFormatting); // may need Beta APIs - see §1
safeStartup("menu item handler", () => {
  world.beforeEvents.itemUse.subscribe((data) => { /* ... */ });
});
```

This turns "one experimental API being unavailable breaks the entire add-on" into "one feature cleanly doesn't activate, with a clear log line explaining why, while everything else works normally." It costs nothing when everything succeeds, and it's the single highest-leverage defensive habit for an add-on that uses any API whose availability might vary by world settings.

Apply the same per-item isolation inside loops that touch multiple independent things (e.g. refreshing several players' HUD, or applying several rank effects) - one player's failure (e.g. they disconnected mid-loop) shouldn't stop the loop from finishing everyone else.

## §9. Diagnosing "it doesn't work" reports

In rough order of value:
1. Ask for the **Content Log** output (Settings > Creator > Content Log GUI, enabled before loading the world). This shows the actual thrown error, often naming the exact file/line/missing key. This ends more debugging sessions than any other single step.
2. Confirm **both packs are active** for the world, not just imported. A behavior-pack-only or resource-pack-only activation is a common, easy-to-miss cause that looks identical to a code bug from the outside.
3. Re-check identifiers are byte-identical everywhere they're referenced (an item ID typo'd differently in the BP item file vs. a script vs. `item_texture.json` fails silently in exactly the way a real bug does).
4. Re-run every mechanical check from the main SKILL.md workflow step 7, even on files that weren't part of the most recent change - don't assume the newest edit is necessarily the cause.
5. For a report that's specific to what one particular player sees (their own message, their own screen) versus what others see, consider client-side display behavior (e.g. a local echo of a just-sent chat message) before concluding the server-side logic must be wrong - verify with a second player/device if possible.
