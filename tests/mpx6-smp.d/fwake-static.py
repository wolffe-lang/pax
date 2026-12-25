#!/usr/bin/env python3
"""WAKE-FENCE-STATIC: the empty-wake answer, from source alone. A wake may answer 0 without the kernel lock only for a call it
fully understands, and only by a count read after the caller's earlier stores have left its processor.
  (a) kernel/fastcall's `wake_call` takes futex (202) alone: op exactly 129 or 138 in its low 32 bits, the word 4-aligned and
      below USER_TOP, 1 to 2^31 - 1 to wake, and for 138 a bitset that is not empty
  (b) `wake_compute` is a full fence, then at once the count's read, and stands only when the count is 0: nothing between
  (c) the fence is a locked instruction (kernel/percpu's `fence`: a sequentially consistent atomic_add), and so is the
      permit's open before it (kernel/sched's `permit_open`: a sequentially consistent atomic_store): two barriers, either
      of which is enough on x86-64; both are held here, so neither can go unseen
  (d) `fcount_peek` is one atomic load of the slot `fcount_take` raises (`fcount_at`)
  (e) `compute` hands a wake to `wake_compute` before anything else, and `after_commit` counts it
Usage: fwake-static.py ROOT | --selftest"""
import pathlib
import re
import sys

FAST, SCHED, PERCPU = 'kernel/fastcall/fastcall.lu', 'kernel/sched/sched.lu', 'kernel/percpu/percpu.lu'

# the whole filter, comments and spacing apart: any test added, dropped or widened is red until this row is read again
WAKE_CALL = ('fn wake_call(uaddr: u64, f: u64) -> bool { if uaddr % 4 != 0 || uaddr >= paging.USER_TOP { return false } '
             'let op = word(f, W_RSI) & 0xffffffff if op != 129 && op != 138 { return false } '
             'let n = word(f, W_RDX) & 0xffffffff if n == 0 || n > 0x7fffffff { return false } '
             'op == 129 || word(f, W_R9) & 0xffffffff != 0 }')


def body(text, name):
    m = re.search(rf'^(?:pub )?fn {name}\(.*?^\}}', re.sub(r'//.*', '', text), re.M | re.S)
    return re.sub(r'\s+', ' ', m[0]) if m else ''


def judge(files):
    fast, sched, percpu = (files.get(p, '') for p in (FAST, SCHED, PERCPU))
    why = []
    b = body(fast, 'wake_call')
    if b != WAKE_CALL:
        why.append('(a) wake_call is not the one filter this row knows' + (f': `{b[:400]}`' if b else ': absent'))
    if not re.search(r'if nr == SYS_FUTEX \{ return if wake_call\(a0, f\) \{ WAKE \} else \{ NONE \} \}', body(fast, 'pick')) or \
            not re.search(r'^const SYS_FUTEX: u64 = 202\b', fast, re.M):
        why.append('(a) pick does not choose the wake by wake_call for call 202 alone')
    if not re.search(r'\{ percpu\.fence\(\) let waiting = sched\.fcount_peek\(paging\.live\(\), word\(f, W_RDI\)\) '
                     r'\(0, waiting == 0, 0, 0, 0\) \}$', body(fast, 'wake_compute')):
        why.append('(b) wake_compute is not a fence, the count\'s read, and an answer only at 0')
    if '.atomic_add(0, Order.seq_cst)' not in body(percpu, 'fence'):
        why.append('(c) percpu.fence is no locked add')
    if not re.search(r'\.atomic_store\(\(\(c \+ 1\) << 2\) \| 1, Order\.seq_cst\)', body(sched, 'permit_open')):
        why.append('(c) permit_open is no sequentially consistent store')
    if len(re.findall(r'fcount_at\(cr3, uaddr\)\.atomic_load\(Order\.seq_cst\)', body(sched, 'fcount_peek'))) != 1:
        why.append('(d) fcount_peek is not one atomic load of the slot')
    if not re.search(r'\{ if which == WAKE \{ return wake_compute\(f\) \}', body(fast, 'compute')):
        why.append('(e) compute does not hand a wake to wake_compute first')
    if not re.search(r'if which == WAKE \{ count\(percpu\.FA_WAKES\) count\(percpu\.FX_WAKE0\) return \}', body(fast, 'after_commit')):
        why.append('(e) after_commit does not count an answered wake')
    return why


GOOD = {FAST: '''const SYS_FUTEX: u64 = 202
fn wake_call(uaddr: u64, f: u64) -> bool {
    if uaddr % 4 != 0 || uaddr >= paging.USER_TOP {
        return false
    }
    let op = word(f, W_RSI) & 0xffffffff
    if op != 129 && op != 138 {
        return false
    }
    let n = word(f, W_RDX) & 0xffffffff
    if n == 0 || n > 0x7fffffff {
        return false
    }
    op == 129 || word(f, W_R9) & 0xffffffff != 0
}
fn pick(nr: u64, a0: u64, f: u64) -> u64 {
    if nr == SYS_FUTEX {
        return if wake_call(a0, f) { WAKE } else { NONE }
    }
    NONE
}
fn wake_compute(f: u64) -> (u64, bool, u64, u64, u64) {
    percpu.fence() // first
    let waiting = sched.fcount_peek(paging.live(), word(f, W_RDI))
    (0, waiting == 0, 0, 0, 0)
}
fn compute(which: u64, f: u64) -> (u64, bool, u64, u64, u64) {
    if which == WAKE {
        return wake_compute(f)
    }
    clock_compute(which, f)
}
fn after_commit(which: u64) {
    if which == WAKE {
        count(percpu.FA_WAKES)
        count(percpu.FX_WAKE0)
        return
    }
}
''', SCHED: '''pub fn permit_open() -> u64 {
    unsafe { (p as *u64).atomic_store(((c + 1) << 2) | 1, Order.seq_cst) }
}
pub fn fcount_peek(cr3: u64, uaddr: u64) -> u64 {
    unsafe { fcount_at(cr3, uaddr).atomic_load(Order.seq_cst) }
}
''', PERCPU: '''pub fn fence() {
    let _o = unsafe { (w as *u64).atomic_add(0, Order.seq_cst) }
}
'''}


def selftest():
    def edit(path, old, new):
        assert old in GOOD[path], old
        return {**GOOD, path: GOOD[path].replace(old, new, 1)}
    fence, peek = '    percpu.fence() // first\n', '    let waiting = sched.fcount_peek(paging.live(), word(f, W_RDI))\n'
    cases = [('green', GOOD, ''), ('no answer', {FAST: 'fn compute() {\n}\n'}, 'aabccdee'), ('no fence', edit(FAST, fence, ''), 'b'),
             ('the fence in a comment', edit(FAST, fence, '    // percpu.fence()\n'), 'b'),
             ('the fence after the read', edit(FAST, fence + peek, peek + fence), 'b'), ('the count ignored', edit(FAST, 'waiting == 0', 'true'), 'b'),
             ('a call between', edit(FAST, fence, fence + '    count(x)\n'), 'b'), ('a weak fence', edit(PERCPU, 'seq_cst', 'relaxed'), 'c'),
             ('a weak open', edit(SCHED, '| 1, Order.seq_cst', '| 1, Order.release'), 'c'), ('shared wakes too', edit(FAST, 'op != 129 &&', 'op != 129 && op != 1 &&'), 'a'),
             ('shared wakes too, at the end', edit(FAST, 'op != 138 {', 'op != 138 && op != 1 {'), 'a'),
             ('an empty bitset', edit(FAST, 'op == 129 || word(f, W_R9) & 0xffffffff != 0', 'true'), 'a'),
             ('any number', edit(FAST, 'n == 0 || n > 0x7fffffff', 'n == 0'), 'a'), ('another call too', edit(FAST, 'nr == SYS_FUTEX', 'nr >= SYS_FUTEX'), 'a'),
             ('another slot', edit(SCHED, 'fcount_at(cr3, uaddr)', 'fcount_at(cr3, 0)'), 'd'), ('not counted', edit(FAST, '        count(percpu.FX_WAKE0)\n', ''), 'e')]
    bad = []
    for name, files, want in cases:
        got = ''.join(w[1] for w in judge(files))
        if got != want:
            bad.append(f'{name}: {got or "green"}, want {want or "green"}')
    print(('FAIL' if bad else 'PASS') + f' FWAKE-STATIC-SELFTEST: {len(cases) - len(bad)} of {len(cases)} cases' + ''.join('; ' + b for b in bad))
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = pathlib.Path(sys.argv[1])
    why = judge({p: (root / p).read_text() for p in (FAST, SCHED, PERCPU)})
    print('FAIL WAKE-FENCE-STATIC: ' + '; '.join(why) if why else
          'PASS WAKE-FENCE-STATIC: a private wake alone is answered, by a count read right after a full fence, the permit\'s open a second one before it')
    sys.exit(1 if why else 0)
