"""Command line interface: blockrap validate | stats | compile | structure | example | send | audit."""
from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .blueprint import Blueprint, BlueprintError, load
from .emit import (FILL_LIMIT, EmitOptions, compile_commands, edition_warnings, normalize_dimension, stats)
from .examples import EXAMPLES, example_json
from .packs import (LEGACY_FORMATS, MODERN_FORMATS, NS_RE, PackOptions, make_zip, render_pack, run_command, write_files)
from .rcon import Rcon, RconError, run_commands
from .structure import DATA_VERSION, FORMATS, place_command, render

PASSWORD_ENV = "BLOCKRAP_RCON_PASSWORD"


def _eprint(*a: object) -> None:
    print(*a, file=sys.stderr)


def _emit_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--coords", choices=("relative", "absolute"), default="relative",
                   help="relative = ~ coordinates, the build appears where you stand (default)")
    p.add_argument("--origin", nargs=3, type=int, metavar=("X", "Y", "Z"), default=[0, 0, 0],
                   help="corner of the build for absolute coordinates")
    p.add_argument("--max-volume", type=int, default=FILL_LIMIT, help="largest region per fill command (max %d)" % FILL_LIMIT)
    p.add_argument("--max-commands", type=int, default=100_000, help="stop if the build needs more commands than this")


def _opts(a: argparse.Namespace, target: str, dimension: Optional[str] = None) -> EmitOptions:
    return EmitOptions(target=target, coords=a.coords, origin=tuple(a.origin), max_volume=a.max_volume,  # type: ignore[arg-type]
                       max_commands=a.max_commands, dimension=dimension)


def cmd_validate(a: argparse.Namespace) -> int:
    bp = load(a.blueprint)
    targets = ("java", "bedrock") if a.target == "both" else (a.target,)
    for t in targets:
        cmds = compile_commands(bp, _opts(a, t))
        print("OK  %-9s %s: %d operations -> %d commands" % (t, bp.name, len(bp.ops), len(cmds)))
        for w in edition_warnings(bp, t):
            _eprint("warning (%s): %s" % (t, w))
    for w in bp.warnings:
        _eprint("warning: %s" % w)
    return 0


def cmd_stats(a: argparse.Namespace) -> int:
    bp = load(a.blueprint)
    s = stats(bp)
    print("name:             %s" % s["name"])
    print("operations:       %s" % s["operations"])
    print("block placements: %s" % s["block_placements"])
    print("size (x, y, z):   %s" % (s["size"],))
    if s["min"] is not None:
        print("from -> to:       %s -> %s" % (s["min"], s["max"]))
    for t in ("java", "bedrock"):
        print("commands (%s): %d" % (t, len(compile_commands(bp, _opts(a, t)))))
    print("blocks used (by palette name):")
    for k, v in s["blocks"].items():  # type: ignore[union-attr]
        print("  %-28s %d" % (k, v))
    return 0


def cmd_example(a: argparse.Namespace) -> int:
    if a.list or not a.name:
        print("\n".join(sorted(EXAMPLES)))
        return 0
    if a.name not in EXAMPLES:
        _eprint("error: unknown example %r. Try: %s" % (a.name, ", ".join(sorted(EXAMPLES))))
        return 2
    sys.stdout.write(example_json(a.name))
    return 0


def cmd_compile(a: argparse.Namespace) -> int:
    bp = load(a.blueprint)
    legacy = a.legacy_folder
    base = LEGACY_FORMATS if legacy else MODERN_FORMATS
    cmds = compile_commands(bp, _opts(a, a.target))
    pk = PackOptions(
        target=a.target, name=bp.name, slug=bp.slug, namespace=a.namespace,
        description=a.description or bp.description, part_size=a.part_size, spread=a.spread,
        pack_format=a.pack_format if a.pack_format is not None else base[0],
        min_format=a.min_format if a.min_format is not None else base[1],
        max_format=a.max_format if a.max_format is not None else base[2],
        legacy_folder=legacy, min_engine=tuple(a.min_engine),  # type: ignore[arg-type]
        uuid_seed=a.uuid_seed, random_uuids=a.random_uuids,
    )
    files, pack_warns = render_pack(cmds, pk, coords_absolute=(a.coords == "absolute"))
    folder = "%s_datapack" % bp.slug if a.target == "java" else "%s_bp" % bp.slug
    dest = Path(a.out) / folder
    write_files(files, dest, force=a.force)
    print("Wrote %d commands in %d file(s): %s" % (len(cmds), len(files), dest))
    if a.zip:
        zpath = Path(a.out) / ("%s_datapack.zip" % bp.slug if a.target == "java" else "%s.mcpack" % bp.slug)
        make_zip(files, zpath)
        print("Wrote archive:        %s" % zpath)
    print("In the game run:      %s" % run_command(pk))
    for w in edition_warnings(bp, a.target) + pack_warns + bp.warnings:
        _eprint("warning: %s" % w)
    return 0


def cmd_structure(a: argparse.Namespace) -> int:
    bp = load(a.blueprint)
    if not NS_RE.fullmatch(a.namespace):
        raise BlueprintError(["namespace must be 1-32 characters: a-z 0-9 _ . -"])
    data, vox, warns = render(bp, a.format, a.data_version)
    dest = Path(a.out) / ("%s.%s" % (bp.slug, a.format))
    if dest.exists() and not a.force:
        raise BlueprintError(["%s already exists; use --force to replace it" % dest])
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    sx, sy, sz = vox.size
    print("Wrote structure:      %s (%d x %d x %d, %d blocks)" % (dest, sx, sy, sz, vox.block_count()))
    if a.format == "nbt":
        print("Copy it to:           <world>/generated/%s/structures/%s.nbt (before you open the world)"
              % (a.namespace, bp.slug))
        print("In the game run:      %s" % place_command(vox, "%s:%s" % (a.namespace, bp.slug)))
    else:
        print("Copy it to:           the WorldEdit schematics folder (config/worldedit/schematics)")
        print("In the game run:      //schem load %s   then   //paste" % bp.slug)
    for w in edition_warnings(bp, "java") + warns + bp.warnings:
        _eprint("warning: %s" % w)
    return 0


def cmd_send(a: argparse.Namespace) -> int:
    bp = load(a.blueprint)
    dim = normalize_dimension(a.dimension)
    a.coords = "absolute"
    cmds = compile_commands(bp, _opts(a, "java", dimension=dim))
    print("%s: %d commands for the %s at origin %s" % (bp.name, len(cmds), dim, tuple(a.origin)))
    for w in edition_warnings(bp, "java") + bp.warnings:
        _eprint("warning: %s" % w)
    if not a.yes:
        print("Dry run. The first commands would be:")
        for c in cmds[:5]:
            print("  " + c)
        print("Nothing was sent. Back up the world, then add --yes to send.")
        return 0
    password = os.environ.get(PASSWORD_ENV)
    if not password:
        if sys.stdin.isatty():
            password = getpass.getpass("RCON password (not shown): ")
        else:
            raise RconError("set %s in your shell; the password is never taken from the command line" % PASSWORD_ENV)
    with Rcon(a.host, a.port, password, timeout=a.timeout, allow_remote=a.allow_remote) as rc:
        counts, errors = run_commands(cmds, rc, delay=a.delay,
                                      progress=lambda i, n: print("  sent %d/%d" % (i, n)))
    print("Done: %d ok, %d unchanged, %d errors" % (counts["ok"], counts["noop"], counts["error"]))
    for e in errors:
        _eprint("error: " + e)
    if counts["error"]:
        _eprint("Hint: fill and setblock only work in chunks that are loaded. Stand near the build area and try again.")
    return 1 if counts["error"] else 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="blockrap", description=__doc__)
    ap.add_argument("--version", action="version", version="blockrap " + __version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("validate", help="check a blueprint and report problems")
    p.add_argument("blueprint")
    p.add_argument("--target", choices=("java", "bedrock", "both"), default="both")
    _emit_args(p)
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("stats", help="show size, block counts and command counts")
    p.add_argument("blueprint")
    _emit_args(p)
    p.set_defaults(func=cmd_stats)

    p = sub.add_parser("example", help="print an example blueprint (JSON)")
    p.add_argument("name", nargs="?")
    p.add_argument("--list", action="store_true")
    p.set_defaults(func=cmd_example)

    p = sub.add_parser("compile", help="write a Java datapack or a Bedrock behavior pack")
    p.add_argument("blueprint")
    p.add_argument("-o", "--out", required=True, help="output folder (a new subfolder is created inside)")
    p.add_argument("--target", choices=("java", "bedrock"), default="java")
    p.add_argument("--namespace", default="blockrap")
    p.add_argument("--description", default="")
    p.add_argument("--part-size", type=int, default=8_000, help="commands per function file")
    p.add_argument("--spread", type=int, default=0, metavar="N",
                   help="Java only: run N commands per tick (needs --coords absolute)")
    p.add_argument("--legacy-folder", action="store_true", help="Java 1.20.x: use the old 'functions' folder name")
    p.add_argument("--pack-format", type=int)
    p.add_argument("--min-format", type=int)
    p.add_argument("--max-format", type=int)
    p.add_argument("--min-engine", nargs=3, type=int, metavar=("A", "B", "C"), default=[1, 21, 0],
                   help="Bedrock min_engine_version")
    p.add_argument("--uuid-seed", help="Bedrock: derive the pack UUIDs from this text")
    p.add_argument("--random-uuids", action="store_true", help="Bedrock: random UUIDs (not reproducible)")
    p.add_argument("--zip", action="store_true", help="also write a .zip (Java) or .mcpack (Bedrock)")
    p.add_argument("--force", action="store_true", help="write into a folder that already has files")
    _emit_args(p)
    p.set_defaults(func=cmd_compile)

    p = sub.add_parser("structure", help="Java only: write a structure file (.nbt or .schem)")
    p.add_argument("blueprint")
    p.add_argument("-o", "--out", required=True, help="output folder (the file is named after the build)")
    p.add_argument("--format", choices=FORMATS, default="nbt",
                   help="nbt = vanilla structure file (default); schem = Sponge schematic for WorldEdit")
    p.add_argument("--namespace", default="blockrap", help="nbt: the namespace in the structure name")
    p.add_argument("--data-version", type=int, default=DATA_VERSION,
                   help="game data version written in the file (default %d = Java 1.21)" % DATA_VERSION)
    p.add_argument("--force", action="store_true", help="replace a file that already exists")
    p.set_defaults(func=cmd_structure)

    p = sub.add_parser("send", help="Java only: build live on a local server through RCON")
    p.add_argument("blueprint")
    p.add_argument("--origin", nargs=3, type=int, metavar=("X", "Y", "Z"), required=True)
    p.add_argument("--dimension", default="overworld", help="overworld, nether or end")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=25575)
    p.add_argument("--timeout", type=float, default=5.0)
    p.add_argument("--delay", type=float, default=0.0, help="seconds to wait between commands")
    p.add_argument("--max-volume", type=int, default=FILL_LIMIT)
    p.add_argument("--max-commands", type=int, default=20_000)
    p.add_argument("--yes", action="store_true", help="really send (without it, only a dry run is shown)")
    p.add_argument("--allow-remote", action="store_true", help="allow a non-local host (RCON is NOT encrypted)")
    p.set_defaults(func=cmd_send)

    # Listed here so it shows up in --help; main() hands the real work to blockrap.audit.
    sub.add_parser("audit", add_help=False,
                   help="scan skills, plugins or zip files for safety and privacy problems (blockrap audit --help)")
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "audit":
        # Everything after the word "audit" goes to the audit tool unchanged (it has its own options).
        from .audit.__main__ import main as audit_main
        return int(audit_main(argv[1:]))
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except BlueprintError as exc:
        for e in exc.errors:
            _eprint("error: " + e)
        return 1
    except RconError as exc:
        _eprint("rcon error: %s" % exc)
        return 1
    except OSError as exc:
        _eprint("error: %s" % (exc.strerror or exc))
        return 1
    except KeyboardInterrupt:
        _eprint("stopped")
        return 130


if __name__ == "__main__":
    sys.exit(main())
