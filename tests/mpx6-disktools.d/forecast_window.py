#!/usr/bin/env python3
"""Fit is not assumed to be monotonic: every size in a window around the
forecast's smallest is formatted for real.

forecast_window.py PAXEXT2 WORKDIR [HALF-WINDOW-IN-BLOCKS]
"""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

program = Path(sys.argv[1]).resolve()
work = Path(sys.argv[2]).resolve()
half = int(sys.argv[3]) if len(sys.argv) > 3 else 200
work.mkdir(parents=True, exist_ok=True)
MIB = 1048576
env = dict(os.environ, SOURCE_DATE_EPOCH='1700000000')


def fill(path, size):
    with path.open('wb') as f:
        for _ in range(size // MIB):
            f.write(b'\x5a' * MIB)
        f.write(b'\x5a' * (size % MIB))


def tree(name):
    root = work / f'tree-{name}'
    root.mkdir()
    if name == 'many':
        for i in range(3000):
            (root / f'f{i:04d}').write_bytes(b'z' * 5000)
    elif name == 'large':
        fill(root / 'one', 200 * MIB)
    elif name == 'deep':
        d = root
        for i in range(60):
            d = d / f'level-{i:02d}'
            d.mkdir()
            for j in range(20):
                (d / f'a-long-enough-name-to-grow-a-directory-{j:02d}' ).write_bytes(b'q' * 9000)
    elif name == 'sparse':
        for i in range(8):
            with (root / f'holes-{i}').open('wb') as f:
                for at in range(0, 64 * MIB, MIB):
                    f.seek(at)
                    f.write(b'x' * 8192)
                f.truncate(64 * MIB)
        fill(root / 'solid', 150 * MIB)
    elif name == 'full':
        for i in range(9):
            fill(root / f'part-{i}', 31 * MIB + 4096 * i)
    return root


def forecast(source, options, size):
    p = subprocess.run([program, '--forecast', '--from', source, *options, str(size)], capture_output=True,
                       timeout=600, env=env)
    assert p.returncode == 0, (size, p.returncode, p.stderr)
    word, body = p.stdout.decode().strip().split(' ', 1)
    assert word == 'forecast'
    return {k: (v if k == 'fits' else int(v)) for k, v in json.loads(body).items()}


def formats(source, options, size, image):
    image.unlink(missing_ok=True)
    with image.open('wb') as f:
        f.truncate(size)
    p = subprocess.run([program, '--from', source, *options, str(size), image], capture_output=True, timeout=600,
                       env=env)
    image.unlink()
    return p.returncode == 0


ext3, ext4 = ('--journal', '4096'), ('--ext4-root',)
cases = [('many', ext3), ('large', ext3), ('deep', ext4), ('sparse', ext4), ('full', ext3)]
failures, total = [], 0
for name, options in cases:
    source = tree(name)
    first = forecast(source, options, 1024 * MIB)
    needed, sure = first['bytes_needed'], first['bytes_sure']
    sizes = sorted({needed + 4096 * d for d in range(-half, half + 1)} |
                   {sure + 4096 * d for d in range(-2, 3)})
    sizes = [s for s in sizes if s >= 8 * MIB]

    def one(item):
        index, size = item
        return size, forecast(source, options, size)['fits'], formats(source, options, size, work / f'image-{index}')

    with ThreadPoolExecutor(max_workers=4) as pool:
        seen = list(pool.map(one, enumerate(sizes)))
    total += len(seen)
    wrong = [(size, said, made) for size, said, made in seen if said != made]
    fits = [made for _, _, made in seen]
    flips = sum(1 for a, b in zip(fits, fits[1:]) if a and not b)
    below = [size for size, _, made in seen if size >= sure and not made]
    print(f'INFO {name}: needed {needed} sure {sure}; {len(seen)} sizes; fit flips back {flips} times', flush=True)
    if wrong:
        failures.append(f'{name}: forecast and format differ at {wrong[:3]}')
    if below:
        failures.append(f'{name}: sizes at or above the sure one do not format: {below[:3]}')
    if not formats(source, options, needed, work / 'image-n'):
        failures.append(f'{name}: the size named does not format')
for failure in failures:
    print(f'FAIL I-forecast-window: {failure}', flush=True)
if failures:
    sys.exit(1)
print(f'PASS I-forecast-window: {total} sizes of {len(cases)} payloads; every one as forecast, '
      f'none at or above the sure size refused', flush=True)
