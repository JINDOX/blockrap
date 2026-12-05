#!/usr/bin/env python3
"""Verify a (modified) Bedrock world database.
Usage: python verify_world_db.py <world_folder> [baseline_world_folder]
Checks: table CRC32C + key order, manifest, every subchunk decodes, and (with a baseline) lists which key categories differ."""
import sys, os, struct, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb

def main(world, baseline=None):
    p = os.path.join(world, 'db'); cur = bdb.read_file(os.path.join(p, 'CURRENT'), 'r').strip()
    man = bdb.read_manifest(os.path.join(p, cur))
    for n in sorted(man['files']):
        b, e = bdb.verify_ldb(os.path.join(p, '%06d.ldb' % n)); print(f"table {n:06d}: {b} blocks, {e} entries, CRC+order OK")
    db, _ = bdb.load_db(p)
    bad = 0; subs = 0
    for k, v in db.items():
        pk = bdb.parse_key(k)
        if pk and pk[3] == 47:
            subs += 1
            try: bdb.SubChunk(v)
            except Exception as ex:
                bad += 1
                if bad < 5: print("  subchunk decode failure", pk, ex)
    print(f"keys {len(db)} | subchunks decoded {subs} | failures {bad}")
    if baseline:
        base, _ = bdb.load_db(os.path.join(baseline, 'db')); chg = collections.Counter()
        for k in set(db) | set(base):
            a, b = db.get(k), base.get(k)
            if a == b: continue
            pk = bdb.parse_key(k)
            cat = f"dim{pk[2]} {bdb.TAG_NAMES[pk[3]]}" if pk else ('digp' if k.startswith(b'digp') else 'actorprefix' if k.startswith(b'actorprefix') else k[:14].decode('latin1'))
            chg[(cat, 'added' if b is None else 'removed' if a is None else 'changed')] += 1
        print("differences vs baseline:"); [print("  ", k, v) for k, v in sorted(chg.items())]

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
