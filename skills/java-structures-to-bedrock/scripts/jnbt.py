import struct, gzip, zlib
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
            n = self.i32(); v = self.d[self.p:self.p + n]; self.p += n; return v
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
        raise ValueError('bad tag %d at %d' % (t, self.p))
    def root(self):
        t = self.u8(); nm = self.s(); return nm, self.payload(t)

def load_gz_nbt(path):
    d = open(path, 'rb').read()
    try: d = gzip.decompress(d)
    except Exception: pass
    return JR(d).root()[1]

def load_bp(path):
    d = open(path, 'rb').read()
    assert d[:4] == bytes.fromhex('0ae5bb36')
    hl = struct.unpack('>I', d[4:8])[0]
    hdr = JR(d, 8).root()[1]
    p = 8 + hl
    pl = struct.unpack('>I', d[p:p + 4])[0]; png = d[p + 4:p + 4 + pl]; p += 4 + pl
    dl = struct.unpack('>I', d[p:p + 4])[0]; body = gzip.decompress(d[p + 4:p + 4 + dl])
    return hdr, png, body
