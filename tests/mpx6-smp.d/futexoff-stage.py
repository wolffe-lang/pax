#!/usr/bin/env python3
"""Make one disposable image from the normal test-words sources, never the shipping kernel."""
import pathlib
import shutil
import sys


def stage(src, out):
    if not (src / 'kernel/lockled/lockled.lu').is_file() or out.exists():
        raise ValueError('need test-words source and a fresh destination')
    shutil.copytree(src, out, symlinks=True)

    def edit(module, old, new):
        p = out / 'kernel' / module / (module + '.lu')
        code = p.read_text()
        if code.count(old) != 1:
            raise ValueError(f'{module}: expected one {old!r}, found {code.count(old)}')
        p.write_text(code.replace(old, new))

    def after(module, old, extra):
        edit(module, old, old + '\n' + extra)

    after('user', '    if nr == SYS_GETPPID {', '''        if a0 == 0x5105fc00 {
            if a1 == 30 { return testwords.fx_reset(a2) }
            if a1 == 31 { return sched.futex_waiters() }
            return testwords.fx_get(a1)
        }''')
    after('user', '    if nr == SYS_FUTEX {', '        if a4 == 0x5105fc01 { testwords.fx_watch() }')
    after('user', '        r = vm.mmap(a, pml4, a0, a1, a2, a3)', '''        if off && a4 == 0x5105fc02 && testwords.fx_get(0) != 0 {
            let limit = testwords.fx_map()
            while !testwords.fx_met(limit) { tlb.answer(); sync.relax() }
            let end = lockled.now() + testwords.fx_get(1) / 10
            while lockled.now() < end { tlb.answer(); sync.relax() }
        }''')
    edit('sched', '                return (w, 0, h, g, 0)', '''                // # Safety: read the reservation just updated under the kernel lock.
                testwords.fx_busy(h, unsafe { na.read_volatile() } == me)
                return (w, 0, h, g, 0)''')
    edit('sched', ' + MM_WAIT_BOUND\n', ' + testwords.fx_quantum(MM_WAIT_BOUND)\n')
    edit('sched', '        mm_wait_free(h, g, t)\n        let t0 = testwords.ledger_now()', '''        let begin = testwords.fx_wait(t)
        mm_wait_free(h, g, t)
        while testwords.fx_linger(begin) { tlb.answer(); sync.relax() }
        testwords.fx_return(begin)
        let t0 = testwords.ledger_now()''')
    after('tlb', '    lockled.took_tlb(w, t0, spun, holder)', '    if w != sync.shoot() { testwords.fx_took(t0, spun) }')
    after('futex', 'use timer', 'use testwords')
    edit('futex', '    if uaccess.get(pml4, uaddr, 4) != val & 0xffffffff {', '''    testwords.fx_boundary(false)
    if uaccess.get(pml4, uaddr, 4) != val & 0xffffffff {''')
    after('sched', '    put_field(c, offset_of(Thread, state), FUTEX)', '    testwords.fx_boundary(true)')
    after('testwords', '    cput(c, C_OPEN, 0)', '    fx_closed(c, key, st, d)')
    with (out / 'kernel/testwords/testwords.lu').open('a') as f:
        f.write(pathlib.Path(__file__).with_name('futexoff.lu').read_text())


if __name__ == '__main__':
    stage(*map(pathlib.Path, sys.argv[1:]))
