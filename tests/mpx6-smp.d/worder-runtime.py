#!/usr/bin/env python3
"""WAKE-ORDER (tests/mpx6-smp.d/worder-probe.h prints, this judges): in every order the test kernel forces of a waiter's
count and last look and a waker's store and read of the count, the waiter is woken or sees the store. The waker's store is
held back by the test kernel, a model of a processor's store buffer, let out by the first locked instruction on the path.
Each of the four shapes: ten rounds, each held (`armed`), none missed. Which way the waiter was saved is the shape's own:
a waiter parked first is woken; one that comes in after the read must see the store.  worder-runtime.py --selftest"""
import re
import sys

ROWS = ('WAKE-ORDER',)
SHAPES = ('first', 'before', 'after', 'look')
SAY = {'first': 'parked before the wake', 'before': 'come in before the wake read the count',
       'after': 'come in after the wake read the count', 'look': 'between its last look and its park'}


def evaluate(text):
    why = []
    for s in SHAPES:
        lines = re.findall(rf'^SMP-RP3B worder {s} rounds (\d+) armed (\d+) woken (\d+) saw (\d+) missed (\d+) other (\d+)$', text, re.M)
        if len(lines) != 1:
            why.append(f'{len(lines)} `SMP-RP3B worder {s}` lines, one wanted')
            continue
        rounds, armed, woken, saw, missed, other = map(int, lines[0])
        if missed:
            why.append(f'{s}: {missed} of {rounds} waiters slept through the wake, {SAY[s]}')
        if other:
            why.append(f'{s}: {other} waits answered something else')
        if armed != rounds:
            why.append(f'{s}: {armed} of {rounds} rounds held by the test kernel: the order was not forced')
        if s in ('first', 'look') and not missed and woken != rounds:
            why.append(f'{s}: {woken} of {rounds} waiters woken: the shape was not met')
        if s == 'after' and not missed and saw != rounds:
            why.append(f'{s}: {saw} of {rounds} waiters saw the store: the shape was not met')
    return {ROWS[0]: why}


def info(text):
    return 'four orders, ten rounds each, the store held back in the test kernel (a model of the store buffer): ' + '; '.join(
        re.findall(r'^SMP-RP3B worder (.*)$', text, re.M))


def fixture(**edit):
    v = {'first': (10, 10, 10, 0, 0, 0), 'before': (10, 10, 1, 9, 0, 0), 'after': (10, 10, 0, 10, 0, 0), 'look': (10, 10, 10, 0, 0, 0)}
    v.update(edit)
    return ''.join('SMP-RP3B worder {} rounds {} armed {} woken {} saw {} missed {} other {}\n'.format(s, *x) for s, x in v.items() if x)


def selftest():
    cases = [('every order safe', fixture(), None), ('nothing printed', '', '0 `SMP-RP3B worder first` lines'),
             ('no hooks in the kernel', fixture(after=(10, 0, 0, 10, 0, 0)), 'after: 0 of 10 rounds held'),
             ('both barriers gone', fixture(after=(10, 10, 0, 0, 10, 0)), 'after: 10 of 10 waiters slept through the wake, come in after'),
             ('the count ignored', fixture(first=(10, 10, 0, 0, 10, 0)), 'first: 10 of 10 waiters slept through'),
             ('counted after the look', fixture(look=(10, 10, 0, 0, 10, 0)), 'look: 10 of 10 waiters slept through the wake, between'),
             ('one in ten', fixture(after=(10, 10, 0, 9, 1, 0)), 'after: 1 of 10'), ('never in the window', fixture(after=(10, 10, 5, 5, 0, 0)),
                                                                                       'after: 5 of 10 waiters saw the store'),
             ('a waiter not parked first', fixture(first=(10, 10, 4, 6, 0, 0)), 'first: 4 of 10 waiters woken'),
             ('another answer', fixture(before=(10, 10, 0, 9, 0, 1)), 'before: 1 waits answered something else')]
    bad = []
    for name, text, want in cases:
        why = evaluate(text)[ROWS[0]]
        if (want is None) != (not why) or (want and not any(want in w for w in why)):
            bad.append(f'{name}: {why}')
    print(('FAIL' if bad else 'PASS') + f' WORDER-RUNTIME-SELFTEST: {len(cases) - len(bad)} of {len(cases)} cases' + ''.join('; ' + b for b in bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(selftest() if sys.argv[1:] == ['--selftest'] else __doc__)
