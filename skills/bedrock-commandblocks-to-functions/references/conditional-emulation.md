# Emulating conditional chains without `execute store`
Keep two fake-player flags in one objective (`cb_f` previous-step success, `cb_g` this-step success). For each step:
1. If the step is conditional, run it only `if score cb_f cbx matches 1`.
2. Compute `cb_g` BEFORE the command changes state, with a pre-check that mirrors the command's success rule, then run the command, then `cb_f = cb_g`.

| previous command | success rule to pre-check |
|---|---|
| `execute if/unless entity ...` / `testfor` | the condition itself |
| `scoreboard players test @p obj min [max]` | `if score @s obj matches min..max` (as the selected player) |
| `scoreboard players add/remove/set @p ...` | the selector matches at least one entity |
| `tag @p add X` | a target exists that does NOT yet have the tag (remove: has it) |
| `clear @p item 0 n` | the player holds at least one matching item (count > 0) |
| `playsound/tellraw/title/say/w/give/spawnpoint/effect` | the selector matches a player |
| `kill`, `tp` | the selector matches |

Delays on chain blocks: keep a per-head step counter decremented every tick and compare to exact thresholds; such heads stay at interval 1.
A head with `TickDelay` D and Always Active: `execute unless score hN cbx matches 1.. run function hN` then `scoreboard players set hN cbx D`,
decrement by the sampling interval S (S must divide D; pick the largest of 5,4,2,1).
Edge-triggered impulse blocks: sample the sensor (`if block X Y Z <button> ["button_pressed_bit"=true]`), run on 0->1 with a latch score.
Level-triggered repeating blocks: run while pressed; repeat the call S times per sample if the effect is rate-sensitive.
Sensors: buttons (`button_pressed_bit`), pressure plates (`redstone_signal` > 0), redstone blocks (permanent power). A button powers the block it is
attached to, which then powers adjacent command blocks - look at the attached block, not only at the immediate neighbours.
