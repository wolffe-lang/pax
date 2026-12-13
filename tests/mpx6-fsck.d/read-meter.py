#!/usr/bin/env python3
"""Check peak.py's Linux read counter against a child with a known read size."""
import json
from pathlib import Path
import subprocess
import sys


def count(work, blocks):
    out = work / f'read-{blocks}.json'
    subprocess.run([sys.executable, '-I', '-B', Path(__file__).with_name('peak.py'), out, '0',
                    'dd', 'if=/dev/zero', 'of=/dev/null', 'bs=65536', f'count={blocks}', 'status=none'],
                   check=True)
    return json.loads(out.read_text())['rchar']


if __name__ == '__main__':
    try:
        work = Path(sys.argv[1])
        work.mkdir(parents=True, exist_ok=True)
        empty, full = count(work, 0), count(work, 128)
        if not (0 <= empty < 65536 and full - empty == 8 << 20):
            raise ValueError((empty, full))
    except Exception as error:
        print(f'FAIL F-read-meter: {error!r}')
        sys.exit(1)
    print(f'PASS F-read-meter: {empty} to {full} bytes, delta {full - empty}')
