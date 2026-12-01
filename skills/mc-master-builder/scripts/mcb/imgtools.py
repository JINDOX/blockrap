"""Image -> blocks helpers.

analyze_image(path)         dominant colours + the nearest Minecraft blocks (pick a build palette from a reference image)
pixel_art(path, width, ...) flat mosaic (wall, floor) from an image, nearest-colour block matching, optional dithering
relief(path, width, ...)    heightmap relief: brightness -> height, colour -> block (photo/terrain/logo sculptures)

Remember: an image of a BUILDING is not a pixel-art job - study it, write a blueprint, build it with shapes.
Use these for logos, portraits, flags, murals, maps and relief sculptures.
"""
import numpy as np
from PIL import Image
from .build import Build
from .colors import Matcher, PALETTE_GROUPS, rgb_to_lab


def _load(path, width, height=None, keep_alpha=True):
    img = Image.open(path)
    img = img.convert("RGBA")
    w0, h0 = img.size
    if height is None:
        height = max(1, round(width * h0 / w0))
    img = img.resize((int(width), int(height)), Image.LANCZOS)
    return np.asarray(img, dtype=np.float64)


def analyze_image(path, k=8, group="all"):
    """Return {'size':(w,h),'aspect':w/h,'dominant':[{'rgb','share','nearest':{group:name}}...]}."""
    img = Image.open(path).convert("RGB")
    small = img.copy()
    small.thumbnail((256, 256))
    q = small.quantize(colors=k, method=Image.Quantize.MEDIANCUT)
    pal = np.array(q.getpalette()[: 3 * k]).reshape(-1, 3)
    counts = np.bincount(np.asarray(q).ravel(), minlength=len(pal))
    order = np.argsort(-counts)
    total = counts.sum()
    out = []
    mt = {g: Matcher(g) for g in ("concrete", "terracotta", "natural", "planks")} if group == "all" else {group: Matcher(group)}
    for i in order:
        rgb = pal[i]
        near = {g: m.names[int(m.nearest(rgb[None])[0])] for g, m in mt.items()}
        out.append({"rgb": tuple(int(v) for v in rgb), "share": round(float(counts[i] / total), 3), "nearest": near})
    return {"size": img.size, "aspect": round(img.size[0] / img.size[1], 3), "dominant": out}


def _floyd_steinberg(rgb, alpha_ok, pal_rgb):
    h, w, _ = rgb.shape
    work = rgb.copy()
    idx = np.full((h, w), -1, dtype=np.int32)
    wts = np.array([2.0, 4.0, 3.0])
    for y in range(h):
        for x in range(w):
            if not alpha_ok[y, x]:
                continue
            px = np.clip(work[y, x], 0, 255)
            i = int((((pal_rgb - px) ** 2) * wts).sum(1).argmin())
            idx[y, x] = i
            err = px - pal_rgb[i]
            if x + 1 < w:
                work[y, x + 1] += err * 7 / 16
            if y + 1 < h:
                if x > 0:
                    work[y + 1, x - 1] += err * 3 / 16
                work[y + 1, x] += err * 5 / 16
                if x + 1 < w:
                    work[y + 1, x + 1] += err * 1 / 16
    return idx


def pixel_art(path, width=64, height=None, palette="concrete", dither=True, plane="wall", depth=1, alpha_cut=128,
              name="pixel_art"):
    """Mosaic from an image. plane='wall': upright, readable when you look at it from the SOUTH (x = left->right).
    plane='floor': lying flat, top of the image = north. depth>1 extrudes it. Transparent pixels stay void."""
    arr = _load(path, width, height)
    h, w, _ = arr.shape
    rgb, alpha_ok = arr[..., :3], arr[..., 3] >= alpha_cut
    m = Matcher(palette)
    if dither:
        idx = _floyd_steinberg(rgb, alpha_ok, m.rgb)
    else:
        idx = m.nearest(rgb).astype(np.int32)
        idx[~alpha_ok] = -1
    size = (w, h, depth) if plane == "wall" else (w, depth, h)
    b = Build(size, name)
    pal_ids = [b._idx(n) for n in m.names]
    for row in range(h):
        for col in range(w):
            i = idx[row, col]
            if i < 0:
                continue
            bid = pal_ids[i]
            if plane == "wall":
                b.grid[col, h - 1 - row, :depth] = bid
            else:
                b.grid[col, :depth, row] = bid
    return b


def relief(path, width=64, height=None, max_height=24, palette="natural", base=1, invert=False, dither=False,
           name="relief", fill_below="same"):
    """Brightness -> height, colour -> block. fill_below: 'same' (solid column of the top block) or a block spec."""
    arr = _load(path, width, height)
    h, w, _ = arr.shape
    rgb, alpha_ok = arr[..., :3], arr[..., 3] >= 128
    lum = rgb @ np.array([0.299, 0.587, 0.114]) / 255.0
    if invert:
        lum = 1 - lum
    H = (base + np.rint(lum * (max_height - base))).astype(int)
    m = Matcher(palette)
    idx = m.nearest(rgb).astype(np.int32)
    b = Build((w, int(H.max()) + 1, h), name)
    pal_ids = [b._idx(n) for n in m.names]
    below_id = None if fill_below == "same" else b._idx(fill_below)
    for row in range(h):
        for col in range(w):
            if not alpha_ok[row, col]:
                continue
            top = int(H[row, col])
            bid = pal_ids[idx[row, col]]
            b.grid[col, 0:top, row] = bid if below_id is None else below_id
            b.grid[col, top, row] = bid
    return b
