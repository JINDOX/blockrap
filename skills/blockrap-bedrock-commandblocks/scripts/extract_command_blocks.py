#!/usr/bin/env python3
"""Extract every command block of a Bedrock world, rebuild the chains, classify them.
Usage: python extract_command_blocks.py <world_folder> <out.json>
Output JSON: {"rows":[...every command block...], "heads":[{"head":row,"chain":[rows],"class":...}], "summary":{...}}
Facts used (verified on a 1105-block world):
  * the REAL mode is the block type (command_block / repeating_command_block / chain_command_block), not LPCommandMode
  * `auto` (NBT) = Always Active; chain blocks follow the head along facing_direction (0 down,1 up,2 north,3 south,4 west,5 east)
  * conditional_bit lives in the block state; TickDelay in the NBT."""
import sys, os, json, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb

FACE = {0: (0, -1, 0), 1: (0, 1, 0), 2: (0, 0, -1), 3: (0, 0, 1), 4: (-1, 0, 0), 5: (1, 0, 0)}
def main(world, out):
    db, _ = bdb.load_db(os.path.join(world, 'db'))
    subs = {}
    def block(dim, x, y, z):
        k = (dim, x >> 4, z >> 4, y >> 4)
        if k not in subs:
            v = db.get(bdb.make_key(k[1], k[2], dim, 47, k[3])); subs[k] = bdb.SubChunk(v) if v else None
        sc = subs[k]
        return None if sc is None else sc.block_at(x & 15, y & 15, z & 15)
    rows = []
    for k, v in db.items():
        pk = bdb.parse_key(k)
        if not pk or pk[3] != 49: continue
        for n in bdb.parse_nbt_list(v):
            if n.get('id') != 'CommandBlock': continue
            b = block(pk[2], n['x'], n['y'], n['z']) or {}
            st = b.get('states', {})
            rows.append(dict(dim=pk[2], x=n['x'], y=n['y'], z=n['z'], block=b.get('name', '?').replace('minecraft:', ''),
                             facing=st.get('facing_direction'), conditional=st.get('conditional_bit'), auto=n.get('auto'), delay=n.get('TickDelay', 0),
                             first_tick=n.get('ExecuteOnFirstTick'), cmd=n.get('Command', ''), name=n.get('CustomName', '')))
    by = {(r['dim'], r['x'], r['y'], r['z']): r for r in rows}
    heads, seen = [], set()
    for r in rows:
        if r['block'] == 'chain_command_block': continue
        chain, cur = [], r
        while True:
            v = FACE.get(cur['facing'])
            nk = None if v is None else (cur['dim'], cur['x'] + v[0], cur['y'] + v[1], cur['z'] + v[2])
            n = by.get(nk)
            if n is None or n['block'] != 'chain_command_block' or nk in seen: break
            seen.add(nk); chain.append(n); cur = n
        # redstone-block neighbour => permanently powered ("static")
        static = False
        if r['auto'] == 0:
            for d, (dx, dy, dz) in FACE.items():
                nb = block(r['dim'], r['x'] + dx, r['y'] + dy, r['z'] + dz)
                if nb and nb.get('name') == 'minecraft:redstone_block': static = True
        cls = ('continuous' if r['block'] == 'repeating_command_block' and r['auto'] == 1 else
               'continuous-static-powered' if r['block'] == 'repeating_command_block' and static else
               'impulse-always-on' if r['block'] == 'command_block' and r['auto'] == 1 else
               'redstone-triggered')
        heads.append(dict(head=r, chain=chain, **{'class': cls}))
    orphans = [r for r in rows if r['block'] == 'chain_command_block' and (r['dim'], r['x'], r['y'], r['z']) not in seen]
    summary = dict(total=len(rows), heads=len(heads), chain_blocks=len(seen), orphan_chain_blocks=len(orphans),
                   classes=dict(collections.Counter(h['class'] for h in heads)), blocks=dict(collections.Counter(r['block'] for r in rows)))
    with open(out, 'w', encoding='utf-8') as f:      # utf-8 on purpose: command text and names may be Arabic or any other script
        json.dump(dict(rows=rows, heads=heads, summary=summary), f, ensure_ascii=False, indent=1)
    print(json.dumps(summary, indent=1))
if __name__ == '__main__': main(sys.argv[1], sys.argv[2])
