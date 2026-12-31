"""One boot of linestate: a line for each thing it was asked, and every frame given back."""
from pathlib import Path
import re
import sys

ROWS = {'stale': 'vt.generation', 'frames': 'vt.grid', 'refuse': 'vt.refuse', 'count': 'vt.count'}
SAYS = {'stale': 'a kept descriptor hangs up and never reaches the next session',
        'frames': 'names and later opens cost no page, the last close returns all',
        'refuse': 'ENOMEM leaves the open terminal whole, and room comes back',
        'count': 'the configured names and numbers, and no other'}


def check(log, asked):
    """[(row, what is wrong or None, detail)] for the modes asked, in order."""
    text = log.replace(b'\r', b'').decode('ascii', 'replace')
    said = re.findall(r'^linestate: (.+)$', text, re.M)
    frames = re.findall(r'^user: frames free (\d+) before, \d+ with \d+ processes, (\d+) after$', text, re.M)
    out = []
    for i, mode in enumerate(asked):
        name = mode.split()[0]
        got = next((s for s in said if s.startswith(name + ' ')), 'nothing said')
        why = None if re.fullmatch(re.escape(mode) + r' ok(, \d+ pages at \d+x\d+)?', got) else got
        if not why and (i >= len(frames) or frames[i][0] != frames[i][1]):
            why = f'the kernel counts frames {frames[i] if i < len(frames) else "nowhere"}'
        out.append((ROWS[name], why, got if name == 'frames' else mode))
    other = [s for s in said if s.split()[0] not in [mode.split()[0] for mode in asked]]
    if other:
        out.append(('vt.state', f'not asked: {other[0]}', ''))
    return out


def selftest():
    def boot(*lines, after=9):
        return b''.join(b'linestate: %s\r\nuser: frames free 9 before, 5 with 1 processes, %d after\r\n' % (s, after) for s in lines)
    red = lambda log, asked: [row for row, why, _ in check(log, asked) if why]
    two = ['stale', 'frames']
    good = boot(b'stale ok', b'frames ok, 34 pages at 160x50')
    assert red(good, two) == []
    assert red(boot(b'stale FAIL line 1: old read (errno 5)', b'frames ok, 34 pages at 160x50'), two) == ['vt.generation']
    assert red(boot(b'stale ok'), two) == ['vt.grid']
    assert red(boot(b'stale ok', b'frames ok, 34 pages at 160x50', after=8), two) == ['vt.generation', 'vt.grid']
    assert red(boot(b'count 6 ok'), ['count 12']) == ['vt.count']
    assert red(good + b'linestate: refuse ok\r\n', two) == ['vt.state']
    print('PASS linestate judge: 6 logs')


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    where, bad = sys.argv[2], 0
    for row, why, detail in check(Path(sys.argv[1]).read_bytes(), sys.argv[3:]):
        print(f'FAIL {row} {where}: {why}' if why else f'PASS {row} {where}: {SAYS[detail.split()[0]]} ({detail})')
        bad |= bool(why)
    sys.exit(bad)
