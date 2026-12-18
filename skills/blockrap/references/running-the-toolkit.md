# Running the toolkit

The build skills use one command, `blockrap`. It is plain Python (3.9 or newer) with no packages to install. This page covers the three ways to run it, and what to do when none works.

Check first: `python3 --version`. On Windows the command is often `python` or `py -3`.

## 1. Installed

The user cloned the repository and installed it once:

```bash
git clone https://github.com/jindox/blockrap
cd blockrap
python3 -m pip install .
blockrap --version
```

After that `blockrap` works from any folder. If pip refuses to install into a system-managed Python, use a virtual environment (`python3 -m venv .venv`, then activate it) or use way 2, which needs no installation.

## 2. Run from the repository folder

The toolkit is the `blockrap/` folder at the root of the repository, next to `skills/`. Put that root on the module path and run it as a module from the folder where the files should be written:

```bash
PYTHONPATH=/path/to/repository python3 -m blockrap --version
```

On Windows PowerShell:

```powershell
$env:PYTHONPATH = "C:\path\to\repository"
python -m blockrap --version
```

On Windows `cmd`: `set PYTHONPATH=C:\path\to\repository`, then `python -m blockrap --version`.

Any sub-command works the same way after `-m blockrap`: `validate`, `stats`, `example`, `compile`, `structure`, `send` and `audit`.

## 3. Installed as a Claude Code plugin

A plugin install copies the whole repository into Claude Code's own plugin folder, so the toolkit is there too. The repository root is the folder two levels above this skill's folder. Claude Code prints the skill's folder when it loads the skill, on the line that starts with "Base directory for this skill". Use way 2 with that root.

Do not write generated files into the plugin folder: an update replaces it. Write them in the user's working folder, for example with `-o out`.

## When none of them works

- Only some skill folders were copied, so there is no `blockrap/` folder at all: ask the user to clone the repository (way 1). Do not download code from any other place and run it.
- There is no shell (for example in a chat window): write the blueprint, show it, and give the user the exact commands to run on their own computer. Say that you have not run them.
- Python is older than 3.9: ask the user to update Python. Do not rewrite the toolkit for an old version.

## Where the files go

Blueprints, packs and reports belong in the user's working folder. Keep them out of the repository folder unless the user is working on the repository itself, and never put passwords, server addresses or world files in a blueprint, a pack or a report.
