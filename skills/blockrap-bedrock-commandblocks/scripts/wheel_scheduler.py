#!/usr/bin/env python3
"""Generate a time-sliced Bedrock function scheduler (20-tick wheel) from a jobs file.
Usage: python wheel_scheduler.py <jobs.json> <out_functions_dir> [--objective cbx]
jobs.json = [{"fn":"cb/h001","x":10,"y":64,"z":-5,"gate":"air","interval":5,
              "cell":"plot3"          # optional: jobs sharing a cell are only evaluated while a player is near the cell box
              }, ...]
interval must divide 20 (1,2,4,5,10,20). `gate` is the block now standing where the command block was (the job only runs while that
chunk is loaded and the block is unchanged). Output: tick.json + cb/tick.mcfunction, cb/s00..s19, cb/s_every, cb/join, cb/zNNN cells."""
import sys, os, json, collections
def write_text(path, text):
    with open(path, 'w', encoding='utf-8', newline='\n') as f: f.write(text)
def main(jobs_path, out, objective='cbx', margin=12):
    with open(jobs_path, encoding='utf-8') as f: jobs = json.load(f)
    os.makedirs(os.path.join(out, 'cb'), exist_ok=True)
    load = [0] * 20; slots = [[] for _ in range(20)]; every = []
    def place(S, line, weight):
        assert 20 % S == 0, 'interval must divide 20'
        if S == 1: every.append(line); return
        ph = min(range(S), key=lambda p: sum(load[k] for k in range(20) if k % S == p))
        for k in range(20):
            if k % S == ph: load[k] += weight; slots[k].append(line)
    def gate(j, fn=None):
        # block x covers x .. x+1, so its centre is x + 0.5. For a negative x that is NOT the text "x.5": block -5 is centred on -4.5.
        return f"execute positioned {j['x'] + 0.5} {j['y'] + 0.5} {j['z'] + 0.5} if block ~ ~ ~ {j.get('gate', 'air')} run function {fn or j['fn']}"
    cells = collections.defaultdict(list)
    for j in jobs:
        if j.get('cell'): cells[j['cell']].append(j)
        else: place(int(j.get('interval', 5)), gate(j), 3)
    for i, (key, lst) in enumerate(sorted(cells.items())):
        xs = [j['x'] for j in lst]; zs = [j['z'] for j in lst]
        x0, z0 = min(xs) - margin, min(zs) - margin; dx, dz = max(xs) - min(xs) + 2 * margin + 1, max(zs) - min(zs) + 2 * margin + 1
        body = [f'# sensor cell {key}: {len(lst)} device(s), evaluated only while a player is near'] + [gate(j) for j in lst]
        write_text(os.path.join(out, 'cb', f'z{i:03d}.mcfunction'), '\n'.join(body) + '\n')
        place(2, f"execute if entity @a[x={x0},y=-64,z={z0},dx={dx},dy=400,dz={dz}] run function cb/z{i:03d}", 8)
    for k in range(20):
        write_text(os.path.join(out, 'cb', f's{k:02d}.mcfunction'), f'# slot {k}/20\n' + '\n'.join(slots[k]) + '\n')
    write_text(os.path.join(out, 'cb', 's_every.mcfunction'), '# every tick (exact timing)\n' + '\n'.join(every) + '\n')
    tick = ['# time-sliced scheduler', 'execute as @a[tag=!cb_ready] run function cb/join', f'scoreboard players add wheel {objective} 1',
            f'execute if score wheel {objective} matches 20.. run scoreboard players set wheel {objective} 0', 'function cb/s_every']
    tick += [f'execute if score wheel {objective} matches {k} run function cb/s{k:02d}' for k in range(20)]
    write_text(os.path.join(out, 'cb', 'tick.mcfunction'), '\n'.join(tick) + '\n')
    write_text(os.path.join(out, 'cb', 'join.mcfunction'), f'scoreboard objectives add {objective} dummy\ntag @s add cb_ready\n')
    with open(os.path.join(out, 'tick.json'), 'w', encoding='utf-8', newline='\n') as f: json.dump({'values': ['cb/tick']}, f, indent=2)
    print('slots balanced:', load, '| every-tick jobs:', len(every), '| cells:', len(cells))
if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[sys.argv.index('--objective') + 1] if '--objective' in sys.argv else 'cbx')
