#!/usr/bin/env python3
"""Inventory extracted Bedrock packs (folders that hold a manifest.json, for example the contents of .mcpack files).

Usage: python inventory_packs.py <folder_with_packs> [--collisions]

Prints one line per pack: name, version, minimum engine version, module types with their versions, dependencies,
file counts for the biggest top folders, and size. With --collisions it also lists the file paths that more than one
resource pack provides: those files must be merged, never overwritten.

Exit code: 0 when at least one pack was found, 1 when none was, 2 when the folder cannot be read.
"""
import argparse
import collections
import json
import os
import re
import sys


def jload(path):
    """Read a manifest the way the game does: whole-line // comments and trailing commas are accepted.

    Returns None when the file cannot be read or is not JSON even then.
    """
    try:
        with open(path, encoding='utf-8-sig', errors='replace') as handle:
            text = handle.read()
    except OSError:
        return None
    text = re.sub(r'(?m)^\s*//.*$', '', text)
    for candidate in (text, re.sub(r',\s*([}\]])', r'\1', text)):
        try:
            return json.loads(candidate)
        except (ValueError, RecursionError):
            pass  # try the next form
    return None


def find_packs(root):
    """Folders below root that hold a manifest.json (not inside a subpacks folder), outer folders first."""
    found = []
    for folder, _dirs, names in os.walk(root):
        if 'manifest.json' in names and 'subpacks' not in os.path.relpath(folder, root).split(os.sep):
            found.append(folder)
    return sorted(found, key=lambda path: (len(path), path))


def dicts(value):
    """The entries of a list that are objects. Anything else gives an empty list."""
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def show_version(value):
    """[1, 0, 0] and "1.0.0" are both shown as 1.0.0."""
    if isinstance(value, list):
        return '.'.join(map(str, value))
    return str(value) if isinstance(value, str) else '?'


def size_of(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0  # for example a link that points nowhere


def main(root, collisions=False):
    """Print the inventory and return how many packs were found."""
    packs = []
    by_path = collections.defaultdict(list)  # resource pack file -> folders of the packs that provide it
    for base in find_packs(root):
        if any(base.startswith(outer + os.sep) for outer in packs):
            continue  # a pack inside another pack
        packs.append(base)
        manifest = jload(os.path.join(base, 'manifest.json'))
        manifest = manifest if isinstance(manifest, dict) else {}
        header = manifest.get('header') if isinstance(manifest.get('header'), dict) else {}
        files = sorted(os.path.relpath(os.path.join(folder, name), base).replace(os.sep, '/')
                       for folder, _dirs, names in os.walk(base) for name in names)
        top = collections.Counter(path.split('/')[0] for path in files)
        modules = [(item.get('type'), item.get('language') or '', item.get('version')) for item in dicts(manifest.get('modules'))]
        needs = [(item.get('module_name') or str(item.get('uuid', ''))[:8], item.get('version'))
                 for item in dicts(manifest.get('dependencies'))]
        size = sum(size_of(os.path.join(base, path)) for path in files)
        shown = os.path.relpath(base, root).replace(os.sep, '/')
        print(f"{shown[:40]:40s} | {header.get('name')} v{show_version(header.get('version'))} "
              f"eng{header.get('min_engine_version')} | {modules} {needs} | {len(files)} files {size // 1024} KB | "
              f"{dict(top.most_common(8))}")
        if any(item.get('type') == 'resources' for item in dicts(manifest.get('modules'))):
            for path in files:
                if path.split('/')[0] != 'subpacks' and path not in ('manifest.json', 'pack_icon.png'):
                    by_path[path].append(os.path.basename(base))
    if not packs:
        print('no pack found: there is no manifest.json below', root)
    if collisions:
        shared = {path: owners for path, owners in sorted(by_path.items()) if len(owners) > 1}
        print(f"\npaths present in more than one resource pack: {len(shared)}")
        for path, owners in shared.items():
            print("  ", path, owners)
    return len(packs)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], epilog='Exit code: 0 a pack was found, '
                                     '1 no pack was found, 2 the folder cannot be read.')
    parser.add_argument('folder', help='the folder to search; every folder below it that holds a manifest.json is a pack')
    parser.add_argument('--collisions', action='store_true',
                        help='also list the files that more than one resource pack provides')
    arguments = parser.parse_args()
    if not os.path.isdir(arguments.folder):
        parser.error('not a folder: %s' % arguments.folder)
    sys.exit(0 if main(arguments.folder, arguments.collisions) else 1)
