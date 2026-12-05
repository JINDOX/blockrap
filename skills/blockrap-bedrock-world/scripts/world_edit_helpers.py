"""Reusable editing primitives for Bedrock worlds (tested while rebuilding the End of a world).
All functions are pure: they take/return bytes or numpy arrays; combine them with bdb.load_db / bdb.write_table."""
import struct, collections
import numpy as np
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb

ALLOWED_BITS = (1, 2, 3, 4, 5, 6, 8, 16)         # Bedrock never uses 7, 9..15 bits per block
def allowed_bits(n):
    for b in ALLOWED_BITS:
        if n <= (1 << b): return b

def encode_storage(idx, rawpal):
    """idx: 4096 palette indices in (x*16+z)*16+y order; rawpal: list of raw NBT palette entries (bytes)."""
    bits = allowed_bits(len(rawpal)); per = 32 // bits; nw = (4096 + per - 1) // per
    a = np.zeros(nw * per, dtype=np.uint32); a[:4096] = np.asarray(idx, dtype=np.uint32); a = a.reshape(nw, per)
    words = np.zeros(nw, dtype=np.uint32)
    for j in range(per): words |= (a[:, j] << np.uint32(j * bits))
    return bytes([bits << 1]) + words.astype('<u4').tobytes() + struct.pack('<i', len(rawpal)) + b''.join(rawpal)

def encode_subchunk(sub_xyz, sy, raws):
    """sub_xyz: (16,16,16) array of GLOBAL block ids indexed [x][y][z]; raws[id] = raw palette entry. Returns the v9 subchunk value."""
    flat = np.ascontiguousarray(sub_xyz.transpose(0, 2, 1)).reshape(-1)          # (x, z, y) order
    uniq, inv = np.unique(flat, return_inverse=True)
    return bytes([9, 1]) + struct.pack('<b', sy) + encode_storage(inv, [raws[int(u)] for u in uniq])

def edit_subchunk_blocks(raw, edits):
    """edits: {(x,y,z) local 0..15: raw palette entry}. Rewrites only storage 0, keeps every other byte of the subchunk."""
    sc = bdb.SubChunk(raw); st = sc.storages[0]
    assert st['idx'] is not None and (st['hdr'] & 1) == 0
    idx = list(st['idx']); pal = list(st['rawpal'])
    for (x, y, z), entry in edits.items():
        if entry not in pal: pal.append(entry)
        idx[(x * 16 + z) * 16 + y] = pal.index(entry)
    used = sorted(set(idx)); remap = {u: i for i, u in enumerate(used)}
    s0, e0 = sc.ranges[0]
    return raw[:s0] + encode_storage([remap[i] for i in idx], [pal[u] for u in used]) + raw[e0:]

def split_entities(data):
    """Split a BlockEntity value into [(raw_bytes, compound)] so that untouched entities are copied byte-for-byte."""
    r = bdb.NBTReader(data, 0); out = []
    while r.p < len(data):
        p0 = r.p; _n, c = r.root(); out.append((data[p0:r.p], c))
    return out

def drop_block_entities(data, predicate):
    parts = split_entities(data)
    return b''.join(raw for raw, c in parts if not predicate(c))

def heightmap_bytes(col_xyz):
    """Data3D heightmap: 256 uint16, index = z*16 + x (z-major!), value = highest non-air y + 1 (0 when empty)."""
    nz = col_xyz != 0
    topy = (col_xyz.shape[1] - 1) - np.argmax(nz[:, ::-1, :], axis=1)
    top = np.where(nz.any(axis=1), topy + 1, 0)                     # (x, z)
    return top.T.reshape(256).astype('<u2').tobytes()

# constants observed in a finalized End column (1.26-era world): copy them from any existing column of the target world if unsure
END_BIOME_TAIL = bytes.fromhex('0109000000010900000001090000000109000000ffffffffffffffffffffffff')
def end_column_values(heightmap, meta_hash):
    return {43: heightmap + END_BIOME_TAIL, 44: b'\x2a', 54: struct.pack('<i', 2), 63: meta_hash, 64: bytes.fromhex('000a'), 65: b'\x00'}

def _ts(s): b = s.encode(); return struct.pack('<H', len(b)) + b
def add_objective(sb, name, display=None):
    """Byte-level insert of a dummy objective into the `scoreboard` key (Objectives is the last root tag). Returns (new_bytes, added)."""
    display = display or name
    r = bdb.NBTReader(sb, 0); t = r.u8(); r.s(); assert t == 10
    while True:
        tt = r.u8(); assert tt != 0; nm = r.s()
        if nm == 'Objectives':
            et = r.u8(); cnt_pos = r.p; cnt = r.i32(); assert et == 10
            names = [r.payload(10).get('Name') for _ in range(cnt)]; end = r.p
            if name in names: return sb, False
            obj = (b'\x08' + _ts('Criteria') + _ts('dummy') + b'\x08' + _ts('DisplayName') + _ts(display) + b'\x08' + _ts('Name') + _ts(name)
                   + b'\x09' + _ts('Scores') + b'\x00' + struct.pack('<i', 0) + b'\x00')
            return sb[:cnt_pos] + struct.pack('<i', cnt + 1) + sb[cnt_pos + 4:end] + obj + sb[end:], True
        r.payload(tt)

def podium_roles(ox, oy, oz):
    """Vanilla End exit-portal podium (EndPodiumFeature): returns {(x,y,z): role} with roles bedrock/end_stone/end_portal/air/torch_*.
    21 portal cells (20 + the bedrock pillar in the middle); each end_portal block also needs a BlockEntity {id:'EndPortal',x,y,z}."""
    roles = {}
    for dx in range(-4, 5):
        for dz in range(-4, 5):
            d2 = dx * dx + dz * dz; x, z = ox + dx, oz + dz
            if d2 + 1 < 6.25: roles[(x, oy - 1, z)] = 'bedrock'
            elif d2 + 1 < 12.25: roles[(x, oy - 1, z)] = 'end_stone'
            if d2 < 6.25: roles[(x, oy, z)] = 'bedrock' if (dx, dz) == (0, 0) else 'end_portal'
            elif d2 < 12.25: roles[(x, oy, z)] = 'bedrock'
    for i in range(1, 4): roles[(ox, oy + i, oz)] = 'bedrock'
    roles[(ox, oy + 2, oz - 1)] = 'torch_attached_south'; roles[(ox, oy + 2, oz + 1)] = 'torch_attached_north'
    roles[(ox + 1, oy + 2, oz)] = 'torch_attached_west'; roles[(ox - 1, oy + 2, oz)] = 'torch_attached_east'
    return roles

def write_world_db(db_dir, items):
    """Write a fresh single-table LevelDB (what a compaction would produce). items: dict key->value."""
    os.makedirs(db_dir, exist_ok=True)
    for f in os.listdir(db_dir): os.remove(os.path.join(db_dir, f))
    size, sm, lg, nxt = bdb.write_table(os.path.join(db_dir, '000003.ldb'), sorted(items.items()), seq_start=1, block_size=4096, ctype=4)
    with open(os.path.join(db_dir, '000004.log'), 'wb'): pass
    bdb.write_manifest(os.path.join(db_dir, 'MANIFEST-000002'), 'leveldb.BytewiseComparator', 4, 5, nxt - 1, [(0, 3, size, sm, lg)])
    with open(os.path.join(db_dir, 'CURRENT'), 'w') as f: f.write('MANIFEST-000002\n')
    return size
