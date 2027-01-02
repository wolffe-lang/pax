#!/usr/bin/env python3
"""Compare what vtprobe.c says on PAX with what it said on Linux, line by line, as three rows.

    vtrecord.py vtprobe.txt SERIAL-LOG WHERE        vtrecord.py --selftest vtprobe.txt

vtprobe.txt is Linux 6.12.118's (Debian's 6.12.118+deb13-amd64 under KVM), the same in four boots, on one processor and on
four. A line of a row that is missing, different or extra is a difference. The probe's `late:` line is not an answer.

RULED: PAX has no select(2) yet, for any file; its line is the refusal, ENOSYS with both sets as they were. The day there is
a select this row is red until the line here goes."""
from difflib import unified_diff
from pathlib import Path
import re
import sys

SAYS = {'active-text': 'the file of the shown terminal reads, opens and polls as Linux\'s',
        'active-wake': 'a sleeper is woken by a switch and not by the shown terminal\'s own number',
        'vt-calls': 'the four calls answer root, an owner and another user as Linux\'s do'}


RULED = {'vt: select: 2 read 1 except 1': 'vt: select: -38 read 1 except 1'}


def rows(text):
    """{row: its lines}: the wakes by name, the calls from the first descriptor asked, the file before."""
    out = {row: [] for row in SAYS}
    calls = False
    for line in re.findall(r'^vt: .*$', text.replace('\r', ''), re.M):
        calls |= line.startswith('vt: root on tty1:')
        out['vt-calls' if calls else 'active-wake' if re.match('vt: (epoll|asleep)', line) else 'active-text'].append(line)
    return out


def check(linux, log):
    want, got = rows(linux), rows(log)
    want = {row: [RULED.get(line, line) for line in lines] for row, lines in want.items()}
    return {row: [d for d in unified_diff(want[row], got[row], n=0, lineterm='') if not re.match(r'---|\+\+\+|@@', d)] for row in SAYS}


def selftest(linux):
    assert all(linux.count(a + '\n') == 1 for a in RULED)
    linux, theirs = ''.join(RULED.get(line, line) + '\n' for line in linux.splitlines()), linux
    assert {row for row, d in check(theirs, theirs).items() if d} == {'active-text'}  # a select that answers

    def red(a, b):
        assert linux.count(a) >= 1, a
        return {row for row, d in check(theirs, linux.replace(a, b, 1)).items() if d}

    want = rows(theirs)
    assert sum(map(len, want.values())) == linux.count('\n') and all(want.values())
    assert not any(check(theirs, 'late: 1 of 2\r\n' + linux.replace('\n', '\r\n')).values())
    assert red('"tty1\\n"', '"tty1"') == {'active-text'}
    assert red('events 0xb', 'events 0x1') == {'active-text'}
    assert red('goes to 1: 0 0, not woken', 'goes to 1: 1 0xa, woken') == {'active-wake'}
    assert red('ACTIVATE 1 -1;', 'ACTIVATE 1 0;') == {'vt-calls'}
    assert red('vt: done\n', '') == {'vt-calls'}
    assert all(check(theirs, '').values())
    print(f'PASS vtrecord selftest: {linux.count(chr(10))} lines, each fault in its own row')


if __name__ == '__main__':
    if sys.argv[1] == '--selftest':
        selftest(Path(sys.argv[2]).read_text())
        sys.exit(0)
    why = check(Path(sys.argv[1]).read_text(), Path(sys.argv[2]).read_bytes().decode('latin-1'))
    for row, d in why.items():
        print(f'FAIL {row} {sys.argv[3]}: {len(d)} lines differ' if d else f'PASS {row} {sys.argv[3]}: {SAYS[row]}')
        for line in d[:40]:
            print('  ' + line)
    sys.exit(any(why.values()))
