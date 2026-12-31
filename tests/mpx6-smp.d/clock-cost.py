#!/usr/bin/env python3
"""Compare matched release results, using bare calls only. Do not select a
larger allowance merely because a clock reports a fine resolution: the
caller identifies which policy is under test and must verify its source.
"""
from pathlib import Path
import runpy
from statistics import median
import sys

probe = runpy.run_path(str(Path(__file__).with_name('warp.py')))


def measurements(paths, policy=None):
    rows = {1: [], 16: []}
    machines = set()
    for path in paths:
        data = probe['parse'](Path(path).read_text(errors='replace'))
        probe['cost'](data)
        active, (guest, invariant, err, quantum) = next(iter(data['machine'].items()))
        if policy is not None:
            target = 10_000_000 if policy == 'tick' else 1
            if err or quantum != target or data['sourceend'].get(active) != (0, 0, target, 0):
                raise ValueError(f'{path}: selected clock did not stay active')
        machines.add((active, guest, invariant))
        for n in rows:
            count = data['cost'][n][0]
            rows[n].extend(data['sample'][10*n + r][0] / (n * count) for r in range(6))
    if len(machines) != 1:
        raise ValueError('mixed processor shapes')
    return machines.pop(), {n: median(v) for n, v in rows.items()}


def compare(mode, before, after):
    limit = {'tick': 5, 'fine': 25}[mode]
    failures = 0
    for n in (1, 16):
        a, b = before[n], after[n]
        ok = b * 100 <= a * (100 + limit)
        print('PASS' if ok else 'FAIL', f'CLOCK-COST-{n} {mode} {a:.2f} -> {b:.2f} cycles/call, '
              f'{100*(b-a)/a:+.2f}%, ceiling +{limit}%')
        failures += not ok
    return int(failures != 0)


if __name__ == '__main__':
    mode = sys.argv[1]
    paths = sys.argv[2:]
    if not paths or len(paths) % 2:
        sys.exit('usage: clock-cost.py tick|fine BASE.serial HEAD.serial [BASE.serial HEAD.serial ...]')
    host, old = measurements(paths[0::2])
    other, new = measurements(paths[1::2], mode)
    if host != other:
        sys.exit('processor shapes differ')
    sys.exit(compare(mode, old, new))
