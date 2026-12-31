#!/usr/bin/env python3
"""One counterexample per decision, including controls expected to pass on the base."""
from pathlib import Path
import runpy

judge = runpy.run_path(str(Path(__file__).with_name('between.py')))['judge']


def workers(n):
    return {'worker': {i: (1 << i, 32, 0, 50_000_000) for i in range(n)}, 'group': {n: (32*n, 50032*n, 0, 4)}}


plain = dict(workers(16), short={i: (64, 64, 0, 320) for i in range(12)},
             res={i: (0, 0, 0, 1) for i in range(12)}, errno={0: (22, 14, 42, 21)},
             sleep={0: (100_000_000, 5500, 5300, 6000), 1: (100_000_000, 99_070_000, 3000, 99_180_000)},
             spin={0: (1000, 129_001_000, 10_000_000, 139_001_000)})
pm = dict(workers(4), pivot={0: (0, 0, 0, 0)}, short={1: (64, 0, 0, 0)}, input={i: (0, 0, 10000000, 0) for i in range(2)},
          fallback={0: (0xffffff, 0, 0, 10000000)}, wrap={0: (0, 12, 3_000_000_000, 0xffffff)},
          drift={i: (i*5_000_000_000, i*5_000_000_000, i*500, i*15_000_000_000) for i in range(1, 13)},
          race={4: (0, 100_000_000, 300_000_000, 3_000_000_000)})


def fails(data):
    return {k for k, (ok, _) in judge(data, 'pm' if 'race' in data else '16').items() if not ok}


for d in (pm, plain):
    if fails(d):
        raise ValueError(fails(d))
for data, key, i, fake, expected in (
        (plain, 'short', 1, (64, 0, 0, 0), 'SHORT-1'),
        (plain, 'short', 3, (64, 0, 0, 0), 'SHORT-3'),
        (plain, 'res', 0, (38, 38, 0, 0), 'RES-0'),
        (plain, 'res', 2, (0, 0, 0, 10_000_000), 'RES-2'),
        (plain, 'errno', 0, (0, 14, 42, 21), 'RES-ERRNO'),
        (plain, 'sleep', 0, (100_000_000, 100_000_000, 100_000_000, 100_000_000), 'CPU-SLEEP'),
        (plain, 'sleep', 1, (100_000_000, 3000, 3000, 99_180_000), 'CPU-SPIN'),
        (plain, 'spin', 0, (1000, 129_001_000, 10_000_000, 109_001_000), 'CPU-SPIN'),
        (plain, 'worker', 7, (7, 32, 1, 50_000_000), 'HANDOFF'),
        (plain, 'group', 16, (512, 0, 0, 800_512), 'FAST'),
        (pm, 'input', 0, (128, 0, 10000000, 0), 'MOUSE'),
        (pm, 'input', 1, (0, 1, 10000000, 0), 'KEYS'),
        (pm, 'fallback', 0, (0xffffff, 0, 0, 1), 'PM-FALLBACK'),
        (pm, 'pivot', 0, (2, 0, 0, 0), 'PIVOT'),
        (pm, 'wrap', 0, (0, 11, 3_000_000_000, 0xffffff), 'PM-WRAP'),
        (pm, 'drift', 5, (25_050_000_000, 25_000_000_000, 2500, 75_000_000_000), 'DRIFT'),
        (pm, 'race', 4, (1, 4_787_000_000, 300_000_000, 3_000_000_000), 'PM-SHARED')):
    bad = {**data, key: {**data[key], i: fake}}
    if fails(bad) != {expected}:
        raise ValueError(f'expected {expected}, saw {fails(bad)}')
    print(f'PASS judge rejects {expected} counterexample')

late = dict(workers(2), shift={0: (19000, 20000, 21000, 21000)}, steps={0: (1, 10_000_000, 10_000_000, 2200000000)})
for override, want in (({}, set()), ({'shift': {0: (19000, 20000, 19000, 21000)}}, {'LATE-SEED'}),
                       ({'steps': {0: (1, 10_000_000, 1, 2200000000)}}, {'LATE-STICKY'})):
    observed = {k for k, (ok, _) in judge({**late, **override}, 'late').items() if not ok}
    if observed != want:
        raise ValueError((observed, want))
print('PASS late-source checks including seed and one-way demotion')
