#!/usr/bin/env python3
"""Validate the packs embedded in a Bedrock world folder after a merge.
Usage: python check_pack_merge.py <world_folder>
Checks: JSON validity (lenient: reports only), manifests, uuid uniqueness, world_*_packs.json <-> folders (id + version), dangling pack
dependencies, relative `import` targets exist, `node --check` on every .js (if node is installed), and flags Script API patterns removed in 2.0."""
import os, sys, json, re, subprocess, shutil
OLD_API = [r'runCommandAsync', r'worldInitialize', r'\.getEntities\(\s*\)']
def main(world):
    ids = {}; problems = 0
    for kind in ('behavior_packs', 'resource_packs'):
        base = os.path.join(world, kind)
        if not os.path.isdir(base): continue
        for d in sorted(os.listdir(base)):
            mp = os.path.join(base, d, 'manifest.json')
            try: m = json.load(open(mp, encoding='utf-8-sig'))
            except Exception as e: print('BAD manifest', kind, d, e); problems += 1; continue
            u = m['header']['uuid']
            if u in ids: print('DUPLICATE uuid', u, d); problems += 1
            ids[u] = (kind, tuple(m['header']['version']), d, m)
    for lst, kind in (('world_behavior_packs.json', 'behavior_packs'), ('world_resource_packs.json', 'resource_packs')):
        p = os.path.join(world, lst)
        if not os.path.exists(p): continue
        entries = json.load(open(p)); seen = set()
        for e in entries:
            got = ids.get(e['pack_id'])
            ok = bool(got) and got[0] == kind and list(got[1]) == list(e['version'])
            if e['pack_id'] in seen: print('DUPLICATE activation', lst, e['pack_id']); problems += 1
            seen.add(e['pack_id'])
            if not ok: print('MISMATCH', lst, e['pack_id'][:8], e['version'], '->', got and got[2:3]); problems += 1
    for u, (kind, ver, d, m) in ids.items():
        for dep in m.get('dependencies', []):
            if 'uuid' in dep and dep['uuid'] not in ids: print('DANGLING dependency in', d, dep); problems += 1
    node = shutil.which('node'); njs = 0; bad_imp = 0
    for u, (kind, ver, d, m) in ids.items():
        sdir = os.path.join(world, kind, d, 'scripts')
        for r, ds, fs in os.walk(sdir):
            for f in fs:
                if not f.endswith('.js'): continue
                p = os.path.join(r, f); t = open(p, encoding='utf-8', errors='replace').read(); njs += 1
                for pat in OLD_API:
                    if re.search(pat, t): print('Script API 2.0 removal pattern', pat, 'in', os.path.relpath(p, world)); problems += 1
                for imp in re.findall(r'(?:import|export)[^;\n]*?from\s+[\'"](\.[^\'"]+)[\'"]|import\s+[\'"](\.[^\'"]+)[\'"]', t):
                    rel = imp[0] or imp[1]
                    if not os.path.exists(os.path.normpath(os.path.join(r, rel))): print('UNRESOLVED import', rel, 'in', os.path.relpath(p, world)); bad_imp += 1; problems += 1
                if node:
                    res = subprocess.run([node, '--check', p], capture_output=True, text=True)
                    if res.returncode: print('SYNTAX', os.path.relpath(p, world), res.stderr.strip().splitlines()[:2]); problems += 1
    print(f"packs: {len(ids)} | js files: {njs} | node check: {'yes' if node else 'node not installed'} | problems: {problems}")
if __name__ == '__main__': main(sys.argv[1])
