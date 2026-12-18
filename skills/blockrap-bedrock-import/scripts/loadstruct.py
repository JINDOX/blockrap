import sys, glob, os, struct
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jnbt

MAX_CELLS = 250_000_000     # refuse a build that needs more blocks than this in memory (about 1 GB as int32)
CHUNK = 1 << 20             # entries unpacked at a time, so a large build does not need many times its own size in temporary arrays

def unpack_spanning(longs, bits, count):
    """litematica: entries packed contiguously across longs"""
    arr = np.array(longs, dtype=np.int64).astype(np.uint64)
    out = np.zeros(count, dtype=np.int32)
    mask = np.uint64((1 << bits) - 1)
    for s in range(0, count, CHUNK):
        idx = np.arange(s, min(s + CHUNK, count), dtype=np.uint64)
        start = idx * np.uint64(bits)
        w = (start >> np.uint64(6)).astype(np.int64); o = (start & np.uint64(63))
        lo = arr[w] >> o
        hi_w = np.minimum(w + 1, len(arr) - 1)
        hi = np.where(o + np.uint64(bits) > np.uint64(64), arr[hi_w] << (np.uint64(64) - o), np.uint64(0))
        out[s:s + len(idx)] = ((lo | hi) & mask).astype(np.int32)
    return out

def state_str(p):
    props = p.get('Properties') or {}
    if not props: return p['Name']
    return p['Name'] + '[' + ','.join('%s=%s' % (k, props[k]) for k in sorted(props)) + ']'

def _check_cells(count, what):
    if count > MAX_CELLS:
        raise ValueError('%s holds %d blocks, more than the %d this loader keeps in memory' % (what, count, MAX_CELLS))

def load_litematic(path):
    n = jnbt.load_gz_nbt(path)
    try:
        regions = n['Regions']
        if len(regions) != 1:
            raise ValueError('this .litematic has %d regions, and only single-region files are read: ask for the build saved as one region' % len(regions))
        (rn, r), = regions.items()
        sx, sy, sz = abs(r['Size']['x']), abs(r['Size']['y']), abs(r['Size']['z'])
        count = sx * sy * sz
        _check_cells(count, 'the region')
        pal = [state_str(p) for p in r['BlockStatePalette']]
        if not pal: raise ValueError('the block palette is empty')
        bits = max(2, (len(pal) - 1).bit_length())
        longs = r['BlockStates']
        need = (count * bits + 63) // 64
        if len(longs) < need:
            raise ValueError('the block data is shorter than the region size needs (%d of %d numbers)' % (len(longs), need))
        flat = unpack_spanning(longs, bits, count)
        if count and int(flat.max()) >= len(pal):
            raise ValueError('the block data points at a palette entry that does not exist')
        arr = flat.reshape(sy, sz, sx).transpose(2, 0, 1)            # -> [x][y][z]
        return arr, pal, dict(size=(sx, sy, sz), tiles=r.get('TileEntities', []), dv=n.get('MinecraftDataVersion'))
    except (KeyError, TypeError, AttributeError, IndexError) as e:
        raise ValueError('this does not look like a valid .litematic file (%s: %s)' % (type(e).__name__, e)) from None

def load_bp(path):
    hdr, png, body = jnbt.load_bp(path)
    root = jnbt.JR(body).root()[1]
    try:
        secs = root['BlockRegion']
        if not secs: raise ValueError('the blueprint has no block sections')
        minx = min(s['X'] for s in secs); miny = min(s['Y'] for s in secs); minz = min(s['Z'] for s in secs)
        maxx = max(s['X'] for s in secs); maxy = max(s['Y'] for s in secs); maxz = max(s['Z'] for s in secs)
        dims = ((maxx - minx + 1) * 16, (maxy - miny + 1) * 16, (maxz - minz + 1) * 16)
        _check_cells(dims[0] * dims[1] * dims[2], 'the area the blueprint spans')
        gpal = []; gidx = {}
        def gid(p):
            k = state_str(p)
            if k not in gidx: gidx[k] = len(gpal); gpal.append(k)
            return gidx[k]
        arr = np.full(dims, -1, dtype=np.int32)
        for s in secs:
            bs = s['BlockStates']; pal = bs['palette']; n = len(pal)
            if n == 0: raise ValueError('a section has an empty palette')
            if n == 1: ids = np.zeros(4096, dtype=np.int32)
            else:
                bits = max(4, (n - 1).bit_length()); per = 64 // bits
                data = np.array(bs['data'], dtype=np.int64).astype(np.uint64)
                if len(data) * per < 4096: raise ValueError('a section has too little block data')
                i = np.arange(4096); w = i // per; o = ((i % per) * bits).astype(np.uint64)
                ids = ((data[w] >> o) & np.uint64((1 << bits) - 1)).astype(np.int32)
                if int(ids.max()) >= n: raise ValueError('a section points at a palette entry that does not exist')
            m = np.array([gid(p) for p in pal], dtype=np.int32)
            sec = m[ids].reshape(16, 16, 16).transpose(2, 0, 1)      # (y,z,x) -> [x][y][z]
            x0, y0, z0 = (s['X'] - minx) * 16, (s['Y'] - miny) * 16, (s['Z'] - minz) * 16
            arr[x0:x0 + 16, y0:y0 + 16, z0:z0 + 16] = sec
        return arr, gpal, dict(name=hdr.get('Name'), blocks=hdr.get('BlockCount'), be=root.get('BlockEntities', []), dv=root.get('DataVersion'))
    except (KeyError, TypeError, AttributeError, IndexError) as e:
        raise ValueError('this does not look like a valid .bp file (%s: %s)' % (type(e).__name__, e)) from None

def canonical_state(text):
    """A block-state string as state_str writes it: the namespace added and the states in alphabetical order."""
    name, bracket, rest = text.partition('[')
    if ':' not in name: name = 'minecraft:' + name
    if not bracket: return name
    if not rest.endswith(']'): raise ValueError('a palette entry is not a valid block state: %r' % text[:80])
    props = {}
    for pair in filter(None, rest[:-1].split(',')):
        k, eq, v = pair.partition('=')
        if not eq or not k: raise ValueError('a palette entry is not a valid block state: %r' % text[:80])
        props[k] = v
    return state_str({'Name': name, 'Properties': props})

def read_varints(data, count):
    """Sponge block data: one unsigned varint (7 bits per byte, low bits first) per cell."""
    raw = np.frombuffer(bytes(data), dtype=np.uint8)
    if not (raw & 0x80).any():                                    # every id is below 128: one byte per cell
        if len(raw) != count: raise ValueError('the block data holds %d entries, but the size needs %d' % (len(raw), count))
        return raw.astype(np.int32)
    out = np.empty(count, dtype=np.int32); n = 0; value = 0; shift = 0
    for b in raw.tolist():
        value |= (b & 0x7F) << shift
        if b & 0x80:
            shift += 7
            if shift > 28: raise ValueError('the block data holds a number that is too large')
            continue
        if n >= count: raise ValueError('the block data holds more entries than the size needs')
        out[n] = value; n += 1; value = 0; shift = 0
    if shift: raise ValueError('the block data is cut short in the middle of a number')
    if n != count: raise ValueError('the block data holds %d entries, but the size needs %d' % (n, count))
    return out

def load_schem(path):
    """Sponge schematic, versions 1, 2 and 3 (WorldEdit .schem)."""
    n = jnbt.load_gz_nbt(path)
    try:
        if isinstance(n.get('Schematic'), dict): n = n['Schematic']   # version 3 wraps everything in a "Schematic" compound
        version = n.get('Version', 1)
        if version not in (1, 2, 3): raise ValueError('this .schem file has version %r, and only versions 1, 2 and 3 are read' % (version,))
        sx, sy, sz = (n['Width'] & 0xFFFF, n['Height'] & 0xFFFF, n['Length'] & 0xFFFF)   # unsigned shorts
        count = sx * sy * sz
        _check_cells(count, 'the schematic')
        if version == 3:
            blocks = n['Blocks']; palette, data = blocks['Palette'], blocks['Data']; tiles = blocks.get('BlockEntities', [])
        else:
            palette, data = n['Palette'], n['BlockData']; tiles = n.get('BlockEntities', n.get('TileEntities', []))
        if not isinstance(palette, dict) or not palette: raise ValueError('the block palette is empty')
        if not isinstance(data, (bytes, bytearray)): raise ValueError('the block data is not a byte array')
        pal = [None] * len(palette)
        for text, i in palette.items():
            if not isinstance(i, int) or not 0 <= i < len(palette) or pal[i] is not None:
                raise ValueError('the palette numbers are not 0 to %d, each used once' % (len(palette) - 1))
            pal[i] = canonical_state(text)
        flat = read_varints(data, count)
        if count and int(flat.max()) >= len(pal):
            raise ValueError('the block data points at a palette entry that does not exist')
        arr = flat.reshape(sy, sz, sx).transpose(2, 0, 1)            # index (y*Length + z)*Width + x -> [x][y][z]
        return arr, pal, dict(size=(sx, sy, sz), tiles=tiles, dv=n.get('DataVersion'), version=version)
    except (KeyError, TypeError, AttributeError, IndexError) as e:
        raise ValueError('this does not look like a valid .schem file (%s: %s)' % (type(e).__name__, e)) from None

def load_nbt(path):
    """Vanilla structure file (structure blocks and /place template). Cells the file does not list are -1: no block."""
    n = jnbt.load_gz_nbt(path)
    try:
        size = n['size']
        if len(size) != 3 or any(not isinstance(v, int) or v < 0 for v in size):
            raise ValueError('the structure size must be three whole numbers of 0 or more')
        sx, sy, sz = size
        _check_cells(sx * sy * sz, 'the structure')
        palettes = 1
        if 'palette' in n: raw = n['palette']
        else:
            palettes = len(n['palettes'])                             # a structure with variants (a shipwreck): the first is read
            if not palettes: raise ValueError('the structure has no palette')
            raw = n['palettes'][0]
        pal = [state_str(p) for p in raw]
        if not pal: raise ValueError('the block palette is empty')
        arr = np.full((sx, sy, sz), -1, dtype=np.int32)
        tiles = []
        for b in n['blocks']:
            pos, i = b['pos'], b['state']
            if not (isinstance(pos, list) and len(pos) == 3 and all(isinstance(v, int) for v in pos) and isinstance(i, int)):
                raise ValueError('a block entry needs a position of three whole numbers and a palette number')
            x, y, z = pos
            if not (0 <= x < sx and 0 <= y < sy and 0 <= z < sz):
                raise ValueError('a block lies outside the structure size: %r' % ([x, y, z],))
            if not 0 <= i < len(pal):
                raise ValueError('a block points at a palette entry that does not exist')
            arr[x, y, z] = i
            if 'nbt' in b: tiles.append(b)
        return arr, pal, dict(size=(sx, sy, sz), tiles=tiles, entities=n.get('entities', []), dv=n.get('DataVersion'), palettes=palettes)
    except (KeyError, TypeError, AttributeError, IndexError) as e:
        raise ValueError('this does not look like a valid .nbt structure file (%s: %s)' % (type(e).__name__, e)) from None

READERS = {'.litematic': load_litematic, '.bp': load_bp, '.schem': load_schem, '.nbt': load_nbt}

def load_any(path):
    reader = READERS.get(os.path.splitext(path)[1].lower())
    if reader is None:
        raise ValueError('cannot read %r: only .litematic, .bp, .schem and .nbt builds are supported'
                         % os.path.basename(path))
    return reader(path)
