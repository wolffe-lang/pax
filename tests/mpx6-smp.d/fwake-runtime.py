#!/usr/bin/env python3
"""The wake answer's rows (tests/mpx6-smp.d/fwake-probe.h prints, this judges), on the shipped kernel:
  WAKE-FAST-TAKEN   of 100,000 private wakes that find nobody at least 99,000 are answered before the kernel lock, the lock
                    is taken under 2,000 times by futex calls over them, and all are counted as wakes that woke no one
  WAKE-FAST-FORKED  a forked child's main thread has 9,900 of 10,000 answered
  WAKE-FAST-SLOT    with a waiter parked on a word, wakes of a word that shares its count only in a 1,024-slot table are
                    answered (9,900 of 10,000); of a word that shares its count, none; its own wake finds it
  WAKE-FAST-REFUSE  the calls the answer must leave to the locked path are answered by it, each with its own result
  WAKE-FAST-NOLOST  waiters and wakers, three phases: no wake lost; exposure: at least 100 waits ended by a wake over the
                    phases, and with two processors or more at least 100 wakes answered
Missing, duplicate or unread lines are red.  fwake-runtime.py --selftest"""
import re
import sys

ROWS = ('WAKE-FAST-TAKEN', 'WAKE-FAST-FORKED', 'WAKE-FAST-SLOT', 'WAKE-FAST-REFUSE', 'WAKE-FAST-NOLOST')
TAKEN, FORKED, SLOT, REFUSE, NOLOST = ROWS
N = r'(-?\d+)'
CASES = {'shared': (0, 0), 'none': (0, 0), 'negative': (0, 0), 'misaligned': (-22, 0), 'empty-bitset': (-22, 0),
         'realtime': (-38, 0), 'kernel-half': (0, 0), 'bitset': (0, 1), 'unmapped': (0, 1)}  # result, whether answered
PHASES = ('apart', 'one-slot', 'cold')


def one(text, head, shape, why):
    lines = re.findall(rf'^SMP-FWAKE {head} (.*)$', text, re.M)
    m = re.fullmatch(shape, lines[0]) if len(lines) == 1 else None
    if m is None:
        why.append(f'{len(lines)} `SMP-FWAKE {head}` lines, one wanted' if len(lines) != 1 else f'unread: {head} {lines[0]}')
        return None
    return tuple(map(int, m.groups()))


def evaluate(text, n):
    out = {r: [] for r in ROWS}
    v = one(text, 'taken', rf'calls {N} answered {N} futex-takes {N} wake0 {N}', out[TAKEN])
    if v:
        calls, answered, takes, wake0 = v
        if answered < 99000:
            out[TAKEN].append(f'answered {answered} of {calls} wakes that found nobody, 99000 wanted')
        if not 0 <= takes < 2000:
            out[TAKEN].append(f'futex calls took the kernel lock {takes} times over them, under 2000 wanted')
        if wake0 < calls:
            out[TAKEN].append(f'{wake0} of {calls} counted as wakes that woke no one')
    v = one(text, 'forked', rf'calls {N} answered {N} status {N}', out[FORKED])
    if v and (v[1] < 9900 or v[2] != 0):
        out[FORKED].append(f'a forked child had {v[1]} of {v[0]} wakes answered, 9900 wanted (its status {v[2]})')
    v = one(text, 'slot', rf'parked {N} apart-answered {N} same-answered {N} same-refused {N} woke {N} wait {N}', out[SLOT])
    if v:
        parked, apart, same, refused, woke, wait = v
        if parked != 1:
            out[SLOT].append('the waiter was not seen parked')
        if apart < 9900:
            out[SLOT].append(f'answered {apart} of 10000 wakes of a word that shares the waiter\'s count only in a narrower table')
        if same != 0 or refused < 9900:
            out[SLOT].append(f'of 10000 wakes of a word that shares the waiter\'s count {same} were answered and {refused} refused')
        if woke != 1 or wait != 0:
            out[SLOT].append(f'the waiter\'s own wake found {woke}, its wait answered {wait}')
    for name, (want, taken) in CASES.items():
        v = one(text, f'case {name}', rf'result {N} alike {N} answered {N}', out[REFUSE])
        if v and (v[0] != want or v[1] != 1):
            out[REFUSE].append(f'case {name}: result {v[0]} (alike {v[1]}), want {want} each time')
        if v and (v[2] != 0 if not taken else v[2] < 90):
            out[REFUSE].append(f'case {name}: {v[2]} of 100 answered before the lock, want {"at least 90" if taken else "none"}')
    woken = answered = read = 0
    for name in PHASES:
        v = one(text, f'pairs {name}', rf'pairs {N} rounds {N} woken {N} lost {N} answered {N} refused {N}', out[NOLOST])
        if v:
            read += 1
            woken += v[2]
            answered += v[4]
            if v[3]:
                out[NOLOST].append(f'{name}: {v[3]} wakes lost in {v[1]} rounds')
    if read == len(PHASES) and (woken < 100 or (n > 1 and answered < 100)):
        out[NOLOST].append(f'not exposed: {woken} waits ended by a wake and {answered} wakes answered, 100 of each wanted')
    if text.splitlines().count('SMP-FWAKE done') != 1:
        for r in ROWS:
            out[r].append('no `SMP-FWAKE done` line, or more than one')
    return out


def info(text):
    return '; '.join(f'{p}: {x}' for p in PHASES for x in re.findall(rf'^SMP-FWAKE pairs {p} (.*)$', text, re.M))


def fixture(answer=True, edit=()):
    a = (lambda x: x) if answer else (lambda x: 0)
    t = (f'SMP-FWAKE taken calls 100000 answered {a(99990)} futex-takes {11 if answer else 100002} wake0 100000\n'
         f'SMP-FWAKE forked calls 10000 answered {a(9998)} status 0\n'
         f'SMP-FWAKE slot parked 1 apart-answered {a(9999)} same-answered 0 same-refused {a(9997)} woke 1 wait 0\n')
    for name, (want, taken) in CASES.items():
        t += f'SMP-FWAKE case {name} result {want} alike 1 answered {a(100) if taken else 0}\n'
    for p in PHASES:
        t += f'SMP-FWAKE pairs {p} pairs 4 rounds 90000 woken 40000 lost 0 answered {a(50000)} refused {a(40000)}\n'
    t += 'SMP-FWAKE done\n'
    for old, new in edit:
        assert old in t, old
        t = t.replace(old, new, 1)
    return t


def selftest():
    cases = [('answered', fixture(), 4, set()), ('one processor, nothing answered in the pairs',
                                                fixture(edit=[('answered 50000', 'answered 0')] * 3), 1, set()),
             ('the same on four', fixture(edit=[('answered 50000', 'answered 0')] * 3), 4, {NOLOST}),
             ('no answer', fixture(False), 4, set(ROWS)), ('nothing printed', '', 4, set(ROWS)), ('twice', fixture() * 2, 4, set(ROWS)),
             ('one lost wake', fixture(edit=[('woken 40000 lost 0', 'woken 40000 lost 1')]), 4, {NOLOST}),
             ('the lock still taken', fixture(edit=[('futex-takes 11', 'futex-takes 2000')]), 4, {TAKEN}),
             ('not counted', fixture(edit=[('wake0 100000', 'wake0 7')]), 4, {TAKEN}),
             ('a forked child refused', fixture(edit=[('answered 9998', 'answered 0')]), 4, {FORKED}),
             ('a narrow table', fixture(edit=[('apart-answered 9999', 'apart-answered 0')]), 4, {SLOT}),
             ('the count ignored', fixture(edit=[('same-answered 0 same-refused 9997', 'same-answered 10000 same-refused 0')]), 4, {SLOT}),
             ('a shared wake answered', fixture(edit=[('case shared result 0 alike 1 answered 0', 'case shared result 0 alike 1 answered 100')]), 4, {REFUSE}),
             ('a wrong result', fixture(edit=[('case realtime result -38', 'case realtime result 0')]), 4, {REFUSE})]
    bad = []
    for name, text, n, want in cases:
        got = {r for r, why in evaluate(text, n).items() if why}
        if got != want:
            bad.append(f'{name}: {sorted(got)}')
    print(('FAIL' if bad else 'PASS') + f' FWAKE-RUNTIME-SELFTEST: {len(cases) - len(bad)} of {len(cases)} cases' + ''.join('; ' + b for b in bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(selftest() if sys.argv[1:] == ['--selftest'] else __doc__)
