#!/usr/bin/env python3
"""Make a disposable kernel tree: mask the invariant bit in the CPUID wrapper
and expose device readings through test-only getppid marks. Never modify the
clock, timer, scheduler or their source in place. PM is selected by QEMU.
"""
from pathlib import Path
import shutil
import sys


def insert(path, anchor, addition):
    source = path.read_text()
    if source.count(anchor) != 1:
        raise ValueError(f'expected one {anchor!r} in {path}')
    path.write_text(source.replace(anchor, anchor + addition))


def stage(src, out):
    out.mkdir()
    for name in ('kernel', 'boot'):
        shutil.copytree(src / name, out / name, symlinks=True)
    # The stage checker supplies only kernel/ and boot/. A real build
    # also needs the user/programs.S named by kernel/wolf.pkg.
    if (src / 'user').is_dir():
        shutil.copytree(src / 'user', out / 'user', symlinks=True)
    user = out / 'kernel/user/user.lu'
    insert(user, '\nuse klock\n', 'use keys\nuse mouse\n')
    insert(user, '    if nr == SYS_GETPPID {',
           '\n        if a0 >= 0x5105bf00 && a0 <= 0x5105bf09 { return between_sample(a0) }')
    with user.open('a') as f:
        f.write('\n' + Path(__file__).with_name('between.lu').read_text())
    insert(user, 'extern "c" fn pax_cpuid7_ebx() -> u64',
           '\nextern "c" fn pax_cpuid(leaf: u64, sub: u64, reg: u64) -> u64')
    with (out / 'kernel/timer/fine.lu').open('a') as f:
        f.write('\n' + Path(__file__).with_name('clock-vectors.lu').read_text())
    insert(out / 'boot/fpu.S', '        movl    %esi, %ecx\n        cpuid\n',
           '        cmpl    $0x80000007, %edi\n        jne     9f\n        andl    $0xfffffeff, %edx\n9:\n')


if __name__ == '__main__':
    stage(Path(sys.argv[1]), Path(sys.argv[2]))
