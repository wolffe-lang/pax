"""Only the terminal owner may change a full-screen program's picture.

On a kernel that also paints log lines, both the injected warning and the
child's exit in this non-quiet boot change pixels. Both messages must still
be on the wire and in the ring when the pictures stay unchanged.
"""
from pathlib import Path
import re
import runpy
import sys

read_ppm = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'tools/screen-ref'))['read_ppm']


def check(directory):
    data = (directory / 'serial.log').read_bytes().replace(b'\r', b'')
    expected = (rb'owned: ready\n', rb'owned: warning\n',
                rb'user: owned pid [0-9]+ exit_group 37 after [0-9]+ runs\n',
                rb'owned: records verified\n', rb'owned: done\n',
                rb'user: owned pid [0-9]+ exit_group 0 after [0-9]+ runs\n')
    for pattern in expected:
        m = re.search(pattern, data)
        if not m:
            raise ValueError(f'missing serial evidence: {pattern!r}')
        data = data[m.end():]
    shots = [read_ppm(str(directory / f'owned-{step}.ppm')) for step in ('ready', 'warning', 'exit')]
    w, h, pixels = shots[0]
    if not w or not h or len(pixels) != 3 * w * h or len(set(pixels)) < 2:
        raise ValueError('no complete starting picture')
    changes = [name for name, old, new in zip(('warning', 'exit'), shots, shots[1:]) if old != new]
    if changes:
        raise ValueError('screen changed after ' + ' and '.join(changes))


if __name__ == '__main__':
    try:
        check(Path(sys.argv[1]))
    except (OSError, ValueError) as error:
        sys.exit(f'FAIL vt.owned {error}')
    print('PASS vt.owned warning and exit in ring and on wire; identical pixels and fresh input')
