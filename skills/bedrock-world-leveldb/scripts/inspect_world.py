#!/usr/bin/env python3
"""Inventory of a Bedrock world folder (the folder that contains `db/` and `level.dat`).
Usage: python inspect_world.py <world_folder> [--commands]
Prints: key counts per dimension/tag, non-chunk keys, block-entity ids, End columns, level.dat flags."""
import sys, os, struct, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb

def read_level(path):
    d = open(path, 'rb').read(); ver, ln = struct.unpack_from('<ii', d, 0)
    r = bdb.NBTReader(d, 8); r.u8(); name = r.s(); return ver, r.payload(10)

def main(world, show_cmd=False):
    db, man = bdb.load_db(os.path.join(world, 'db'))
    print(f"keys: {len(db)} | tables: {len(man['files'])} | manifest comparator: {man['comparator']}")
    cnt = collections.Counter(); size = collections.Counter(); cols = collections.defaultdict(set); other = collections.Counter()
    be = collections.Counter(); cmd = 0
    for k, v in db.items():
        pk = bdb.parse_key(k)
        if pk:
            x, z, dim, tag, sub = pk
            cnt[(dim, bdb.TAG_NAMES[tag])] += 1; size[(dim, bdb.TAG_NAMES[tag])] += len(v); cols[dim].add((x, z))
            if tag == 49:
                for n in bdb.parse_nbt_list(v):
                    be[(dim, n.get('id'))] += 1
                    if n.get('id') == 'CommandBlock': cmd += 1
        else:
            nm = k[:12].decode('latin1') if all(32 <= b < 127 for b in k[:12]) else k[:6].hex()
            other[nm if len(k) < 24 else nm[:11] + '..'] += 1
    print("chunk columns per dimension:", {d: len(s) for d, s in sorted(cols.items())})
    for key in sorted(cnt): print(f"  dim{key[0]} {key[1]:16s} {cnt[key]:7d}  {size[key] / 1024:9.0f} KB")
    print("block entities:", dict(sorted(be.items(), key=lambda t: -t[1])[:15]))
    print("command blocks:", cmd)
    print("non-chunk keys:", dict(other.most_common(20)))
    lp = os.path.join(world, 'level.dat')
    if os.path.exists(lp):
        ver, lv = read_level(lp)
        keys = ['LevelName', 'GameType', 'Generator', 'commandsEnabled', 'sendcommandfeedback', 'commandblockoutput', 'functioncommandlimit', 'maxcommandchainlength',
                'randomtickspeed', 'serverChunkTickRange', 'experiments', 'lastOpenedWithVersion']
        print("level.dat (storage version %d):" % ver, {k: lv[k] for k in keys if k in lv})

if __name__ == '__main__':
    main(sys.argv[1], '--commands' in sys.argv)
