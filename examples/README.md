# Examples

Three small blueprints. They use only blocks that have the same id on Java and Bedrock, plus one block (bricks) that has a different id on each edition, to show how the `palette` handles that.

| File | What it builds | Where to stand | Commands |
|---|---|---|---|
| [cottage.json](cottage.json) | A 9 by 7 cottage with a stepped roof | At the south-west corner | 23 |
| [watchtower.json](watchtower.json) | A round stone tower with three floors and a parapet | At the centre | 55 |
| [dome.json](dome.json) | A glass dome, radius 12, on a stone floor, with a doorway on the south side | At the centre | 285 |

The files are exactly what `blockrap example NAME` prints. A test checks that, so they cannot drift.

## Try one

```bash
blockrap validate examples/cottage.json
blockrap stats examples/cottage.json
blockrap compile examples/cottage.json -o out --target java --zip
blockrap compile examples/cottage.json -o out --target bedrock --zip
```

Then follow the `README.txt` that `compile` puts inside each pack. In short:

1. **Back up your world.**
2. Java: put the datapack folder (or the `.zip`) into your world's `datapacks` folder and run `/reload`. Bedrock: open the `.mcpack` file and turn the pack on for your world.
3. Stand where the table above says, on flat ground, with cheats on.
4. Java: `/function blockrap:cottage`. Bedrock: `/function blockrap/cottage`.

The build appears relative to where you stand: x grows east, y grows up, z grows south.

## Builds from the community

Other people's blueprints live in [community/](community/README.md). Each one is checked by the tests for both editions. You can add yours: the guide there takes about ten minutes.

## Make your own

Copy one file, change the numbers, and run `blockrap validate` again. Every problem is listed at once, with a path such as `$.steps[3].to`. The full format is in [the blueprint reference](../skills/blockrap-build/references/blueprint-format.md), and [ten ready-made step patterns](../skills/blockrap-design/references/patterns.md) show common shapes.

These packs have been checked by unit tests. They have **not** been run inside the game yet. If you try one, please tell us what happened (see [CONTRIBUTING](../CONTRIBUTING.md)).
