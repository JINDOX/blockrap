#!/usr/bin/env python3
"""Harvest every palette entry (exact raw NBT bytes) used in a Bedrock world -> palette_lib.pkl.
Usage: python build_palette_library.py <world_folder> <out.pkl>
Why: block-state schemas change between game versions; cloning an entry that the world already contains (and only changing state VALUES)
guarantees correct tag types and key sets. Anything missing falls back to a typed guess."""
import sys, os, pickle

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb
def main(world, out):
    db, _ = bdb.load_db(os.path.join(world, 'db')); lib = {}
    for k, v in db.items():
        pk = bdb.parse_key(k)
        if pk and pk[3] == 47:
            for st in bdb.SubChunk(v).storages:
                for p, raw in zip(st['pal'], st['rawpal']):
                    key = (p['name'], tuple(sorted((a, str(b)) for a, b in p.get('states', {}).items())))
                    lib.setdefault(key, raw)
    pickle.dump(lib, open(out, 'wb')); print(len(lib), 'palette entries,', len({k[0] for k in lib}), 'distinct block names ->', out)
if __name__ == '__main__': main(sys.argv[1], sys.argv[2])
