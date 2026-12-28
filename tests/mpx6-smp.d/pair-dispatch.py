#!/usr/bin/env python3
"""The clock, read and wake share a permit, not an answer tag or a tally."""
from pathlib import Path
import re
import sys


def body(text, name):
    m = re.search(rf'(?m)^(?:pub )?fn {name}\([^\n]*\{{\n([\s\S]*?)^\}}', text)
    return ' '.join(m[1].split()) if m else ''


def faults(source, report):
    why = []
    src = re.sub(r'//[^\n]*', '', source)
    for tag, n in zip(('NONE', 'CLOCK', 'TIME', 'TOD', 'READ', 'WAKE', 'SYS_FUTEX', 'SYS_PREAD64'), (0, 1, 2, 3, 4, 5, 202, 17)):
        if re.findall(rf'^const {tag}: u64 = (\d+)\b', src, re.M) != [str(n)]:
            why.append('tag-' + tag)
    pick = body(src, 'pick')
    if 'if nr == SYS_PREAD64 { return READ }' not in pick or 'if nr == SYS_FUTEX { return if wake_call(a0, f) { WAKE } else { NONE } }' not in pick:
        why.append('pick')
    if not body(src, 'compute').startswith('if which == WAKE { return wake_compute(f) } if which == READ { let n = read(f) return (n, n != 0, 0, 0, 0) } clock_compute(which, f)'):
        why.append('compute')
    after = body(src, 'after_commit')
    if not after.startswith('if which == WAKE { count(percpu.FA_WAKES) count(percpu.FX_WAKE0) return }') or after.count('count(') != 2:
        why.append('wake-tally')
    if 'if which != TOD { return }' not in after or 'which == READ' in after:
        why.append('read-no-clock-store')
    tally = body(src, 'tally')
    if tally != 'if which == READ { count(if outcome == 0 { percpu.FR_ANSWERS } else { percpu.FR_REFUSED }) return } count(off) testwords.rp_try(slot, entry, t1, outcome)':
        why.append('read-tally')
    answer = body(src, 'answer')
    if answer.count('tally(') != 4 or answer.count('after_commit(') != 1 or answer.count('sched.fast_charge(') != 1:
        why.append('outcomes')
    labels = ['fast answers ', 'reads answered ', 'futex counts sum ', 'journal due-longest ']
    text = body(report, 'paxcpus')
    if any(text.count(x) != 1 for x in labels) or sorted(labels, key=text.find) != labels:
        why.append('cpu-report')
    return why


def mix(text, stopped):
    """The readfast probe's 4,096 triples, including two independent counts of reads."""
    lines = [s for s in text.splitlines() if s.startswith('PAIR-MIX ')]
    if len(lines) != 1:
        return (['duplicate mixed calls' if lines else 'missing mixed calls'], [])
    m = re.fullmatch(r'PAIR-MIX rounds 4096 reads (\d+) observed (\d+) wakes (\d+) clocks (\d+) bad 0', lines[0])
    if not m:
        return (['malformed line or wrong result'], lines)
    reads, shown, wakes, clocks = map(int, m.groups())
    why = ['timeout or unexpected kernel diagnostic'] if stopped else []
    if reads != shown:
        why.append('the two read counts disagree')
    for name, n in [('reads', reads), ('wakes', wakes), ('clocks', clocks)]:
        if not 4055 <= n <= 4096:
            why.append(f'{n} fast {name}, want 4055 to 4096')
    return why, lines


def main(root):
    src = (root / 'kernel/fastcall/fastcall.lu').read_text()
    proc = (root / 'kernel/procfs/procfs.lu').read_text()
    why = faults(src, proc)
    if not why:
        for old, new, need in [('const WAKE: u64 = 5', 'const WAKE: u64 = 4', 'tag-WAKE'),
                               ('count(percpu.FX_WAKE0)', '', 'wake-tally'),
                               ('count(off)\n', 'count(percpu.FA_ANSWERS)\n', 'read-tally')]:
            if src.count(old) != 1 or faults(src.replace(old, new), proc) != [need]:
                why.append('control-' + need)
    if why:
        print('FAIL PAIR-DISPATCH-STATIC: ' + ' '.join(why))
        return 1
    print('PASS PAIR-DISPATCH-STATIC: separate tags, counters and reports; three controls rejected')
    return 0


if __name__ == '__main__':
    sys.exit(main(Path(sys.argv[1])))
