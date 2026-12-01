"""Preview renderers (PIL + numpy). Use them to LOOK at what you built before delivering - always.

render_iso(b, path, rot)   isometric view from above (rot 0..3 = camera at SE, SW, NW, NE)
render_top(b, path)        top-down map (height-shaded)
render_elev(b, path, side) flat elevation looking at the 'south'|'east'|'north'|'west' face
render_sheet(b, path)      2x2 contact sheet: two isometric angles + top + south elevation (one image to inspect)
materials_text(b)          shopping list with stacks
"""
import numpy as np
from PIL import Image, ImageDraw
from .colors import rgb_for

SKY = (206, 222, 240)


def _tables(b):
    cols, ext, air, glassy = [], [], [], []
    for blk in b.palette:
        n = blk.short
        c = rgb_for(n)
        is_glass = "glass" in n or n == "iron_bars"
        if is_glass:
            c = tuple(int(0.55 * v + 0.45 * s) for v, s in zip(c, SKY))
        cols.append(c)
        air.append(n == "air")
        glassy.append(is_glass)
        if n.endswith("_slab") and not n.endswith("double_slab"):
            ext.append((0.5, 1.0) if blk.states.get("minecraft:vertical_half") == "top" else (0.0, 0.5))
        elif "carpet" in n or n == "snow_layer":
            ext.append((0.0, 0.12))
        else:
            ext.append((0.0, 1.0))
    return np.array(cols + [(0, 0, 0)], dtype=np.float64), ext + [(0, 1)], np.array(air + [True])


def _shade(c, f):
    return tuple(int(max(0, min(255, v * f))) for v in c)


def render_iso(b, path=None, rot=0, scale=None, max_px=1400, outline=True):
    """Isometric render. Returns the PIL image (and saves it if path is given)."""
    c = b.cropped() if b.bbox() is not None else b
    g = np.rot90(c.grid, k=rot, axes=(0, 2)) if rot % 4 else c.grid
    sx, sy, sz = g.shape
    cols, ext, air = _tables(c)
    solid = ~air[g]
    pad = np.pad(solid, 1)
    top = solid & ~pad[1:-1, 2:, 1:-1]
    south = solid & ~pad[1:-1, 1:-1, 2:]
    east = solid & ~pad[2:, 1:-1, 1:-1]
    pts = np.argwhere(top | south | east)
    pts = pts[np.argsort(pts.sum(1), kind="stable")]
    if scale is None:
        scale = int(max(2, min(16, max_px / max(1.0, (sx + sz) * 0.866 + 2), max_px / max(1.0, (sx + sz) * 0.5 + sy + 2))))
    s = scale
    a, bb = 0.866 * s, 0.5 * s
    m = 8
    W = int((sx + sz) * a + 2 * m)
    H = int((sx + sz) * bb + sy * s + 2 * m)
    ox, oy = sz * a + m, sy * s + m
    img = Image.new("RGB", (W, H), SKY)
    dr = ImageDraw.Draw(img)

    def P(px, py, pz):
        return (ox + a * (px - pz), oy + bb * (px + pz) - s * py)

    use_outline = outline and s >= 5
    for x, y, z in pts:
        i = g[x, y, z]
        col = tuple(cols[i])
        y0, y1 = ext[i]
        ya, yb = y + y0, y + y1
        if top[x, y, z]:
            poly = [P(x, yb, z), P(x + 1, yb, z), P(x + 1, yb, z + 1), P(x, yb, z + 1)]
            dr.polygon(poly, fill=_shade(col, 1.0), outline=_shade(col, 0.82) if use_outline else None)
        if south[x, y, z]:
            poly = [P(x, ya, z + 1), P(x + 1, ya, z + 1), P(x + 1, yb, z + 1), P(x, yb, z + 1)]
            dr.polygon(poly, fill=_shade(col, 0.78), outline=_shade(col, 0.62) if use_outline else None)
        if east[x, y, z]:
            poly = [P(x + 1, ya, z), P(x + 1, ya, z + 1), P(x + 1, yb, z + 1), P(x + 1, yb, z)]
            dr.polygon(poly, fill=_shade(col, 0.58), outline=_shade(col, 0.46) if use_outline else None)
    if path:
        img.save(path)
    return img


def _px(arr, px):
    im = Image.fromarray(arr.astype(np.uint8))
    return im.resize((im.width * px, im.height * px), Image.NEAREST)


def render_top(b, path=None, px=None, max_px=900):
    c = b.cropped()
    g = c.grid
    sx, sy, sz = g.shape
    cols, _, air = _tables(c)
    solid = ~air[g]
    has = solid.any(1)
    ty = (sy - 1) - np.argmax(solid[:, ::-1, :], axis=1)
    idx = np.take_along_axis(g, ty[:, None, :], axis=1)[:, 0, :]
    rgb = cols[idx] * (0.65 + 0.35 * ty[..., None] / max(1, sy - 1))
    rgb[~has] = SKY
    px = px or int(max(2, min(24, max_px // max(sx, sz))))
    img = _px(np.clip(rgb.transpose(1, 0, 2), 0, 255), px)  # rows = z (north at top), cols = x
    if path:
        img.save(path)
    return img


def render_elev(b, path=None, side="south", px=None, max_px=900):
    c = b.cropped()
    g = c.grid
    if side == "south":
        v = g
    elif side == "north":
        v = g[::-1, :, ::-1]
    elif side == "east":
        v = np.rot90(g, k=1, axes=(0, 2))
    elif side == "west":
        v = np.rot90(g, k=-1, axes=(0, 2))
    else:
        raise ValueError("side must be south|north|east|west")
    sx, sy, sz = v.shape
    cols, _, air = _tables(c)
    solid = ~air[v]
    has = solid.any(2)
    first = np.argmax(solid[:, :, ::-1], axis=2)  # distance from the viewer (south = high z)
    zz = sz - 1 - first
    idx = np.take_along_axis(v, zz[:, :, None], axis=2)[:, :, 0]
    shade = 1.0 - 0.45 * first / max(1, sz - 1)
    rgb = cols[idx] * shade[..., None]
    rgb[~has] = SKY
    px = px or int(max(2, min(24, max_px // max(sx, sy))))
    img = _px(np.clip(rgb.transpose(1, 0, 2)[::-1], 0, 255), px)
    if path:
        img.save(path)
    return img


def render_sheet(b, path, tile=720):
    tiles = [("iso SE", render_iso(b, None, rot=0, max_px=tile)), ("iso NW", render_iso(b, None, rot=2, max_px=tile)),
             ("top (north up)", render_top(b, None, max_px=tile)), ("south elevation", render_elev(b, None, "south", max_px=tile))]
    sheet = Image.new("RGB", (tile * 2 + 30, tile * 2 + 66), (30, 34, 42))
    dr = ImageDraw.Draw(sheet)
    for k, (label, im) in enumerate(tiles):
        im = im.copy()
        im.thumbnail((tile, tile))
        cx, cy = 10 + (k % 2) * (tile + 10), 10 + (k // 2) * (tile + 38)
        sheet.paste(im, (cx + (tile - im.width) // 2, cy + 20 + (tile - im.height) // 2))
        dr.text((cx, cy), label, fill=(230, 230, 230))
    sheet.save(path)
    return sheet


def materials_text(b, top=None):
    rows = b.materials()
    if top:
        rows = rows[:top]
    total = sum(n for _, n in b.materials())
    lines = [f"{'block':34s} {'count':>8s}  stacks"]
    for name, n in rows:
        lines.append(f"{name:34s} {n:8d}  {n // 64} x64 + {n % 64}")
    lines.append(f"{'TOTAL':34s} {total:8d}")
    return "\n".join(lines)


def render_compare(b, ref_path, path, rot=0, height=760):
    """Reference image (left) next to the isometric render of your build (right) - use it to iterate on image-driven builds."""
    ref = Image.open(ref_path).convert("RGB")
    mine = render_iso(b, None, rot=rot, max_px=height * 2).convert("RGB")
    ref = ref.resize((max(1, int(ref.width * height / ref.height)), height))
    mine = mine.resize((max(1, int(mine.width * height / mine.height)), height))
    sheet = Image.new("RGB", (ref.width + mine.width + 12, height), (24, 26, 32))
    sheet.paste(ref, (0, 0))
    sheet.paste(mine, (ref.width + 12, 0))
    sheet.save(path)
    return sheet
