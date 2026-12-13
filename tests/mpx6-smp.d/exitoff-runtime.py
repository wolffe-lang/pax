#!/usr/bin/env python3
"""pax#734: the exitoff kind's evidence, read from a boot's serial (tests/mpx6-smp.d/exitoff-probe.h's rounds); the
fixture below executes no guest code.

MM-EXIT-OFFLOCK: in each of 64 rounds a thread's exit(2) lands inside a sibling's bounded brk hold of the space's mm
word (`pax.brkgap`). The change of `mmspin ... other` over the round (class 0's mm spin under the kernel lock, sys 60
among them) bounds the exit's spin there: under 1 ms in every round; and the exit's wait off the lock (its call to the
joiner's return, less that bound) at least 40 ms in at least 60 rounds, so the hold was met. MEM-EXIT-CTID: in every
round the clear-child-tid word was zeroed and its joiner woken at most once, returning once; a canary then written to
the word stays and a 20 ms wait on it times out (no second zero, no second wake)."""
import re

ROWS = ('MM-EXIT-OFFLOCK', 'MEM-EXIT-CTID')
N_ROUNDS = 64
HIT_ROUNDS = 60
CANARY = 0x5105e817
LINE = re.compile(r'^SMP-EXITOFF round (\d+) done (\d+) read (\d+) spin-cycles (\d+) wait-cycles (\d+) hold-cycles (\d+) '
                  r'exit-after-start (\d+) woken (\d+) eagain (\d+) other (\d+) second (-?\d+) canary ([0-9a-fx]+)$', re.M)


def evaluate(text, cpus, hz):
    out = {r: [] for r in ROWS}
    if cpus < 4:
        if re.findall(r'^SMP-EXITOFF not-asked cpus (\d+)$', text, re.M) != [str(cpus)]:
            for r in ROWS:
                out[r].append('no `SMP-EXITOFF not-asked` line for a small processor count')
            return out
        return {r: None for r in ROWS}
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
    spun, hits, slow, unread = [], 0, [], []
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
                                      f'want {HIT_ROUNDS}: the hold was not met (rounds {slow[:8]})')
    if ctid:
        out['MEM-EXIT-CTID'].append(f'{len(ctid)} rounds: ' + '; '.join(ctid[:4]))
    return out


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
    t = f'SMP-EXITOFF begin rounds {N_ROUNDS}\n'
    for k in range(N_ROUNDS):
        t += (f'SMP-EXITOFF round {k} done 1 read 1 spin-cycles {spin} wait-cycles {wait} hold-cycles 300000000 '
              f'exit-after-start 30000000 woken 1 eagain 0 other 0 second -110 canary 0x{CANARY:x}\n')
    return t + 'SMP-EXITOFF done\n' + race_fixture(n, **race)


RACE_KINDS = ('group', 'exec', 'unmap')
RACE_ROUNDS = 8


def race_fixture(n, group='refused', exec_='refused', unmap='quiet'):
    """The race rounds at n processors, hz 3e9: each kind's 8 rounds in one shape (`refused`: the exit ended in place
    before its commit, its word untouched and no wake; `committed`: zeroed and its waiter woken once; `quiet`: the
    unmap's waiter not woken), or a list of 8 shapes. T's tid is 200 + 3k + the kind's index."""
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
