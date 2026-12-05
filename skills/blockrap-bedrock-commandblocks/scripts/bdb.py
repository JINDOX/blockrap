"""Minimal pure-python LevelDB reader/writer for Minecraft Bedrock worlds + NBT/subchunk helpers."""
import struct, zlib, os, ctypes, io

# ------------------------------------------------------------------ CRC32C
_T = []
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = (_c >> 1) ^ 0x82F63B78 if _c & 1 else _c >> 1
    _T.append(_c)

def crc32c(data, crc=0):
    crc ^= 0xFFFFFFFF
    t = _T
    for b in data:
        crc = t[(crc ^ b) & 0xFF] ^ (crc >> 8)
    return crc ^ 0xFFFFFFFF

def mask_crc(c):
    return ((((c >> 15) | (c << 17)) & 0xFFFFFFFF) + 0xA282EAD8) & 0xFFFFFFFF

def read_file(path, mode='rb'):
    with open(path, mode) as f:
        return f.read()

def varint(buf, pos):
    r = 0; s = 0
    while True:
        b = buf[pos]; pos += 1
        r |= (b & 0x7F) << s
        if not (b & 0x80):
            return r, pos
        s += 7

def enc_varint(v):
    out = bytearray()
    while v >= 0x80:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    out.append(v)
    return bytes(out)

# ------------------------------------------------------------------ snappy via ctypes (only if needed)
_snappy = None
def snappy_decompress(raw):
    global _snappy
    if _snappy is None:
        _snappy = ctypes.CDLL("libsnappy.so.1")
    n = ctypes.c_size_t()
    _snappy.snappy_uncompressed_length(raw, len(raw), ctypes.byref(n))
    out = ctypes.create_string_buffer(n.value)
    ln = ctypes.c_size_t(n.value)
    _snappy.snappy_uncompress(raw, len(raw), out, ctypes.byref(ln))
    return out.raw[:ln.value]

# ------------------------------------------------------------------ table reading
MAGIC = 0xDB4775248B80FB57

def _decomp(raw, ctype):
    if ctype == 0:
        return raw
    if ctype == 1:
        return snappy_decompress(raw)
    if ctype == 2:
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return zlib.decompress(raw, -15)
    if ctype == 4:
        return zlib.decompress(raw, -15)
    raise ValueError("unknown compression %d" % ctype)

def parse_block(data):
    nr = struct.unpack_from('<I', data, len(data) - 4)[0]
    end = len(data) - 4 - 4 * nr
    pos = 0; key = b''; out = []
    while pos < end:
        sh, pos = varint(data, pos)
        ns, pos = varint(data, pos)
        vl, pos = varint(data, pos)
        key = key[:sh] + data[pos:pos + ns]; pos += ns
        out.append((key, data[pos:pos + vl])); pos += vl
    return out

def read_block(buf, off, size, stats=None):
    raw = buf[off:off + size]
    ctype = buf[off + size]
    if stats is not None:
        stats[ctype] = stats.get(ctype, 0) + 1
    return parse_block(_decomp(raw, ctype))

def read_ldb(path, stats=None):
    """yield (user_key, seq, vtype, value)"""
    buf = read_file(path)
    foot = buf[-48:]
    assert struct.unpack('<Q', foot[-8:])[0] == MAGIC, "bad magic"
    p = 0
    _mo, p = varint(foot, p); _ms, p = varint(foot, p)
    io_, p = varint(foot, p); is_, p = varint(foot, p)
    for _k, h in read_block(buf, io_, is_, stats):
        off, q = varint(h, 0); sz, q = varint(h, q)
        for ik, v in read_block(buf, off, sz, stats):
            t = struct.unpack('<Q', ik[-8:])[0]
            yield ik[:-8], t >> 8, t & 0xFF, v

def read_log_records(path):
    data = read_file(path)
    pos = 0; B = 32768; rec = b''
    while pos + 7 <= len(data):
        left = B - (pos % B)
        if left < 7:
            pos += left; continue
        _crc, ln, rt = struct.unpack_from('<IHB', data, pos); pos += 7
        if rt == 0 and ln == 0:
            continue
        pl = data[pos:pos + ln]; pos += ln
        if rt == 1: yield pl
        elif rt == 2: rec = pl
        elif rt == 3: rec += pl
        elif rt == 4:
            rec += pl; yield rec; rec = b''

def parse_batch(rec):
    seq, cnt = struct.unpack_from('<QI', rec, 0); pos = 12
    for i in range(cnt):
        t = rec[pos]; pos += 1
        kl, pos = varint(rec, pos); k = rec[pos:pos + kl]; pos += kl
        if t == 1:
            vl, pos = varint(rec, pos); v = rec[pos:pos + vl]; pos += vl
            yield seq + i, 1, k, v
        else:
            yield seq + i, 0, k, None

def read_manifest(path):
    st = {'files': {}, 'log': None, 'next': None, 'last_seq': None, 'comparator': None, 'edits': 0}
    for rec in read_log_records(path):
        st['edits'] += 1
        pos = 0
        while pos < len(rec):
            tag, pos = varint(rec, pos)
            if tag == 1:
                l, pos = varint(rec, pos); st['comparator'] = rec[pos:pos + l].decode(); pos += l
            elif tag == 2: st['log'], pos = varint(rec, pos)
            elif tag == 3: st['next'], pos = varint(rec, pos)
            elif tag == 4: st['last_seq'], pos = varint(rec, pos)
            elif tag == 5:
                _lv, pos = varint(rec, pos); l, pos = varint(rec, pos); pos += l
            elif tag == 6:
                lv, pos = varint(rec, pos); n, pos = varint(rec, pos); st['files'].pop(n, None)
            elif tag == 7:
                lv, pos = varint(rec, pos); n, pos = varint(rec, pos); sz, pos = varint(rec, pos)
                l1, pos = varint(rec, pos); sm = rec[pos:pos + l1]; pos += l1
                l2, pos = varint(rec, pos); lg = rec[pos:pos + l2]; pos += l2
                st['files'][n] = (lv, sz, sm, lg)
            elif tag == 9: _pl, pos = varint(rec, pos)
            else:
                raise ValueError("unknown manifest tag %d" % tag)
    return st

def load_db(path, verbose=False):
    """Return dict user_key -> value (latest sequence wins, deletions removed)."""
    man = None
    cur = read_file(os.path.join(path, 'CURRENT'), 'r').strip()
    man = read_manifest(os.path.join(path, cur))
    best = {}  # key -> (seq, type, value)
    def feed(k, seq, t, v):
        o = best.get(k)
        if o is None or seq > o[0]:
            best[k] = (seq, t, v)
    for n in sorted(man['files']):
        fp = os.path.join(path, '%06d.ldb' % n)
        if not os.path.exists(fp):
            fp2 = os.path.join(path, '%06d.sst' % n)
            fp = fp2 if os.path.exists(fp2) else None
        if fp is None:
            if verbose: print("missing table", n)
            continue
        for k, seq, t, v in read_ldb(fp):
            feed(k, seq, t, v)
    logs = sorted(f for f in os.listdir(path) if f.endswith('.log'))
    for lg in logs:
        num = int(lg.split('.')[0])
        if man['log'] is not None and num < man['log']:
            continue
        for rec in read_log_records(os.path.join(path, lg)):
            for seq, t, k, v in parse_batch(rec):
                feed(k, seq, t, v)
    return {k: v[2] for k, v in best.items() if v[1] == 1}, man

# ------------------------------------------------------------------ table writing
class BlockBuilder:
    def __init__(self, interval=16):
        self.buf = bytearray(); self.restarts = [0]; self.counter = 0
        self.last = b''; self.interval = interval
    def add(self, key, val):
        sh = 0
        if self.counter < self.interval:
            m = min(len(self.last), len(key))
            while sh < m and self.last[sh] == key[sh]:
                sh += 1
        else:
            self.restarts.append(len(self.buf)); self.counter = 0
        self.buf += enc_varint(sh) + enc_varint(len(key) - sh) + enc_varint(len(val))
        self.buf += key[sh:] + val
        self.last = key; self.counter += 1
    def size(self):
        return len(self.buf) + 4 * len(self.restarts) + 4
    def finish(self):
        out = bytes(self.buf) + b''.join(struct.pack('<I', r) for r in self.restarts) + struct.pack('<I', len(self.restarts))
        return out
    def empty(self):
        return len(self.buf) == 0

def _emit_block(out, contents, ctype):
    if ctype == 4:
        co = zlib.compressobj(6, zlib.DEFLATED, -15)
        comp = co.compress(contents) + co.flush()
        if len(comp) >= len(contents) - len(contents) // 8:
            comp = contents; t = 0
        else:
            t = 4
    else:
        comp = contents; t = 0
    off = len(out)
    out += comp
    out.append(t)
    out += struct.pack('<I', mask_crc(crc32c(comp + bytes([t]))))
    return off, len(comp)

def write_table(path, items, seq_start=1, block_size=4096, ctype=4):
    """items: iterable of (user_key, value) sorted ascending by user_key. Returns (size, smallest_ikey, largest_ikey, nextseq)."""
    out = bytearray()
    idx = BlockBuilder(1)
    blk = BlockBuilder(16)
    seq = seq_start
    smallest = largest = None
    last_key = None
    def flush():
        nonlocal blk
        if blk.empty():
            return
        off, sz = _emit_block(out, blk.finish(), ctype)
        idx.add(last_ikey, enc_varint(off) + enc_varint(sz))
        blk = BlockBuilder(16)
    last_ikey = None
    for k, v in items:
        if last_key is not None:
            assert k > last_key, "items must be strictly sorted"
        ik = k + struct.pack('<Q', (seq << 8) | 1)
        seq += 1
        if smallest is None: smallest = ik
        largest = ik
        blk.add(ik, v)
        last_ikey = ik; last_key = k
        if blk.size() >= block_size:
            flush()
    flush()
    mb = BlockBuilder(1)
    moff, msz = _emit_block(out, mb.finish(), 0)
    ioff, isz = _emit_block(out, idx.finish(), 0)
    footer = enc_varint(moff) + enc_varint(msz) + enc_varint(ioff) + enc_varint(isz)
    footer += b'\x00' * (40 - len(footer))
    footer += struct.pack('<Q', MAGIC)
    out += footer
    with open(path, 'wb') as f:
        f.write(out)
    return len(out), smallest, largest, seq

def _log_record(payload, rtype=1):
    crc = mask_crc(crc32c(bytes([rtype]) + payload))
    return struct.pack('<IHB', crc, len(payload), rtype) + payload

def write_manifest(path, comparator, log_number, next_file, last_seq, files):
    """files: list of (level, number, size, smallest_ikey, largest_ikey). Single record, fits one block."""
    rec = bytearray()
    rec += enc_varint(1) + enc_varint(len(comparator)) + comparator.encode()
    rec += enc_varint(2) + enc_varint(log_number)
    rec += enc_varint(3) + enc_varint(next_file)
    rec += enc_varint(4) + enc_varint(last_seq)
    for lv, n, sz, sm, lg in files:
        rec += enc_varint(7) + enc_varint(lv) + enc_varint(n) + enc_varint(sz)
        rec += enc_varint(len(sm)) + sm + enc_varint(len(lg)) + lg
    # split into 32K log blocks if necessary
    out = bytearray(); data = bytes(rec); pos = 0; first = True
    B = 32768
    while True:
        left = B - (len(out) % B)
        if left < 7:
            out += b'\x00' * left; left = B
        avail = left - 7
        chunk = data[pos:pos + avail]; pos += len(chunk)
        last = pos >= len(data)
        if first and last: rt = 1
        elif first: rt = 2
        elif last: rt = 4
        else: rt = 3
        out += _log_record(chunk, rt)
        first = False
        if last: break
    with open(path, 'wb') as f:
        f.write(out)

# ------------------------------------------------------------------ NBT (Bedrock little-endian)
class NBTReader:
    def __init__(self, data, pos=0):
        self.d = data; self.p = pos
    def u8(self): v = self.d[self.p]; self.p += 1; return v
    def i16(self): v = struct.unpack_from('<h', self.d, self.p)[0]; self.p += 2; return v
    def u16(self): v = struct.unpack_from('<H', self.d, self.p)[0]; self.p += 2; return v
    def i32(self): v = struct.unpack_from('<i', self.d, self.p)[0]; self.p += 4; return v
    def i64(self): v = struct.unpack_from('<q', self.d, self.p)[0]; self.p += 8; return v
    def f32(self): v = struct.unpack_from('<f', self.d, self.p)[0]; self.p += 4; return v
    def f64(self): v = struct.unpack_from('<d', self.d, self.p)[0]; self.p += 8; return v
    def s(self):
        n = self.u16(); v = self.d[self.p:self.p + n].decode('utf-8', 'replace'); self.p += n; return v
    def payload(self, t):
        if t == 1: return self.u8()
        if t == 2: return self.i16()
        if t == 3: return self.i32()
        if t == 4: return self.i64()
        if t == 5: return self.f32()
        if t == 6: return self.f64()
        if t == 7:
            n = self.i32(); v = self.d[self.p:self.p + n]; self.p += n; return v
        if t == 8: return self.s()
        if t == 9:
            it = self.u8(); n = self.i32()
            return [self.payload(it) for _ in range(n)]
        if t == 10:
            r = {}
            while True:
                tt = self.u8()
                if tt == 0: return r
                nm = self.s(); r[nm] = self.payload(tt)
        if t == 11:
            n = self.i32(); return [self.i32() for _ in range(n)]
        if t == 12:
            n = self.i32(); return [self.i64() for _ in range(n)]
        raise ValueError("bad nbt tag %d at %d" % (t, self.p))

    def typed_payload(self, t):
        """like payload() but keeps tag types: compound -> {name: (type, value)}, list -> (elemtype, [values])"""
        if t == 10:
            r = {}
            while True:
                tt = self.u8()
                if tt == 0: return r
                nm = self.s(); r[nm] = (tt, self.typed_payload(tt))
        if t == 9:
            it = self.u8(); n = self.i32()
            return (it, [self.typed_payload(it) for _ in range(n)])
        return self.payload(t)
    def root(self):
        t = self.u8()
        nm = self.s()
        return nm, self.payload(t)

def parse_nbt_list(data):
    """Parse consecutive root compounds."""
    r = NBTReader(data); out = []
    while r.p < len(data):
        _n, v = r.root(); out.append(v)
    return out

# NBT writing helpers: tags are tuples (type, value)
def _ws(s):
    b = s.encode('utf-8'); return struct.pack('<H', len(b)) + b

def w_payload(t, v):
    if t == 1: return struct.pack('<B', v & 0xFF)
    if t == 2: return struct.pack('<h', v)
    if t == 3: return struct.pack('<i', v)
    if t == 4: return struct.pack('<q', v)
    if t == 5: return struct.pack('<f', v)
    if t == 6: return struct.pack('<d', v)
    if t == 8: return _ws(v)
    if t == 9:
        it, items = v
        return struct.pack('<B', it) + struct.pack('<i', len(items)) + b''.join(w_payload(it, x) for x in items)
    if t == 10:
        out = b''
        for k, (tt, vv) in v.items():
            out += struct.pack('<B', tt) + _ws(k) + w_payload(tt, vv)
        return out + b'\x00'
    raise ValueError(t)

def w_root(compound, name=''):
    return struct.pack('<B', 10) + _ws(name) + w_payload(10, compound)

# ------------------------------------------------------------------ keys / subchunks
TAG_NAMES = {43: 'Data3D', 44: 'Version', 45: 'Data2D', 46: 'Data2DLegacy', 47: 'SubChunk', 48: 'LegacyTerrain',
             49: 'BlockEntity', 50: 'Entity', 51: 'PendingTicks', 52: 'LegacyExtra', 53: 'BiomeState',
             54: 'FinalizedState', 55: 'ConversionData', 56: 'BorderBlocks', 57: 'HardSpawners', 58: 'RandomTicks',
             59: 'Checksums', 60: 'GenSeed', 61: 'PreCavesBlend', 62: 'BlendBiomeH', 63: 'MetaDataHash', 64: 'BlendData', 65: 'ActorDigestVer', 118: 'LegacyVersion'}

def parse_key(k):
    """Return (x, z, dim, tag, sub) for chunk keys, else None."""
    n = len(k)
    if n in (9, 10, 13, 14):
        x, z = struct.unpack_from('<ii', k, 0)
        dim = 0; p = 8
        if n in (13, 14):
            dim = struct.unpack_from('<i', k, 8)[0]; p = 12
        tag = k[p]
        if tag in TAG_NAMES:
            sub = struct.unpack_from('<b', k, p + 1)[0] if (tag == 47 and n in (10, 14)) else None
            if tag == 47 and sub is None:
                return None
            if tag != 47 and n in (10, 14):
                return None
            return x, z, dim, tag, sub
    return None

def make_key(x, z, dim, tag, sub=None):
    k = struct.pack('<ii', x, z)
    if dim: k += struct.pack('<i', dim)
    k += bytes([tag])
    if sub is not None: k += struct.pack('<b', sub)
    return k

class SubChunk:
    def __init__(self, data):
        self.raw = data
        self.version = data[0]
        pos = 1
        self.storages = []
        self.yidx = None
        if self.version in (8, 9):
            ns = data[pos]; pos += 1
            if self.version == 9:
                self.yidx = struct.unpack_from('<b', data, pos)[0]; pos += 1
        elif self.version == 1:
            ns = 1
        else:
            raise ValueError("subchunk version %d" % self.version)
        self.ranges = []
        self.hdr_end = pos
        for _ in range(ns):
            _s0 = pos
            hdr = data[pos]; pos += 1
            bits = hdr >> 1
            if bits == 0:
                words = None
            else:
                per = 32 // bits
                nw = (4096 + per - 1) // per
                words = struct.unpack_from('<%dI' % nw, data, pos); pos += 4 * nw
            if bits == 0:
                pc = 1          # uniform storage: a single palette entry follows directly, no count field
            else:
                pc = struct.unpack_from('<i', data, pos)[0]
                pos += 4
            r = NBTReader(data, pos)
            pal = []; rawpal = []
            for _i in range(pc):
                _p0 = r.p
                _n, c = r.root(); pal.append(c); rawpal.append(data[_p0:r.p])
            pos = r.p
            idxs = None
            if words is not None:
                per = 32 // bits; idxs = []
                mask = (1 << bits) - 1
                for w in words:
                    for j in range(per):
                        idxs.append((w >> (j * bits)) & mask)
                idxs = idxs[:4096]
            self.storages.append({'bits': bits, 'idx': idxs, 'pal': pal, 'rawpal': rawpal, 'hdr': hdr})
            self.ranges.append((_s0, pos))
        self.tail = data[pos:]

    def block_at(self, x, y, z, layer=0):
        st = self.storages[layer]
        if st['idx'] is None:
            return st['pal'][0]
        return st['pal'][st['idx'][(x * 16 + z) * 16 + y]]

def pal_name(p):
    return p.get('name', '?')

def verify_ldb(path):
    """Full structural check of a table: footer magic, every block CRC32C, index ordering, key ordering. Returns (blocks, entries)."""
    buf = read_file(path)
    assert struct.unpack('<Q', buf[-8:])[0] == MAGIC, 'bad magic'
    foot = buf[-48:]; p = 0
    mo, p = varint(foot, p); ms, p = varint(foot, p); io_, p = varint(foot, p); is_, p = varint(foot, p)
    def chk(off, size):
        raw = buf[off:off + size + 1]
        crc = struct.unpack_from('<I', buf, off + size + 1)[0]
        assert mask_crc(crc32c(raw)) == crc, 'CRC mismatch at %d' % off
    chk(mo, ms); chk(io_, is_)
    blocks = 0; entries = 0; last = None
    for _k, h in read_block(buf, io_, is_):
        off, q = varint(h, 0); sz, q = varint(h, q)
        chk(off, sz); blocks += 1
        for ik, v in read_block(buf, off, sz):
            if last is not None: assert ik[:-8] > last, 'order violation'
            last = ik[:-8]; entries += 1
    return blocks, entries
