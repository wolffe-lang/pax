#!/usr/bin/env python3
"""MEM-NO-RETAKE and MEM-SAME, from tests/mpx6-smp.d/memcall-probe.h's lines on one processor.
MEM-NO-RETAKE: 3,000 memory calls that succeed take the kernel lock a second time (/proc/pax-held's `retake`) for at most
one in fifty of them. A call that is over goes straight back to its program. Every call must have been served, or the
row says nothing and is red.
MEM-SAME: every answer, refusal and byte is Linux's.  memcall-runtime.py --selftest | --linux LOG (a run of `smpprobe
memsame` on Linux holds the table itself)"""
import re
import sys

ROWS = ('MEM-NO-RETAKE', 'MEM-SAME')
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


def same(text):
    got = re.findall(r'^SMP-MEMSAME (\S+) (-?\d+)$', text, re.M)
    why = [] if text.splitlines().count('SMP-MEMSAME done') == 1 else ['no `SMP-MEMSAME done` line, or more than one']
    if [g[0] for g in got] != [n for n, _ in SAME]:
        why.append(f'{len(got)} answers printed, the {len(SAME)} of the table wanted, each once and in order')
    want = dict(SAME)
    return why + [f'{n}: {v}, {want[n]} wanted' for n, v in got if n in want and int(v) != want[n]]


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
    return {ROWS[0]: why, ROWS[1]: same(text)}


def info(text):
    w = window(text)
    first = 'not read' if isinstance(w, str) else f'{w[0]} second takes and {w[1]} first takes for {CALLS} memory calls'
    right = dict(SAME)
    got = re.findall(r'^SMP-MEMSAME (\S+) (-?\d+)$', text, re.M)
    return f'{first}; {sum(right.get(n) == int(v) for n, v in got)} of {len(SAME)} answers, refusals and bytes as on Linux'


def fixture(retake=0, memory=CALLS, right=CALLS, edit=None, base=(700, 900)):
    t = f'SMP-MEMCALL before memory {base[0]} retake {base[1]}\nSMP-MEMCALL after memory {base[0] + memory} retake {base[1] + retake}\n'
    t += f'SMP-MEMCALL done calls {CALLS} right {right}\n'
    return t + ''.join(f'SMP-MEMSAME {n} {(edit or {}).get(n, v)}\n' for n, v in SAME) + 'SMP-MEMSAME done\n'


def selftest():
    good, a, b = fixture(), ROWS[0], ROWS[1]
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
             ('cut short', good.replace('SMP-MEMSAME done\n', ''), None, 'no `SMP-MEMSAME done`'), ('nothing', '', 'read 0 times', '0 answers printed')]
    bad = []
    for name, text, *wants in cases:
        got = evaluate(text)
        for row, want in zip((a, b), wants):
            why = got[row]
            if (want is None) != (not why) or (want and not any(want in w for w in why)):
                bad.append(f'{name}: {row} {why}')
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
