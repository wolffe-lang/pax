#!/usr/bin/env python3
"""FUTEX-COUNT: the kernel's count of the threads parked on private futexes (tests/mpx6-smp.d/fcount-probe.h prints it at
points where the program knows the number). At each, the table's sum and the parked threads found are that number. A count
left behind (the sum above) would send wakes to the lock for ever; one missing (below) would let a wake pass a sleeper.
A read missing, twice or without the kernel's line is red.  fcount-runtime.py --selftest"""
import re
import sys

ROWS = ('FUTEX-COUNT',)
EXPECT = dict([('start', 0), ('parked', 8)] + [(f'woke-{i}', 7 - i) for i in range(8)] +
              [('one-word', 4), ('two-left', 2), ('none-left', 0), ('timed', 0), ('passed', 0), ('eagain', 0),
               ('signal', 0), ('shared', 0), ('groupexit', 0), ('exec', 0)])


def evaluate(text):
    why = []
    got = re.findall(r'^SMP-FCOUNT (\S+) sum (-?\d+) waiting (-?\d+)$', text, re.M)
    if any(s == '-1' or w == '-1' for _, s, w in got):
        return {ROWS[0]: ['no `futex counts` line in /proc/pax-cpus']}
    for tag, want in EXPECT.items():
        r = [(int(s), int(w)) for t, s, w in got if t == tag]
        if len(r) != 1:
            why.append(f'`{tag}` read {len(r)} times, once wanted')
            continue
        s, w = r[0]
        if s != w:
            why.append(f'{tag}: the table counts {s}, {w} threads wait')
        elif w != want:
            why.append(f'{tag}: {w} threads wait, {want} expected')
    if text.splitlines().count('SMP-FCOUNT done') != 1:
        why.append('no `SMP-FCOUNT done` line, or more than one')
    return {ROWS[0]: why}


def info(text):
    return (f'{len(EXPECT)} reads, the table and the parked threads equal at each: up to 8 words, 4 threads on one, a wake, '
            'a deadline, a signal, an exit_group and an exec')


def fixture(edit=None, line=True):
    """The probe's lines; edit={tag: (sum, waiting)}; line=False: a kernel without the count."""
    out = ''
    for tag, n in EXPECT.items():
        s, w = (edit or {}).get(tag, (n, n)) if line else (-1, -1)
        out += f'SMP-FCOUNT {tag} sum {s} waiting {w}\n'
    return out + 'SMP-FCOUNT done\n'


def selftest():
    good = fixture()
    left = {t: (20, 0) for t in ('eagain', 'signal', 'shared', 'groupexit', 'exec')}
    cases = [('exact', good, None), ('no line in the kernel', fixture(line=False), 'no `futex counts` line'),
             ('no reads', '', 'read 0 times'), ('twice', good * 2, 'read 2 times'),
             ('no end', good.replace('SMP-FCOUNT done\n', ''), 'no `SMP-FCOUNT done`'),
             ('a count left at EAGAIN', fixture(left), 'eagain: the table counts 20, 0 threads wait'),
             ('a waiter not counted', fixture({'parked': (7, 8)}), 'parked: the table counts 7, 8 threads wait'),
             ('two dropped for one', fixture({'woke-3': (3, 4)}), 'woke-3: the table counts 3, 4 threads wait'),
             ('a wake of two woke three', fixture({'two-left': (1, 1)}), 'two-left: 1 threads wait, 2 expected'),
             ('shared waits counted', fixture({'shared': (2, 0)}), 'shared: the table counts 2, 0 threads wait'),
             ('the signal missed', good.replace('signal sum', 'signal-missed sum'), '`signal` read 0 times')]
    bad = []
    for name, text, want in cases:
        why = evaluate(text)[ROWS[0]]
        if (want is None) != (not why) or (want and not any(want in w for w in why)):
            bad.append(f'{name}: {why}')
    print(('FAIL' if bad else 'PASS') + f' FCOUNT-RUNTIME-SELFTEST: {len(cases) - len(bad)} of {len(cases)} cases' +
          ''.join('; ' + b for b in bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(selftest() if sys.argv[1:] == ['--selftest'] else __doc__)
