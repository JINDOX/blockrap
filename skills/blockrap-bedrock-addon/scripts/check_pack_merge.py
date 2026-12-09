#!/usr/bin/env python3
"""Validate the packs embedded in a Bedrock world folder after a merge.

Usage: python check_pack_merge.py <world_folder>

Checks: JSON validity of the manifests and of world_*_packs.json (it reports and goes on), the manifest fields it
needs, uuid uniqueness, world_*_packs.json <-> pack folders (id, kind and version), dangling pack dependencies,
relative `import` targets that do not exist, `node --check` on every .js file (if node is installed), and the Script
API patterns that were removed in 2.0. A getEntities() call without a filter is only a note: it is valid, but it
reads every entity (see references/performance.md).

A version may be written as [1, 0, 0] or as the string "1.0.0". Both mean the same.

Exit code: 0 when nothing was reported, 1 when problems were reported, 2 when the folder cannot be read.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

REMOVED_IN_2 = [r'runCommandAsync', r'worldInitialize']
UNFILTERED = r'\.getEntities\(\s*\)'
# import ... from './x.js'   export ... from './x.js'   import './x.js'   (a statement may run over several lines)
IMPORT = re.compile(r"""(?:import|export)\s*[^;'"]*?\bfrom\s*['"](\.[^'"]+)['"]|import\s*['"](\.[^'"]+)['"]""")
PACK_LISTS = (('world_behavior_packs.json', 'behavior_packs'), ('world_resource_packs.json', 'resource_packs'))


def read_json(path):
    """(data, None), or (None, why the file cannot be used). A byte-order mark is accepted."""
    try:
        with open(path, encoding='utf-8-sig') as handle:
            return json.load(handle), None
    except OSError as error:
        return None, error.strerror or str(error)
    except ValueError as error:  # also a file that is not UTF-8
        return None, str(error)
    except RecursionError:
        return None, 'nested too deeply'


def as_version(value):
    """[1, 2, 3] and "1.2.3" both give (1, 2, 3). Anything else gives None. A suffix such as -beta is ignored."""
    if isinstance(value, str):
        found = re.match(r'(\d+)\.(\d+)\.(\d+)', value)
        return tuple(int(part) for part in found.groups()) if found else None
    if isinstance(value, list) and value and all(isinstance(part, int) and not isinstance(part, bool) for part in value):
        return tuple(value)
    return None


def read_manifest(path):
    """(manifest, None), or (None, why it cannot be used)."""
    data, why = read_json(path)
    if why:
        return None, why
    try:
        uuid, version = data['header']['uuid'], data['header']['version']
    except (KeyError, TypeError):
        return None, 'header, uuid or version is missing'
    if not isinstance(uuid, str) or as_version(version) is None:
        return None, 'uuid or version has a form that cannot be used'
    return data, None


def strip_comments(text):
    """Drop the // comments that fill a whole line and the /* */ blocks that start a line, so a comment raises no alarm."""
    text = re.sub(r'(?ms)^[ \t]*/\*.*?\*/', '', text)
    return re.sub(r'(?m)^[ \t]*//.*$', '', text)


def node_check(node, path, shown, work):
    """Run node --check. Return a one-line description of the first error, or None.

    The file is checked as a copy called .mjs: a Bedrock script is an ES module, but an older Node reads a .js file as
    a CommonJS script and refuses every `import` in it.
    """
    copy = os.path.join(work, 'check.mjs')
    shutil.copyfile(path, copy)
    done = subprocess.run([node, '--check', copy], capture_output=True, encoding='utf-8', errors='replace', timeout=60)
    if done.returncode == 0:
        return None
    lines = [line.strip() for line in done.stderr.splitlines() if line.strip()]
    # The first line of what node prints is where the error is, such as file:///folder/check.mjs:3
    where = re.search(r':(\d+)$', lines[0]) if lines else None
    message = next((line for line in lines if re.match(r'\w*Error\b', line)), lines[0] if lines else 'syntax error')
    return '%s%s %s' % (shown, ':' + where.group(1) if where else '', message)


def main(world):
    """Print what is wrong and return how many problems there are."""
    problems = notes = scripts = 0
    packs = []   # (kind, folder, manifest) of every pack whose manifest can be used
    ids = {}     # uuid -> (kind, version, folder)
    found = False
    for kind in ('behavior_packs', 'resource_packs'):
        base = os.path.join(world, kind)
        if not os.path.isdir(base):
            continue
        found = True
        for folder in sorted(os.listdir(base)):
            if not os.path.isdir(os.path.join(base, folder)):
                continue  # a stray file is not a pack
            manifest, why = read_manifest(os.path.join(base, folder, 'manifest.json'))
            if why:
                print('BAD manifest', kind, folder, why)
                problems += 1
                continue
            uuid = manifest['header']['uuid']
            if uuid in ids:
                print('DUPLICATE uuid', uuid, folder)
                problems += 1
            ids[uuid] = (kind, as_version(manifest['header']['version']), folder)
            packs.append((kind, folder, manifest))
    if not found:
        print('NOT A WORLD FOLDER: no behavior_packs or resource_packs folder in', world)
        problems += 1

    for name, kind in PACK_LISTS:
        path = os.path.join(world, name)
        if not os.path.exists(path):
            continue
        entries, why = read_json(path)
        if why is None and not isinstance(entries, list):
            why = 'a list was expected'
        if why:
            print('BAD pack list', name, why)
            problems += 1
            continue
        seen = set()
        for entry in entries:
            pack_id = entry.get('pack_id') if isinstance(entry, dict) else None
            if not isinstance(pack_id, str):
                print('BAD pack list entry', name, entry)
                problems += 1
                continue
            got, wanted = ids.get(pack_id), as_version(entry.get('version'))
            if pack_id in seen:
                print('DUPLICATE activation', name, pack_id)
                problems += 1
            seen.add(pack_id)
            if not (got and got[0] == kind and wanted is not None and got[1] == wanted):
                found_as = '%s (%s %s)' % (got[2], got[0], '.'.join(map(str, got[1]))) if got else 'no pack with this id'
                print('MISMATCH', name, pack_id[:8], entry.get('version'), '->', found_as)
                problems += 1

    for kind, folder, manifest in packs:
        dependencies = manifest.get('dependencies')
        for dependency in dependencies if isinstance(dependencies, list) else []:
            if isinstance(dependency, dict) and 'uuid' in dependency and dependency['uuid'] not in ids:
                print('DANGLING dependency in', folder, dependency)
                problems += 1

    node = shutil.which('node')
    node_state = 'yes' if node else 'node not installed'
    with tempfile.TemporaryDirectory() as work:
        for kind, folder, manifest in packs:
            for root, dirs, files in os.walk(os.path.join(world, kind, folder, 'scripts')):
                dirs.sort()
                for name in sorted(files):
                    if not name.endswith('.js'):
                        continue
                    path = os.path.join(root, name)
                    shown = os.path.relpath(path, world).replace(os.sep, '/')
                    scripts += 1
                    try:
                        with open(path, encoding='utf-8', errors='replace') as handle:
                            text = strip_comments(handle.read())
                    except OSError as error:
                        print('UNREADABLE', shown, error.strerror or error)
                        problems += 1
                        continue
                    for pattern in REMOVED_IN_2:
                        if re.search(pattern, text):
                            print('Script API 2.0 removal pattern', pattern, 'in', shown)
                            problems += 1
                    if re.search(UNFILTERED, text):
                        print('NOTE getEntities() without a filter reads every entity, in', shown)
                        notes += 1
                    for first, second in IMPORT.findall(text):
                        target = first or second
                        if not os.path.exists(os.path.normpath(os.path.join(root, target))):
                            print('UNRESOLVED import', target, 'in', shown)
                            problems += 1
                    if node:
                        try:
                            bad = node_check(node, path, shown, work)
                        except (OSError, subprocess.SubprocessError) as error:
                            print('NODE could not run:', error)
                            problems += 1
                            node, node_state = None, 'node could not run'
                            continue
                        if bad:
                            print('SYNTAX', bad)
                            problems += 1
    print('packs: %d | js files: %d | node check: %s | problems: %d%s'
          % (len(packs), scripts, node_state, problems, ' | notes: %d' % notes if notes else ''))
    return problems


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], epilog='Exit code: 0 nothing reported, '
                                     '1 problems reported, 2 the folder cannot be read.')
    parser.add_argument('world_folder', help='a Bedrock world folder (the one that holds behavior_packs and resource_packs)')
    arguments = parser.parse_args()
    if not os.path.isdir(arguments.world_folder):
        parser.error('not a folder: %s' % arguments.world_folder)
    sys.exit(1 if main(arguments.world_folder) else 0)
