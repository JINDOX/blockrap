# Security policy

## Report a problem privately

Please report security problems **privately**. On the repository page, open **Security** and choose **Report a vulnerability** (GitHub's private vulnerability reporting). Do not open a public issue or pull request for a vulnerability, and do not post exploit details in discussions.

Please include:

- what you found and why it matters;
- the smallest example that shows it (a blueprint, an archive, a command line);
- the output of `blockrap --version`, your operating system and your Python version.

This is a small volunteer project. We answer as soon as we can and we will tell you what we decide. We are happy to credit you in the release notes; tell us if you would rather stay unnamed.

## Supported versions

Only the latest release and the `main` branch. The project is in alpha.

## What counts as a security problem

| Area | Examples |
|---|---|
| Blueprint parsing | A blueprint that makes Blockrap write a command it should not, or write outside the output folder. |
| Pack writing | Path traversal, symbolic-link tricks, or overwriting files that are not part of the pack. |
| RCON client | Leaking the password, connecting to a non-local host without `--allow-remote`, hanging for ever on a hostile server, or sending anything other than commands built from a blueprint. |
| Audit tool | An archive or file that makes the scanner run code, write to disk, hang, or use unbounded memory; or a report that prints a secret in full. |
| Automation | A workflow setting that could expose the repository's access token or run untrusted code with write permission. |

These are **not** security problems, but we still welcome them as normal issues: a rule that misses something or raises a false alarm, a bug in the game itself, and a vulnerability inside someone else's skill that the audit tool found.

## What the project does to stay safe

- **No runtime dependencies.** `pip install .` installs only this package.
- **Blueprints are data.** They are validated against strict patterns and limits and are never executed.
- **No shell and no web requests.** The package does not start processes. Its only network code is the RCON client, and it talks to your own computer (`127.0.0.1`) unless you pass `--allow-remote`.
- **Passwords stay out of sight.** The RCON password comes from an environment variable or a hidden prompt, never from the command line, and it is never printed.
- **Archives are never extracted by the scanner.** They are read in memory, and traversal paths, symbolic links and zip bombs are refused.
- **Every one of these has tests.** The list is in [`skills/blockrap-control/references/safety-model.md`](skills/blockrap-control/references/safety-model.md).
- **Careful automation.** The GitHub workflow uses a read-only token and actions pinned to full commit hashes. See [docs/PRIVACY-AND-ACCOUNT-SECURITY.md](docs/PRIVACY-AND-ACCOUNT-SECURITY.md).

## Using it safely

- Treat the RCON password like a key to your server. Never share it, and keep the port closed to the internet.
- Back up your world before you run any pack or live build.
- Packs are plain text. Open the `.mcfunction` files and read them if you do not trust the source.
- A clean `blockrap audit` report is not proof that something is safe. Read what you install.
