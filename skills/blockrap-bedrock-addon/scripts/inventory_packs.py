#!/usr/bin/env python3
"""Inventory extracted Bedrock packs (folders or a folder of .mcpack/.mcaddon contents).
Usage: python inventory_packs.py <dir_with_packs> [--collisions]
Prints per pack: name, version, min_engine, module types (script versions), dependencies, file counts by top folder, size.
--collisions lists file paths that exist in more than one resource pack (they must be merged, not overwritten)."""
import os, sys, json, re, collections
def jload(p):
    t = open(p, encoding='utf-8-sig', errors='replace').read(); t = re.sub(r'(?m)^\s*//.*$', '', t)
    try: return json.loads(t)
    except Exception:
        try: return json.loads(re.sub(r',\s*([}\]])', r'\1', t))
        except Exception: return None
def find_packs(root):
    out = []
    for r, ds, fs in os.walk(root):
        if 'manifest.json' in fs and 'subpacks' not in r.split(os.sep): out.append(r)
    return sorted(out, key=len)
def main(root, collisions=False):
    seen = []; allf = collections.defaultdict(list)
    for base in find_packs(root):
        if any(base.startswith(s + os.sep) for s in seen): continue
        seen.append(base); m = jload(os.path.join(base, 'manifest.json')) or {}; h = m.get('header', {})
        files = [os.path.relpath(os.path.join(r, f), base) for r, ds, fs in os.walk(base) for f in fs]
        top = collections.Counter(f.split(os.sep)[0] for f in files)
        mods = [(x.get('type'), x.get('language') or '', x.get('version')) for x in m.get('modules', [])]
        deps = [(d.get('module_name') or d.get('uuid', '')[:8], d.get('version')) for d in m.get('dependencies', [])]
        size = sum(os.path.getsize(os.path.join(base, f)) for f in files)
        print(f"{os.path.relpath(base, root)[:40]:40s} | {h.get('name')} v{'.'.join(map(str, h.get('version', [])))} eng{h.get('min_engine_version')} | {mods} {deps} | {len(files)} files {size // 1024} KB | {dict(top.most_common(8))}")
        if any(x.get('type') == 'resources' for x in m.get('modules', [])):
            for f in files:
                if not f.startswith('subpacks') and f not in ('manifest.json', 'pack_icon.png'): allf[f].append(os.path.basename(base))
    if collisions:
        d = {k: v for k, v in allf.items() if len(v) > 1}
        print(f"\npaths present in more than one resource pack: {len(d)}")
        for k, v in d.items(): print("  ", k, v)
if __name__ == '__main__': main(sys.argv[1], '--collisions' in sys.argv)
