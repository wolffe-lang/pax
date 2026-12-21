#!/usr/bin/env python3
"""px259 (Car 3b): the return permit's guest rows, from the probe's SMP-RP3B lines (tests/mpx6-smp.d/rp3b-probe.h).
RPERMIT-RACE  (race) revoked tries > 0 (exposure), no bad commit (a committed try whose slot had a duty write stamped
              inside its window at least 2,000 cycles before its commit), signals taken at the SYSCALL's return (R) > 0
              and those taken one instruction later (N) at most R / 100 (SYSRET's interrupt shadow, Intel's text: none);
              (traced) the seize succeeded, no try of the traced thread committed after it, at least one refused for its
              tracer, its PTRACE_EVENT_EXIT stop seen, the child's status exit_group(7)
RPERMIT-END   revoked tries > 0 (a try held at the end), no bad commit, duty writes stamped, status exit_group(9)
RPERMIT-VETO  (Car 3c) with the journal veto set by a test mark, no try commits and some refuse for it; cleared, tries
              commit again
A kernel without the dispatch (the stage's marks answer -ENOSYS) is red in both rows by name. Missing never counts as
zero."""
import re
import sys

ROWS = ('RPERMIT-RACE', 'RPERMIT-END', 'RPERMIT-VETO')
LINES = {
    'race': r'tries (\d+) committed (\d+) revoked (\d+) refused (\d+) bad (\d+) duties (\d+) pending (\d+) rip-r (\d+) '
            r'rip-n (\d+) rip-other (\d+) signals (\d+) sent (\d+) iters (\d+)',
    'traced': r'seize (-?\d+) committed-at-seize (\d+) committed-after (\d+) refused-tracer (\d+) event (\d+) status (-?\d+)',
    'end': r'committed (\d+) revoked (\d+) bad (\d+) duties (\d+) status (-?\d+)',
    'veto': r'set-tries (\d+) refused-veto (\d+) committed-while-set (\d+) committed-after-clear (\d+)',
}


def parse(text, tag):
    lines = re.findall(rf'^SMP-RP3B {tag} (.*)$', text, re.M)
    m = re.fullmatch(LINES[tag], lines[0]) if len(lines) == 1 else None
    return [int(x) for x in m.groups()] if m else None


def evaluate(text):
    out = {r: [] for r in ROWS}
    if re.search(r'^SMP-RP3B absent', text, re.M):
        for r in ROWS:
            out[r].append('no fast answer (ENOSYS)')
        return out
    race, traced, end = parse(text, 'race'), parse(text, 'traced'), parse(text, 'end')
    if re.search(r'^SMP-RP3B veto absent', text, re.M):
        out['RPERMIT-VETO'].append('no journal veto (ENOSYS)')
    elif (veto := parse(text, 'veto')) is None:
        out['RPERMIT-VETO'].append('missing, duplicate or malformed veto line')
    else:
        tries, refused, during, after = veto
        if during:
            out['RPERMIT-VETO'].append(f'{during} tries committed while the veto was set')
        elif refused == 0:
            out['RPERMIT-VETO'].append(f'none of {tries} tries refused for the veto (no exposure)')
        if after == 0:
            out['RPERMIT-VETO'].append('no try committed after the veto cleared')
    if race is None:
        out['RPERMIT-RACE'].append('missing, duplicate or malformed race line')
    else:
        tries, committed, revoked, refused, bad, duties, pending, r, n, other, sigs, sent, iters = race
        if revoked == 0:
            out['RPERMIT-RACE'].append(f'no try revoked in {tries} (no exposure)')
        if bad:
            out['RPERMIT-RACE'].append(f'{bad} commits after a duty write inside their window (a commit succeeded after '
                                       'a raise)')
        if r == 0:
            out['RPERMIT-RACE'].append(f'no signal taken at the SYSCALL\'s return ({sigs} taken, {other} elsewhere)')
        elif n * 100 > r:
            out['RPERMIT-RACE'].append(f'{n} signals taken one instruction after the return against {r} at it: an '
                                       'interrupt shadow after SYSRET')
    if traced is None:
        out['RPERMIT-RACE'].append('missing, duplicate or malformed traced line')
    else:
        sz, at, after, tracer, event, status = traced
        if sz != 0:
            out['RPERMIT-RACE'].append(f'the seize answered {sz}')
        elif after != at:
            out['RPERMIT-RACE'].append(f'the traced thread committed {after - at} tries after the seize')
        elif tracer == 0:
            out['RPERMIT-RACE'].append('no try refused for its tracer (no exposure)')
        if event != 1 or status != 7 << 8:
            out['RPERMIT-RACE'].append(f'no PTRACE_EVENT_EXIT stop or a wrong status (event {event}, status {status})')
    if end is None:
        out['RPERMIT-END'].append('missing, duplicate or malformed end line')
    else:
        committed, revoked, bad, duties, status = end
        if bad:
            out['RPERMIT-END'].append(f'{bad} commits after the end was written (a caller returned past a known end)')
        if revoked == 0 or duties == 0:
            out['RPERMIT-END'].append(f'no try held at the end (revoked {revoked}, duties {duties}: no exposure)')
        if status != 9 << 8:
            out['RPERMIT-END'].append(f'the child\'s status {status}, want {9 << 8}')
    return out


def info(text):
    if re.search(r'^SMP-RP3B absent', text, re.M):
        return 'no dispatch (ENOSYS)'
    return f'race {parse(text, "race")}; traced {parse(text, "traced")}; end {parse(text, "end")}'


def fixture(**edit):
    lines = {'race': 'tries 9000 committed 8000 revoked 900 refused 100 bad 0 duties 1200 pending 100 rip-r 800 '
                     'rip-n 0 rip-other 200 signals 1000 sent 1000 iters 9000',
             'traced': 'seize 0 committed-at-seize 40 committed-after 40 refused-tracer 12 event 1 status 1792',
             'end': 'committed 3 revoked 1 bad 0 duties 2 status 2304',
             'veto': 'set-tries 200 refused-veto 200 committed-while-set 0 committed-after-clear 198'}
    for k, (old, new) in edit.items():
        lines[k] = lines[k].replace(old, new, 1)
    return ''.join(f'SMP-RP3B {k} {v}\n' for k, v in lines.items())


def selftest():
    cases = [
        ('green', fixture(), set()),
        ('absent', 'SMP-RP3B absent: the kernel answered ENOSYS\n', set(ROWS)),
        ('no exposure', fixture(race=('revoked 900', 'revoked 0')), {'RPERMIT-RACE'}),
        ('a bad commit (norevoke)', fixture(race=('bad 0', 'bad 4')), {'RPERMIT-RACE'}),
        ('a shadow', fixture(race=('rip-n 0', 'rip-n 700')), {'RPERMIT-RACE'}),
        ('no signal at the return', fixture(race=('rip-r 800', 'rip-r 0')), {'RPERMIT-RACE'}),
        ('a traced commit', fixture(traced=('committed-after 40', 'committed-after 41')), {'RPERMIT-RACE'}),
        ('no exit stop', fixture(traced=('event 1', 'event 0')), {'RPERMIT-RACE'}),
        ('never refused for its tracer', fixture(traced=('refused-tracer 12', 'refused-tracer 0')), {'RPERMIT-RACE'}),
        ('past a known end', fixture(end=('bad 0', 'bad 1')), {'RPERMIT-END'}),
        ('nothing held at the end', fixture(end=('revoked 1', 'revoked 0')), {'RPERMIT-END'}),
        ('a wrong status', fixture(end=('status 2304', 'status 0')), {'RPERMIT-END'}),
        ('the veto ignored (the control)', fixture(veto=('committed-while-set 0', 'committed-while-set 200')),
         {'RPERMIT-VETO'}),
        ('no veto refusal', fixture(veto=('refused-veto 200', 'refused-veto 0')), {'RPERMIT-VETO'}),
        ('nothing after the clear', fixture(veto=('committed-after-clear 198', 'committed-after-clear 0')),
         {'RPERMIT-VETO'}),
        ('no veto (the 3c rows commit)', fixture().replace(
            'SMP-RP3B veto set-tries 200 refused-veto 200 committed-while-set 0 committed-after-clear 198',
            'SMP-RP3B veto absent: the kernel answered ENOSYS'), {'RPERMIT-VETO'}),
        ('missing', fixture().replace('SMP-RP3B end', 'SMP-RP3B ended'), {'RPERMIT-END'}),
        ('duplicate', fixture() + 'SMP-RP3B traced seize 0 committed-at-seize 1 committed-after 1 refused-tracer 1 '
                                  'event 1 status 1792\n', {'RPERMIT-RACE'}),
    ]
    bad = [name for name, text, want in cases if {r for r, w in evaluate(text).items() if w} != want]
    if bad:
        print('FAIL RP3B-RUNTIME-SELFTEST: ' + ', '.join(bad))
        return 1
    print(f'PASS RP3B-RUNTIME-SELFTEST: {len(cases)} of {len(cases)} cases as expected')
    return 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    sys.exit(__doc__)
