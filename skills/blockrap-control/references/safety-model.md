# Safety model of `blockrap send`

This page lists the risks of letting an AI assistant drive a game server, what the code does about each, and the test that checks it. The code is in `blockrap/rcon.py` and `blockrap/cli.py`; the tests are in `tests/test_rcon_cli.py` and `tests/test_blueprint.py`.

| Risk | What the tool does | Test |
|---|---|---|
| A blueprint smuggles extra commands in a block name | Block ids are matched against a strict pattern. Spaces outside a state list, semicolons, braces, line breaks, `..` and invisible characters are rejected. | `test_hostile_block_names_are_rejected` |
| The assistant (or a bug) sends an arbitrary command | There is no raw-command option. Only `fill` and `setblock`, built from a validated blueprint, are produced (in the Nether or the End they are wrapped in `execute in <dimension> run`). Each command must be one printable line of at most 1,446 bytes before it can be sent. | `test_commands_must_be_one_short_line`, `test_bad_commands_never_reach_the_server` |
| The password leaks | It comes from `BLOCKRAP_RCON_PASSWORD` or a hidden prompt. It is never a command-line argument, never printed and never part of an error message. | `test_wrong_password_fails_without_printing_it`, `test_wrong_password_never_leaks` |
| The password travels over the internet in clear text | Hosts other than loopback are refused before any network call. After connecting, the peer address is checked again, so a name that resolves somewhere else is also refused. `--allow-remote` is an explicit, loud opt-in. | `test_remote_host_is_refused`, `test_a_name_that_resolves_to_a_remote_address_is_refused` |
| A build is sent by accident | Without `--yes` the command only prints a dry run and never connects. | `test_dry_run_never_connects` |
| A build is far too large | The command count is capped (`--max-commands`, default 20,000 for `send`) and each fill is capped at the 32,768 block limit. | `test_max_commands`, `test_big_fill_is_split_under_the_fill_limit` |
| A hostile server stalls the client forever | Every socket read has a timeout, packet sizes are range-checked, and the number of unrelated packets the client will skip is capped. | `test_silence_times_out`, `test_strange_sizes_are_refused`, `test_flood_does_not_hang` |
| The wrong dimension is addressed | The dimension must be one of the three vanilla names. Anything else is rejected, including text that tries to add more command words. | `test_dimension_names` |

## What the tool cannot protect against

- Someone with the RCON password can run any command by other means. Keep the password and the port private.
- The blueprint can still delete a lot of terrain if its boxes are large. That is why there is a dry run and a backup step.
- RCON replies are matched by simple text rules. A game update that changes the wording of replies can make a success look like an error or the other way round. The command counts are then less reliable, so look at the world.
- The wire format is checked against a second, independently written fake server in the tests, **not** against a real Minecraft server. Please tell us if a real server behaves differently.
