#!/usr/bin/env python3
"""Compare the Linux process read counter with a separately counted payload."""
import json
import os
from pathlib import Path
import subprocess
import sys

BLOCKS = 128
SIZE = 65536
PEAK = Path(__file__).with_name('peak.py')


def probe(blocks):
    # Only bytes actually returned on this descriptor count as payload.
    fd = os.open('/dev/zero', os.O_RDONLY)
    try:
        payload = 0
        for _ in range(blocks):
            payload += len(os.read(fd, SIZE + (payload == 0)))
        print(payload)
    finally:
        os.close(fd)


def measure(work, blocks):
    out = work / f'read-{blocks}.json'
    out.unlink(missing_ok=True)
    p = subprocess.run([sys.executable, '-I', '-B', PEAK, out, '0',
                        sys.executable, '-I', '-B', '-S', __file__, '--probe', str(blocks)],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise ValueError(f'probe exited {p.returncode}: {p.stderr.strip()}')
    total = json.loads(out.read_text()).get('rchar')
    if total is None:
        raise ValueError('missing rchar in peak report')
    if type(total) is not int or total < 0:
        raise ValueError('invalid rchar in peak report')
    payload = int(p.stdout)
    if payload != blocks * SIZE:
        raise ValueError(f'expected {blocks * SIZE} payload bytes, measured {payload}')
    if total < payload:
        raise ValueError('process read count below payload')
    return payload, total


def check(work):
    work.mkdir(parents=True, exist_ok=True)
    _, empty = measure(work, 0)
    payload, total = measure(work, BLOCKS)
    # rchar includes the interpreter's own reads. Measure them on a matching
    # empty run and allow one filesystem block of variation, not one byte of
    # payload error. The actual checker has its own read plan in capacity.py.
    if empty >= payload:
        raise ValueError('empty control reads as much as the payload')
    drift = abs(total - payload - empty)
    if drift > 4096:
        raise ValueError(f'process overhead differs by {drift} bytes, limit 4096')
    print(f'PASS F-read-meter: payload={payload} empty={empty} total={total} drift={drift}')


if __name__ == '__main__':
    try:
        if sys.argv[1] == '--probe':
            probe(int(sys.argv[2]))
        else:
            check(Path(sys.argv[1]))
    except (OSError, ValueError) as error:
        print(f'FAIL F-read-meter: {error}', file=sys.stderr)
        sys.exit(1)
