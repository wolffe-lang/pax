#!/usr/bin/env python3
"""Judge tests/mpx5-monitor.d/links.c: /proc/PID/cwd, exe and root, on PAX and on Linux, by one table.

    links.py links|links-cost pax|linux LOG [release]
    links.py --selftest

A row holds the answers named beside it; both systems must give exactly these. `links-cost` runs under QEMU's
instruction-counting clock. A release kernel may take at most twice Linux's 15,000 instructions for a readlink of each
(a 6.8 guest: cwd 15,031, exe 15,081, root 14,884). A native one, whose code is not optimized, is held to 1.25 times
its own readlink of /proc/self/fd/0. Exit 0 when no row was red.
"""
from pathlib import Path
import re
import sys

T = '/tmp/links'
SHAPE = 'mode 120777 size 0 uid 0 gid 0'
NOTE = '4 bytes 6e6f7465'
ELF = '4 bytes 7f454c46'
ROWS = {
    'LINK-SELF': {'self-cwd': T + '/a', 'self-root': '/', 'own-cwd': T + '/a'},
    'LINK-BUFFER': {'short': '4', 'none': 'errno 22'},
    'LINK-OTHER': {'other-cwd': T + '/b', 'other-exe': T + '/prog', 'other-root': '/'},
    'LINK-SHAPE': {'other-shape-cwd': SHAPE, 'other-shape-exe': SHAPE, 'other-shape-root': SHAPE},
    'LINK-LISTED': {'listed': 'cwd 1 exe 1 root 1'},
    'LINK-FOLLOW': {'follow-cwd': 'same', 'follow-exe': 'same', 'follow-root': 'same', 'nofollow': 'errno 40',
                    'under-exe': 'errno 20'},
    'LINK-SELF-DIR': {'self-seen-from-outside': 'same'},
    'LINK-THROUGH': {'through-cwd': NOTE, 'through-root': NOTE, 'open-exe': ELF, 'opened-exe': T + '/prog', 'opened-cwd': T + '/b', 'run-exe': 'exit 7', 'make-through': 'ok', 'made': 'ok',
                     'enter': 'ok', 'entered': T + '/b'},
    'LINK-MOVES': {'moved-cwd': T + '/c', 'renamed-cwd': T + '/d', 'removed-cwd': T + '/d (deleted)',
                   'opened-removed-cwd': T + '/d (deleted)', 'root-cwd': '/'},
    'LINK-EXE-GONE': {'renamed-exe': T + '/gone', 'removed-exe': T + '/gone (deleted)', 'open-removed-exe': ELF,
                      'opened-removed-exe': T + '/gone (deleted)', 'run-removed-exe': 'exit 7'},
    'LINK-ACCESS': {'root-sees-user': T + '/b', 'user-sees-root-cwd': 'errno 13', 'user-sees-root-exe': 'errno 13',
                    'user-sees-root-root': 'errno 13', 'user-through-root': 'errno 13', 'user-lstat': 'ok',
                    'user-sees-closed': 'errno 13', 'user-sees-own': T + '/b',
                    'user-self': T + '/a'},
    'LINK-ENDED': {'ended-cwd': 'errno 2', 'ended-exe': 'errno 2', 'ended-root': 'errno 2',
                   'ended-listed': 'cwd 1 exe 1 root 1'},
    'LINK-NOBODY': {'%s-%s' % (w, k): 'errno 2' for w in ('reaped', 'nobody') for k in ('cwd', 'exe', 'root')},
}
# steps the rows stand on: a failure here is the probe's, said by name
STEPS = ('copy', 'chdir', 'back', 'rename', 'rmdir', 'rename-exe', 'unlink-exe')
MORE = 1.25
LINUX = 15000


def judge(kind, who, text, release=False):
    """[(PASS, FAIL or CONTROL, row, detail)]"""
    lines = text.replace('\r', '').splitlines()
    out = [('PASS' if 'links end' in lines else 'FAIL', 'LINK-RAN', 'the probe ran to its end' if 'links end' in lines else 'no end')]
    if kind == 'links':
        got = {}
        for line in lines:
            m = re.fullmatch(r'link ([\w/-]+): (.*)', line)
            if m:
                got.setdefault(m[1], m[2])
        bad = ['%s %s' % (s, got.get(s)) for s in STEPS if got.get(s) != 'ok'] + [k for k in got if k.startswith('told-')]
        out.append(('FAIL' if bad else 'PASS', 'LINK-STEPS', '; '.join(bad) or 'every step of the probe worked'))
        for row, want in ROWS.items():
            off = ['%s is %r, not %r' % (k, got.get(k), v) for k, v in want.items() if got.get(k) != v]
            out.append(('FAIL' if off else 'PASS', row, '; '.join(off) or '%d answers as documented' % len(want)))
        return out
    counts = {m[1]: (int(m[2]), int(m[3])) for m in (re.fullmatch(r'count (\S+) length (-?\d+) lowest (\d+)', s) for s in lines) if m}
    old = counts.get('/proc/self/fd/0', (-1, 0))
    for k in ('cwd', 'exe', 'root'):
        n, c = counts.get('/proc/self/' + k, (-1, 0))
        most = 2 * LINUX if release else int(MORE * old[1])
        ok = n > 0 and old[0] > 0 and c <= most
        said = 'CONTROL' if who == 'linux' else 'PASS' if ok else 'FAIL'
        out.append((said, 'LINK-COST-' + k, '%d instructions a readlink, at most %d, %d of /proc/self/fd/0 (length %d)' % (c, most, old[1], n)))
    return out


def selftest():
    good = ['link %s: ok' % s for s in STEPS] + ['link %s: %s' % kv for r in ROWS.values() for kv in r.items()] + ['links end']
    text = '\n'.join(good)
    red = lambda k, t, who='pax', release=False: [r for s, r, _ in judge(k, who, t, release) if s == 'FAIL']
    assert red('links', text) == [], red('links', text)
    for row, want in ROWS.items():
        for k, v in want.items():
            assert red('links', text.replace('link %s: %s' % (k, v), 'link %s: wrong' % k)) == [row], (row, k)
    assert red('links', text.replace('link rmdir: ok', 'link rmdir: errno 39')) == ['LINK-STEPS']
    assert red('links', text + '\nlink told-b: failed') == ['LINK-STEPS']
    assert set(red('links', '')) == set(ROWS) | {'LINK-RAN', 'LINK-STEPS'}
    cost = 'links end\n' + '\n'.join('count /proc/self/%s length %d lowest %d' % x for x in (('fd/0', 12, 8000), ('cwd', 4, 9999), ('exe', 9, 8000), ('root', 1, 8000)))
    assert red('links-cost', cost) == []
    assert red('links-cost', cost.replace('9999', '10001')) == ['LINK-COST-cwd']
    assert red('links-cost', cost.replace('exe length 9', 'exe length -1')) == ['LINK-COST-exe']
    assert red('links-cost', cost.replace('9999', '10001'), 'linux') == []
    slow = cost.replace('8000', '44000').replace('9999', '30001')
    assert red('links-cost', slow) == [] and red('links-cost', slow, release=True) == ['LINK-COST-cwd', 'LINK-COST-exe', 'LINK-COST-root']
    assert red('links-cost', cost.replace('fd/0 length 12 lowest 8000', 'fd/0 length 12 lowest 1'), release=True) == []
    print('PASS links-selftest: every answer red when it is another')


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        selftest()
        sys.exit(0)
    kind, who, path = sys.argv[1:4]
    rows = judge(kind, who, Path(path).read_text(errors='replace'), sys.argv[4:] == ['release'])
    for said, row, detail in rows:
        print('%s %s %s: %s' % (said, row, who, detail))
    sys.exit(any(said == 'FAIL' for said, _, _ in rows))
