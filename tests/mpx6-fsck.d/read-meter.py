#!/usr/bin/env python3
"""Check peak.py's Linux read counter against a known payload in one child."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

BLOCKS = 128
SIZE = 65536
PEAK = Path(__file__).with_name('peak.py')


def probe():
    # Two independent execs need not consume the same number of bytes on
    # startup. Count this child's startup, including the counter read itself,
    # then do exactly the payload reads and exit without interpreter cleanup.
    reads = runpy.run_path(str(PEAK))['reads']
    fd = os.open('/dev/zero', os.O_RDONLY)
    startup, counter = reads()
    for _ in range(BLOCKS):
        if len(os.read(fd, SIZE)) != SIZE:
            raise ValueError('short calibration read')
    os.write(1, str(startup + counter).encode('ascii'))
    os._exit(0)


def check(work):
    work.mkdir(parents=True, exist_ok=True)
    out = work / 'read-meter.json'
    out.unlink(missing_ok=True)
    p = subprocess.run([sys.executable, '-I', '-B', PEAK, out, '0',
                        sys.executable, '-I', '-B', __file__, '--probe'], capture_output=True, text=True)
    if p.returncode != 0:
        raise ValueError(f'probe exited {p.returncode}: {p.stderr.strip()}')
    total = json.loads(out.read_text()).get('rchar')
    if total is None:
        raise ValueError('missing rchar in peak report')
    if type(total) is not int or total < 0:
        raise ValueError('invalid rchar in peak report')
    startup = int(p.stdout)
    if total < startup or startup < 0:
        raise ValueError('read count below startup')
    delta = total - startup
    if delta != BLOCKS * SIZE:
        raise ValueError(f'expected {BLOCKS * SIZE} bytes, measured {delta}')
    print(f'PASS F-read-meter: {startup} to {total} bytes, delta {delta}')


if __name__ == '__main__':
    try:
        if sys.argv[1] == '--probe':
            probe()
        check(Path(sys.argv[1]))
    except (OSError, ValueError) as error:
        print(f'FAIL F-read-meter: {error}', file=sys.stderr)
        sys.exit(1)
