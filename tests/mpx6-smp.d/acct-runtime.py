#!/usr/bin/env python3
"""px259 (Car 3a): the deferred charge's guest rows, from the probe's SMP-ACCT lines (tests/mpx6-smp.d/acct-probe.h).
The staged hook charges N fake fast returns of K cycles each; `ns` is their sum in nanoseconds (the kernel's own
conversion), at least 0.1 s.
ACCT-DEFER-SELF    the thread's getrusage(RUSAGE_THREAD) system time rises by at least ns (less a microsecond) and by
                   at most ns + 5% + 2 ms (the marks' own calls): folded once, never twice
ACCT-DEFER-REMOTE  while the holder waits off the lock with its charge pending (it said so: state 1, and it answered
                   ns within 0.1%, not -ETIMEDOUT: the kernel converts cycles at a rate it measures afresh at each
                   call, so the self call's ns and the hold's may differ by parts per million), a sibling's read of its task/<tid>/stat and of the group's stat each show the
                   system time risen by at least ns's 10 ms ticks less one
ACCT-DEFER-REAP    a child that charged and exited: its parent's wait4 rusage shows at least ns of system time
A kernel without the deferred charge (the hook answers -ENOSYS) is red in every row by name. Missing never counts as
zero."""
import re
import sys

ROWS = ('ACCT-DEFER-SELF', 'ACCT-DEFER-REMOTE', 'ACCT-DEFER-REAP')
TICK_NS = 10_000_000
LINES = {
    'self': r'ns (-?\d+) before (\d+) after (\d+)',
    'remote': r'ns (-?\d+) rc (-?\d+) state (-?\d+) task (-?\d+) (-?\d+) group (-?\d+) (-?\d+)',
    'reap': r'ns (-?\d+) waited (\d+) status (-?\d+) stime-us (\d+)',
}


def parse(text, tag):
    lines = re.findall(rf'^SMP-ACCT {tag} (.*)$', text, re.M)
    m = re.fullmatch(LINES[tag], lines[0]) if len(lines) == 1 else None
    return [int(x) for x in m.groups()] if m else None


def evaluate(text):
    out = {r: [] for r in ROWS}
    if re.search(r'^SMP-ACCT absent', text, re.M):
        for r in ROWS:
            out[r].append('the kernel answered ENOSYS (no deferred charge)')
        return out
    s, r, p = parse(text, 'self'), parse(text, 'remote'), parse(text, 'reap')
    if s is None:
        out['ACCT-DEFER-SELF'].append('missing, duplicate or malformed self line')
    else:
        ns, before, after = s
        lo, hi = ns // 1000 - 1, ns * 105 // 100000 + 2000
        rise = after - before
        if ns < 100_000_000:
            out['ACCT-DEFER-SELF'].append(f'a charge of {ns} ns, want at least 0.1 s')
        elif rise < lo:
            out['ACCT-DEFER-SELF'].append(f"the thread's system time rose by {rise} us, want at least {lo}")
        elif rise > hi:
            out['ACCT-DEFER-SELF'].append(f"the thread's system time rose by {rise} us, more than {hi}: charged twice")
    if r is None:
        out['ACCT-DEFER-REMOTE'].append('missing, duplicate or malformed remote line')
    else:
        ns, rc, state, t0, t1, g0, g1 = r
        want = ns // TICK_NS - 1
        if not close(rc, ns) or state != 1:
            out['ACCT-DEFER-REMOTE'].append(f'no remote read while pending (the holder answered {rc}, state {state})')
        elif min(t0, t1, g0, g1) < 0:
            out['ACCT-DEFER-REMOTE'].append(f'an unreadable stat (task {t0} {t1}, group {g0} {g1})')
        else:
            if t1 - t0 < want:
                out['ACCT-DEFER-REMOTE'].append(f'a remote read missed the deferred charge (task +{t1 - t0} ticks, '
                                                f'want at least {want})')
            if g1 - g0 < want:
                out['ACCT-DEFER-REMOTE'].append(f'a remote read missed the deferred charge (group +{g1 - g0} ticks, '
                                                f'want at least {want})')
    if p is None:
        out['ACCT-DEFER-REAP'].append('missing, duplicate or malformed reap line')
    else:
        ns, waited, status, us = p
        if not waited or status != 0:
            out['ACCT-DEFER-REAP'].append(f'the child was not reaped cleanly (waited {waited}, status {status})')
        elif us < ns // 1000 - 1:
            out['ACCT-DEFER-REAP'].append(f"the parent's wait4 rusage missed the child's charge (stime {us} us, want "
                                          f'at least {ns // 1000 - 1})')
    return out


def info(text):
    s, r, p = parse(text, 'self'), parse(text, 'remote'), parse(text, 'reap')
    if re.search(r'^SMP-ACCT absent', text, re.M):
        return 'no deferred charge (ENOSYS)'
    return (f'self {s and (s[0], s[2] - s[1])}; remote {r and (r[1], r[2], r[4] - r[3], r[6] - r[5])}; '
            f'reap {p and (p[1], p[2], p[3])}')


def close(rc, ns):
    """The hold's answer is the charge: within 0.1% of the self call's (the same n and k converted by a rate measured
    at each call), never -ETIMEDOUT or another error."""
    return rc > 0 and ns > 0 and abs(rc - ns) * 1000 <= ns


def fixture(**edit):
    lines = {'self': 'ns 300000000 before 1200 after 301400',
             'remote': 'ns 300000000 rc 300000000 state 1 task 0 30 group 1 31',
             'reap': 'ns 300000000 waited 1 status 0 stime-us 300900'}
    for k, (old, new) in edit.items():
        lines[k] = lines[k].replace(old, new, 1)
    return ''.join(f'SMP-ACCT {k} {v}\n' for k, v in lines.items())


def selftest():
    cases = [
        ('green', fixture(), set()),
        ('absent', 'SMP-ACCT absent: the kernel answered ENOSYS\n', set(ROWS)),
        ('no fold', fixture(self=('after 301400', 'after 1300')), {'ACCT-DEFER-SELF'}),
        ('folded twice', fixture(self=('after 301400', 'after 601400')), {'ACCT-DEFER-SELF'}),
        ('small charge', fixture(self=('ns 300000000', 'ns 5000')), {'ACCT-DEFER-SELF'}),
        ('remote missed', fixture(remote=('task 0 30', 'task 0 0')), {'ACCT-DEFER-REMOTE'}),
        ('group missed', fixture(remote=('group 1 31', 'group 1 2')), {'ACCT-DEFER-REMOTE'}),
        ('no hold', fixture(remote=('rc 300000000', 'rc -110')), {'ACCT-DEFER-REMOTE'}),
        ('a hold converted 12 ppm apart', fixture(remote=('rc 300000000', 'rc 300003600')), set()),
        ('a hold 1% apart', fixture(remote=('rc 300000000', 'rc 297000000')), {'ACCT-DEFER-REMOTE'}),
        ('never pending', fixture(remote=('state 1', 'state 0')), {'ACCT-DEFER-REMOTE'}),
        ('unreadable', fixture(remote=('task 0 30', 'task -1 30')), {'ACCT-DEFER-REMOTE'}),
        ('reap missed', fixture(reap=('stime-us 300900', 'stime-us 900')), {'ACCT-DEFER-REAP'}),
        ('not reaped', fixture(reap=('waited 1', 'waited 0')), {'ACCT-DEFER-REAP'}),
        ('missing', fixture().replace('SMP-ACCT reap', 'SMP-ACCT reaped'), {'ACCT-DEFER-REAP'}),
        ('duplicate', fixture() + 'SMP-ACCT self ns 300000000 before 1200 after 301400\n', {'ACCT-DEFER-SELF'}),
    ]
    bad = [name for name, text, want in cases if {r for r, w in evaluate(text).items() if w} != want]
    if bad:
        print('FAIL ACCT-RUNTIME-SELFTEST: ' + ', '.join(bad))
        return 1
    print(f'PASS ACCT-RUNTIME-SELFTEST: {len(cases)} of {len(cases)} cases as expected')
    return 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    sys.exit(__doc__)
