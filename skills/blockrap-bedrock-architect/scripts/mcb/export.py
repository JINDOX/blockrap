"""Exporters: .mcstructure, behavior-pack zip (.mcaddon/.mcpack) and a .mcfunction fallback.

File-format facts (Bedrock Wiki '.mcstructure', checked Nov 2026):
* uncompressed LITTLE-endian NBT, unnamed root compound
* block_indices = 2 lists (primary, secondary/waterlog) of EQUAL length = sx*sy*sz, order: x outer, y, z inner
* index -1 = void (keeps the existing world block), an index outside the palette places air
* BP/structures/<namespace>/<name>.mcstructure  ->  identifier  <namespace>:<name>
"""
import io
import json
import re
import uuid
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np

from . import nbt
from .nbt import Compound, List, IntList, Int, String
from .blocks import AIR, TRANSLATED

BLOCK_VERSION = 18168865  # 1.21.60.33 - the value Bedrock 1.26.30 itself saves (Bedrock Wiki). Override if needed.
MAX_FILL = 32768          # /fill and /clone volume limit


def slug(s, default="build"):
    s = re.sub(r"[^a-z0-9_]+", "_", str(s).lower()).strip("_")
    return s or default


# ------------------------------------------------------------------------------------ .mcstructure
def build_bytes(b, air="clear", version=BLOCK_VERSION, connect_states=False):
    """Serialise a Build -> (bytes, info). air='clear': empty cells become AIR (site is cleared inside the box);
    air='keep': empty cells are void (-1) so existing terrain/buildings are preserved."""
    if air not in ("clear", "keep"):
        raise ValueError("air must be 'clear' or 'keep'")
    c = b.cropped()
    c.finalize(connect_states)
    g = c.grid.copy()
    if air == "clear":
        g[g == -1] = c._idx(AIR)
    used = np.unique(g[g >= 0])
    remap = np.full(len(c.palette) + 1, -1, dtype=np.int32)
    remap[used] = np.arange(len(used), dtype=np.int32)
    flat = remap[g.ravel(order="C")]  # -1 -> remap[-1] == -1 (sentinel slot)
    pal = [c.palette[int(i)] for i in used]
    sx, sy, sz = c.size

    bpd = Compound()
    for (x, y, z), data in c.block_entities.items():
        idx = (x * sy + y) * sz + z
        bpd[str(idx)] = Compound({"block_entity_data": Compound(data)})

    default = Compound()
    default["block_palette"] = List([p.to_nbt(version) for p in pal], elem=nbt.COMPOUND)
    default["block_position_data"] = bpd
    structure = Compound()
    structure["block_indices"] = List([IntList(flat), IntList(np.full(flat.shape, -1, dtype=np.int32))], elem=nbt.LIST)
    structure["entities"] = List([], elem=nbt.COMPOUND)
    structure["palette"] = Compound({"default": default})
    root = Compound()
    root["format_version"] = Int(1)
    root["size"] = List([Int(sx), Int(sy), Int(sz)], elem=nbt.INT)
    root["structure"] = structure
    root["structure_world_origin"] = List([Int(0), Int(0), Int(0)], elem=nbt.INT)
    data = nbt.dumps(root)
    info = {
        "size": (sx, sy, sz),
        "blocks": int((flat >= 0).sum()),
        "palette": len(pal),
        "bytes": len(data),
        "air": air,
        "translated_names": dict(TRANSLATED),
    }
    return data, info


def write_mcstructure(b, path, air="clear", version=BLOCK_VERSION, connect_states=False):
    data, info = build_bytes(b, air, version, connect_states)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    info["path"] = str(p)
    return info


# ------------------------------------------------------------------------------------ pack
def _manifest(pack_name, description, version, min_engine, seed):
    # The uuid seeds are part of the pack ids. A pack that is built again from the same seed gets the same
    # uuid, so the game replaces the old copy (with a higher version) instead of listing a second pack.
    return {
        "format_version": 2,
        "header": {
            "name": pack_name,
            "description": description,
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"blockrap/{seed}/header")),
            "version": list(version),
            "min_engine_version": list(min_engine),
        },
        "modules": [{
            "type": "data",
            "description": "Structures",
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"blockrap/{seed}/data")),
            "version": list(version),
        }],
        "metadata": {"authors": ["Blockrap"]},
    }


def _icon_png(first_build, size=256):
    try:
        from PIL import Image
        from .preview import render_iso
        buf = io.BytesIO()
        if first_build is not None:
            tmp = io.BytesIO()
            img = render_iso(first_build, None, max_px=size - 24)
            canvas = Image.new("RGB", (size, size), (40, 52, 70))
            img.thumbnail((size - 24, size - 24))
            canvas.paste(img, ((size - img.width) // 2, (size - img.height) // 2), img if img.mode == "RGBA" else None)
            canvas.save(buf, "PNG")
        else:
            Image.new("RGB", (size, size), (60, 120, 60)).save(buf, "PNG")
        return buf.getvalue()
    except Exception:
        return None


def make_pack(structures, out_path, pack_name, namespace=None, description="", version=(1, 0, 0),
              min_engine=(1, 21, 0), kind="mcaddon", air="clear", functions=True, icon=True, connect_states=False,
              ground=0):
    """Create an importable behavior pack containing the given structures.
    structures: {name: Build | path to .mcstructure | raw bytes}.
    kind: 'mcaddon' (zip with one pack folder) or 'mcpack' (zip with manifest at the root).
    ground: number of layers of the build that should sit BELOW the player's feet when placed with the shortcut
    commands/functions (use 1 when layer y=0 is the ground/foundation so it replaces the block you stand on).
    Returns dict with the file path and the exact /structure load commands."""
    ns = slug(namespace or pack_name)
    ys = "~" if not ground else f"~-{int(ground)}"
    folder = f"{slug(pack_name)}_BP"
    prefix = f"{folder}/" if kind == "mcaddon" else ""
    files = {}
    commands = []
    first_build = None
    for raw_name, src in structures.items():
        name = slug(raw_name)
        if hasattr(src, "grid"):
            data, info = build_bytes(src, air, connect_states=connect_states)
            first_build = first_build or src
            size = info["size"]
        else:
            data = Path(src).read_bytes() if isinstance(src, (str, Path)) else bytes(src)
            _, root = nbt.loads(data)
            size = tuple(int(v) for v in root["size"])
        files[f"{prefix}structures/{ns}/{name}.mcstructure"] = data
        ident = f"{ns}:{name}"
        commands.append({"name": name, "id": ident, "size": size,
                         "load": f"/structure load {ident} ~ {ys} ~",
                         "load_centered": f"/structure load {ident} ~-{size[0] // 2} {ys} ~-{size[2] // 2}"})
        if functions:
            files[f"{prefix}functions/{ns}/place_{name}.mcfunction"] = (
                f"# Stand where the NORTH-WEST bottom corner should be, then run: /function {ns}/place_{name}\n"
                f"structure load {ident} ~ {ys} ~\n").encode()
            files[f"{prefix}functions/{ns}/place_{name}_centered.mcfunction"] = (
                f"# Stand where the CENTRE should be, then run: /function {ns}/place_{name}_centered\n"
                f"structure load {ident} ~-{size[0] // 2} {ys} ~-{size[2] // 2}\n").encode()
    man = _manifest(pack_name, description or f"{pack_name} - generated structures", version, min_engine, f"{ns}/{pack_name}")
    files[f"{prefix}manifest.json"] = json.dumps(man, indent=2).encode()
    if icon:
        png = _icon_png(first_build)
        if png:
            files[f"{prefix}pack_icon.png"] = png
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return {"path": str(out), "kind": kind, "namespace": ns, "structures": commands, "pack_uuid": man["header"]["uuid"]}


# ------------------------------------------------------------------------------------ mcfunction fallback
def _merge(items, key_of, coord_of, make):
    g = defaultdict(list)
    for it in items:
        g[key_of(it)].append(coord_of(it))
    out = []
    for key, cs in g.items():
        cs.sort()
        s = p = cs[0]
        for c in cs[1:]:
            if c == p + 1:
                p = c
                continue
            out.append(make(key, s, p))
            s = p = c
        out.append(make(key, s, p))
    return out


def boxes_from_grid(grid):
    """Greedy box merging -> [(x0,x1,y0,y1,z0,z1,idx)] covering all non-void cells."""
    sx, sy, sz = grid.shape
    rows = grid.reshape(-1, sz)
    ext = np.concatenate([np.full((rows.shape[0], 1), -2, rows.dtype), rows, np.full((rows.shape[0], 1), -2, rows.dtype)], axis=1)
    d = ext[:, 1:] != ext[:, :-1]
    r, j = np.nonzero(d)
    same = r[:-1] == r[1:]
    starts, ends, rr = j[:-1][same], j[1:][same] - 1, r[:-1][same]
    vals = rows[rr, starts]
    keep = vals >= 0
    starts, ends, rr, vals = starts[keep], ends[keep], rr[keep], vals[keep]
    runs = list(zip((rr // sy).tolist(), (rr % sy).tolist(), starts.tolist(), ends.tolist(), vals.tolist()))
    rects = _merge(runs, lambda t: (t[0], t[2], t[3], t[4]), lambda t: t[1],
                   lambda k, a, b: (k[0], a, b, k[1], k[2], k[3]))  # (x,y0,y1,z0,z1,idx)
    return _merge(rects, lambda t: (t[1], t[2], t[3], t[4], t[5]), lambda t: t[0],
                  lambda k, a, b: (a, b, k[0], k[1], k[2], k[3], k[4]))


def _split(box):
    x0, x1, y0, y1, z0, z1, i = box
    vol = (x1 - x0 + 1) * (y1 - y0 + 1) * (z1 - z0 + 1)
    if vol <= MAX_FILL:
        return [box]
    spans = [(x1 - x0, 0), (y1 - y0, 1), (z1 - z0, 2)]
    _, ax = max(spans)
    lo = [x0, y0, z0]
    hi = [x1, y1, z1]
    mid = (lo[ax] + hi[ax]) // 2
    a = list(hi); a[ax] = mid
    c = list(lo); c[ax] = mid + 1
    return _split((lo[0], a[0], lo[1], a[1], lo[2], a[2], i)) + _split((c[0], hi[0], c[1], hi[1], c[2], hi[2], i))


def _block_text(b):
    if not b.states:
        return b.name
    parts = []
    for k, v in sorted(b.states.items()):
        vv = "true" if v is True else "false" if v is False else str(v) if isinstance(v, int) else f'"{v}"'
        parts.append(f'"{k}"={vv}')
    return f'{b.name} [{",".join(parts)}]'


def _rel(v):
    return "~" if v == 0 else f"~{v}"


def to_mcfunction(b, out_dir, namespace, name, origin=(0, 0, 0), max_cmds=7000, air="clear", connect_states=False):
    """Write functions/<ns>/<name>.mcfunction (master) + functions/<ns>/<name>/part_NNN.mcfunction under out_dir.
    Run with  /function <ns>/<name>  - the build's north-west-bottom corner lands at the player + origin offset."""
    c = b.cropped()
    c.finalize(connect_states)
    g = c.grid.copy()
    if air == "clear":
        g[g == -1] = c._idx(AIR)
    air_i = c._pmap.get(AIR, -999)
    boxes = []
    for bx in boxes_from_grid(g):
        boxes.extend(_split(bx))
    boxes.sort(key=lambda t: (t[6] != air_i, t[2], t[0], t[4]))
    ox, oy, oz = origin
    cmds = []
    for x0, x1, y0, y1, z0, z1, i in boxes:
        bt = _block_text(c.palette[i])
        if (x0, y0, z0) == (x1, y1, z1):
            cmds.append(f"setblock {_rel(x0 + ox)} {_rel(y0 + oy)} {_rel(z0 + oz)} {bt}")
        else:
            cmds.append(f"fill {_rel(x0 + ox)} {_rel(y0 + oy)} {_rel(z0 + oz)} {_rel(x1 + ox)} {_rel(y1 + oy)} {_rel(z1 + oz)} {bt}")
    ns, nm = slug(namespace), slug(name)
    base = Path(out_dir) / "functions" / ns
    (base / nm).mkdir(parents=True, exist_ok=True)
    parts = [cmds[i:i + max_cmds] for i in range(0, len(cmds), max_cmds)] or [[]]
    master = [f"# {nm}: stand at the north-west bottom corner (offset {origin}) and run /function {ns}/{nm}",
              "# if it stops early: /gamerule maxcommandchainlength 100000"]
    for n, part in enumerate(parts, 1):
        fn = f"part_{n:03d}"
        (base / nm / f"{fn}.mcfunction").write_text("\n".join(part) + "\n")
        master.append(f"function {ns}/{nm}/{fn}")
    (base / f"{nm}.mcfunction").write_text("\n".join(master) + "\n")
    return {"commands": len(cmds), "parts": len(parts), "function": f"/function {ns}/{nm}", "size": c.size}


def make_function_pack(b, out_path, pack_name, namespace, name, origin=(0, 0, 0), kind="mcaddon", air="clear",
                       version=(1, 0, 0), min_engine=(1, 21, 0), max_cmds=7000):
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        info = to_mcfunction(b, td, namespace, name, origin, max_cmds, air)
        ns = slug(namespace)
        folder = f"{slug(pack_name)}_BP"
        prefix = f"{folder}/" if kind == "mcaddon" else ""
        man = _manifest(pack_name, f"{pack_name} - function build", version, min_engine, f"{ns}/{pack_name}/fn")
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(f"{prefix}manifest.json", json.dumps(man, indent=2))
            for p in Path(td).rglob("*.mcfunction"):
                z.write(p, f"{prefix}{p.relative_to(td).as_posix()}")
    info["path"] = str(out_path)
    return info
