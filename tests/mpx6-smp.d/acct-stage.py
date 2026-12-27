#!/usr/bin/env python3
"""px259 (Car 3a): one disposable image from the normal test-words sources, never the shipping kernel: the deferred
charge's test hook. getppid marks:
  0x5105fd10 (n, k)  n fake fast returns of k cycles each, through kernel/sched's fast_charge with the kernel lock given
                     back and interrupts off (as a fast return's are), each entry stamped k cycles before now, so the
                     mark's own call costs a few thousand cycles: the answer is cycles_ns(n * k)
  0x5105fd11 (n, k)  the same, then waits off the lock, interrupts off (no tick here folds the charge), answering
                     shootdowns, until a sibling's 0x5105fd12 or 10^10 cycles (then -ETIMEDOUT)
  0x5105fd12         a sibling's read is done
  0x5105fd13         1 while a 0x5105fd11 caller waits, else 0 or 2
A tree whose sched has no fast_charge gets a hook that answers -ENOSYS to every mark, so every ACCT row is red by name
there rather than the image failing to build."""
import pathlib
import shutil
import sys

HOOK = '''
// px259 (Car 3a), tests/mpx6-smp.d/acct-stage.py: a dedicated test image only. `n` fake fast returns of `k` cycles,
// charged through kernel/sched's fast_charge with the kernel lock given back and interrupts off; with `hold`, then a
// wait off the lock until a sibling's 0x5105fd12. The charge in nanoseconds, or -ETIMEDOUT when no sibling came.
fn acct_probe(n: u64, k: u64, hold: bool) -> u64 {
    klock.give_for_call()
    var i: u64 = 0
    while i < n {
        sched.fast_charge(testwords.ac_now() - k)
        i += 1
    }
    var late = false
    if hold {
        testwords.ac_set(0, 1)
        let until = testwords.ac_now() + 10000000000
        while testwords.ac_get(0) == 1 && !late {
            tlb.answer()
            sync.relax()
            late = testwords.ac_now() > until
        }
    }
    klock.take_after_call()
    sched.ambient_resume()
    if late { 0xffffffffffffff92 } else { sched.cycles_ns(n * k) }
}
'''
ABSENT = '''
// px259 (Car 3a), tests/mpx6-smp.d/acct-stage.py: this tree has no deferred charge; every mark answers -ENOSYS.
fn acct_probe(_n: u64, _k: u64, _hold: bool) -> u64 {
    0xffffffffffffffda
}
'''
MARKS = ('\n        if a0 == 0x5105fd10 { return acct_probe(a1, a2, false) }'
         '\n        if a0 == 0x5105fd11 { return acct_probe(a1, a2, true) }')
MARKS_LIVE = ('\n        if a0 == 0x5105fd12 { testwords.ac_set(0, 2); return 0 }'
              '\n        if a0 == 0x5105fd13 { return testwords.ac_get(0) }')
MARKS_ABSENT = ('\n        if a0 == 0x5105fd12 { return 0xffffffffffffffda }'
                '\n        if a0 == 0x5105fd13 { return 0xffffffffffffffda }')


def stage(src, out):
    if not (src / 'kernel/lockled/lockled.lu').is_file() or out.exists():
        raise ValueError('need test-words source and a fresh destination')
    shutil.copytree(src, out, symlinks=True)
    has = 'pub fn fast_charge_(' in (out / 'kernel/sched/sched.lu').read_text()
    user = out / 'kernel/user/user.lu'
    code = user.read_text()
    anchor = '    if nr == SYS_GETPPID {'
    if code.count(anchor) != 1:
        raise ValueError(f'user: expected one {anchor!r}, found {code.count(anchor)}')
    code = code.replace(anchor, anchor + MARKS + (MARKS_LIVE if has else MARKS_ABSENT))
    user.write_text(code + (HOOK if has else ABSENT))
    if has:
        words = out / 'kernel/testwords/testwords.lu'
        with words.open('a') as f:
            f.write(pathlib.Path(__file__).with_name('acct.lu').read_text())
    print(f'acct-stage: {"the deferred charge hook" if has else "no deferred charge in this tree: the hook answers -ENOSYS"}')


if __name__ == '__main__':
    stage(*map(pathlib.Path, sys.argv[1:]))
