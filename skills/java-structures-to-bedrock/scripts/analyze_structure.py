#!/usr/bin/env python3
"""Analyse a .litematic or Axiom .bp structure before placing it.
Usage: python analyze_structure.py <file> [--png out.png] [--known known_names.txt]
Prints: dimensions, content bbox, y-range, translation fidelity (blocks reproduced / skipped), 6-face solidity of the content bbox
(open faces reveal cut-aways), and optionally renders N/S/E/W elevations to a PNG so the FRONT can be chosen by eye."""
import sys, os, re, hashlib, collections
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import loadstruct, j2b
def colour(n):
    h = hashlib.md5(n.encode()).digest()
    for k, c in (('gold', (240, 200, 60)), ('copper', (190, 110, 70)), ('leaves', (50, 110, 50)), ('glass', (150, 200, 230)), ('quartz', (235, 230, 225)), ('spruce', (95, 70, 45)),
                 ('dark_oak', (70, 50, 30)), ('deepslate', (65, 65, 72)), ('mud', (70, 58, 50)), ('stone', (120, 120, 120)), ('concrete', (120, 140, 160))):
        if k in n: return c
    return (70 + h[0] % 140, 70 + h[1] % 140, 70 + h[2] % 140)
def main(path, png=None, known=None):
    if known: j2b.set_known(open(known).read().split())
    arr, pal, meta = loadstruct.load_any(path)
    air = np.array([bool(re.match(r'minecraft:(air|cave_air|void_air|structure_void)', s)) for s in pal])
    m = (arr >= 0) & ~air[np.clip(arr, 0, None)]
    nz = np.argwhere(m); lo, hi = nz.min(axis=0), nz.max(axis=0)
    sub = m[lo[0]:hi[0] + 1, lo[1]:hi[1] + 1, lo[2]:hi[2] + 1]
    print(f"array {arr.shape} | content bbox {sub.shape} at offset {tuple(lo)} | y-range {lo[1]}..{hi[1]} | non-air {int(m.sum())}")
    cnt = np.bincount(arr[m].ravel(), minlength=len(pal)); ok = 0; skipped = collections.Counter(); unknown = collections.Counter()
    for i, s in enumerate(pal):
        if not cnt[i] or air[i]: continue
        r = j2b.translate(s)
        if r is None: skipped[s.split('[')[0].replace('minecraft:', '')] += int(cnt[i]); continue
        ok += int(cnt[i])
        if j2b.KNOWN and not j2b.name_ok(r[0]): unknown[r[0]] += int(cnt[i])
    print(f"translated {ok} ({100 * ok / m.sum():.2f}%) | skipped: {dict(skipped.most_common(10))} | names outside the verified set: {dict(unknown.most_common(6))}")
    f = lambda a: float(a.mean())
    print("face solidity  -x %.2f +x %.2f -z %.2f +z %.2f bottom %.2f top %.2f  (low value = open/cut-away face)" % (f(sub[0]), f(sub[-1]), f(sub[:, :, 0]), f(sub[:, :, -1]), f(sub[:, 0, :]), f(sub[:, -1, :])))
    if png:
        from PIL import Image
        cm = np.array([colour(s.split('[')[0].replace('minecraft:', '')) for s in pal], dtype=np.uint8)
        a = arr[lo[0]:hi[0] + 1, lo[1]:hi[1] + 1, lo[2]:hi[2] + 1]
        def proj(axis, rev):
            o = np.flip(sub, axis) if rev else sub; aa = np.flip(a, axis) if rev else a
            first = np.where(o.any(axis=axis), np.argmax(o, axis=axis), -1)
            col = np.take_along_axis(aa, np.expand_dims(np.clip(first, 0, None), axis), axis=axis).squeeze(axis)
            return np.where(first[..., None] >= 0, cm[col], 0).astype(np.uint8)
        views = [proj(2, False).transpose(1, 0, 2)[::-1], proj(2, True).transpose(1, 0, 2)[::-1][:, ::-1], proj(0, False)[::-1].transpose(1, 0, 2), proj(0, True)[::-1].transpose(1, 0, 2)]
        tiles = [Image.fromarray(v) for v in views]; W = 420
        sheet = Image.new('RGB', (W * 2 + 10, W * 2 + 10), (15, 15, 22))
        for i, t in enumerate(tiles):
            s = min((W - 4) / t.width, (W - 4) / t.height); t = t.resize((max(1, int(t.width * s)), max(1, int(t.height * s))), Image.NEAREST)
            sheet.paste(t, ((i % 2) * (W + 10) + 2, (i // 2) * (W + 10) + 2))
        sheet.save(png); print('wrote', png, '(order: seen from -z, +z, -x, +x)')
if __name__ == '__main__':
    a = sys.argv; main(a[1], a[a.index('--png') + 1] if '--png' in a else None, a[a.index('--known') + 1] if '--known' in a else None)
