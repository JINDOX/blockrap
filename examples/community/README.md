# Community blueprints

Share a build with everyone. A community blueprint is one small JSON file in this folder. A pull request that adds one is welcome, and it is one of the easiest ways to make your first contribution: you do not need to write any code.

The first file, [stone-bridge.json](stone-bridge.json), is a starting point. Copy it and change it.

## How to add yours

1. Copy `stone-bridge.json` and give the copy a new name: lower-case words joined by hyphens, ending in `.json`. For example `my-lighthouse.json`.
2. Change `name`, `description` and `steps`. The `description` must say **where to stand**, because a build appears relative to the player. Write "Stand at ..." as the other examples do.
3. Check your file. This checks it for Java and for Bedrock at the same time. Replace the file name with yours:

   ```bash
   blockrap validate examples/community/stone-bridge.json
   blockrap stats examples/community/stone-bridge.json
   ```

4. Run the project tests (`python3 -m unittest discover -s tests -t .`). A test opens every file in this folder and checks the rules below.
5. Open a pull request. In it, say which edition and version you tried it in, if you did. See [the verification log](../../docs/VERIFIED.md) for how to share what you saw in the game.

## Rules

- **Your own work.** Design the build yourself. Do not copy a build from a map, a video, a website or another project. If an AI assistant helped, say so in the pull request.
- **One file, JSON only.** This folder holds `.json` files and this guide, nothing else. No scripts, no images, no archives.
- **Both editions.** The file must pass `blockrap validate` for Java and for Bedrock. Use blocks that have the same id on both editions, or give each edition its own id in the `palette` (the [blueprint format](../../skills/blockrap-build/references/blueprint-format.md) shows how).
- **Size.** At most 100,000 bytes. Small and clear is better than huge.
- **A good name.** Letters, digits, spaces, `_`, `.` and `-`. Two files must not have names that become the same pack name.
- **No personal data.** No real names, home-folder paths, server addresses or passwords, not even in a note. Keys that start with an underscore (`_note`) are ignored by the tool, but they are still public.
- **Licence.** By opening a pull request you agree that your file is released under the [MIT licence](../../LICENSE) of this project.

## What happens next

The checks run on your pull request. When they pass, a maintainer reads the file and merges it, or asks for a change. You keep the credit: your commit stays in the history under your name.
