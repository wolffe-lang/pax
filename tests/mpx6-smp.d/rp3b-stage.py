#!/usr/bin/env python3
"""px259 (Car 3b): one disposable image from the normal test-words sources, never the shipping kernel: the return
permit's test answer. kernel/fastcall's `pick` (NONE for every call as shipped) is given one answer here:
  getppid with a0 = 0x5105fd24  answered 0 before the kernel lock, through the dispatch's real open, refusals, commit
                                and SYSRETQ, holding the permit open a1 TSC cycles between its compute and its commit
and getppid marks (the locked path) read and steer the test words' order counters:
  0x5105fd25 (i)     counter i (tests/mpx6-smp.d/testwords.lu's RP_*)
  0x5105fd26         watch the calling thread's slot: its duty writes are stamped, its tries counted; counters reset
  0x5105fd27 (b)     (Car 3c) set the journal veto (kernel/jdue) to b; -ENOSYS in a tree without kernel/jdue
A try the dispatch refuses or revokes reaches the locked getppid, which answers 0x5105fd24 with the same 0.
A tree without kernel/fastcall's dispatch answers -ENOSYS to every mark, and 0x5105fd24 reaches the locked getppid,
which answers -ENOSYS too, so every RPERMIT guest row is red by name there."""
import pathlib
import shutil
import sys

SELECT_OLD = '''fn pick(nr: u64, a0: u64) -> u64 {
    NONE
}'''
SELECT_NEW = '''fn pick(nr: u64, a0: u64) -> u64 {
    if nr == 110 && a0 == 0x5105fd24 { TEST } else { NONE } // px259 (Car 3b), tests/mpx6-smp.d/rp3b-stage.py
}'''
COMPUTE_OLD = '''fn compute(which: u64, f: u64) -> u64 {
    0
}'''
COMPUTE_NEW = '''fn compute(which: u64, f: u64) -> u64 {
    if which == TEST { testwords.rp_spin(word(f, W_RSI)) } // px259 (Car 3b): the window held open, nothing written
    0
}'''
MARKS = ('\n        if a0 == 0x5105fd24 { return 0 }'
         '\n        if a0 == 0x5105fd25 { return testwords.rp_get(a1) }'
         '\n        if a0 == 0x5105fd26 { return testwords.rp_watch(sched.self_slot()) }')
ABSENT = ('\n        if a0 == 0x5105fd24 { return 0xffffffffffffffda }'
          '\n        if a0 == 0x5105fd25 { return 0xffffffffffffffda }'
          '\n        if a0 == 0x5105fd26 { return 0xffffffffffffffda }')


VETO = '\n        if a0 == 0x5105fd27 { jdue.set(a1); return 0 }'
VETO_ABSENT = '\n        if a0 == 0x5105fd27 { return 0xffffffffffffffda }'


def stage(src, out):
    if not (src / 'kernel/lockled/lockled.lu').is_file() or out.exists():
        raise ValueError('need test-words source and a fresh destination')
    shutil.copytree(src, out, symlinks=True)
    fc = out / 'kernel/fastcall/fastcall.lu'
    code = fc.read_text() if fc.is_file() else ''
    has = 'pub fn answer(' in code and code.count(SELECT_OLD) == 1 and code.count(COMPUTE_OLD) == 1
    if has:
        fc.write_text(code.replace(SELECT_OLD, SELECT_NEW).replace(COMPUTE_OLD, COMPUTE_NEW))
    user = out / 'kernel/user/user.lu'
    text = user.read_text()
    anchor = '    if nr == SYS_GETPPID {'
    if text.count(anchor) != 1:
        raise ValueError(f'user: expected one {anchor!r}, found {text.count(anchor)}')
    veto = (out / 'kernel/jdue/jdue.lu').is_file()
    text = text.replace(anchor, anchor + (MARKS if has else ABSENT) + (VETO if veto and has else VETO_ABSENT))
    if veto and has:
        text = text.replace('\nuse sched\n', '\nuse sched\nuse jdue\n', 1)
    user.write_text(text)
    print(f'rp3b-stage: {"the test answer in the dispatch" if has else "no dispatch in this tree: the marks answer -ENOSYS"}')


if __name__ == '__main__':
    stage(*map(pathlib.Path, sys.argv[1:]))
