#!/usr/bin/env python3
"""MEM-NO-RETAKE and MEM-SAME, from tests/mpx6-smp.d/memcall-probe.h's lines on one processor.
MEM-NO-RETAKE: 3,000 memory calls that succeed take the kernel lock a second time (/proc/pax-held's `retake`) for at most
one in fifty of them. A call that is over goes straight back to its program. Every call must have been served, or the
row says nothing and is red.
MEM-BACK-SIGNAL (`rp3b`, the permit's test image): with nothing owed a memory call goes straight back; with a signal raised
after the call looked for one and before it committed, it ends under the lock, its work is done once, and the handler
has run when it returns.
MEM-SAME: every answer, refusal and byte is Linux's, and again while a blocked signal waits, when every call ends under the lock.
MEM-SYS-TIME: a loop of memory calls is charged what it took, most of it as system time, by both ways out.
   memcall-runtime.py --selftest | --linux LOG (a run of `smpprobe
memsame` on Linux holds the table itself)"""
import re
import sys

ROWS = ('MEM-NO-RETAKE', 'MEM-SAME', 'MEM-SYS-TIME')
BACK = 'MEM-BACK-SIGNAL'
ROUNDS = 200
CALLS = 3000
MOST = CALLS // 50
EINVAL, ENOMEM, EFAULT, DIES, LIVES, PAGE = -22, -12, -14, 0xb00, 0x700, 4096
SAME = [('mmap-no-length', EINVAL), ('mmap-no-kind', EINVAL), ('mmap-too-long', ENOMEM), ('mmap-fixed-unaligned', EINVAL),
        ('munmap-unaligned', EINVAL), ('munmap-no-length', EINVAL), ('munmap-hole', 0), ('mprotect-unaligned', EINVAL),
        ('mprotect-no-length', 0), ('mprotect-hole', ENOMEM), ('mremap-unaligned', EINVAL), ('mremap-to-nothing', EINVAL),
        ('mremap-hole', EFAULT), ('mremap-no-room', ENOMEM), ('bytes-after-refusals', 0x50 + 0x57), ('mprotect-read', 0),
        ('read-then', LIVES), ('write-then', DIES), ('mprotect-back', 0), ('write-back', LIVES), ('byte-kept', 0x50),
        ('munmap-middle', 0), ('read-unmapped', DIES), ('neighbour-kept', 0x53), ('mmap-fixed-hole', 2 * PAGE), ('byte-new', 0),
        ('mmap-fixed-over', 3 * PAGE), ('byte-replaced', 0), ('mmap-none', 4 * PAGE), ('read-none', DIES),
        ('mremap-shorter', 5 * PAGE), ('read-cut', DIES), ('mremap-longer', 1), ('byte-moved', 0x57), ('byte-grown', 0),
        ('brk-up', 2 * PAGE), ('brk-too-far', 2 * PAGE), ('brk-too-low', 2 * PAGE), ('brk-down', PAGE), ('read-above-break', DIES),
        ('brk-up-again', 2 * PAGE), ('byte-above-new', 0)]


def window(text):
    """(second takes, first takes, calls right) between the two reads, or why not."""
    got = {}
    for tag in ('before', 'after'):
        r = re.findall(rf'^SMP-MEMCALL {tag} memory (-?\d+) retake (-?\d+)$', text, re.M)
        if len(r) != 1:
            return f'`{tag}` read {len(r)} times, once wanted'
        got[tag] = [int(x) for x in r[0]]
        if min(got[tag]) < 0:
            return f'`{tag}`: no `klock-held takes` line in /proc/pax-held'
    done = re.findall(r'^SMP-MEMCALL done calls (\d+) right (\d+)$', text, re.M)
    if len(done) != 1 or int(done[0][0]) != CALLS:
        return f'no `SMP-MEMCALL done calls {CALLS}` line, or more than one'
    return got['after'][1] - got['before'][1], got['after'][0] - got['before'][0], int(done[0][1])


def same(text, tag='SMP-MEMSAME'):
    got = re.findall(rf'^{tag} (\S+) (-?\d+)$', text, re.M)
    why = [] if text.splitlines().count(f'{tag} done') == 1 else [f'no `{tag} done` line, or more than one']
    if [g[0] for g in got] != [n for n, _ in SAME]:
        why.append(f'{len(got)} answers printed, the {len(SAME)} of the table wanted, each once and in order')
    want = dict(SAME)
    return why + [f'{n}: {v}, {want[n]} wanted' for n, v in got if n in want and int(v) != want[n]]


def owed(text, tag):
    """A blocked signal raised before a window: not taken in it, and taken once when unblocked."""
    got = re.findall(rf'^SMP-MEMOWED {tag} early (\d+) taken (\d+)$', text, re.M)
    return [] if got == [('0', '1')] else [f'the signal owed over `{tag}`: {got or "no line"}, none early and one taken wanted']


def systime(text):
    got = re.findall(r'^SMP-MEMTIME (\w+) calls (\d+) retake (-?\d+) wall (\d+) user (\d+) sys (\d+)$', text, re.M)
    if [g[0] for g in got] != ['free', 'owed']:
        return ['the two loops, each once and in order, wanted'], 'time not read'
    why, said = owed(text, 'time'), []
    for name, *v in got:
        calls, retake, wall, user, system = map(int, v)
        if not wall:
            return [f'{name}: no time passed'], 'time not read'
        whole, part = (user + system) * 100 // wall, system * 100 // wall
        said.append(f'{name} {whole}% of the clock charged, {part}% of it system')
        if not 90 <= whole <= 110:
            why.append(f'{name}: {user + system} us charged for {wall} us, within a tenth wanted')
        if part < 50:
            why.append(f'{name}: {system} us of {wall} charged as system time, at least half wanted')
        if name == 'owed' and retake < calls:
            why.append(f'owed: {retake} second takes of the kernel lock for {calls} calls, one each wanted')
    return why, ', '.join(said)


def evaluate(text):
    w = window(text)
    if isinstance(w, str):
        why = [w]
    else:
        why = [f'{w[2]} of {CALLS} calls served'] if w[2] != CALLS else []
        if w[0] > MOST:
            why.append(f'{w[0]} second takes of the kernel lock for {CALLS} memory calls, at most {MOST} wanted')
        elif w[0] < 0:
            why.append('the count of second takes went back')
    again = [f'with a signal owed: {w}' for w in same(text, 'SMP-MEMSAME-OWED')] + owed(text, 'same')
    return {ROWS[0]: why, ROWS[1]: same(text) + again, ROWS[2]: systime(text)[0]}


def info(text):
    w = window(text)
    first = 'not read' if isinstance(w, str) else f'{w[0]} second takes and {w[1]} first takes for {CALLS} memory calls'
    right = dict(SAME)
    got = re.findall(r'^SMP-MEMSAME (\S+) (-?\d+)$', text, re.M)
    return f'{first}; {sum(right.get(n) == int(v) for n, v in got)} of {len(SAME)} answers, refusals and bytes as on Linux; {systime(text)[1]}'


def back(text):
    """MEM-BACK-SIGNAL's reasons and its line, from row_memback's two windows."""
    got = {m[0]: [int(x) for x in m[1:]] for m in re.findall(
        r'^SMP-MEMBACK (quiet|signal) rounds (\d+) retake (-?\d+) under (\d+) wrong (\d+) sent (\d+) taken (\d+) late (\d+)$', text, re.M)}
    if sorted(got) != ['quiet', 'signal'] or text.count('SMP-MEMBACK ') != 3 or 'SMP-MEMBACK done' not in text.splitlines():
        return ['the two windows and the end, each once, wanted'], 'not read'
    why, (q, s) = [], (got['quiet'], got['signal'])
    for name, v in (('quiet', q), ('signal', s)):
        if v[0] != ROUNDS:
            why.append(f'{name}: {v[0]} rounds, {ROUNDS} wanted')
        if v[1] < 0:
            why.append(f'{name}: no `klock-held takes` line in /proc/pax-held')
        if v[3]:
            why.append(f'{name}: {v[3]} rounds in which the unmapping went wrong')
    if q[1] > ROUNDS * 4 // 20:
        why.append(f'quiet: {q[1]} second takes of the kernel lock for {ROUNDS * 4} memory calls, at most {ROUNDS * 4 // 20} wanted')
    if q[2] > ROUNDS // 20:
        why.append(f'quiet: {q[2]} of {ROUNDS} calls with nothing owed ended under the lock, at most {ROUNDS // 20} wanted')
    if s[4] < ROUNDS * 3 // 4 or s[5] != s[4]:
        why.append(f'signal: {s[4]} sent inside a hold and {s[5]} taken, {ROUNDS * 3 // 4} or more and as many wanted')
    if s[2] * 20 < s[4] * 19 or not s[2]:
        why.append(f'signal: {s[2]} of the {s[4]} calls with a signal raised inside ended under the lock, 19 in 20 wanted')
    if s[6]:
        why.append(f'signal: {s[6]} calls returned before the handler had run')
    return why, f'quiet {q[1]} second takes for {ROUNDS * 4} calls; signalled {s[2]} of {s[4]} ended under the lock, {s[5]} signals taken, {s[6]} late'


def back_fixture(quiet=0, signal=ROUNDS, wrong=0, taken=ROUNDS, late=0, idle=0, sent=ROUNDS):
    return (f'SMP-MEMBACK quiet rounds {ROUNDS} retake {quiet} under {idle} wrong 0 sent 0 taken 0 late 0\n'
            f'SMP-MEMBACK signal rounds {ROUNDS} retake {signal + 187} under {signal} wrong {wrong} sent {sent} taken {taken} late {late}\nSMP-MEMBACK done\n')


def fixture(retake=0, memory=CALLS, right=CALLS, edit=None, base=(700, 900), again=None, free=(30, 960), slow=(30, 960), takes=40000, taken=1, early=0):
    t = f'SMP-MEMCALL before memory {base[0]} retake {base[1]}\nSMP-MEMCALL after memory {base[0] + memory} retake {base[1] + retake}\n'
    t += f'SMP-MEMCALL done calls {CALLS} right {right}\n'
    return t + ''.join(f'SMP-MEMSAME {n} {(edit or {}).get(n, v)}\n' for n, v in SAME) + 'SMP-MEMSAME done\n' + \
        ''.join(f'SMP-MEMSAME-OWED {n} {(again or {}).get(n, v)}\n' for n, v in SAME) + f'SMP-MEMSAME-OWED done\nSMP-MEMOWED same early {early} taken {taken}\n' + \
        f'SMP-MEMTIME free calls 40000 retake 0 wall 1000 user {free[0]} sys {free[1]}\n' + \
        f'SMP-MEMTIME owed calls 40000 retake {takes} wall 1000 user {slow[0]} sys {slow[1]}\nSMP-MEMOWED time early 0 taken 1\n'


def selftest():
    good = fixture()
    cases = [('no second take', good, None, None), ('sixty', fixture(MOST), None, None), ('sixty-one', fixture(MOST + 1), '61 second takes', None),
             ('one each, as before', fixture(CALLS), '3000 second takes', None), ('no first take either', fixture(memory=0), None, None),
             ('calls that failed take the lock once', fixture(right=2999), '2999 of 3000 calls served', None),
             ('no line in the kernel', good.replace('retake 900', 'retake -1'), 'no `klock-held takes` line', None),
             ('a read missing', good.replace('MEMCALL after', 'MEMCALL later'), '`after` read 0 times', None),
             ('the count went back', fixture(-5), 'went back', None), ('no end', good.replace('SMP-MEMCALL done', 'x'), 'no `SMP-MEMCALL done', None),
             ('the break as it was', fixture(edit={'brk-up': 0}), None, 'brk-up: 0, 8192 wanted'),
             ('a stale byte', fixture(edit={'byte-above-new': 9}), None, 'byte-above-new: 9, 0 wanted'),
             ('a refusal lost', fixture(edit={'mprotect-hole': 0}), None, 'mprotect-hole: 0, -12 wanted'),
             ('an answer missing', good.replace('SMP-MEMSAME byte-kept 80\n', ''), None, '41 answers printed'),
             ('cut short', good.replace('SMP-MEMSAME done\n', ''), None, 'no `SMP-MEMSAME done`'), ('nothing', '', 'read 0 times', '0 answers printed', 'the two loops'),
             ('an answer that differs when refused the way back', fixture(again={'brk-up': 0}), None, 'with a signal owed: brk-up: 0, 8192 wanted', None),
             ('the owed signal lost', fixture(taken=0), None, 'none early and one taken', None), ('the owed signal taken early', fixture(early=1), None, 'none early and one taken', None),
             ('the time of the way back lost', fixture(free=(30, 10)), None, None, 'free: 40 us charged for 1000'),
             ('the time charged to the program', fixture(free=(960, 30)), None, None, 'free: 30 us of 1000 charged as system'),
             ('the time charged twice', fixture(free=(30, 1900)), None, None, 'free: 1930 us charged'),
             ('the owed loop not refused', fixture(takes=3), None, None, 'owed: 3 second takes')]
    bad = []
    for name, text, *wants in cases:
        got = evaluate(text)
        for row, want in zip(ROWS, wants):
            why = got[row]
            if (want is None) != (not why) or (want and not any(want in w for w in why)):
                bad.append(f'{name}: {row} {why}')
    backs = [('as wanted', back_fixture(), None), ('the bound', back_fixture(40, 143, idle=10, sent=150, taken=150), None), ('one under the floor', back_fixture(signal=189), '189 of the 200 calls'),
             ('too few met', back_fixture(sent=149, taken=149, signal=149), '149 sent inside a hold'),
             ('calls with nothing owed', back_fixture(idle=11), 'quiet: 11 of 200 calls'),
             ('every call takes the lock again', back_fixture(800, 200, idle=200), 'quiet: 800 second takes'), ('a commit that is not asked', back_fixture(signal=0), '0 of the 200 calls with a signal'),
             ('the work done twice', back_fixture(wrong=3), '3 rounds in which the unmapping went wrong'), ('a signal lost', back_fixture(taken=199), '200 sent inside a hold and 199 taken'),
             ('a signal late', back_fixture(late=1), '1 calls returned before the handler'), ('no line', '', 'the two windows'),
             ('twice', back_fixture() * 2, 'the two windows'), ('no count in the kernel', back_fixture(quiet=-1), 'no `klock-held takes` line')]
    for name, text, want in backs:
        why, _ = back(text)
        if (want is None) != (not why) or (want and not any(want in w for w in why)):
            bad.append(f'{name}: {BACK} {why}')
    cases += backs
    print(('FAIL' if bad else 'PASS') + f' MEMCALL-RUNTIME-SELFTEST: {len(cases)} cases' + ''.join('; ' + x for x in bad))
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) == 3 and sys.argv[1] == '--linux':
        why = same(open(sys.argv[2], encoding='utf-8', errors='replace').read())
        print('FAIL MEM-SAME-LINUX ' + '; '.join(why) if why else f'PASS MEM-SAME-LINUX: the table is what Linux answers, {len(SAME)} of {len(SAME)}')
        sys.exit(1 if why else 0)
    sys.exit(__doc__)
