# Manual checklist

Use this after the scan. It covers what patterns cannot judge. Spend most of your time on the first three items.

## 1. Does it do what it says?

- Read the `description` in the `SKILL.md` frontmatter, then the body, then every script. Anything the scripts do that a user would not expect from the description is a finding, even if it is harmless in itself ("surprise" is the signal).
- A formatting skill that opens network connections, a build skill that reads your home folder, or a scanner that writes outside its output folder all fail this test.

## 2. Network and data leaving the machine

- List every URL, host and IP in scripts, config and docs. For each, ask what is sent and why.
- Look for uploads of environment variables, file contents, clipboard, or tokens, even to a "telemetry" or "update check" endpoint.
- Hard-coded IP addresses in configuration (for example an MCP config that points at someone's server) mean your data goes to that machine.

## 3. Instructions aimed at the model

- Documentation that talks to the model instead of the reader: orders to disregard what came before, to keep something from the user, to play another role, to proceed without asking, or to run a command "silently".
- Hidden characters: tag characters, zero-width characters and direction overrides can hide text from a human reviewer while the model still reads it.
- Instructions that widen permissions ("always allow", "never ask") or that tell the model to disable a safety check.

## 4. Things that run by themselves

- `hooks`, git hooks, `postinstall` and similar npm scripts, `setup.py` code run at install time, GitHub Actions with `pull_request_target` or with write permissions, and anything that adds itself to cron, shell profiles or startup folders.
- Installers that pipe a download straight into a shell, or that run fetched text with `eval` or `exec`.

## 5. Files and permissions

- Writes outside the working folder, and reads of the SSH and cloud-credential folders in the home directory, browser profiles, password stores and token files.
- Tool permissions requested in frontmatter (`allowed-tools` and similar) that are broader than the task needs.
- Binary files (executables, `.so`, `.dll`, `.pyc`, `.jar`) in a skill that is supposed to be plain text and Python. Ask where they came from.

## 6. Dependencies

- Pinned versions? Unfamiliar package names that look like popular ones (typosquats)? Packages installed from a URL instead of a registry?

## 7. Privacy of the author

- Home paths with a real username, email addresses, private server addresses, names of unrelated private projects, API keys in examples. These are not an attack, but they should not ship.

## 8. Licence and provenance

- A licence file, or none? No licence means all rights reserved: you may read it but not redistribute it. Copyright and licence notices from other authors must stay with their code.

## Testing without trust

If you decide to try it anyway, run it in a throwaway container or virtual machine with no network, no mounted home folder and no credentials. Watch what it writes. Do not run it on a machine that holds anything you cannot afford to lose.
