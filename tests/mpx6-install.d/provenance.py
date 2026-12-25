#!/usr/bin/env python3
"""Guest proof of provenance in the read-only confirmed-install chooser."""
import argparse
import os
from pathlib import Path
import runpy
import shutil
import struct
import subprocess
import sys
import uuid

HERE = Path(__file__).parent
# The confirmed suite's accelerator and bound multiplier (tests/mpx6-confirm); alone: KVM, its bounds.
ACCEL = os.environ.get('PAX_CONFIRM_ACCEL', 'kvm')
FACTOR = int(os.environ.get('PAX_CONFIRM_FACTOR', '1'))
D = runpy.run_path(str(HERE/'disk-screen.py'))
E = runpy.run_path(str(HERE/'confirm-screen.py'))
CASES = {
    'bios': ('I-confirm-PROVENANCE-BIOS', 'bios'),
    'uefi': ('I-confirm-PROVENANCE-UEFI', 'uefi'),
    'optical': ('I-confirm-PROVENANCE', 'bios'),
    'cleared': ('I-confirm-PROVENANCE-MISSING', 'bios'),
}
LAYOUT = 'PAX installer / Choose a layout (read-only)'
CANCEL = 'PAX installer / Cancelled\nNo disks were written.\n'
REFUSE = E['refusal']('boot medium provenance could not be verified')
REFUSED = 'PAX installer / Refused before writing'
BOOT_RECORD = 'boot: /boot/initramfs.cpio from a disk: partition 1, GPT disk {}, partition {}'
RULED_INPUT = 'n\n2\n'
PROVE_LAYOUT = '^{Layout choice: }q\n'


def guid_pair(image):
    # This only reads the independent fixture's standard GPT sectors, not
    # installer output or the production parser. Reject a missing fixture ID.
    with image.open('rb') as disk:
        disk.seek(512)
        header = disk.read(512)
        assert header.startswith(b'EFI PART')
        entries = struct.unpack_from('<Q', header, 72)[0]
        assert entries == 2
        disk.seek(entries * 512)
        part1 = disk.read(128)
    ids = tuple(uuid.UUID(bytes_le=blob) for blob in (header[56:72], part1[16:32]))
    assert all(guid.int for guid in ids)
    return ids


def boot(repo, work, case, firmware, drive, stick, target, elf, expect_layout):
    log = work/'session.log'
    keys = work/'keys'
    keys.write_text(RULED_INPUT + (PROVE_LAYOUT if expect_layout else ''))
    media = (['--ahci', f'{stick},serial=paxboot,model=QEMU HARDDISK'] if case == 'optical'
             else ['--boot-ahci'])
    with (work/'halt.log').open('wb') as halt:
        booted = subprocess.run([str(repo/'tools/qemu-halt'), '--firmware', firmware,
                                '--elf', str(elf), '--accel', ACCEL, '--serial', str(log),
                                '--timeout', str(65 * FACTOR), '--marker', 'halt', '--no-screen', *media,
                                '--drive', f'{target};serial=SCREEN-DATA', '--type', str(keys),
                                '--prompt', E['PROMPT'], str(drive)], stdout=halt, stderr=halt, timeout=210 * FACTOR)
    meta = log.with_suffix('.log.meta').read_text()
    receipt = (work/'halt.log').read_text()
    text = log.read_text(errors='replace').replace('\r\n', '\n')
    typed = log.with_suffix('.log.typed')
    typed = typed.read_text() if typed.is_file() else ''
    # Past its refusal the installer waits at the layout screen and never halts (confirm-screen.contract).
    if (booted.returncode == 1 and E['WAITED'].search(receipt) and f'accel: {ACCEL}' in meta.splitlines()
            and f'firmware: {firmware}' in meta.splitlines() and ('media=cdrom' in meta) == (case == 'optical')
            and not expect_layout and E['input_receipt'](typed, ['n', '2'], 'serial', False)
            and text.count(LAYOUT) == 1 and text.index(LAYOUT) > text.rindex(E['PROMPT']) and REFUSED not in text):
        return text, True
    if (booted.returncode or f'accel: {ACCEL}' not in meta.splitlines()
            or f'firmware: {firmware}' not in meta.splitlines()
            or 'qemu-halt: HALTED in pax_halt' not in receipt):
        raise RuntimeError(f'no verified firmware-specific {ACCEL} halt')
    if ('media=cdrom' in meta) != (case == 'optical'):
        raise RuntimeError('wrong optical boot fixture')
    answers = ['n', '2'] + (['q'] if expect_layout else [])
    if not E['input_receipt'](typed, answers, 'serial', expect_layout):
        raise RuntimeError('unexpected typed input receipt')
    return text, False


def proof(case, mode, text, ids, same, waiting):
    row, firmware = CASES[case]
    expected = BOOT_RECORD.format(*ids)
    current = f'PROVENANCE current {expected}'
    if not same or 'PAX installer / Installing' in text:
        raise RuntimeError('unexpected write or changed attached image')
    if ('Disk 1 of 2: /dev/sda\n' not in text or 'Disk 2 of 2: /dev/vda\n' not in text
            or 'Serial: "paxboot"' not in text or 'Serial: "SCREEN-DATA"' not in text):
        raise RuntimeError('paired medium and target were not both enumerated')
    if case == 'optical':
        if expected in text or 'PROVENANCE current kernel disk records 0' not in text:
            raise RuntimeError('optical boot unexpectedly yielded disk provenance')
    elif case == 'cleared':
        if (f'PROVENANCE before-clear {expected}' not in text
                or 'PROVENANCE current kernel disk records 0' not in text
                or 'PROVENANCE clear witnessed' not in text):
            raise RuntimeError('no genuine boot record observed and cleared in this guest')
    elif text.count(current) != 1 or 'PROVENANCE current kernel disk records 1' not in text:
        raise RuntimeError('no unique current kernel boot record matching the fixture GPT GUIDs')
    if case in ('bios', 'uefi'):
        if text.count(LAYOUT) != 1 or CANCEL not in text or REFUSE in text:
            raise RuntimeError('legitimate boot medium did not lead to the read-only layout and quit')
        print(f'PASS {row}: kernel boot GUIDs match medium GPT; {firmware} layout reached; images unchanged', flush=True)
        return True
    if waiting:
        print(f'FAIL {row}: unproven boot medium not refused: the layout screen opened', flush=True)
        return False
    if mode == 'fixed':
        if text.count(REFUSE) != 1 or LAYOUT in text:
            print(f'FAIL {row}: unproven boot medium reached layout or lacked the named refusal', flush=True)
            return False
        print(f'PASS {row}: named provenance refusal before layout; images unchanged', flush=True)
        return True
    if text.count(LAYOUT) != 1 or CANCEL not in text or REFUSE in text:
        raise RuntimeError('no positive witness that unproven medium admitted the target to layout')
    print(f'PASS {row}-{mode}-witness: provenance absent; layout reached; images unchanged', flush=True)
    print(f'FAIL {row}: unproven boot medium reached layout or lacked the named refusal', flush=True)
    return False


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'work', 'installer', 'dt', 'mount', 'kernel', 'limine', 'witness'):
        p.add_argument(name, type=Path)
    p.add_argument('--case', choices=tuple(CASES), required=True)
    p.add_argument('--mode', choices=('before', 'fixed', 'plant'), required=True)
    a = p.parse_args()
    firmware = CASES[a.case][1]
    clear = 'clear' if a.case == 'cleared' else 'observe'
    here = a.work/a.case
    stick, _, target, _, _, _ = D['fixture'](
        a.repo, here, a.installer, a.dt, a.mount, a.kernel, a.limine,
        screen='guided-install', visits=1, paxpart=a.dt/'paxpart',
        run_prefix=f'/bin/provenance-witness {clear}\n/bin/mount -t tmpfs tmpfs /tmp\n',
        extra_paths=(f'/bin/provenance-witness={a.witness}:755', '/tmp/:1777'))
    drive = stick
    if a.case == 'optical':
        drive = here/'live.iso'
        D['run'](a.repo/'tools/mkimage', '--conf', here/'limine.conf', '--add', here/'initramfs.cpio',
                 'initramfs.cpio', a.kernel, drive)
    ids = guid_pair(stick)
    (here/'fixture-guid.txt').write_text(f'{ids[0]} {ids[1]}\n')
    disks = (stick, target, drive) if drive != stick else (stick, target)
    before = E['digests'](here, 'before.sha256', disks)
    expect_layout = a.mode != 'fixed' or a.case in ('bios', 'uefi')
    try:
        text, waiting = boot(a.repo, here, a.case, firmware, drive, stick, target, a.kernel, expect_layout)
        after = E['digests'](here, 'after.sha256', disks)
    finally:
        D['publish_guest'](a.case, here)
        if 'PAX_SCREEN_RECORDS' in os.environ:
            out = Path(os.environ['PAX_SCREEN_RECORDS']) / a.case
            shutil.copyfile(here/'fixture-guid.txt', out/'fixture-guid.txt')
    return not proof(a.case, a.mode, text, ids, before == after, waiting)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (AssertionError, OSError, RuntimeError, subprocess.TimeoutExpired) as e:
        print(f'FAIL I-confirm-PROVENANCE-SETUP: {e}', file=sys.stderr, flush=True)
        sys.exit(2)
