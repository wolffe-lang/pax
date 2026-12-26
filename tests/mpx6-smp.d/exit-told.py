#!/usr/bin/env python3
"""NOTICE-STATIC (pax#1112): a child's end is told once it can be collected, from kernel/sched's source alone.
  (a) CLD_EXITED and CLD_KILLED are raised by `tell_end` alone, and by `trace_real_parent`, which tells the parent after a
      tracer has collected: no other function tells an end
  (b) both ends of a process or thread, `process_ends` and `trace_death`, go through `announce_end`; it asks `still_on`
      before it tells, and marks the slot when another processor is still on it
  (c) `run_next` tells the ends its thread held up (`tell_ends`) once, after that thread's processor word is cleared and
      before the next thread is taken; `tell_late` tells nothing while `still_on` names a processor
  (d) `departure` answers what `still_on` answers, so the signal and the collect go by one test; `reap` tells a mark it finds
Usage: exit-told.py ROOT | --selftest"""
import pathlib
import re
import sys

SCHED = 'kernel/sched/sched.lu'
FN = re.compile(r'^(?:pub |export )*fn (\w+)\(.*?^\}', re.M | re.S)


def functions(text):
    """{name: body}, comments and spacing gone."""
    return {m[1]: re.sub(r'\s+', ' ', m[0]) for m in FN.finditer(re.sub(r'//.*', '', text))}


def before(body, *marks):
    """Whether each mark is there and they come in this order."""
    at = -1
    for m in marks:
        at = body.find(m, at + 1)
        if at < 0:
            return False
    return True


def judge(text):
    fns, why = functions(text), []

    def get(n):
        return fns.get(n, '')
    tellers = {n for n, b in fns.items() if re.search(r'raise_group\([^;]*I_CHLD_EXITED', b)}
    if tellers != {'tell_end', 'trace_real_parent'}:
        why.append(f'(a) an end is told by {sorted(tellers)}, known: tell_end, trace_real_parent')
    callers = {n for n, b in fns.items() if n != 'tell_end' and re.search(r'\btell_end\(', b)}
    if callers != {'announce_end', 'tell_late'}:
        why.append(f'(a) tell_end is called by {sorted(callers)}, known: announce_end, tell_late')
    for n in ('process_ends', 'trace_death'):
        if get(n).count('announce_end(') != 1:
            why.append(f'(b) {n} does not announce its end once')
    if not re.search(r'if still_on\(s\) != 0 \{ put_field\(s, offset_of\(Thread, wstop\), END_UNTOLD[^}]*\} else \{ tell_end\(s\) \}', get('announce_end')):
        why.append('(b) announce_end does not mark an end another processor is still on, and tell one none is')
    b = get('run_next')
    if b.count('tell_ends(') != 1 or not before(b, 'put_slot_word(from, W_CPU, 0)', 'tell_ends(from)', 'take_next()'):
        why.append('(c) run_next does not tell the ends its thread held up between clearing its processor word and taking the next thread')
    if not before(get('tell_ends'), 'tell_late(from)', 'field(from, offset_of(Thread, lead))', 'tell_late(l)'):
        why.append("(c) tell_ends does not look at the thread's own end and at its leader's")
    if not re.search(r'if \w+ & END_UNTOLD == 0 \|\| still_on\(s\) != 0 \{ return \}', get('tell_late')):
        why.append('(c) tell_late does not wait for the last processor')
    if not before(get('departure'), 'let k = still_on(s)', 'smp.resched(k - 1)') or not get('departure').endswith('} k }'):
        why.append('(d) departure does not answer what still_on answers')
    if not before(get('reap'), 'departure(s) == 0', 'tell_late(s)', 'free_stack(s)'):
        why.append('(d) reap does not tell a mark it finds')
    return why


GOOD = '''fn still_on(s: u64) -> u64 {
    slot_word(s, W_CPU)
}
fn departure(s: u64) -> u64 {
    let k = still_on(s)
    if k != 0 {
        smp.resched(k - 1)
    }
    k
}
fn run_next() -> u64 {
    put_slot_word(from, W_CPU, 0)
    tell_if_last(from)
    tell_ends(from) // told
    var n = take_next()
}
fn reap() {
    if departure(s) == 0 {
        tell_late(s)
        free_stack(s)
    }
}
fn process_ends(l: u64, st: u64) {
    let traced = trace_death(l)
    announce_end(l, 0)
}
fn announce_end(s: u64, by: u64) {
    if still_on(s) != 0 {
        put_field(s, offset_of(Thread, wstop), END_UNTOLD | by)
    } else {
        tell_end(s)
    }
}
fn tell_end(s: u64) {
    raise_group(ps, SIGCHLD, sig_info(if killed { I_CHLD_KILLED } else { I_CHLD_EXITED }, 0))
}
fn tell_ends(from: u64) {
    tell_late(from)
    let l = field(from, offset_of(Thread, lead))
    if l != from { tell_late(l) }
}
fn tell_late(s: u64) {
    let w = field(s, offset_of(Thread, wstop))
    if w & END_UNTOLD == 0 || still_on(s) != 0 {
        return
    }
    tell_end(s)
}
fn trace_death(s: u64) -> bool {
    announce_end(s, END_TRACER)
    true
}
fn trace_real_parent(s: u64) -> bool {
    raise_group(ps, SIGCHLD, sig_info(if killed { I_CHLD_KILLED } else { I_CHLD_EXITED }, 0))
    true
}
fn trace_park() {
    raise_group(ps, SIGCHLD, sig_info(I_CHLD_TRAPPED, 0))
}
'''


def selftest():
    def edit(a, b):
        assert GOOD.count(a) == 1, a
        return GOOD.replace(a, b)
    end = 'raise_group(ps, SIGCHLD, sig_info(I_CHLD_EXITED, 0))\n'
    cases = [('green', GOOD, ''),
             ('the end told where the process ends, as it was', edit('    announce_end(l, 0)\n', '    ' + end), 'ab'),
             ('a tracer told at once', edit('    announce_end(s, END_TRACER)\n', '    ' + end), 'ab'),
             ('told past the test', edit('    announce_end(l, 0)\n', '    tell_end(l)\n'), 'ab'),
             ('always told now', edit('if still_on(s) != 0 {\n        put_field', 'if false {\n        put_field'), 'b'),
             ('the switch tells nothing', edit('    tell_ends(from) // told\n', '    // tell_ends(from)\n'), 'c'),
             ('told before the processor word is cleared',
              GOOD.replace('    tell_ends(from) // told\n', '').replace('    put_slot_word(from', '    tell_ends(from)\n    put_slot_word(from'), 'c'),
             ('told after the next thread is taken',
              GOOD.replace('    tell_ends(from) // told\n', '').replace('take_next()\n', 'take_next()\n    tell_ends(from)\n'), 'c'),
             ('the leader alone', edit('    tell_late(from)\n', ''), 'c'),
             ('the thread alone', edit('    if l != from { tell_late(l) }\n', ''), 'c'),
             ('told while a processor is on it', edit(' || still_on(s) != 0', ''), 'c'),
             ('departure by a test of its own', edit('    let k = still_on(s)\n', '    let k = slot_word(s, W_CPU)\n'), 'd'),
             ('reap drops a mark', edit('        tell_late(s)\n        free', '        free'), 'd')]
    bad = []
    for name, text, want in cases:
        got = ''.join(sorted({w[1] for w in judge(text)}))
        if got != want:
            bad.append(f'{name}: {got or "green"}, want {want or "green"}')
    print(('FAIL' if bad else 'PASS') + f' NOTICE-STATIC-SELFTEST: {len(cases) - len(bad)} of {len(cases)} cases' + ''.join('; ' + b for b in bad))
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    why = judge((pathlib.Path(sys.argv[1]) / SCHED).read_text())
    print('FAIL NOTICE-STATIC: ' + '; '.join(why) if why else
          "PASS NOTICE-STATIC: a child's end is told by one function, when no other processor is still on it, or by the switch that takes the last one off")
    sys.exit(1 if why else 0)
