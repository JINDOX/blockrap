# Verified API Patterns

Concrete, confirmed-correct code shapes for things that come up in almost every script-driven add-on. "Confirmed" means checked against official Microsoft documentation and/or official example code, not inferred from a single tutorial. When in doubt about something NOT listed here, verify it the same way before relying on it - see the note at the end of this file.

## Forms (`@minecraft/server-ui`)

Classic positional style - confirmed still shown working in current official documentation examples:

```js
import { ActionFormData, ModalFormData, MessageFormData } from "@minecraft/server-ui";

new ActionFormData()
  .title("Title")
  .body("Body text")
  .button("First button")
  .button("Second button")
  .show(player)
  .then((response) => {
    if (response.canceled) return;
    // response.selection is the button's index
  });

new ModalFormData()
  .title("Title")
  .textField("Label", "placeholder text", "default value")   // 3rd arg optional
  .toggle("Label", true)                                       // default optional
  .slider("Label", 0, 100, 5, 50)                                // min, max, step, default
  .dropdown("Label", ["Option A", "Option B"], 0)                 // options array, default index
  .show(player)
  .then((response) => {
    if (response.canceled) return;
    const [textValue, toggleValue, sliderValue, dropdownIndex] = response.formValues;
    // ^ order MUST match the .textField/.toggle/.slider/.dropdown call order exactly
  });

new MessageFormData()
  .title("Confirm")
  .body("Are you sure?")
  .button1("Cancel")
  .button2("Confirm")
  .show(player)
  .then((response) => {
    if (response.canceled) return;
    // response.selection: 0 = button1, 1 = button2
  });
```

`@minecraft/server-ui` 2.x introduced an object-parameter style for some of these with different argument shapes - if you're targeting 2.x deliberately, verify the current signature for that specific version rather than assuming either style; don't mix a 1.x-style call against a 2.x-only dependency declaration.

## Dynamic properties (persistence)

No registration step needed in current versions - call directly:

```js
// World-scoped
world.setDynamicProperty("yourprefix:config", JSON.stringify(configObject));
const raw = world.getDynamicProperty("yourprefix:config"); // string | number | boolean | Vector3 | undefined
world.setDynamicProperty("yourprefix:config", undefined); // removes it

// Player-scoped (per-entity)
player.setDynamicProperty("yourprefix:nickname", "SomeName");
const nickname = player.getDynamicProperty("yourprefix:nickname");
```

Always guard parsing: `typeof raw === "string"` before `JSON.parse(raw)`, and wrap the parse in try/catch, falling back to a default value - a corrupted or missing value should never throw uncaught.

## Scoreboard (persistent per-player or global counters)

```js
if (!world.scoreboard.getObjective("yourprefix_kills")) {
  world.scoreboard.addObjective("yourprefix_kills", "yourprefix_kills");
}
const obj = world.scoreboard.getObjective("yourprefix_kills");
obj.addScore(player, 1);           // player (Entity) accepted directly
obj.setScore(player, 0);
const value = obj.getScore(player) ?? 0;   // getScore can return undefined if never set

// Listing/sorting all entries (e.g. for a leaderboard), including offline players:
const rows = obj.getScores()
  .map((entry) => ({ name: entry.participant?.displayName ?? "?", score: entry.score }))
  .sort((a, b) => b.score - a.score);
```

## Common events

```js
world.afterEvents.playerSpawn.subscribe(({ player, initialSpawn }) => {
  if (!initialSpawn) return; // fires on every respawn too, not just joining
});

world.afterEvents.playerLeave.subscribe(({ playerId, playerName }) => {
  // NO live Player object here - see pitfalls.md §5 if you need their state
});

world.beforeEvents.itemUse.subscribe((data) => {
  // data.source (Player), data.itemStack
  // restricted execution context - defer UI/writes:
  if (data.itemStack.typeId === "yourprefix:menu_item") {
    system.run(() => showMainMenu(data.source));
  }
});

world.beforeEvents.chatSend.subscribe((event) => {
  // event.sender (Player), event.message (string), event.cancel (writable)
  // needs Beta APIs regardless of module version - see pitfalls.md §1
  // event.cancel = true and world.sendMessage()/player.sendMessage() are
  // both fine called directly here per official examples.
});
```

## Giving an item

```js
import { ItemStack } from "@minecraft/server";

const inventory = player.getComponent("inventory"); // no "minecraft:" prefix on this string
if (inventory && inventory.container) {
  const leftover = inventory.container.addItem(new ItemStack("minecraft:diamond", 5));
  if (leftover !== undefined) {
    // inventory couldn't fully fit it - handle gracefully (don't charge currency
    // for an item that wasn't actually delivered)
  }
}
```

## Status effects

```js
player.addEffect("speed", 300, { amplifier: 0, showParticles: false });
// duration is in TICKS (20/sec), not seconds. Re-apply periodically with a
// duration longer than your refresh interval for a "continuously granted"
// feel - don't reapply every single tick.
```

## Custom slash command

```js
import { system, CommandPermissionLevel, CustomCommandStatus } from "@minecraft/server";

system.beforeEvents.startup.subscribe((init) => {
  init.customCommandRegistry.registerCommand(
    {
      name: "yourprefix:yourcommand",   // must be namespaced
      description: "What it does",
      permissionLevel: CommandPermissionLevel.Any
    },
    (origin) => {
      const player = origin.sourceEntity;
      if (player) system.run(() => doSomething(player));
      return { status: CustomCommandStatus.Success };
    }
  );
});
// Needs Beta APIs regardless of module version - see pitfalls.md §1. Wrap in
// safeStartup().
```

## Item icon chain (see pitfalls.md §2 for why each piece matters)

```jsonc
// BP: items/your_item.item.json
{
  "format_version": "1.20.80",
  "minecraft:item": {
    "description": { "identifier": "yourprefix:menu" },
    "components": {
      "minecraft:icon": "yourprefix_menu_icon",
      "minecraft:hand_equipped": true,
      "minecraft:max_stack_size": 1,
      "minecraft:display_name": { "value": "Your Item Name" }
    }
  }
}
```
```jsonc
// RP: textures/item_texture.json
{
  "resource_pack_name": "your_pack",
  "texture_name": "atlas.items",
  "texture_data": {
    "yourprefix_menu_icon": { "textures": "textures/items/your_icon_file" }
  }
}
```
`textures/items/your_icon_file.png` must actually exist in the RP.

## Custom HUD panel (see pitfalls.md §3 for the anchor/alpha traps)

```jsonc
// RP: ui/hud_screen.json - action-bar channel version (keeps /title free)
{
  "namespace": "hud",
  "hud_actionbar_text": {
    "type": "image",
    "size": ["100%c + 12px", "100%c + 6px"],
    "anchor_from": "right_middle",
    "anchor_to": "right_middle",
    "offset": [-25, 0],
    "texture": "textures/ui/hud_tip_text_background",
    "alpha": "@hud.anim_actionbar_text_background_alpha_out",
    "controls": [
      {
        "your_label": {
          "type": "label",
          "anchor_from": "center",
          "anchor_to": "center",
          "text_alignment": "left",
          "color": "$tool_tip_text",
          "layer": 31,
          "text": "$actionbar_text",
          "shadow": true,
          "localize": false,
          "alpha": "@hud.anim_actionbar_text_alpha_out"
        }
      }
    ]
  }
}
```
```js
// BP script side
player.onScreenDisplay.setActionBar(text);   // drives $actionbar_text above
// or, if using the title channel instead (occupies /title, see pitfalls.md §3):
player.onScreenDisplay.setTitle(text, { fadeInDuration: 0, fadeOutDuration: 0, stayDuration: 30 });
```

## If you need something not listed here

Verify it against current official documentation (`learn.microsoft.com/minecraft/creator`) before relying on it, preferring pages that show actual example code over ones that only list a type signature - a worked example is much more reliable evidence of what genuinely works than a signature listing, since signatures can be technically accurate but still mask an execution-context restriction (like the `beforeEvent` "restricted mode" issue) that only shows up in practice. If official docs are ambiguous or you can't find the specific case, cross-check a community reference (e.g. wiki.bedrock.dev) as a second source before committing to an assumption - and if you're extending an EXISTING add-on, check whether it already uses the API you need somewhere, since a call pattern already working in that exact codebase is stronger evidence than a fresh doc lookup.
