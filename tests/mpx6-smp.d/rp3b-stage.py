#!/usr/bin/env python3
"""px259 (Car 3b): one disposable image from the normal test-words sources, never the shipping kernel: the return
permit's test answer. kernel/fastcall's `pick` (NONE for every call as shipped) is given one answer here:
  getppid with a0 = 0x5105fd24  answered 0 before the kernel lock, through the dispatch's real open, refusals, commit
                                and SYSRETQ, holding the permit open a1 TSC cycles between its compute and its commit;
                                with a1 = 0x5105fd28 its compute refuses instead (cause 9, nothing written)
and getppid marks (the locked path) read and steer the test words' order counters:
  0x5105fd25 (i)     counter i (tests/mpx6-smp.d/testwords.lu's RP_*)
  0x5105fd26         watch the calling thread's slot: its duty writes are stamped, its tries counted; those counters reset
  0x5105fd2a         how many marked munmaps have stood in their hold so far (MEM-BACK-SIGNAL)
  0x5105fd27 (b)     (Car 3c) set the journal veto (kernel/jdue) to b; -ENOSYS in a tree without kernel/jdue
A try the dispatch refuses or revokes reaches the locked getppid, which answers 0x5105fd24 with the same 0.
RPERMIT-RACE's witness (the test words' counters 12..18): kernel/fastcall's `answer` notes the watched slot's duty
writes right after its permit_open and again right before its permit_commit, and kernel/sched's put_field notes at its
end that the watched slot's write (and its revoke) has returned, so an early commit (a duty write stamped after the open
and returned from put_field before the commit, yet committed: a fault) is told from a late one (its writer still
between the write and the revoke: the protocol's commit-first case) by counts, never by clocks.
A tree without kernel/fastcall's dispatch answers -ENOSYS to every mark, and 0x5105fd24 reaches the locked getppid,
which answers -ENOSYS too, so every RPERMIT guest row is red by name there."""
import pathlib
import re
import shutil
import sys

SELECT_OLD = '''fn pick(nr: u64, a0: u64, f: u64) -> u64 {
'''
SELECT_NEW = '''fn pick(nr: u64, a0: u64, f: u64) -> u64 {
    if nr == 110 && a0 == 0x5105fd24 { return TEST } // px259 (Car 3b), tests/mpx6-smp.d/rp3b-stage.py
'''
COMPUTE_OLD = '''fn compute(which: u64, f: u64) -> (u64, bool, u64, u64, u64) {
'''
COMPUTE_NEW = '''fn compute(which: u64, f: u64) -> (u64, bool, u64, u64, u64) {
    if which == TEST && word(f, W_RSI) == 0x5105fd28 { // px259: the compute's refusal (RPERMIT-COUNTS)
        return (0, false, 0, 0, 0)
    }
    if which == TEST { // px259 (Car 3b): the window held open, nothing written
        testwords.rp_spin(word(f, W_RSI))
        return (0, true, 0, 0, 0)
    }
'''
MARKS = ('\n        if a0 == 0x5105fd24 { return 0 }'
         '\n        if a0 == 0x5105fd25 { return testwords.rp_get(a1) }'
         '\n        if a0 == 0x5105fd26 { return testwords.rp_watch(sched.self_slot()) }')
ABSENT = ('\n        if a0 == 0x5105fd24 { return 0xffffffffffffffda }'
          '\n        if a0 == 0x5105fd25 { return 0xffffffffffffffda }'
          '\n        if a0 == 0x5105fd26 { return 0xffffffffffffffda }')


OPENED = '    let s1 = sched.permit_open()\n    if s1 == 0 {\n        return 0\n    }\n'
OPENED_NEW = OPENED + '    testwords.rp_open_seen(s1 - 1) // px259: RPERMIT-RACE\'s witness (rp3b-stage.py)\n'
COMMIT = '    let ok = sched.permit_commit(s1)\n'
COMMIT_NEW = '    testwords.rp_commit_seen(s1 - 1) // px259: RPERMIT-RACE\'s witness (rp3b-stage.py)\n' + COMMIT
PUT = '    store_field(s, off, v)\n    revoke_written(s, off) // px259 (Car 3b): a return duty voids an open return permit\n}\n'
PUT_NEW = PUT[:-2] + ('    testwords.rp_handled(s, off == offset_of(Thread, state) || off == offset_of(Thread, pend) || '
                      'off == offset_of(Thread, gpend) || off == offset_of(Thread, tracer)) // px259: RPERMIT-RACE\'s '
                      'witness (rp3b-stage.py): a duty write returned\n}\n')


def one(text, old, new, what):
    if text.count(old) != 1:
        raise ValueError(f'{what}: expected one {old!r}, found {text.count(old)}')
    return text.replace(old, new)


# WAKE-ORDER (tests/mpx6-smp.d/worder.lu): the marked wake's store held at the call's entry, let out after each locked
# instruction before the count's read (the permit's open, the wake's fence: each hook goes in only beside its own
# instruction, so a kernel without one has no hook there), else after the read; the pauses on either side of the read;
# the marked wait's pause between its last look and its park.
WO_ENTRY = '    let entry = tsc()\n'
WO_ENTRY_NEW = WO_ENTRY + (
    '    if which == WAKE && word(f, 5) & 0xfffffff8 == 0x5105fe00 { // WAKE-ORDER (rp3b-stage.py): %r10, %r8, %r9\n'
    '        testwords.wo_hold(target(paging.live(), word(f, 7), 4), target(paging.live(), word(f, W_RDI), 4), word(f, 5) & 7, word(f, 6))\n'
    '    }\n')
WO_CAUSE = '    if cause != 0 {\n'
WO_OPEN = 'as *u64).atomic_store(((c + 1) << 2) | 1, Order.seq_cst) }\n'
WO_FENCE = re.compile(r'^    percpu\.fence\(\)[^\n]*\n', re.M)
WO_PEEK = re.compile(r'^    let waiting = sched\.fcount_peek\([^\n]*\n', re.M)
WO_LOOK = '    if passed {\n'
DRAIN = '    testwords.wo_drain() // WAKE-ORDER (rp3b-stage.py)\n'


def order_hooks(out, code):
    """fastcall's text with the hooks, sched and futex edited in place; '' when no wake is answered here."""
    if len(WO_PEEK.findall(code)) != 1:
        return ''
    code = one(code, WO_ENTRY, WO_ENTRY_NEW, 'fastcall answer')
    code = one(code, WO_CAUSE, WO_CAUSE + '    ' + DRAIN, 'fastcall answer')
    fences = len(WO_FENCE.findall(code))
    code = WO_FENCE.sub(lambda m: m[0] + DRAIN, code)
    code = WO_PEEK.sub(lambda m: '    testwords.wo_pause(1)\n' + m[0] + '    testwords.wo_pause(2)\n' + DRAIN, code)
    sc = out / 'kernel/sched/sched.lu'
    text = sc.read_text()
    opens = text.count(WO_OPEN)
    if opens > 1 or fences > 1:
        raise ValueError(f'wake order: {opens} permit opens and {fences} fences, one of each at most')
    sc.write_text(text.replace(WO_OPEN, WO_OPEN + DRAIN))
    print(f'rp3b-stage: a held store leaves at the permit\'s open: {opens}, at the wake\'s fence: {fences}')
    return code


def look_hook(out):
    fx = out / 'kernel/futex/futex.lu'
    text = one(fx.read_text(), WO_LOOK, '    if cmd == FUTEX_WAIT && val3 == 0x5105fe08 { // WAKE-ORDER (rp3b-stage.py)\n'
               '        let look = paging.user_leaf(pml4, uaddr + 4)\n'
               '        if look != 0 { testwords.wo_look(paging.leaf_kva(look, uaddr + 4)) }\n    }\n' + WO_LOOK, 'futex prepare')
    fx.write_text(one(text, 'use timer\n', 'use testwords\nuse timer\n', 'futex'))
    with (out / 'kernel/testwords/testwords.lu').open('a') as f:
        f.write(pathlib.Path(__file__).with_name('worder.lu').read_text())


STAND = '''
// --- MEM-BACK-SIGNAL (tests/mpx6-smp.d/rp3b-stage.py) ---
var mb_stands: u64 = 0
/// A marked munmap stands between its look for a duty and its commit: counted first, for the sender to see, then held.
pub fn mb_stand(n: u64) {
    // # Safety: a test counter; the one marked call at a time writes it, interrupts off.
    unsafe { mb_stands = mb_stands + 1 }
    rp_spin(n)
}
pub fn mb_stood() -> u64 {
    // # Safety: as above; one aligned word.
    unsafe { mb_stands }
}
'''
MEMBACK = '    let cause = sched.permit_refusal(word(f, W_RFLAGS))\n'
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
        code = code.replace(SELECT_OLD, SELECT_NEW).replace(COMPUTE_OLD, COMPUTE_NEW)
        code = one(code, OPENED, OPENED_NEW, 'fastcall answer')
        look_hook(out)
        code = order_hooks(out, code) or code
        fc.write_text(one(code, COMMIT, COMMIT_NEW, 'fastcall answer'))
        sc = out / 'kernel/sched/sched.lu'
        sc.write_text(one(sc.read_text(), PUT, PUT_NEW, 'sched put_field'))
    user = out / 'kernel/user/user.lu'
    text = user.read_text()
    anchor = '    if nr == SYS_GETPPID {'
    if text.count(anchor) != 1:
        raise ValueError(f'user: expected one {anchor!r}, found {text.count(anchor)}')
    veto = (out / 'kernel/jdue/jdue.lu').is_file()
    text = text.replace(anchor, anchor + (MARKS if has else ABSENT) + (VETO if veto and has else VETO_ABSENT))
    if veto and has:
        text = text.replace('\nuse sched\n', '\nuse sched\nuse jdue\n', 1)
    # MEM-BACK-SIGNAL (memcall-probe.h): a marked munmap that found nothing owed is counted, then held, %r8 cycles, before its commit. A kernel
    # whose memory calls always end under the lock has no such place and no hook.
    looks = text.count(MEMBACK)
    if looks > 1:
        raise ValueError(f'user: expected one {MEMBACK!r} at most, found {looks}')
    text = text.replace(MEMBACK, MEMBACK + '    if word(f, W_RAX) == 11 && word(f, W_R10) == 0x5105fd29 && cause == 0 { testwords.mb_stand(word(f, W_R8)) } // rp3b-stage.py\n')
    text = text.replace(anchor, anchor + '\n        if a0 == 0x5105fd2a { return testwords.mb_stood() }')
    with (out / 'kernel/testwords/testwords.lu').open('a') as f:
        f.write(STAND)
    print(f'rp3b-stage: a memory call\'s commit held when marked: {looks}')
    user.write_text(text)
    print(f'rp3b-stage: {"the test answer in the dispatch" if has else "no dispatch in this tree: the marks answer -ENOSYS"}')


if __name__ == '__main__':
    stage(*map(pathlib.Path, sys.argv[1:]))
