#!/usr/bin/env python3
"""Make a disposable kernel tree: mask the invariant bit in the CPUID wrapper
and expose device readings through test-only getppid marks. Never modify the
clock, timer, scheduler or their source in place. PM is selected by QEMU.
"""
from pathlib import Path
import shutil
import sys


MARKS = '''
        if a0 == 0x5105cb00 { return clock.mask_of() }
        if a0 == 0x5105cb01 { return clock.wrapped() }
        if a0 == 0x5105cb02 { return clock.now_ns() }
        if a0 == 0x5105cb03 { return timer.mono_ns() }
        if a0 == 0x5105cb04 { return timer.ticks() }
        if a0 == 0x5105cb05 {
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
        if a0 == 0x5105cb06 { return timer.mono_step() }
        if a0 == 0x5105cb07 { return unsafe { pax_cpuid(0x80000007, 0, 3) } & 256 }'''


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
    insert(user, '    if nr == SYS_GETPPID {', MARKS)
    insert(user, 'extern "c" fn pax_cpuid7_ebx() -> u64',
           '\nextern "c" fn pax_cpuid(leaf: u64, sub: u64, reg: u64) -> u64')
    insert(out / 'boot/fpu.S', '        movl    %esi, %ecx\n        cpuid\n',
           '        cmpl    $0x80000007, %edi\n        jne     9f\n        andl    $0xfffffeff, %edx\n9:\n')


if __name__ == '__main__':
    stage(Path(sys.argv[1]), Path(sys.argv[2]))
