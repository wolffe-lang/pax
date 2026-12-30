#!/usr/bin/env python3
"""Make a disposable kernel tree: mask the invariant bit in the CPUID wrapper
and expose device readings through test-only getppid marks. Never modify the
clock, timer, scheduler or their source in place. PM is selected by QEMU.
"""
from pathlib import Path
import shutil
import sys


MARKS = '''
        if a0 == 0x5105bf00 { return clock.mask_of() }
        if a0 == 0x5105bf01 { return clock.wrapped() }
        if a0 == 0x5105bf02 { return clock.now_ns() }
        if a0 == 0x5105bf03 {
            let r = mouse.open()
            let d = mouse.attach(mouse.REL, timer.mono_ns())
            let (_new, _a, _b, _c) = mouse.words(r)
            let ok = mouse.report(d, 1, 0, 0, 0, timer.mono_ns())
            let (stamp, info, _x, _y) = mouse.words(r)
            let _gone = mouse.detach(d, timer.mono_ns())
            mouse.close(r)
            return if ok && info != 0 { stamp } else { 0 }
        }
        if a0 == 0x5105bf08 {
            // One synthetic press in this serial-only test guest, no user input.
            let d = keys.attach(timer.mono_ns())
            keys.give(true, timer.mono_ns())
            let r = keys.open(timer.mono_ns())
            while keys.pending(r) != 0 { let (_new, _a, _b, _c) = keys.pull(r) }
            let ok = keys.event(d, 4, true, timer.mono_ns())
            let (stamp, info, _x, _y) = keys.pull(r)
            keys.close(r)
            keys.give(false, timer.mono_ns())
            let _gone = keys.detach(d, timer.mono_ns())
            return if ok && info != 0 { stamp } else { 0 }
        }
        if a0 == 0x5105bf04 { return timer.ticks() }
        if a0 == 0x5105bf05 {
            klock.give_for_call()
            var reads: u64 = 0
            while reads < 512 {
                let _sample = clock.now_ns()
                tlb.answer()
                reads += 1
            }
            klock.take_after_call()
            sched.ambient_resume()
            return reads
        }
        if a0 == 0x5105bf06 { return timer.mono_step() }
        // # Safety: boot/fpu.S supplies CPUID; only its masked invariant bit is observed.
        if a0 == 0x5105bf07 { return unsafe { pax_cpuid(0x80000007, 0, 3) } & 256 }'''


def insert(path, anchor, addition):
    source = path.read_text()
    if source.count(anchor) != 1:
        raise ValueError(f'expected one {anchor!r} in {path}')
    path.write_text(source.replace(anchor, anchor + addition))


def stage(src, out):
    out.mkdir()
    for name in ('kernel', 'boot', 'user'):
        shutil.copytree(src / name, out / name, symlinks=True)
    user = out / 'kernel/user/user.lu'
    insert(user, '\nuse klock\n', 'use keys\nuse mouse\n')
    insert(user, '    if nr == SYS_GETPPID {', MARKS)
    insert(user, 'extern "c" fn pax_cpuid7_ebx() -> u64',
           '\nextern "c" fn pax_cpuid(leaf: u64, sub: u64, reg: u64) -> u64')
    insert(out / 'boot/fpu.S', '        movl    %esi, %ecx\n        cpuid\n',
           '        cmpl    $0x80000007, %edi\n        jne     9f\n        andl    $0xfffffeff, %edx\n9:\n')


if __name__ == '__main__':
    stage(Path(sys.argv[1]), Path(sys.argv[2]))
