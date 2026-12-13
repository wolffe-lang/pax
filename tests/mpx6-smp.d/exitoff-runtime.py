#!/usr/bin/env python3
"""pax#734: the exitoff kind's evidence, read from a boot's serial (tests/mpx6-smp.d/exitoff-probe.h's rounds); the
fixture below executes no guest code.

MM-EXIT-OFFLOCK: in each of 64 rounds a thread's exit(2) lands inside a sibling's bounded brk hold of the space's mm
word (`pax.brkgap`). The change of `mmspin ... other` over the round (class 0's mm spin under the kernel lock, sys 60
among them) bounds the exit's spin there: under 1 ms in every round; and the exit's wait off the lock (its call to the
joiner's return, less that bound) at least 40 ms in at least 60 rounds, so the hold was met. MEM-EXIT-CTID: in every
round the clear-child-tid word was zeroed and its joiner woken at most once, returning once; a canary then written to
the word stays and a 20 ms wait on it times out (no second zero, no second wake).

MEM-EXIT-RACE: then 8 rounds of each of three races, each in a forked child whose exiting thread's clear-child-tid word
the parent reads after the child is gone. `group`: the exit lands in the hold, then a sibling's exit_group(5) inside the
exit's wait: the exit ended in place before its commit in every round (its word, on a page the parent shares, never
zeroed, and the parent's timed wait on it never woken), status 0x500. `exec`: a sibling's execve (of a program that
exits 7) enters the hold first, the exit 10 ms later: the exit committed exactly once (zeroed, its waiter woken once, a
canary then left alone) in every round, before exec's commit, and exec then committed, status 0x700. An exec takes the
space's word twice, to read its arguments (then gives it back) and to commit; the exit reserves the word while the first
take holds it and so commits between the two, and exec's commit then finds T gone. A refusal here (the word untouched:
exec's commit first, T ended in place) is not this shape's order and is red; refusal is shown by `group`. User space
sees no event between the two commits, so the order is read from what each leaves: a zero seen at the parent's first
wake, while the child lives, and nothing after; a zero seen only after the exec'd image exited is named as the exit's
commit after exec's. A `group` round is refused or committed, never anything else.
`unmap`: a sibling's munmap of the page holding the exiter's word (private to the child) enters the hold first, the
exit 10 ms later: the waiter parked on the word is never woken, munmap answers 0 and the group ends 0. Every
round's times are printed, the unmap's order among them.

A test kernel makes no brk hold until CPU 0's tick has timed the TSC against its clock, a second or more after boot
(under KVM the probe reached its first rounds before that), so the probe first waits for `klock-ledger hz` in
/proc/pax-klock and prints `SMP-EXITOFF hold-live hz H waited-ms M` (or `hold-live none` when it never came): without
that line neither MM-EXIT-OFFLOCK nor MEM-EXIT-RACE passes, as both need the hold."""
import re

ROWS = ('MM-EXIT-OFFLOCK', 'MEM-EXIT-CTID', 'MEM-EXIT-RACE')
N_ROUNDS = 64
HIT_ROUNDS = 60
CANARY = 0x5105e817
LIVE = re.compile(r'^SMP-EXITOFF hold-live (?:hz (\d+)|none) waited-ms (\d+)$', re.M)
LINE = re.compile(r'^SMP-EXITOFF round (\d+) done (\d+) read (\d+) spin-cycles (\d+) wait-cycles (\d+) hold-cycles (\d+) '
                  r'exit-after-start (\d+) woken (\d+) eagain (\d+) other (\d+) second (-?\d+) canary ([0-9a-fx]+)$', re.M)


def evaluate(text, cpus, hz):
    out = {r: [] for r in ROWS}
    if cpus < 4:
        for tag, rows in (('SMP-EXITOFF', ('MM-EXIT-OFFLOCK', 'MEM-EXIT-CTID')), ('SMP-EXITRACE', ('MEM-EXIT-RACE',))):
            said = re.findall(rf'^{tag} not-asked cpus (\d+)$', text, re.M) == [str(cpus)]
            for r in rows:
                out[r] = None if said else [f'no `{tag} not-asked` line for a small processor count']
        return out
    out['MEM-EXIT-RACE'] = race_reasons(text)
    live = LIVE.findall(text)
    if len(live) != 1 or not live[0][0] or int(live[0][0]) == 0:
        why = (f'no `SMP-EXITOFF hold-live hz` line: the brk hold was not shown live before the rounds (the test '
               f'kernel times it only once its TSC rate is measured; {len(live)} hold-live lines)')
        out['MM-EXIT-OFFLOCK'].append(why)
        out['MEM-EXIT-RACE'].append(why)
    if not hz:
        out['MM-EXIT-OFFLOCK'].append('no `SMP-PROBE tsc-hz` line: cycles cannot be read as time')
    ms = (lambda c: c * 1000 / hz) if hz else (lambda c: 0.0)
    begun = re.findall(r'^SMP-EXITOFF begin rounds (\d+)$', text, re.M)
    rounds = {}
    for m in LINE.finditer(text):
        rounds.setdefault(int(m[1]), []).append(m)
    if begun != [str(N_ROUNDS)] or len(re.findall(r'^SMP-EXITOFF done$', text, re.M)) != 1 or \
            sorted(rounds) != list(range(N_ROUNDS)) or any(len(v) != 1 for v in rounds.values()):
        why = (f'want one `begin rounds {N_ROUNDS}`, rounds 0-{N_ROUNDS - 1} once each and one `done`: '
               f'begin {begun}, {len(rounds)} rounds')
        for r in ROWS:
            out[r].append(why)
        return out
    spun, hits, slow, unread, holds = [], 0, [], [], []
    ctid = []
    for k in range(N_ROUNDS):
        m = rounds[k][0]
        done, read, spin, wait = int(m[2]), int(m[3]), int(m[4]), int(m[5])
        woken, other, second, canary = int(m[8]), int(m[10]), int(m[11]), int(m[12], 16)
        if not done or not read:
            unread.append(k)
            continue
        if hz and spin * 1000 >= hz:
            spun.append((k, spin))
        if hz and (wait - spin) * 1000 >= 40 * hz:
            hits += 1
        else:
            slow.append(k)
            holds.append(f'{ms(int(m[6])):.1f}')
        if woken > 1 or other or second != -110 or canary != CANARY:
            ctid.append(f'round {k}: woken {woken}, other returns {other}, second wait {second}, word {canary:#x}')
    if unread:
        why = f'rounds {unread[:8]} did not finish or their `mmspin` reads failed'
        out['MM-EXIT-OFFLOCK'].append(why)
        out['MEM-EXIT-CTID'].append(why)
    if spun:
        top = max(spun, key=lambda x: x[1])
        out['MM-EXIT-OFFLOCK'].append(f'the exit spun for the word under the kernel lock 1 ms or more in {len(spun)} of '
                                      f'{N_ROUNDS} rounds (the longest {ms(top[1]):.2f} ms, round {top[0]})')
    if hz and hits < HIT_ROUNDS:
        out['MM-EXIT-OFFLOCK'].append(f'the exit waited off the lock 40 ms or more in {hits} of {N_ROUNDS} rounds, '
                                      f'want {HIT_ROUNDS}: the hold was not met (rounds {slow[:8]}; their brk calls took '
                                      f'{", ".join(holds[:8])} ms)')
    if ctid:
        out['MEM-EXIT-CTID'].append(f'{len(ctid)} rounds: ' + '; '.join(ctid[:4]))
    return out


RACE_KINDS = ('group', 'exec', 'unmap')
RACE_ROUNDS = 8
RACE_STATUS = {'group': 0x500, 'exec': 0x700, 'unmap': 0}
RACE_LINE = re.compile(r'^SMP-EXITRACE round (group|exec|unmap) (\d+) ready (\d+) tid (\d+) status (0x[0-9a-f]+) '
                       r'exit-after-start (\d+) call-after-start (\d+) call-ret-after-start (\d+) hold-cycles (\d+) '
                       r'(?:wait (-?\d+) word (0x[0-9a-f]+) second (-?\d+) after (0x[0-9a-f]+) final (0x[0-9a-f]+)|'
                       r'jwait (-?\d+) unmapped (-?\d+))$', re.M)


def race_rounds(text):
    """{(kind, k): [match, ...]}, the begin lines and the count of `done` lines."""
    rounds = {}
    for m in RACE_LINE.finditer(text):
        rounds.setdefault((m[1], int(m[2])), []).append(m)
    return (rounds, re.findall(r'^SMP-EXITRACE begin rounds (\d+)$', text, re.M),
            len(re.findall(r'^SMP-EXITRACE done$', text, re.M)))


def race_shape(m):
    """A group or exec round: 'refused' (word untouched, no wake), 'committed' (zeroed, woken once, the canary kept)
    or None."""
    tid = int(m[4])
    got = (int(m[10]), int(m[11], 16), int(m[12]), int(m[13], 16), int(m[14], 16))
    if got == (-110, tid, -110, tid, tid):
        return 'refused'
    if got == (0, 0, -110, CANARY, CANARY):
        return 'committed'
    if got == (-110, tid, -110, tid, 0):
        return 'late'
    return None


def race_reasons(text):
    rounds, begun, done = race_rounds(text)
    want = sorted((kind, k) for kind in RACE_KINDS for k in range(RACE_ROUNDS))
    if begun != [str(RACE_ROUNDS)] or done != 1 or sorted(rounds) != want or any(len(v) != 1 for v in rounds.values()):
        return [f'want one `SMP-EXITRACE begin rounds {RACE_ROUNDS}`, rounds 0-{RACE_ROUNDS - 1} of each kind once and '
                f'one `done`: begin {begun}, {len(rounds)} rounds, {done} done']
    shapes = {'group': {'refused': 0, 'committed': 0}, 'exec': {'refused': 0, 'committed': 0}}
    faults = []
    for kind in RACE_KINDS:
        for k in range(RACE_ROUNDS):
            m, name = rounds[(kind, k)][0], f'{kind} round {k}'
            if m[3] != '1':
                faults.append(f'{name}: did not start')
                continue
            if (kind == 'unmap') != (m[15] is not None):
                faults.append(f'{name}: the wrong record for its kind')
                continue
            if int(m[5], 16) != RACE_STATUS[kind]:
                faults.append(f'{name}: status {m[5]}, want {RACE_STATUS[kind]:#x}')
            if kind == 'unmap':
                if m[16] != '0':
                    faults.append(f'{name}: munmap returned {m[16]}')
                if m[15] != '-110':
                    faults.append(f'{name}: the waiter returned {m[15]}, want -110 (no wake: no zero of the word)')
                continue
            shape = race_shape(m)
            if shape == 'late' and kind == 'exec':
                faults.append(f'{name}: the exit committed after exec\'s commit: its word untouched through both waits, '
                              f'zeroed only after the exec\'d image exited (final {m[14]})')
            elif shape not in ('refused', 'committed'):
                faults.append(f'{name}: not exactly once: wait {m[10]}, word {m[11]}, second wait {m[12]}, then '
                              f'{m[13]}, after the group {m[14]} (tid {m[4]})')
            else:
                shapes[kind][shape] += 1
    why = []
    g, e = shapes['group'], shapes['exec']
    if g['refused'] == 0:
        why.append(f'group: the exit was never ended in place before its commit (refused in 0 of {RACE_ROUNDS} rounds, '
                   f'want {RACE_ROUNDS}; committed in {g["committed"]})')
    elif g['refused'] < RACE_ROUNDS:
        why.append(f'group: the exit ended in place in {g["refused"]} of {RACE_ROUNDS} rounds, want {RACE_ROUNDS} '
                   f'(committed in {g["committed"]})')
    if e['refused']:
        why.append(f'exec: the exit was ended in place in {e["refused"]} of {RACE_ROUNDS} rounds, want 0: in this shape '
                   f'it commits between exec\'s two takes of the word, before exec\'s commit (committed in '
                   f'{e["committed"]})')
    if faults:
        why.append(f'{len(faults)} round faults: ' + '; '.join(faults[:4]))
    return why


def race_info(text, hz):
    rounds, _, _ = race_rounds(text)
    n = {('group', 'refused'): 0, ('group', 'committed'): 0, ('exec', 'refused'): 0, ('exec', 'committed'): 0}
    quiet, unmap = 0, []
    for (kind, _k), ms in rounds.items():
        m = ms[0]
        if kind == 'unmap' and m[15] is not None:
            quiet += m[15] == '-110'
            unmap.append((int(m[6]), int(m[7]), int(m[8]), int(m[9])))
        elif kind != 'unmap' and m[10] is not None and race_shape(m) in ('refused', 'committed'):
            n[(kind, race_shape(m))] += 1
    t = (f'group: refused {n[("group", "refused")]} of {RACE_ROUNDS}, committed {n[("group", "committed")]}; '
         f'exec: refused {n[("exec", "refused")]} of {RACE_ROUNDS}, committed {n[("exec", "committed")]}; '
         f'unmap: no wake in {quiet} of {RACE_ROUNDS}')
    if unmap and hz:
        med = lambda xs: sorted(xs)[len(xs) // 2] * 1000 / hz
        t += (f' (into the hold, medians: munmap called {med([u[1] for u in unmap]):.1f} ms, the exit '
              f'{med([u[0] for u in unmap]):.1f} ms, munmap returned {med([u[2] for u in unmap]):.1f} ms, the hold '
              f'ended {med([u[3] for u in unmap]):.1f} ms; munmap returned after the exit called in '
              f'{sum(u[2] > u[0] for u in unmap)} of {len(unmap)})')
    return t


def info(text, hz):
    w = [(int(m[4]), int(m[5])) for m in LINE.finditer(text)]
    if not w or not hz:
        return 'no rounds'
    sp = max(s for s, _ in w) * 1000 / hz
    off = sorted((x - s) * 1000 / hz for s, x in w)
    return (f'{len(w)} rounds; the largest spin bound {sp:.3f} ms; the exit\'s wait off the lock: least {off[0]:.1f} ms, '
            f'median {off[len(off) // 2]:.1f} ms')


def fixture(n, spin=30000, wait=270000000, **race):
    """A boot's lines at n processors, hz 3e9 (rows-selftest's head): every round met with `spin` and `wait` cycles,
    then the race rounds (race_fixture, given `race`)."""
    if n < 4:
        return f'SMP-EXITOFF not-asked cpus {n}\n' + race_fixture(n, **race)
    t = f'SMP-EXITOFF hold-live hz 3000000000 waited-ms 0\nSMP-EXITOFF begin rounds {N_ROUNDS}\n'
    for k in range(N_ROUNDS):
        t += (f'SMP-EXITOFF round {k} done 1 read 1 spin-cycles {spin} wait-cycles {wait} hold-cycles 300000000 '
              f'exit-after-start 30000000 woken 1 eagain 0 other 0 second -110 canary 0x{CANARY:x}\n')
    return t + 'SMP-EXITOFF done\n' + race_fixture(n, **race)


def race_fixture(n, group='refused', exec_='committed', unmap='quiet'):
    """The race rounds at n processors, hz 3e9: each kind's 8 rounds in one shape (`refused`: the exit ended in place
    before its commit, its word untouched and no wake; `committed`: zeroed and its waiter woken once; `quiet`: the
    unmap's waiter not woken), or a list of 8 shapes; by default the fixed kernel's (the first KVM dry's readings).
    T's tid is 200 + 3k + the kind's index."""
    if n < 4:
        return f'SMP-EXITRACE not-asked cpus {n}\n'
    t = f'SMP-EXITRACE begin rounds {RACE_ROUNDS}\n'
    times = {'group': (30000000, 120000000, 0, 0), 'exec': (45000000, 15000000, 0, 0),
             'unmap': (45000000, 15000000, 300000000, 300000000)}
    status = {'group': 0x500, 'exec': 0x700, 'unmap': 0}
    for k in range(RACE_ROUNDS):
        for i, (kind, how) in enumerate((('group', group), ('exec', exec_), ('unmap', unmap))):
            how = how if isinstance(how, str) else how[k]
            tid = 200 + 3 * k + i
            ex, call, ret, hold = times[kind]
            t += (f'SMP-EXITRACE round {kind} {k} ready 1 tid {tid} status 0x{status[kind]:x} exit-after-start {ex} '
                  f'call-after-start {call} call-ret-after-start {ret} hold-cycles {hold} ')
            if kind == 'unmap':
                t += f'jwait {-110 if how == "quiet" else 0} unmapped 0\n'
            elif how == 'refused':
                t += f'wait -110 word 0x{tid:x} second -110 after 0x{tid:x} final 0x{tid:x}\n'
            else:
                t += f'wait 0 word 0x0 second -110 after 0x{CANARY:x} final 0x{CANARY:x}\n'
    return t + 'SMP-EXITRACE done\n'
