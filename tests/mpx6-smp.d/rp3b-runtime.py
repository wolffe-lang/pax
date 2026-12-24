#!/usr/bin/env python3
"""px259 (Car 3b): the return permit's guest rows, from the probe's SMP-RP3B lines (tests/mpx6-smp.d/rp3b-probe.h).
RPERMIT-RACE  (race) revoked tries > 0 (exposure), no early commit (a committed try although a duty write to its
              slot stamped after its open had returned from put_field, its revoke done, before its commit: a fault,
              counted in duty writes, never in clocks), signals taken at the SYSCALL's return (R) > 0
              and those taken one instruction later (N) at most R / 100 (SYSRET's interrupt shadow, Intel's text: none);
              (traced) the seize succeeded, no try of the traced thread committed after it, at least one refused for its
              tracer, its PTRACE_EVENT_EXIT stop seen, the child's status exit_group(7)
RPERMIT-END   revoked tries > 0 (a try held at the end), no early commit, duty writes stamped, status exit_group(9)
              Both report, never judge, the bad commits (a duty write stamped inside the window at least 2,000 cycles,
              on two processors' clocks, before the commit: what a writer delayed between its stamp and its revoke
              makes with no fault, a host preempting its processor there) and the late ones (the writer still between
              its write and its revoke at the commit: the commit first, which the protocol allows), and the longest
              stamp-to-return of a duty write on its writer's own clock (gapmax)
RPERMIT-VETO  (Car 3c) with the journal veto set by a test mark, no try commits and some refuse for it; cleared, tries
              commit again
RPERMIT-UNTRACED a forked process's own main thread, untraced, makes 1,000 tries: none refused for a trace word (fork
              keeps the creating thread's id, parent_tid, in the child's trace record for its life: bookkeeping the
              locked return never acts on), and at least 900 committed (at most a tenth refused or revoked for any
              cause), the child's status exit_group(11): a fast path that refuses most of what it picks in an
              untraced process is red here, not silent in a take's fast line
RPERMIT-COUNTS /proc/pax-cpus' `fast` line, the dispatch's own counts summed over the processors, read last: its
              answers, revoked commits and refusals by each of the nine causes equal every thread's tries by outcome
              (the test words' `all` line, read just before it), its wakes 0 (no answer here is a wake); exposure:
              some tries committed, revoked, refused for a tracer and (with Car 3c) for the veto, and refused by the
              compute (`waiters`) at most once for each of the probe's refusing tries. A pending signal's refusals
              are compared, never required: the race makes 0 to 10 a boot (0 in 30 of 204 boots seen under KVM)
A kernel without the dispatch (the stage's marks answer -ENOSYS) is red in both rows by name. Missing never counts as
zero."""
import re
import sys

ROWS = ('RPERMIT-RACE', 'RPERMIT-END', 'RPERMIT-VETO', 'RPERMIT-COUNTS', 'RPERMIT-UNTRACED')
UNTRACED_MIN = 0.9
CAUSES = ('pending', 'tracer', 'step', 'ended', 'call', 'trace', 'resched', 'veto', 'waiters')
LINES = {
    'race': r'tries (\d+) committed (\d+) revoked (\d+) refused (\d+) bad (\d+) duties (\d+) pending (\d+) rip-r (\d+) '
            r'rip-n (\d+) rip-other (\d+) signals (\d+) sent (\d+) iters (\d+) early (\d+) late (\d+) returned (\d+) '
            r'gapmax (\d+)',
    'traced': r'seize (-?\d+) committed-at-seize (\d+) committed-after (\d+) refused-tracer (\d+) event (\d+) status (-?\d+)',
    'end': r'committed (\d+) revoked (\d+) bad (\d+) duties (\d+) status (-?\d+) early (\d+) late (\d+) returned (\d+) '
           r'gapmax (\d+)',
    'veto': r'set-tries (\d+) refused-veto (\d+) committed-while-set (\d+) committed-after-clear (\d+)',
    'untraced': r'tries (\d+) committed (\d+) revoked (\d+) refused (\d+) refused-trace (\d+) status (-?\d+)',
    'all': r'committed (\d+) revoked (\d+) ' + ' '.join(rf'{c} (\d+)' for c in CAUSES) + r' compute-tries (\d+)',
    'fast': r'answers (\d+) wakes (\d+) revoked (\d+) refused ' + ' '.join(rf'{c} (\d+)' for c in CAUSES),
}


def parse(text, tag):
    lines = re.findall(rf'^SMP-RP3B {tag} (.*)$', text, re.M)
    m = re.fullmatch(LINES[tag], lines[0]) if len(lines) == 1 else None
    return [int(x) for x in m.groups()] if m else None


def untraced(text, why):
    """RPERMIT-UNTRACED: an untraced forked process's tries are answered, not refused for a trace word."""
    u = parse(text, 'untraced')
    if u is None:
        why.append('missing, duplicate or malformed untraced line')
        return
    tries, committed, revoked, refused, trace, status = u
    if trace:
        why.append(f'{trace} of {tries} tries refused for a trace word in an untraced forked process (fork\'s '
                   'bookkeeping, which the locked return never acts on)')
    if committed < UNTRACED_MIN * tries:
        why.append(f'{committed} of {tries} committed: more than a tenth refused or revoked ({refused} refused, '
                   f'{revoked} revoked)')
    if status != 11 << 8:
        why.append(f'the forked child\'s status {status}, want {11 << 8}')


def counts(text, why):
    """RPERMIT-COUNTS: the dispatch's fast line against every thread's tries by outcome."""
    every, fast = parse(text, 'all'), parse(text, 'fast')
    if every is None:
        why.append('missing, duplicate or malformed all line')
    if re.search(r'^SMP-RP3B fast missing', text, re.M):
        why.append('no `fast` line in /proc/pax-cpus')
    elif fast is None:
        why.append('missing, duplicate or malformed fast line')
    if every is None or fast is None:
        return
    committed, revoked, *refused, tries = every
    answers, wakes, frevoked, *frefused = fast
    if answers != committed:
        why.append(f'fast answers {answers} against {committed} committed tries')
    if frevoked != revoked:
        why.append(f'fast revoked {frevoked} against {revoked} revoked tries')
    for name, f, t in zip(CAUSES, frefused, refused):
        if f != t:
            why.append(f'fast refused {name} {f} against {t} tries refused for it')
    if wakes:
        why.append(f'fast wakes {wakes} with no wake answered here')
    veto = not re.search(r'^SMP-RP3B veto absent', text, re.M)
    for name, v in (('committed', committed), ('revoked', revoked), ('tracer', refused[1]),
                    ('veto', refused[7] if veto else 1), ('waiters', refused[8])):
        if v == 0:
            why.append(f'no try {name if name in ("committed", "revoked") else "refused for " + name} (no exposure)')
    if refused[8] > tries:
        why.append(f'{refused[8]} computes refused against {tries} tries made to refuse')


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
    counts(text, out['RPERMIT-COUNTS'])
    untraced(text, out['RPERMIT-UNTRACED'])
    if race is None:
        out['RPERMIT-RACE'].append('missing, duplicate or malformed race line')
    else:
        (tries, committed, revoked, refused, bad, duties, pending, r, n, other, sigs, sent, iters, early, late, returned,
         gapmax) = race
        if revoked == 0:
            out['RPERMIT-RACE'].append(f'no try revoked in {tries} (no exposure)')
        if early:
            out['RPERMIT-RACE'].append(f'{early} early commits: a duty write after the open had returned from put_field, '
                                       f'its revoke done, before the commit (bad {bad}, late {late})')
        if returned != duties:
            out['RPERMIT-RACE'].append(f'{returned} duty writes returned from put_field of {duties} stamped (the witness '
                                       'unread)')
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
        committed, revoked, bad, duties, status, early, late, returned, gapmax = end
        if early:
            out['RPERMIT-END'].append(f'{early} early commits after the end was written (a caller returned past a known '
                                      f'end; bad {bad}, late {late})')
        if returned != duties:
            out['RPERMIT-END'].append(f'{returned} duty writes returned from put_field of {duties} stamped (the witness '
                                      'unread)')
        if revoked == 0 or duties == 0:
            out['RPERMIT-END'].append(f'no try held at the end (revoked {revoked}, duties {duties}: no exposure)')
        if status != 9 << 8:
            out['RPERMIT-END'].append(f'the child\'s status {status}, want {9 << 8}')
    return out


def info(text):
    if re.search(r'^SMP-RP3B absent', text, re.M):
        return 'no dispatch (ENOSYS)'
    return (f'race {parse(text, "race")}; traced {parse(text, "traced")}; end {parse(text, "end")}; untraced '
            f'{parse(text, "untraced")}; all {parse(text, "all")}; fast {parse(text, "fast")}')


def fixture(**edit):
    lines = {'race': 'tries 9000 committed 8000 revoked 900 refused 100 bad 0 duties 1200 pending 100 rip-r 800 '
                     'rip-n 0 rip-other 200 signals 1000 sent 1000 iters 9000 early 0 late 0 returned 1200 gapmax 900',
             'traced': 'seize 0 committed-at-seize 40 committed-after 40 refused-tracer 12 event 1 status 1792',
             'end': 'committed 3 revoked 1 bad 0 duties 2 status 2304 early 0 late 0 returned 2 gapmax 700',
             'veto': 'set-tries 200 refused-veto 200 committed-while-set 0 committed-after-clear 198',
             'untraced': 'tries 1000 committed 998 revoked 0 refused 2 refused-trace 0 status 2816',
             'all': 'committed 8241 revoked 901 pending 100 tracer 12 step 0 ended 3 call 0 trace 0 resched 40 veto 200 '
                    'waiters 100 compute-tries 100',
             'fast': 'answers 8241 wakes 0 revoked 901 refused pending 100 tracer 12 step 0 ended 3 call 0 trace 0 '
                     'resched 40 veto 200 waiters 100'}
    for k, (old, new) in edit.items():
        k = k.rstrip('2')  # race2, end2: a second edit of the same line
        assert old in lines[k], (k, old)
        lines[k] = lines[k].replace(old, new, 1)
    return ''.join(f'SMP-RP3B {k} {v}\n' for k, v in lines.items())


def selftest():
    cases = [
        ('green', fixture(), set()),
        ('absent', 'SMP-RP3B absent: the kernel answered ENOSYS\n', set(ROWS)),
        ('no exposure', fixture(race=('revoked 900', 'revoked 0')), {'RPERMIT-RACE'}),
        ('an early commit (norevoke)', fixture(race=('early 0', 'early 4')), {'RPERMIT-RACE'}),
        ('a bad and late commit, no early (a writer preempted between its stamp and its revoke): reported, green',
         fixture(race=('bad 0', 'bad 1'), race2=('late 0 returned 1200 gapmax 900', 'late 1 returned 1200 gapmax 9000000')),
         set()),
        ('a bad commit with an early one', fixture(race=('bad 0', 'bad 1'), race2=('early 0', 'early 1')),
         {'RPERMIT-RACE'}),
        ('the witness unread (an old probe line)',
         fixture(race=(' early 0 late 0 returned 1200 gapmax 900', '')), {'RPERMIT-RACE'}),
        ('duty writes not all returned', fixture(race=('returned 1200', 'returned 1199')), {'RPERMIT-RACE'}),
        ('a shadow', fixture(race=('rip-n 0', 'rip-n 700')), {'RPERMIT-RACE'}),
        ('no signal at the return', fixture(race=('rip-r 800', 'rip-r 0')), {'RPERMIT-RACE'}),
        ('a traced commit', fixture(traced=('committed-after 40', 'committed-after 41')), {'RPERMIT-RACE'}),
        ('no exit stop', fixture(traced=('event 1', 'event 0')), {'RPERMIT-RACE'}),
        ('never refused for its tracer', fixture(traced=('refused-tracer 12', 'refused-tracer 0')), {'RPERMIT-RACE'}),
        ('past a known end', fixture(end=('early 0', 'early 1')), {'RPERMIT-END'}),
        ('a late end commit only: green', fixture(end=('bad 0 duties 2', 'bad 1 duties 2'), end2=('late 0', 'late 1')),
         set()),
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
        ('an untraced fork refused for its bookkeeping (the control: every trace word read)',
         fixture(untraced=('committed 998 revoked 0 refused 2 refused-trace 0',
                           'committed 0 revoked 0 refused 1000 refused-trace 1000')), {'RPERMIT-UNTRACED'}),
        ('an untraced fork refused a tenth for other causes', fixture(untraced=('committed 998 revoked 0 refused 2',
                                                                               'committed 850 revoked 30 refused 120')),
         {'RPERMIT-UNTRACED'}),
        ('the untraced child ended wrongly', fixture(untraced=('status 2816', 'status 0')), {'RPERMIT-UNTRACED'}),
        ('a probe without the untraced phase', fixture().replace('SMP-RP3B untraced ', 'SMP-RP3B traceless '),
         {'RPERMIT-UNTRACED'}),
        ('refusals counted one cause off (the control)',
         fixture(fast=('revoked 901 refused pending 100 tracer 12 step 0 ended 3 call 0 trace 0 resched 40 veto 200 '
                       'waiters 100', 'revoked 1001 refused pending 0 tracer 100 step 12 ended 0 call 3 trace 0 '
                                      'resched 0 veto 40 waiters 200')), {'RPERMIT-COUNTS'}),
        ('an answer uncounted', fixture(fast=('answers 8241', 'answers 8240')), {'RPERMIT-COUNTS'}),
        ('a revoke uncounted', fixture(fast=('revoked 901', 'revoked 0')), {'RPERMIT-COUNTS'}),
        ('a wake counted', fixture(fast=('wakes 0', 'wakes 1')), {'RPERMIT-COUNTS'}),
        ('no try refused for a pending signal (the race makes 0 to 10): green',
         fixture(all=('pending 100', 'pending 0'), fast=('pending 100', 'pending 0')), set()),
        ('no compute refused (no exposure)', fixture(all=('waiters 100', 'waiters 0'), fast=('waiters 100', 'waiters 0')),
         {'RPERMIT-COUNTS'}),
        ('more computes refused than asked', fixture(all=('waiters 100', 'waiters 101'),
                                                     fast=('waiters 100', 'waiters 101')), {'RPERMIT-COUNTS'}),
        ('a compute refused at most once a try, some refused earlier: green',
         fixture(all=('pending 100', 'pending 101'), all2=('waiters 100', 'waiters 99'), fast=('pending 100', 'pending 101'),
                 fast2=('waiters 100', 'waiters 99')), set()),
        ('no fast line', fixture().replace('SMP-RP3B fast answers', 'SMP-RP3B fast missing: no `fast` line in '
                                           '/proc/pax-cpus\nSMP-RP3B old answers'), {'RPERMIT-COUNTS'}),
        ('an old probe (no all line)', fixture().replace('SMP-RP3B all ', 'SMP-RP3B every '), {'RPERMIT-COUNTS'}),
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
