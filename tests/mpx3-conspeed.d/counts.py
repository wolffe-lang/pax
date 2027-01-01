#!/usr/bin/env python3
"""tests/mpx3-conspeed.d/counts.py: C13, what a visible byte and cell cost in instructions, held to a count.

    counts.py TABLE.txt TIER counts.txt      counts.py --selftest counts.txt

TABLE.txt is conspeed's screen from a boot with screen-run.py --count, where a millisecond is a million instructions on
every host. Two boots of one kernel count alike, whatever the firmware; a native and a release build do not, so each TIER
has its own lines. A test may take one in a thousand more than its line in counts.txt: what
a whole write costs is in the figure too. Prints `PASS C13 ...` or `FAIL C13 ...`, exit 0 or 1."""
from pathlib import Path
import re
import runpy
import sys

parse = runpy.run_path(str(Path(__file__).with_name('rows.py')))['parse']
SLACK = 1.001


def lines(text, tier):
    return {t: float(v) for t, v in re.findall(rf'^{tier} (\w+) ([\d.]+)$', text, re.M)}


def check(text, most):
    if not most:
        return False, 'no line for this build'
    _, got = parse(text)
    lost = [t for t in most if t not in got or got[t]['frames'] < 1 or got[t]['least'] <= 0]
    if lost:
        return False, f'no count for {" ".join(lost)}'
    over = [t for t in most if got[t]['least'] > most[t] * SLACK]
    said = ', '.join(f'{t} {got[t]["least"]:.3f} of {most[t]:.3f}' for t in most)
    return not over, f'millions of instructions a frame: {said}' + (f'; over: {" ".join(over)}' if over else '')


def main():
    held = Path(sys.argv[-1]).read_text()
    if sys.argv[1] == '--selftest':
        most = lines(held, 'release')
        assert list(most) == ['bytes', 'same', 'plain', 'clear', 'cursor', 'cub']

        def table(f, only=None, leave=None):
            return ''.join(f'{t} 100 28800 28800 {9:.3f} {v * (f if only in (None, t) else 1):.3f} 1.00 0.1\n'
                           for t, v in most.items() if t != leave)
        assert check(table(1), most)[0] and check(table(.95), most)[0]
        assert check(table(1.02), most)[1].endswith('over: ' + ' '.join(most))
        for t in most:
            assert check(table(1.002, t), most)[1].endswith(f'over: {t}')
            assert check(table(1, leave=t), most) == (False, f'no count for {t}')
        assert check(table(1), lines(held, 'other')) == (False, 'no line for this build')
        print(f'PASS C13 selftest: {len(most)} tests, each red alone at two in a thousand more and when missing')
        return 0
    most = lines(held, sys.argv[2])
    ok, said = check(Path(sys.argv[1]).read_text(), most)
    print(f'{"PASS" if ok else "FAIL"} C13 {said}')
    return not ok


if __name__ == '__main__':
    sys.exit(main())
