import struct, gzip, zlib

MAX_UNPACKED = 1 << 30      # refuse gzip data that unpacks to more than 1 GiB (a "zip bomb" would otherwise fill the memory)
BP_MAGIC = bytes.fromhex('0ae5bb36')


class NbtError(ValueError):
    """The file is damaged, cut short, too large, or not the kind of NBT file the loader expects."""


class JR:
    """big-endian (Java) NBT reader"""
    def __init__(self, d, p=0): self.d = d; self.p = p
    def u8(self): v = self.d[self.p]; self.p += 1; return v
    def i8(self): v = struct.unpack_from('>b', self.d, self.p)[0]; self.p += 1; return v
    def i16(self): v = struct.unpack_from('>h', self.d, self.p)[0]; self.p += 2; return v
    def u16(self): v = struct.unpack_from('>H', self.d, self.p)[0]; self.p += 2; return v
    def i32(self): v = struct.unpack_from('>i', self.d, self.p)[0]; self.p += 4; return v
    def i64(self): v = struct.unpack_from('>q', self.d, self.p)[0]; self.p += 8; return v
    def f32(self): v = struct.unpack_from('>f', self.d, self.p)[0]; self.p += 4; return v
    def f64(self): v = struct.unpack_from('>d', self.d, self.p)[0]; self.p += 8; return v
    def s(self):
        n = self.u16(); v = self.d[self.p:self.p + n].decode('utf-8', 'replace'); self.p += n; return v
    def payload(self, t):
        if t == 1: return self.i8()
        if t == 2: return self.i16()
        if t == 3: return self.i32()
        if t == 4: return self.i64()
        if t == 5: return self.f32()
        if t == 6: return self.f64()
        if t == 7:
            n = self.i32()
            if n < 0 or self.p + n > len(self.d): raise NbtError('truncated NBT data (a byte array is longer than the file)')
            v = self.d[self.p:self.p + n]; self.p += n; return v
        if t == 8: return self.s()
        if t == 9:
            it = self.u8(); n = self.i32(); return [self.payload(it) for _ in range(n)]
        if t == 10:
            r = {}
            while True:
                tt = self.u8()
                if tt == 0: return r
                nm = self.s(); r[nm] = self.payload(tt)
        if t == 11:
            n = self.i32(); v = struct.unpack_from('>%di' % n, self.d, self.p); self.p += 4 * n; return list(v)
        if t == 12:
            n = self.i32(); v = struct.unpack_from('>%dq' % n, self.d, self.p); self.p += 8 * n; return list(v)
        raise NbtError('bad NBT tag %d at byte %d' % (t, self.p))
    def root(self):
        try:
            t = self.u8(); nm = self.s(); return nm, self.payload(t)
        except (IndexError, struct.error, RecursionError) as e:
            raise NbtError('truncated or damaged NBT data (%s)' % type(e).__name__) from None


def _read(path):
    with open(path, 'rb') as f: return f.read()


def gunzip(data):
    """Unpack gzip data (one or more members). Stops with NbtError when the data is damaged, cut short or too large."""
    out = []; total = 0
    while data:
        z = zlib.decompressobj(16 + zlib.MAX_WBITS)
        try: chunk = z.decompress(data, MAX_UNPACKED - total + 1)
        except zlib.error as e: raise NbtError('damaged gzip data (%s)' % e) from None
        total += len(chunk)
        if total > MAX_UNPACKED: raise NbtError('refusing to unpack more than %d MiB of data' % (MAX_UNPACKED >> 20))
        if not z.eof: raise NbtError('gzip data is cut short')
        out.append(chunk); data = z.unused_data.lstrip(b'\x00')
    return b''.join(out)


def load_gz_nbt(path):
    d = _read(path)
    if d[:2] == b'\x1f\x8b': d = gunzip(d)      # a plain, uncompressed NBT file is read as it is
    return JR(d).root()[1]


def load_bp(path):
    d = _read(path)
    if d[:4] != BP_MAGIC: raise NbtError('not an Axiom .bp file (the first four bytes are wrong)')
    try:
        hl = struct.unpack('>I', d[4:8])[0]
        hdr = JR(d, 8).root()[1]
        p = 8 + hl
        pl = struct.unpack('>I', d[p:p + 4])[0]
        if p + 4 + pl > len(d): raise NbtError('the .bp file is cut short (the thumbnail)')
        png = d[p + 4:p + 4 + pl]; p += 4 + pl
        dl = struct.unpack('>I', d[p:p + 4])[0]
    except struct.error: raise NbtError('the .bp file is cut short') from None
    if p + 4 + dl > len(d): raise NbtError('the .bp file is cut short (the block data)')
    return hdr, png, gunzip(d[p + 4:p + 4 + dl])
