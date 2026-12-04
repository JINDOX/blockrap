import sys, glob, os, struct
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jnbt

def unpack_spanning(longs, bits, count):
    """litematica: entries packed contiguously across longs"""
    arr = np.array(longs, dtype=np.int64).astype(np.uint64)
    out = np.zeros(count, dtype=np.int32)
    idx = np.arange(count, dtype=np.uint64)
    start = idx * np.uint64(bits)
    w = (start >> np.uint64(6)).astype(np.int64); o = (start & np.uint64(63))
    mask = np.uint64((1 << bits) - 1)
    lo = arr[w] >> o
    hi_w = np.minimum(w + 1, len(arr) - 1)
    hi = np.where(o + np.uint64(bits) > np.uint64(64), arr[hi_w] << (np.uint64(64) - o), np.uint64(0))
    return ((lo | hi) & mask).astype(np.int32)

def state_str(p):
    props = p.get('Properties') or {}
    if not props: return p['Name']
    return p['Name'] + '[' + ','.join('%s=%s' % (k, props[k]) for k in sorted(props)) + ']'

def load_litematic(path):
    n = jnbt.load_gz_nbt(path)
    (rn, r), = n['Regions'].items()
    sx, sy, sz = abs(r['Size']['x']), abs(r['Size']['y']), abs(r['Size']['z'])
    pal = [state_str(p) for p in r['BlockStatePalette']]
    bits = max(2, (len(pal) - 1).bit_length())
    flat = unpack_spanning(r['BlockStates'], bits, sx * sy * sz)
    arr = flat.reshape(sy, sz, sx).transpose(2, 0, 1)            # -> [x][y][z]
    return arr, pal, dict(size=(sx, sy, sz), tiles=r.get('TileEntities', []), dv=n.get('MinecraftDataVersion'))

def load_bp(path):
    hdr, png, body = jnbt.load_bp(path)
    root = jnbt.JR(body).root()[1]
    secs = root['BlockRegion']
    minx = min(s['X'] for s in secs); miny = min(s['Y'] for s in secs); minz = min(s['Z'] for s in secs)
    maxx = max(s['X'] for s in secs); maxy = max(s['Y'] for s in secs); maxz = max(s['Z'] for s in secs)
    gpal = []; gidx = {}
    def gid(p):
        k = state_str(p)
        if k not in gidx: gidx[k] = len(gpal); gpal.append(k)
        return gidx[k]
    arr = np.full(((maxx - minx + 1) * 16, (maxy - miny + 1) * 16, (maxz - minz + 1) * 16), -1, dtype=np.int32)
    for s in secs:
        bs = s['BlockStates']; pal = bs['palette']; n = len(pal)
        if n == 1: ids = np.zeros(4096, dtype=np.int32)
        else:
            bits = max(4, (n - 1).bit_length()); per = 64 // bits
            data = np.array(bs['data'], dtype=np.int64).astype(np.uint64)
            i = np.arange(4096); w = i // per; o = ((i % per) * bits).astype(np.uint64)
            ids = ((data[w] >> o) & np.uint64((1 << bits) - 1)).astype(np.int32)
        m = np.array([gid(p) for p in pal], dtype=np.int32)
        sec = m[ids].reshape(16, 16, 16).transpose(2, 0, 1)      # (y,z,x) -> [x][y][z]
        x0, y0, z0 = (s['X'] - minx) * 16, (s['Y'] - miny) * 16, (s['Z'] - minz) * 16
        arr[x0:x0 + 16, y0:y0 + 16, z0:z0 + 16] = sec
    return arr, gpal, dict(name=hdr.get('Name'), blocks=hdr.get('BlockCount'), be=root.get('BlockEntities', []), dv=root.get('DataVersion'))

def load_any(path):
    lower = path.lower()
    if lower.endswith('.litematic'):
        return load_litematic(path)
    if lower.endswith('.bp'):
        return load_bp(path)
    raise ValueError('cannot read %r: only .litematic and .bp builds are supported (.schem and .nbt are not read yet)'
                     % os.path.basename(path))
