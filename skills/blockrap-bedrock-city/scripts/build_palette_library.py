#!/usr/bin/env python3
"""Harvest every palette entry (exact raw NBT bytes) used in a Bedrock world -> palette_lib.json.
Usage: python build_palette_library.py <world_folder> <out.json>
Why: block-state schemas change between game versions; cloning an entry that the world already contains (and only changing state VALUES)
guarantees correct tag types and key sets. Anything missing falls back to a typed guess.
The file is JSON on purpose: it is plain data, and reading it can never run code (a pickle file can).
Format: {"entries": [{"name": "minecraft:stone", "states": {"key": "value"}, "raw_hex": "0a00..."}]}; raw_hex is the exact NBT."""
import sys, os, json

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
    entries = [{'name': name, 'states': dict(states), 'raw_hex': raw.hex()} for (name, states), raw in sorted(lib.items())]
    with open(out, 'w', encoding='utf-8') as f: json.dump({'entries': entries}, f, indent=1)
    print(len(lib), 'palette entries,', len({k[0] for k in lib}), 'distinct block names ->', out)
if __name__ == '__main__': main(sys.argv[1], sys.argv[2])
