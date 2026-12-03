import sys, pickle, struct
sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import bdb

class World:
    def __init__(self, db):
        self.db = db; self.cache = {}
    def sub(self, dim, cx, cz, sy):
        key = (dim, cx, cz, sy)
        if key in self.cache: return self.cache[key]
        k = bdb.make_key(cx, cz, dim, 47, sy)
        v = self.db.get(k)
        sc = bdb.SubChunk(v) if v else None
        self.cache[key] = sc
        return sc
    def block(self, dim, x, y, z, layer=0):
        sc = self.sub(dim, x >> 4, z >> 4, y >> 4)
        if sc is None: return None
        if layer >= len(sc.storages): return {'name': 'minecraft:air'}
        return sc.block_at(x & 15, y & 15, z & 15, layer)
    def name(self, dim, x, y, z):
        b = self.block(dim, x, y, z)
        return None if b is None else b.get('name', '?').replace('minecraft:', '')
    def states(self, dim, x, y, z):
        b = self.block(dim, x, y, z)
        return {} if b is None else {k: (v if not isinstance(v, (bytes,)) else v) for k, v in b.get('states', {}).items()}
