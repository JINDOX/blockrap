"""Turn a validated Blueprint into command lines for one edition."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from .blueprint import Blueprint, BlueprintError, Fill, Place, resolve
from .geometry import split_box

TARGETS = ("java", "bedrock")
FILL_LIMIT = 32_768

# Block ids that differ between the editions. Bare ids from the wrong edition load as
# "update" blocks or air, so we warn. Only unambiguous pairs are listed here.
JAVA_TO_BEDROCK: Dict[str, str] = {
    "bricks": "brick_block",
    "oak_door": "wooden_door",
    "oak_trapdoor": "trapdoor",
    "oak_fence": "fence",
    "oak_fence_gate": "fence_gate",
    "oak_button": "wooden_button",
    "oak_pressure_plate": "wooden_pressure_plate",
    "dirt_path": "grass_path",
    "cobweb": "web",
    "lily_pad": "waterlily",
    "jack_o_lantern": "lit_pumpkin",
    "nether_bricks": "nether_brick",
    "red_nether_bricks": "red_nether_brick",
    "end_stone_bricks": "end_bricks",
    "end_stone_brick_stairs": "end_brick_stairs",
}
BEDROCK_TO_JAVA = {v: k for k, v in JAVA_TO_BEDROCK.items()}

_DIMENSIONS = {
    "overworld": "minecraft:overworld", "minecraft:overworld": "minecraft:overworld",
    "nether": "minecraft:the_nether", "the_nether": "minecraft:the_nether", "minecraft:the_nether": "minecraft:the_nether",
    "end": "minecraft:the_end", "the_end": "minecraft:the_end", "minecraft:the_end": "minecraft:the_end",
}


def normalize_dimension(name: str) -> str:
    found = _DIMENSIONS.get(name.strip().lower())
    if found is None:
        raise BlueprintError(["dimension must be overworld, nether or end"])
    return found


@dataclass(frozen=True)
class EmitOptions:
    target: str = "java"
    coords: str = "relative"                 # relative (~) or absolute
    origin: Tuple[int, int, int] = (0, 0, 0)  # used by absolute coordinates
    max_volume: int = FILL_LIMIT
    max_commands: int = 100_000
    dimension: Optional[str] = None          # Java only; needs absolute coordinates


def check_options(opts: EmitOptions) -> None:
    errs: List[str] = []
    if opts.target not in TARGETS:
        errs.append("target must be 'java' or 'bedrock'")
    if opts.coords not in ("relative", "absolute"):
        errs.append("coords must be 'relative' or 'absolute'")
    if not (1 <= opts.max_volume <= FILL_LIMIT):
        errs.append("max volume must be from 1 to %d" % FILL_LIMIT)
    if opts.max_commands < 1:
        errs.append("max commands must be at least 1")
    if opts.dimension is not None:
        if opts.target != "java":
            errs.append("a dimension can only be set for the java target")
        if opts.coords != "absolute":
            errs.append("a dimension needs absolute coordinates (use --origin)")
    if any(abs(n) > 30_000_000 for n in opts.origin):
        errs.append("origin must be within the world border (+/-30,000,000)")
    if errs:
        raise BlueprintError(errs)


def _coord(v: int, axis: int, opts: EmitOptions) -> str:
    if opts.coords == "relative":
        return "~" if v == 0 else "~%d" % v
    return str(opts.origin[axis] + v)


def _pos(x: int, y: int, z: int, opts: EmitOptions) -> str:
    return "%s %s %s" % (_coord(x, 0, opts), _coord(y, 1, opts), _coord(z, 2, opts))


def compile_commands(bp: Blueprint, opts: EmitOptions) -> List[str]:
    """Return the command lines (no leading slash). Large fills are split under the limit."""
    check_options(opts)
    prefix = "execute in %s run " % opts.dimension if opts.dimension else ""
    out: List[str] = []
    for op in bp.ops:
        blk = resolve(bp.palette, op.block, opts.target)
        if isinstance(op, Place):
            out.append("%ssetblock %s %s" % (prefix, _pos(op.at[0], op.at[1], op.at[2], opts), blk))
        else:
            tail = ""
            if op.replace is not None:
                tail = " replace " + resolve(bp.palette, op.replace, opts.target)
            elif op.keep:
                tail = " keep"
            for part in split_box(op.box, opts.max_volume):
                out.append("%sfill %s %s %s%s" % (
                    prefix, _pos(part.x1, part.y1, part.z1, opts), _pos(part.x2, part.y2, part.z2, opts), blk, tail))
        if len(out) > opts.max_commands:
            raise BlueprintError(["this needs more than %d commands; make the build smaller or raise --max-commands"
                                  % opts.max_commands])
    return out


def _used_refs(bp: Blueprint) -> List[str]:
    seen: Dict[str, None] = {}
    for op in bp.ops:
        seen[op.block] = None
        if isinstance(op, Fill) and op.replace is not None:
            seen[op.replace] = None
    return list(seen)


def edition_warnings(bp: Blueprint, target: str) -> List[str]:
    """Hints about block names that probably belong to the other edition."""
    warns: List[str] = []
    for ref in _used_refs(bp):
        try:
            text = resolve(bp.palette, ref, target)
        except BlueprintError:
            continue
        head = text.split("[", 1)[0].strip()
        ident = head.split(":")[-1]
        label = ref if ref in bp.palette else text
        if target == "bedrock":
            if ident in JAVA_TO_BEDROCK:
                warns.append("%s: '%s' is the Java name; on Bedrock it is '%s' (use a per-edition palette entry)"
                             % (label, ident, JAVA_TO_BEDROCK[ident]))
            if ident == "stone_stairs":
                warns.append("%s: 'stone_stairs' is COBBLESTONE stairs on Bedrock; stone stairs are 'normal_stone_stairs'" % label)
            if re.search(r"\[[^\]\"]*=[^\]\"]*\]", text):
                warns.append("%s: looks like Java block-state syntax; Bedrock uses [\"state\"=value]" % label)
        else:
            if ident in BEDROCK_TO_JAVA:
                warns.append("%s: '%s' is the Bedrock name; on Java it is '%s' (use a per-edition palette entry)"
                             % (label, ident, BEDROCK_TO_JAVA[ident]))
            if '"' in text:
                warns.append("%s: looks like Bedrock block-state syntax; Java uses [state=value]" % label)
    return warns


def stats(bp: Blueprint) -> Dict[str, object]:
    """Counts and size of the build (placements counts every block a step paints)."""
    usage: Dict[str, int] = {}
    placements = 0
    lo = [10 ** 9] * 3
    hi = [-10 ** 9] * 3
    for op in bp.ops:
        if isinstance(op, Place):
            n, a, b = 1, op.at, op.at
        else:
            n = op.box.volume()
            a, b = (op.box.x1, op.box.y1, op.box.z1), (op.box.x2, op.box.y2, op.box.z2)
        placements += n
        usage[op.block] = usage.get(op.block, 0) + n
        for i in range(3):
            lo[i] = min(lo[i], a[i])
            hi[i] = max(hi[i], b[i])
    size = tuple(hi[i] - lo[i] + 1 for i in range(3)) if bp.ops else (0, 0, 0)
    return {
        "name": bp.name,
        "operations": len(bp.ops),
        "block_placements": placements,
        "min": tuple(lo) if bp.ops else None,
        "max": tuple(hi) if bp.ops else None,
        "size": size,
        "blocks": dict(sorted(usage.items(), key=lambda kv: -kv[1])),
    }
