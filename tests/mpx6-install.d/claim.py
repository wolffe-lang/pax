#!/usr/bin/env python3
"""Real PAX claim and descriptor baseline on disposable images, with no writer."""
import argparse
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

HERE = Path(__file__).parent
D = runpy.run_path(str(HERE/'disk-screen.py'))
E = runpy.run_path(str(HERE/'confirm-screen.py'))
ROWS = {
    'claim': 'FAIL I-confirm-CLAIM: exclusivity did not cover the next operation',
    'bound': 'FAIL I-confirm-BOUND: the GPT child was given a target pathname instead of the held description',
    'held': 'PASS I-confirm-HANDOFF-ABI: inherited block description shared offset and excluded claim and mount',
}
TRIGGERS = {
    'claim': ('CLAIM preview reported an available disk', 'CLAIM contender opened and mounted read-only',
              'CLAIM mounted partition blocked a later whole-disk claim'),
    'bound': ('phase bound: started', 'phase bound: durable',
              'CLAIM old GPT action supplied a pathname and no target descriptor'),
    'held': ('CLAIM competing exclusive open and mount blocked',
             'CLAIM inherited block descriptor advanced the open offset',
             'CLAIM contender opened and mounted read-only',
             'CLAIM mounted partition blocked a later whole-disk claim'),
}


def boot(repo, here, stick, disk, kernel):
    log = here/'session.log'
    with (here/'halt.log').open('wb') as receipt:
        child = subprocess.run([str(repo/'tools/qemu-halt'), '--firmware', 'bios', '--boot-ahci',
                                '--elf', str(kernel), '--accel', 'kvm', '--serial', str(log),
                                '--timeout', '65', '--marker', 'halt', '--no-screen',
                                '--drive', f'{disk};serial=SCREEN-DATA', str(stick)],
                               stdout=receipt, stderr=receipt, timeout=210)
    meta = log.with_suffix('.log.meta').read_text()
    halt = (here/'halt.log').read_text()
    if (child.returncode or 'accel: kvm' not in meta.splitlines()
            or ' -accel kvm ' not in meta or 'firmware: bios' not in meta.splitlines()
            or 'qemu-halt: HALTED in pax_halt ' not in halt or log.with_suffix('.log.typed').exists()):
        raise RuntimeError('no verified KVM halt without typed input')
    return log.read_text().replace('\r\n', '\n')


def proof(case, text, unchanged):
    lines = text.splitlines()
    red = [s for s in lines if s.startswith('FAIL ')]
    expected_red = [] if case == 'held' else [ROWS[case]]
    if not unchanged or red != expected_red or lines.count(ROWS[case]) != 1:
        raise RuntimeError(f'wrong claim result or a disk changed: {red}')
    if not all(lines.count(trigger) == 1 for trigger in TRIGGERS[case]):
        raise RuntimeError('no distinct product/ABI witnesses')
    if case == 'held':
        print(ROWS[case], flush=True)
        print('VERIFIED I-confirm-HANDOFF-ABI all attached images unchanged', flush=True)
        return 0
    print(f'PASS {case}-before-witness: real legacy call path reached, halt verified, both images unchanged', flush=True)
    print(ROWS[case], flush=True)
    return 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'work', 'checker', 'dt', 'mount', 'kernel', 'limine', 'witness'):
        p.add_argument(name, type=Path)
    p.add_argument('--case', choices=tuple(ROWS), required=True)
    a = p.parse_args()
    here = a.work / a.case
    a.work.mkdir(parents=True, exist_ok=True)
    seed = a.work/'ram-source'
    seed.write_bytes(b'Claim witness staged boot input, not executable.\n')
    ram_files = tuple(f'{path}={seed}:644' for path in (
        '/boot/pax', '/boot/limine/limine-bios.sys', '/boot/limine/limine.conf', '/boot/EFI/BOOT/BOOTX64.EFI'))
    stick, _, disk, _, _, _ = D['fixture'](
        a.repo, here, a.checker, a.dt, a.mount, a.kernel, a.limine,
        visits=0, include_installer=False,
        run_prefix=f'/bin/mount -t tmpfs tmpfs /tmp\n/bin/claim-check {a.case}\n',
        extra_paths=('/tmp/:1777', f'/bin/claim-check={a.checker / "pax-claim-check"}:755',
                     f'/bin/claim-witness={a.witness}:755', *ram_files))
    disks = (stick, disk)
    before = E['digests'](here, 'before.sha256', disks)
    try:
        text = boot(a.repo, here, stick, disk, a.kernel)
        after = E['digests'](here, 'after.sha256', disks)
    finally:
        D['publish_guest'](a.case, here)
        if 'PAX_SCREEN_RECORDS' in os.environ:
            out = Path(os.environ['PAX_SCREEN_RECORDS']) / a.case
            shutil.copyfile(here/'run', out/'guest-command.txt')
    return proof(a.case, text, before == after)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (AssertionError, OSError, RuntimeError, subprocess.TimeoutExpired) as e:
        print(f'FAIL I-confirm-CLAIM-SETUP: {e}', file=sys.stderr, flush=True)
        sys.exit(2)
