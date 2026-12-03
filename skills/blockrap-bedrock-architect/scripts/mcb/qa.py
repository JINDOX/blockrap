"""Quality checks that catch build bugs a preview image can miss."""
import numpy as np


def qa(b, min_island=12):
    """Return a dict of findings: size, blocks, clipped ops, floating fragments, unsupported hanging lanterns.
    Print it and FIX what is not intentional (floating islands/bridges are fine if you meant them)."""
    c = b.cropped()
    g = c.grid
    air = np.array([blk.short == "air" for blk in c.palette] + [True])
    water = np.array([blk.short in ("water", "flowing_water", "lava") for blk in c.palette] + [False])
    solid = ~air[g] & ~water[g]
    out = {"size": tuple(int(v) for v in c.size), "solid_blocks": int(solid.sum()), "clipped_operations": b.oob,
           "floating_fragments": [], "hanging_lanterns_without_support": 0}
    try:
        from scipy import ndimage
        lab, n = ndimage.label(solid, structure=ndimage.generate_binary_structure(3, 2))  # faces+edges
        if n > 1:
            sizes = np.bincount(lab.ravel())[1:]
            main = int(sizes.argmax()) + 1
            for i in np.argsort(sizes):
                if int(i) + 1 == main or sizes[i] >= min_island * 40:
                    continue
                idx = np.argwhere(lab == i + 1)
                out["floating_fragments"].append({"blocks": int(sizes[i]), "at": tuple(int(v) for v in idx.min(0)),
                                                  "to": tuple(int(v) for v in idx.max(0))})
            out["floating_fragments"] = out["floating_fragments"][:8]
    except ImportError:
        out["floating_fragments"] = "scipy not installed - skipped"
    lant = [i for i, blk in enumerate(c.palette) if blk.short.endswith("lantern") and blk.states.get("hanging")]
    if lant:
        for x, y, z in np.argwhere(np.isin(g, lant)):
            if y + 1 >= g.shape[1] or not solid[x, y + 1, z]:
                out["hanging_lanterns_without_support"] += 1
    return out
