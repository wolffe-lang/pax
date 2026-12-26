#!/usr/bin/env python3
"""What names a private futex: its address space and address (tests/mpx6-smp.d/fkey-probe.h prints, this judges).
  WAKE-ALIAS   a private wake through a second mapping of the word finds nobody, through the waiter's own finds it; a
               shared one through the second mapping finds a shared waiter
  WAKE-SPACES  a private wake from another process that shares the page finds nobody
  WAKE-COW     a private waiter on a never-written page of a private file mapping is found after the first store to it
  WAKE-REUSE   a waiter whose page was unmapped is found by no private wake on a new page, in its process or another
A line missing, twice or unread is red, and so is a wait never seen parked: nothing was asked of the kernel there."""
import re

ROWS = ('WAKE-ALIAS', 'WAKE-SPACES', 'WAKE-COW', 'WAKE-REUSE')
ALIAS, SPACES, COW, REUSE = ROWS
N = r'(-?\d+)'
LINES = {'alias': rf'parked {N} {N} private-second {N} private-first {N} shared-second {N} waits {N} {N}',
         'spaces': rf'parked {N} child {N} own {N} wait {N}', 'cow': rf'parked {N} woke {N} wait {N}',
         'cow-unflagged': rf'parked {N} woke {N} wait {N}', 'reuse other': rf'parked {N} found {N} timed-out {N}',
         'reuse same': rf'parked {N} found {N} timed-out {N}'}


def evaluate(text):
    out, got = {r: [] for r in ROWS}, {}
    row = {'alias': ALIAS, 'spaces': SPACES, 'cow': COW, 'cow-unflagged': COW, 'reuse other': REUSE, 'reuse same': REUSE}
    for k, shape in LINES.items():
        lines = re.findall(rf'^SMP-FKEY {k} (parked .*)$', text, re.M)
        m = re.fullmatch(shape, lines[0]) if len(lines) == 1 else None
        if m:
            got[k] = tuple(map(int, m.groups()))
        else:
            out[row[k]].append(f'{len(lines)} `SMP-FKEY {k}` lines, one wanted' if len(lines) != 1 else f'unread: {lines[0]}')
    def parked(r, *v):
        if any(x != 1 for x in v):
            out[r].append('a wait was not seen parked')
    if 'alias' in got:
        i, j, second, first, shared, r, r2 = got['alias']
        parked(ALIAS, i, j)
        if second != 0:
            out[ALIAS].append(f'a private wake through a second mapping of the word found {second}, want 0')
        if first != 1 or r != 0:
            out[ALIAS].append(f'a private wake through the waiter\'s own mapping found {first}, want 1 (its wait answered {r})')
        if shared != 1 or r2 != 0:
            out[ALIAS].append(f'a shared wake through a second mapping found {shared}, want 1 (its wait answered {r2})')
    if 'spaces' in got:
        i, child, own, r = got['spaces']
        parked(SPACES, i)
        if child != 0:
            out[SPACES].append(f'another process\'s private wake found {child}, want 0')
        if own != 1 or r != 0:
            out[SPACES].append(f'the waiter\'s own process found {own}, want 1 (the wait answered {r})')
    if 'cow' in got:
        i, woke, r = got['cow']
        parked(COW, i)
        if woke != 1 or r != 0:
            out[COW].append(f'the wake after the first store to the page found {woke}, want 1 (the wait answered {r})')
    for k in ('reuse other', 'reuse same'):
        if k in got:
            i, found, timed = got[k]
            parked(REUSE, i)
            if found != 0 or timed != 16:
                out[REUSE].append(f'{k}: private wakes on new pages found {found} waiters of unmapped ones, want 0 '
                                  f'({timed} of 16 waits ran to their deadline)')
    if text.splitlines().count('SMP-FKEY done') != 1:
        for r in ROWS:
            out[r].append('no `SMP-FKEY done` line, or more than one')
    return out


def info(text):
    m = re.search(rf'^SMP-FKEY cow-unflagged parked {N} woke {N} ', text, re.M)
    return 'keyed by address space and address; without the private flag the wake after the first store found ' + \
        (m[2] if m else '?') + ' (printed)'


def fixture(frame=False):
    """The probe's lines: keyed by space and address, or by the page frame (before)."""
    v = ('1 1 private-second 1 private-first 0', 'child 1 own 0', 'woke 0 wait -110', 'found 2 timed-out 14', 'found 11 timed-out 5') if frame else \
        ('1 1 private-second 0 private-first 1', 'child 0 own 1', 'woke 1 wait 0', 'found 0 timed-out 16', 'found 0 timed-out 16')
    return (f'SMP-FKEY alias parked {v[0]} shared-second 1 waits 0 0\nSMP-FKEY spaces parked 1 {v[1]} wait 0\n'
            f'SMP-FKEY cow parked 1 {v[2]}\nSMP-FKEY cow-unflagged parked 1 woke 0 wait -110\n'
            f'SMP-FKEY reuse other parked 1 {v[3]}\nSMP-FKEY reuse same parked 1 {v[4]}\nSMP-FKEY done\n')


def selftest():
    good = fixture()
    cases = [('by space and address', good, set()), ('by frame', fixture(True), set(ROWS)), ('no lines', '', set(ROWS)), ('twice', good * 2, set(ROWS)),
             ('no end', good.replace('SMP-FKEY done\n', ''), set(ROWS)),
             ('alias found', good.replace('private-second 0', 'private-second 1'), {ALIAS}),
             ('shared missed', good.replace('shared-second 1', 'shared-second 0'), {ALIAS}),
             ('own missed', good.replace('own 1', 'own 0'), {SPACES}), ('child found', good.replace('child 0', 'child 1'), {SPACES}),
             ('cow missed', good.replace('woke 1 wait 0', 'woke 0 wait -110'), {COW}),
             ('cow not parked', good.replace('cow parked 1', 'cow parked 0'), {COW}),
             ('unflagged found', good.replace('unflagged parked 1 woke 0 wait -110', 'unflagged parked 1 woke 1 wait 0'), set()),
             ('one of sixteen', good.replace('same parked 1 found 0 timed-out 16', 'same parked 1 found 1 timed-out 15'), {REUSE}),
             ('other process', good.replace('other parked 1 found 0 timed-out 16', 'other parked 1 found 1 timed-out 15'), {REUSE}),
             ('unread', good.replace('child 0', 'child x'), {SPACES})]
    bad = [n for n, t, want in cases if {r for r, why in evaluate(t).items() if why} != want]
    print(('FAIL' if bad else 'PASS') + f' FKEY-RUNTIME-SELFTEST: {len(cases) - len(bad)} of {len(cases)} cases {" ".join(bad)}'.rstrip())
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(selftest())
