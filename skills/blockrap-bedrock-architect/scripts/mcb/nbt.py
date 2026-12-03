"""Minimal little-endian NBT reader/writer (Bedrock Edition). Needs only numpy.

.mcstructure files are *uncompressed little-endian* NBT with an unnamed root compound.
Typed wrappers matter: Bedrock cares whether a state is a Byte (booleans), Int or String.
"""
import struct
import numpy as np

END, BYTE, SHORT, INT, LONG, FLOAT, DOUBLE, BYTE_ARRAY, STRING, LIST, COMPOUND, INT_ARRAY, LONG_ARRAY = range(13)


class Byte(int): pass
class Short(int): pass
class Int(int): pass
class Long(int): pass
class Float(float): pass
class Double(float): pass
class String(str): pass
class Compound(dict): pass


class List(list):
    """NBT list. `elem` = element tag id (inferred from the first item when omitted)."""

    def __init__(self, items=(), elem=None):
        super().__init__(items)
        self.elem = elem


class IntList:
    """TAG_List of TAG_Int backed by a numpy array (fast path for huge block-index lists)."""

    def __init__(self, arr):
        self.arr = np.ascontiguousarray(arr, dtype="<i4")

    def __len__(self):
        return len(self.arr)

    def __iter__(self):
        return iter(self.arr.tolist())

    def tolist(self):
        return self.arr.tolist()


def _tid(v):
    if isinstance(v, bool):
        return BYTE
    if isinstance(v, Byte):
        return BYTE
    if isinstance(v, Short):
        return SHORT
    if isinstance(v, Int):
        return INT
    if isinstance(v, Long):
        return LONG
    if isinstance(v, Float):
        return FLOAT
    if isinstance(v, Double):
        return DOUBLE
    if isinstance(v, String):
        return STRING
    if isinstance(v, dict):
        return COMPOUND
    if isinstance(v, (list, tuple, IntList)):
        return LIST
    if isinstance(v, int):
        return INT
    if isinstance(v, float):
        return FLOAT
    if isinstance(v, str):
        return STRING
    raise TypeError(f"cannot encode {type(v)} as NBT")


def _wstr(out, s):
    b = s.encode("utf-8")
    out += struct.pack("<H", len(b))
    out += b


def _wpayload(out, v, tid):
    if tid == BYTE:
        out += struct.pack("<b", int(v))
    elif tid == SHORT:
        out += struct.pack("<h", int(v))
    elif tid == INT:
        out += struct.pack("<i", int(v))
    elif tid == LONG:
        out += struct.pack("<q", int(v))
    elif tid == FLOAT:
        out += struct.pack("<f", float(v))
    elif tid == DOUBLE:
        out += struct.pack("<d", float(v))
    elif tid == STRING:
        _wstr(out, str(v))
    elif tid == COMPOUND:
        for k, x in v.items():
            t = _tid(x)
            out.append(t)
            _wstr(out, k)
            _wpayload(out, x, t)
        out.append(END)
    elif tid == LIST:
        if isinstance(v, IntList):
            out.append(INT)
            out += struct.pack("<i", len(v.arr))
            out += v.arr.tobytes()
            return
        items = list(v)
        elem = getattr(v, "elem", None)
        if elem is None:
            elem = _tid(items[0]) if items else END
        out.append(elem)
        out += struct.pack("<i", len(items))
        for x in items:
            _wpayload(out, x, elem)
    else:
        raise TypeError(f"unsupported tag id {tid}")


def dumps(root, name=""):
    """Serialize a Compound/dict as little-endian NBT with a named (default empty) root."""
    out = bytearray([COMPOUND])
    _wstr(out, name)
    _wpayload(out, root, COMPOUND)
    return bytes(out)


class _Reader:
    def __init__(self, data):
        self.d = data
        self.p = 0

    def u(self, fmt, n):
        v = struct.unpack_from(fmt, self.d, self.p)[0]
        self.p += n
        return v

    def string(self):
        n = self.u("<H", 2)
        s = self.d[self.p:self.p + n].decode("utf-8")
        self.p += n
        return String(s)

    def payload(self, tid):
        if tid == BYTE:
            return Byte(self.u("<b", 1))
        if tid == SHORT:
            return Short(self.u("<h", 2))
        if tid == INT:
            return Int(self.u("<i", 4))
        if tid == LONG:
            return Long(self.u("<q", 8))
        if tid == FLOAT:
            return Float(self.u("<f", 4))
        if tid == DOUBLE:
            return Double(self.u("<d", 8))
        if tid == STRING:
            return self.string()
        if tid == BYTE_ARRAY:
            n = self.u("<i", 4)
            b = self.d[self.p:self.p + n]
            self.p += n
            return bytes(b)
        if tid == INT_ARRAY:
            n = self.u("<i", 4)
            arr = np.frombuffer(self.d, dtype="<i4", count=n, offset=self.p).copy()
            self.p += 4 * n
            return IntList(arr)
        if tid == LONG_ARRAY:
            n = self.u("<i", 4)
            arr = np.frombuffer(self.d, dtype="<i8", count=n, offset=self.p).copy()
            self.p += 8 * n
            return arr
        if tid == LIST:
            elem = self.d[self.p]
            self.p += 1
            n = self.u("<i", 4)
            if elem == INT:
                arr = np.frombuffer(self.d, dtype="<i4", count=n, offset=self.p).copy()
                self.p += 4 * n
                return IntList(arr)
            lst = List(elem=elem)
            for _ in range(n):
                lst.append(self.payload(elem))
            return lst
        if tid == COMPOUND:
            c = Compound()
            while True:
                t = self.d[self.p]
                self.p += 1
                if t == END:
                    break
                k = str(self.string())
                c[k] = self.payload(t)
            return c
        raise ValueError(f"unknown tag id {tid} at byte {self.p}")


def loads(data):
    """Parse little-endian NBT bytes -> (root_name, Compound)."""
    r = _Reader(data)
    t = r.d[0]
    r.p = 1
    if t != COMPOUND:
        raise ValueError(f"root tag is {t}, expected compound (is this really an uncompressed Bedrock NBT file?)")
    name = str(r.string())
    return name, r.payload(COMPOUND)
