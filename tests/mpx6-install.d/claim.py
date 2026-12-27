#!/usr/bin/env python3
"""Real PAX claim and descriptor baseline on disposable images, with no writer."""
import argparse
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys

HERE = Path(__file__).parent
# The confirmed suite's accelerator and bound multiplier (tests/mpx6-confirm); alone: KVM, its bounds.
ACCEL = os.environ.get('PAX_CONFIRM_ACCEL', 'kvm')
FACTOR = int(os.environ.get('PAX_CONFIRM_FACTOR', '1'))
D = runpy.run_path(str(HERE/'disk-screen.py'))
E = runpy.run_path(str(HERE/'confirm-screen.py'))
ROWS = {
    'claim': 'FAIL I-confirm-CLAIM: exclusivity did not cover the next operation',
    'order': 'FAIL I-confirm-CLAIM-ORDER: review facts were read without retained exclusive custody',
    'bound': 'FAIL I-confirm-BOUND: the GPT child was given a target pathname instead of the held description',
    'held': 'PASS I-confirm-HANDOFF-ABI: inherited block description shared offset and excluded claim and mount',
    'wrong': 'PASS I-confirm-WRONG-DESCRIPTION-WITNESS: same block device, different description rejected',
    'layout': 'FAIL I-confirm-LAYOUT: a changed validated layout passed the old commit check',
}
CAPABILITY = {'held', 'wrong'}
INHERITED = {'held', 'bound', 'wrong', 'layout'}
TRIGGERS = {
    'claim': ('CLAIM preview reported an available disk', 'CLAIM contender opened and mounted read-only',
              'CLAIM mounted partition blocked a later whole-disk claim'),
    'order': ('CLAIM contender succeeded before the legacy layout read',
              'CLAIM legacy layout reader returned validated GPT facts'),
    'bound': ('phase bound: started', 'phase bound: durable',
              'CLAIM old GPT action supplied a pathname and no target descriptor',
              'CLAIM held description remained live across the legacy child'),
    'held': ('CLAIM competing exclusive open and mount blocked',
             'CLAIM inherited block descriptor advanced the open offset',
             'CLAIM contender opened and mounted read-only',
             'CLAIM mounted partition blocked a later whole-disk claim'),
    'wrong': ('CLAIM mapped block descriptor has offset 0 instead of 4096',
              'CLAIM competing exclusive open and mount blocked'),
    'layout': ('CLAIM review snapshot read under the live fixture claim',
               'CLAIM commit snapshot GPT identity changed with unchanged hardware and layout geometry'),
}


def fixture_command(case):
    prefix = '/bin/mount -t tmpfs tmpfs /tmp\n'
    if case in INHERITED:
        return prefix + '/bin/adopt-diagnostic-native open idle ro-x 657536\n'
    return prefix + f'/bin/claim-check {case}\n'


def boot(repo, here, stick, disk, kernel):
    log = here/'session.log'
    with (here/'halt.log').open('wb') as receipt:
        child = subprocess.run([str(repo/'tools/qemu-halt'), '--firmware', 'bios', '--boot-ahci',
                                '--elf', str(kernel), '--accel', ACCEL, '--serial', str(log),
                                '--timeout', str(65 * FACTOR), '--marker', 'halt', '--no-screen',
                                '--drive', f'{disk};serial=SCREEN-DATA', str(stick)],
                               stdout=receipt, stderr=receipt, timeout=210 * FACTOR)
    meta = log.with_suffix('.log.meta').read_text()
    halt = (here/'halt.log').read_text()
    if (child.returncode or f'accel: {ACCEL}' not in meta.splitlines()
            or f' -accel {ACCEL} ' not in meta or 'firmware: bios' not in meta.splitlines()
            or 'qemu-halt: HALTED in pax_halt ' not in halt or log.with_suffix('.log.typed').exists()):
        raise RuntimeError(f'no verified {ACCEL} halt without typed input')
    return log.read_text().replace('\r\n', '\n')


def proof(case, text, unchanged):
    lines = text.splitlines()
    red = [s for s in lines if s.startswith('FAIL ')]
    expected_red = [] if case in CAPABILITY else [ROWS[case]]
    if not unchanged or red != expected_red or lines.count(ROWS[case]) != 1:
        raise RuntimeError(f'wrong claim result or a disk changed: {red}')
    if not all(lines.count(trigger) == 1 for trigger in TRIGGERS[case]):
        raise RuntimeError('no distinct product/ABI witnesses')
    if case in INHERITED:
        opened = [s for s in lines if re.fullmatch(
            r'OPEN state=idle mode=ro-x origin=inherited flags=657536 raw=([3-9]|[1-9][0-9]+) ret=\1 errno=0', s)]
        if len(opened) != 1 or lines.count('CLAIM adopted inherited exclusive fd 9') != 1:
            raise RuntimeError('no inherited exclusive claim and adoption receipt')
    if case in CAPABILITY:
        print(ROWS[case], flush=True)
        print(f'VERIFIED {case} ABI control and all attached images unchanged', flush=True)
        return 0
    print(f'PASS {case}-before-witness: real legacy call path reached, halt verified, both images unchanged', flush=True)
    print(ROWS[case], flush=True)
    return 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'work', 'checker', 'dt', 'mount', 'kernel', 'limine', 'witness', 'supervisor'):
        p.add_argument(name, type=Path)
    p.add_argument('--case', choices=tuple(ROWS), required=True)
    a = p.parse_args()
    here = a.work / a.case
    a.work.mkdir(parents=True, exist_ok=True)
    seed = a.work/'ram-source'
    seed.write_bytes(b'Claim witness staged boot input, not executable.\n')
    ram_files = tuple(f'{path}={seed}:644' for path in (
        '/boot/pax', '/boot/limine/limine-bios.sys', '/boot/limine/limine.conf', '/boot/EFI/BOOT/BOOTX64.EFI'))
    selected = a.work/'claim-case'
    selected.write_text(a.case+'\n')
    extra = (f'/bin/pax-adopt-diagnostic={a.checker / "pax-claim-check"}:755',
             f'/bin/adopt-diagnostic-native={a.supervisor}:755', f'/etc/claim-case={selected}:644') if a.case in INHERITED else ()
    if a.case == 'layout':
        # Snapshot delivery is a test state seam. Neither attached disk is
        # modified by the fixture transition or by the legacy check.
        for label in ('review', 'commit'):
            view = a.work/f'{label}.img'
            D['size_image'](view, 4)
            D['run'](a.dt/'paxgpt', '--seed', f'stale-{label}', view, '1:linux:2048:4095:sample')
            extra += (f'/fixture/{label}.img={view}:444',)
    stick, _, disk, _, _, _ = D['fixture'](
        a.repo, here, a.checker, a.dt, a.mount, a.kernel, a.limine,
        visits=0, include_installer=False, paxpart=a.dt/'paxpart' if a.case == 'order' else None,
        run_prefix=fixture_command(a.case),
        extra_paths=('/tmp/:1777', f'/bin/claim-check={a.checker / "pax-claim-check"}:755',
                     f'/bin/claim-witness={a.witness}:755', *ram_files, *extra))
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
