# Workflows that chain the skills

Each recipe names the skills in the order to use them and what passes from one to the next. Follow the steps inside each skill; this page only says how they fit together. Before any recipe, ask the four questions in the main `SKILL.md`: edition, version, what exists, and where Claude runs.

## A. A new build for a Java world

1. `blockrap-design`: settle silhouette, palette and scale, and write the plan.
2. `blockrap-build`: turn the plan into a JSON blueprint, then `blockrap validate plan.json --target java` and `blockrap stats plan.json`.
3. Compile: `blockrap compile plan.json -o out --target java --zip`.
4. Hand over the datapack, the run command the tool prints, the install steps from the pack's `README.txt`, and a backup reminder.
5. Say what was checked (tests, not the game). Offer one or two variations.

## B. A new build for a Bedrock world

Same as A, with `--target bedrock` in both commands. The result is a behavior pack (`.mcpack`) that the player turns on for the world and runs with `/function`. For a large or detailed build, or one made from a picture, use recipe D instead.

## C. Build it live in a Java world

1. Do steps 1 to 3 of recipe A.
2. `blockrap-live`: set up RCON once, then the dry run, the backup and the live send, in that order.
3. Look at the result with the player and change the blueprint, not the world.

If Claude runs in a cloud sandbox it cannot reach the player's `localhost`. Write and validate the blueprint, then give the player the exact `blockrap send` commands to run on their own computer.

## D. A rich Bedrock build, or one made from a picture

1. `blockrap-bedrock-architect` alone. It has its own design notes, checks, preview image and delivery text.
2. It needs Python with numpy and Pillow. If they are missing and cannot be installed, fall back to recipe B and say what is lost.

## E. Make a Bedrock add-on, or fix one

1. `blockrap-bedrock-addon` for a new add-on or a bug in one. Read its list of silent-failure pitfalls first.
2. Several add-ons that clash, or a world that lags: the same skill. Its pages `skills/blockrap-bedrock-addon/references/merging.md` and `skills/blockrap-bedrock-addon/references/performance.md` cover merging and FPS or TPS.

## F. Clean up a world full of command blocks

1. Back up. Work on a copy of the world file, never on the original.
2. `blockrap-bedrock-world`: look inside the world and list what is there.
3. `blockrap-bedrock-commandblocks`: decide the scope with the player first, then convert.
4. Use `blockrap-bedrock-world` again to write the change, and run its verification so that only the intended keys differ.
5. Say that structure was verified and in-game behaviour was not.

## G. Bring Java builds into a Bedrock world or city

1. `blockrap-bedrock-import`: read the file, analyse it, translate the blocks, and report what was lost.
2. Many structures in one place, or a whole district: `blockrap-bedrock-city` for the layout and the checks.
3. `blockrap-bedrock-world` for any write to the world file. Back up first.

## H. Check something before you install or publish it

1. `blockrap-audit` on the skill, zip, plugin or repository.
2. Read what the scan flags. A clean report is not proof of safety.
3. Before publishing the user's own project, add the words that must not appear (a real name, a city, an old username) to a private list outside the repository and scan with it.

## I. A request that no skill covers

Say so in the first sentence. Help from general knowledge if you can, mark it as unchecked, and point to `docs/ROADMAP.md`. If the user will need it often, suggest writing a new skill: see `references/extending.md`.
