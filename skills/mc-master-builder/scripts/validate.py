#!/usr/bin/env python3
"""Validate Bedrock .mcstructure files and behavior packs (.mcaddon/.mcpack/.zip) BEFORE giving them to the user.

    python validate.py build.mcstructure
    python validate.py pack.mcaddon          # also checks manifest + structure paths and prints the load commands
    python validate.py x.mcaddon --json

Rules come from the Bedrock Wiki '.mcstructure' page ("What happens if..."): the game refuses to load a structure when a
required tag is missing/wrong, block_indices is not exactly two equal-length lists of sx*sy*sz entries, etc.
Exit code 0 = no errors (warnings allowed), 1 = errors.
"""
import argparse
import io
import json
import re
import sys
import zipfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcb import nbt  # noqa: E402
from mcb.blocks import JAVA_TO_BEDROCK, AMBIGUOUS  # noqa: E402

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
NAME_RE = re.compile(r"^[a-z0-9_]+:[a-z0-9_./]+$")


def check_structure(data, label="structure"):
    errs, warns, info = [], [], {}
    try:
        name, root = nbt.loads(data)
    except Exception as e:  # noqa: BLE001
        return [f"{label}: not readable as uncompressed little-endian NBT ({e}). Is it gzip/big-endian (Java .nbt)?"], warns, info
    if name != "":
        warns.append(f"{label}: root tag name is {name!r} (Bedrock writes an empty name; usually harmless)")
    for key, typ in (("format_version", nbt.Int), ("size", nbt.IntList), ("structure", dict), ("structure_world_origin", nbt.IntList)):
        if key not in root:
            errs.append(f"{label}: missing required tag '{key}'")
        elif not isinstance(root[key], typ):
            errs.append(f"{label}: tag '{key}' has the wrong type ({type(root[key]).__name__})")
    if errs:
        return errs, warns, info
    if int(root["format_version"]) != 1:
        warns.append(f"{label}: format_version is {int(root['format_version'])} (game writes 1)")
    size = [int(v) for v in root["size"]]
    if len(size) != 3 or min(size) < 1:
        errs.append(f"{label}: bad size {size}")
        return errs, warns, info
    sx, sy, sz = size
    info["size"] = tuple(size)
    st = root["structure"]
    for key in ("block_indices", "entities", "palette"):
        if key not in st:
            errs.append(f"{label}: structure.{key} missing")
    if errs:
        return errs, warns, info
    bi = st["block_indices"]
    if not isinstance(bi, nbt.List) or len(bi) != 2:
        errs.append(f"{label}: block_indices must be a list of exactly 2 lists (found {len(bi) if hasattr(bi, '__len__') else '?'})")
        return errs, warns, info
    lay = []
    for k, layer in enumerate(bi):
        if not isinstance(layer, nbt.IntList):
            errs.append(f"{label}: block_indices[{k}] must be a list of ints")
            return errs, warns, info
        lay.append(layer.arr)
    if len(lay[0]) != len(lay[1]):
        errs.append(f"{label}: the two block_indices arrays differ in length ({len(lay[0])} vs {len(lay[1])})")
    if len(lay[0]) != sx * sy * sz:
        errs.append(f"{label}: block_indices has {len(lay[0])} entries but size {size} needs {sx * sy * sz}")
    pal_root = st["palette"]
    if "default" not in pal_root:
        errs.append(f"{label}: palette.default missing (the game would place no blocks)")
        return errs, warns, info
    d = pal_root["default"]
    if "block_palette" not in d or "block_position_data" not in d:
        errs.append(f"{label}: palette.default needs block_palette and block_position_data")
        return errs, warns, info
    pal = d["block_palette"]
    n = len(pal)
    info["palette"] = n
    if errs:
        return errs, warns, info
    primary = lay[0]
    if primary.size and (primary.max() >= n or primary.min() < -1):
        warns.append(f"{label}: some indices are outside the palette -> the game places AIR there")
    names = {}
    for i, e in enumerate(pal):
        nm = str(e.get("name", ""))
        if not NAME_RE.match(nm):
            errs.append(f"{label}: palette[{i}] has an invalid block id {nm!r}")
            continue
        short = nm.split(":", 1)[1]
        if nm.startswith("minecraft:"):
            if short in JAVA_TO_BEDROCK:
                errs.append(f"{label}: '{nm}' is a Java name; Bedrock id is minecraft:{JAVA_TO_BEDROCK[short]}")
            if short in AMBIGUOUS:
                warns.append(f"{label}: '{nm}': {AMBIGUOUS[short]}")
        if "states" not in e or "version" not in e:
            errs.append(f"{label}: palette[{i}] ({nm}) needs 'states' and 'version'")
        names[i] = nm
    used = np.unique(primary[primary >= 0]) if primary.size else []
    counts = {}
    flat = primary[primary >= 0]
    if flat.size:
        for i, c in zip(*np.unique(flat, return_counts=True)):
            nm = names.get(int(i), "?")
            counts[nm] = counts.get(nm, 0) + int(c)
    air = counts.get("minecraft:air", 0)
    info["blocks_non_air"] = int(sum(counts.values()) - air)
    info["void_cells"] = int((primary == -1).sum())
    info["top_blocks"] = sorted(((k, v) for k, v in counts.items() if k != "minecraft:air"), key=lambda kv: -kv[1])[:12]
    if info["blocks_non_air"] == 0:
        errs.append(f"{label}: structure contains no solid blocks")
    if sx > 64 or sz > 64 or sy > 384:
        warns.append(f"{label}: bigger than a Structure Block can save (about 64 wide/deep); files this size still load with "
                     f"/structure load - only editing/re-saving it with a Structure Block is limited")
    if len(used) and len(used) < n:
        warns.append(f"{label}: {n - len(used)} unused palette entries (harmless)")
    return errs, warns, info


def check_pack(path):
    errs, warns, infos, loads = [], [], [], []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        mans = [n for n in names if n.endswith("manifest.json")]
        if not mans:
            return ["no manifest.json in the archive"], warns, infos, loads
        for m in mans:
            try:
                man = json.loads(z.read(m))
            except Exception as e:  # noqa: BLE001
                errs.append(f"{m}: invalid JSON ({e})")
                continue
            base = m[: -len("manifest.json")]
            h = man.get("header", {})
            if man.get("format_version") != 2:
                warns.append(f"{m}: format_version is {man.get('format_version')} (2 recommended)")
            for k in ("name", "description", "uuid", "version", "min_engine_version"):
                if k not in h:
                    errs.append(f"{m}: header.{k} missing")
            if "uuid" in h and not UUID_RE.match(str(h["uuid"])):
                errs.append(f"{m}: header.uuid is not a valid lowercase UUID")
            if not (isinstance(h.get("version"), list) and len(h["version"]) == 3):
                errs.append(f"{m}: header.version must be [major, minor, patch]")
            mods = man.get("modules", [])
            if not mods:
                errs.append(f"{m}: no modules")
            for mod in mods:
                if mod.get("type") not in ("data", "script", "resources"):
                    errs.append(f"{m}: unknown module type {mod.get('type')!r}")
                if not UUID_RE.match(str(mod.get("uuid", ""))):
                    errs.append(f"{m}: module uuid invalid")
                if mod.get("uuid") == h.get("uuid"):
                    errs.append(f"{m}: module uuid must differ from header uuid")
            if any(mod.get("type") == "data" for mod in mods) is False:
                warns.append(f"{m}: structures need a 'data' module (behavior pack)")
            for n in names:
                if n.startswith(base + "structures/") and n.endswith(".mcstructure"):
                    rel = n[len(base + "structures/"):]
                    parts = rel[:-len(".mcstructure")].split("/")
                    if len(parts) == 1:
                        warns.append(f"{n}: directly in structures/ -> namespace 'mystructure' ({'mystructure:' + parts[0]})")
                        ident = f"mystructure:{parts[0]}"
                    else:
                        ident = f"{parts[0]}:{'/'.join(parts[1:])}"
                    if rel != rel.lower():
                        errs.append(f"{n}: structure file/folder names must be lowercase")
                    if re.search(r"[^a-z0-9_./]", rel):
                        errs.append(f"{n}: use only a-z 0-9 _ in structure paths")
                    e, w, inf = check_structure(z.read(n), n)
                    errs += e
                    warns += w
                    inf["id"] = ident
                    infos.append(inf)
                    sz = inf.get("size")
                    if sz:
                        cmd = f"/structure load {ident} ~ ~ ~"
                        fn = f"{base}functions/{ident.split(':')[0]}/place_{ident.split(':', 1)[1]}.mcfunction"
                        if fn in names:   # the pack's own shortcut knows the intended ground offset
                            for line in z.read(fn).decode().splitlines():
                                if line.startswith("structure load"):
                                    cmd = "/" + line
                        loads.append(f"{cmd}     (size {sz[0]}x{sz[1]}x{sz[2]})")
    return errs, warns, infos, loads


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    p = Path(a.path)
    if p.suffix.lower() in (".mcaddon", ".mcpack", ".zip"):
        errs, warns, infos, loads = check_pack(p)
    else:
        e, w, inf = check_structure(p.read_bytes(), p.name)
        errs, warns, infos, loads = e, w, [inf], ([f"size {inf['size']}"] if "size" in inf else [])
    if a.json:
        print(json.dumps({"errors": errs, "warnings": warns, "structures": infos, "load": loads}, indent=2, default=str))
    else:
        for inf in infos:
            if inf:
                print(f"- {inf.get('id', p.name)}: size {inf.get('size')}, {inf.get('blocks_non_air', 0)} blocks, "
                      f"{inf.get('palette', 0)} palette entries")
                for nm, c in inf.get("top_blocks", [])[:8]:
                    print(f"    {nm:40s} {c}")
        for w in warns:
            print("WARN ", w)
        for e in errs:
            print("ERROR", e)
        if loads:
            print("Load in game:")
            for l in loads:
                print("  ", l)
        print("RESULT:", "FAILED" if errs else "OK")
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
