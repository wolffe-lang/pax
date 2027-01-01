#!/usr/bin/env python3
"""tests/mpx3-conspeed.d/counts.py: C13, what a visible byte and cell cost in instructions, held to a count.

    counts.py TABLE.txt counts.txt      counts.py --selftest counts.txt

TABLE.txt is conspeed's screen from a boot with screen-run.py --count, where a millisecond is a million instructions on
every host. Two boots of one kernel count alike. A test may take one in a thousand more than its line in counts.txt: what
a whole write costs is in the figure too. Prints `PASS C13 ...` or `FAIL C13 ...`, exit 0 or 1."""
from pathlib import Path
import re
import runpy
import sys

parse = runpy.run_path(str(Path(__file__).with_name('rows.py')))['parse']
SLACK = 1.001


def check(text, most):
    _, got = parse(text)
    lost = [t for t in most if t not in got or got[t]['frames'] < 1 or got[t]['least'] <= 0]
    if lost:
        return False, f'no count for {" ".join(lost)}'
    over = [t for t in most if got[t]['least'] > most[t] * SLACK]
    said = ', '.join(f'{t} {got[t]["least"]:.3f} of {most[t]:.3f}' for t in most)
    return not over, f'millions of instructions a frame: {said}' + (f'; over: {" ".join(over)}' if over else '')


def main():
    most = {t: float(v) for t, v in re.findall(r'^(\w+) ([\d.]+)$', Path(sys.argv[-1]).read_text(), re.M)}
    if sys.argv[1] == '--selftest':
        def table(f, leave=None):
            return ''.join(f'{t} 100 28800 28800 {9:.3f} {v * f:.3f} 1.00 0.1\n' for t, v in most.items() if t != leave)
        assert check(table(1), most)[0] and check(table(.95), most)[0]
        assert check(table(1.02), most)[1].endswith('over: bytes same clear cub')
        assert check(table(1, 'cub'), most) == (False, 'no count for cub')
        print(f'PASS C13 selftest: {len(most)} tests; two in a hundred more is red, and so is a missing one')
        return 0
    ok, said = check(Path(sys.argv[1]).read_text(), most)
    print(f'{"PASS" if ok else "FAIL"} C13 {said}')
    return not ok


if __name__ == '__main__':
    sys.exit(main())
