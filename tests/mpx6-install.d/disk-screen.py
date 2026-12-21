#!/usr/bin/env python3
"""The live stick layout from tools/mkdisk --usb, staged with the static disk
 tools as in pax-boot.py. Boot and type via the ordinary installer harness.
"""
import hashlib
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys

MIB = 1 << 20
TITLE = 'PAX installer / Choose a disk (read-only)'
PROMPT = 'Disk choice: '
KEYS = 'Keys: n/p next/previous, disk number selects, q quits.'
SAFE = 'Selectable for preview. Selecting does not write.'
LIVE = 'Not selectable: install medium.'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def run(*argv):
    p = subprocess.run(list(map(str, argv)), capture_output=True, text=True, timeout=180)
    if p.returncode:
        raise RuntimeError(f'{argv}: {p.returncode}\n{p.stdout[-4096:]}\n{p.stderr[-4096:]}')
    return p.stdout


def size_image(path, mib):
    with path.open('wb') as f:
        f.truncate(mib * MIB)


def page(number, dev, model, serial, mib, table, disposition, *parts):
    return '\n'.join((TITLE, f'Disk {number} of 6: /dev/{dev}', f'Size: {mib} MiB ({mib * MIB} bytes)',
                      f'Model: {model}', f'Serial: {serial}', f'Partition table: {table}', disposition,
                      *parts, KEYS, PROMPT))


def goldens():
    ordinary = 'Not reported'
    return (
        page(1, 'sda', '"QEMU HARDDISK"', '"paxboot"', 67, 'GPT', LIVE,
             '  1. 64 MiB, name "esp", FAT32 label "PAX-ESP"',
             '  3. 1 MiB, name "bios", filesystem not recognized'),
        page(2, 'vda', ordinary, '"SCREEN-EMPTY"', 256, 'none detected', SAFE,
             '  No partitions listed.'),
        page(3, 'vdb', ordinary, '"SCREEN-DATA"', 256, 'GPT', SAFE,
             '  1. 16 MiB, name "data", ext2 label "Archive"'),
        page(4, 'vdc', ordinary, '"SCREEN-MBR"', 256, 'MBR', SAFE,
             '  1. 16 MiB, type 0x83, ext3 label "Work"'),
        page(5, 'vdd', ordinary, '"SCREEN-DAMAGED"', 256, 'damaged or unsupported',
             'Not selectable: partition table could not be verified.', '  No partitions listed.'),
        page(6, 'vde', ordinary, '"SCREEN-MOUNTED"', 256, 'GPT',
             'Not selectable: contains a mounted filesystem.',
             '  1. 16 MiB, name "data", ext2 label "Mounted"'),
    )


def panels(text):
    # The console may echo the typed answer after the prompt. Match the
    # whole panel byte for byte, not merely individual lines somewhere.
    return re.findall(re.escape(TITLE) + r'\n.*?\n' + re.escape(PROMPT), text, re.S)


def fixture(repo, work, installer, dt, mount, kernel, limine, *, screen="disks", visits=3, paxpart=None):
    work.mkdir(parents=True, exist_ok=False)
    (work/'allow').write_text('model=QEMU HARDDISK serial=paxboot\n' + ''.join(
        f'model= serial=SCREEN-{name}\n' for name in ('EMPTY', 'DATA', 'MBR', 'DAMAGED', 'MOUNTED')))
    command = f'/bin/pax-install --{screen}'
    # Keep the scratch directory out of this initramfs on purpose. The
    # read-only preview must not need one to inspect the actual live ESP.
    (work/'run').write_text('/bin/mount -o ro /dev/vde1 /mnt\n' + (command + '\n') * visits)
    (work/'limine.conf').write_text((repo/'boot/limine-initramfs.conf').read_text() + '\n    cmdline: quiet\n')
    extra = [f'/bin/paxpart={paxpart}:755'] if paxpart else []
    run(repo/'tools/mkinitramfs', work/'initramfs.cpio',
        '/bin/pax-install='+str(installer/'pax-install')+':755',
        '/bin/paxfat='+str(dt/'paxfat')+':755',
        '/bin/mount='+str(mount/'mount')+':755',
        '/etc/pax-run='+str(work/'run')+':644', '/mnt/:755', *extra)
    stick = work/'live.img'
    size_image(stick, 67)
    run(dt/'paxgpt', '--seed', 'screen-live', stick, '1:esp:4096:135167:esp', '3:bios:2048:4095:bios')

    def fat(*args):
        return run(dt/'paxfat', '--offset', 2*MIB, *args)

    fat('mkfs', stick, 64*MIB, 'PAX-ESP')
    for d in ('/EFI', '/EFI/BOOT', '/boot', '/boot/limine', '/pax', '/pax/logs'):
        fat('mkdir', stick, d)
    for source, dest in ((limine/'BOOTX64.EFI', '/EFI/BOOT/BOOTX64.EFI'),
                         (limine/'limine-bios.sys', '/boot/limine/limine-bios.sys'),
                         (work/'limine.conf', '/boot/limine/limine.conf'),
                         (kernel, '/boot/pax'), (work/'initramfs.cpio', '/boot/initramfs.cpio'),
                         (work/'allow', '/pax/install-targets')):
        fat('copy', stick, source, dest)
    run(limine/'limine', 'bios-install', stick, '3')

    empty, data, mbr, damaged, mounted = [work/(n+'.img') for n in ('empty', 'data', 'mbr', 'damaged', 'mounted')]
    for p in (empty, data, mbr, mounted):
        size_image(p, 256)
    for p, label in ((data, 'Archive'), (mounted, 'Mounted')):
        additional = ['2:linux:34816:67583:work'] if paxpart and p == data else []
        run(dt/'paxgpt', '--seed', 'screen-'+p.stem, p, '1:linux:2048:34815:data', *additional)
        if additional:
            run(dt/'paxext2', '--offset', 17*MIB, '--label', 'Projects', '--journal', 1024, 16*MIB, p)
        run(dt/'paxext2', '--offset', MIB, '--label', label, 16*MIB, p)
    sector = bytearray(512)
    sector[450] = 0x83
    struct.pack_into('<II', sector, 454, 2048, 32768)
    sector[510:] = b'\x55\xaa'
    with mbr.open('r+b') as f:
        f.write(sector)
    run(dt/'paxext2', '--offset', MIB, '--label', 'Work', '--journal', 1024, 16*MIB, mbr)
    runpy.run_path(str(Path(__file__).with_name('part-draft.py')))['image'](damaged, split=True)
    return stick, empty, data, mbr, damaged, mounted


def check(repo, work, installer, dt, mount, kernel, limine, accel, mode):
    work.mkdir(parents=True, exist_ok=False)
    failures = []
    control = mode == 'plant'

    def row(name, ok, text):
        print(f'{"PASS" if ok else "FAIL"} {name}: {text}', flush=True)
        if not ok:
            failures.append(name)

    for leg in (('serial',) if control else ('serial', 'framebuffer')):
        legdir = work/leg
        disks = fixture(repo, legdir, installer, dt, mount, kernel, limine)
        before = {p.name: sha(p) for p in disks}
        (legdir/'before.sha256').write_text(''.join(f'{v}  {k}\n' for k, v in before.items()))
        keys = legdir/'keys'
        # Try the live disk first. Essential for the control: if the unsafe
        # action succeeds, we still get a complete log with a named failure.
        keys.write_text('1\nq\nq\n' if control else '1\n\n2\nn\nx\nn\nn\nn\nn\n6\nn\np\np\np\n3\n^D\nq\n')
        log = legdir/'session.log'
        args = ['--no-screen'] if leg == 'serial' else ['--no-serial', '--keyboard', 'ps2']
        for disk in disks[1:]:
            args.extend(('--drive', f'{disk};serial=SCREEN-{disk.stem.upper()}'))
        if leg == 'framebuffer':
            args.extend(('--cmd', f'screendump {legdir}/framebuffer.ppm'))
        with (legdir/'halt.log').open('wb') as f:
            boot = subprocess.run([str(repo/'tools/qemu-halt'), '--firmware', 'bios', '--boot-ahci',
                                   '--elf', str(kernel), '--accel', accel, '--serial', str(log),
                                   '--timeout', '30', '--type', str(keys), '--prompt', PROMPT,
                                   '--marker', 'halt', *args, str(disks[0])], stdout=f, stderr=f, timeout=600)
        text = log.read_text(errors='replace').replace('\r\n', '\n')
        after = {p.name: sha(p) for p in disks}
        (legdir/'after.sha256').write_text(''.join(f'{v}  {k}\n' for k, v in after.items()))
        if not panels(text):
            if mode == 'before' and 'usage: pax-install' not in text:
                row('I-disk-screen-SETUP', False, 'old installer usage did not run')
            else:
                row('I-disk-screen-GOLDEN', False, 'first disk panel not reached')
            break  # qemu-halt itself declines another typed boot after a missing first prompt
        refused = 'Disk 1 is not selectable: install medium.\n' in text
        row('I-disk-screen-LIVE', refused, f'{leg} refuses its own boot disk' if refused else 'install medium was not refused')
        if control:
            row('I-disk-screen-DIGEST', after == before, 'control leaves all six images byte-identical')
            if not refused and (boot.returncode != 0 or 'Selected /dev/sda for preview. No changes made.' not in text):
                row('I-disk-screen-CONTROL', False, 'missing positive witness that the live disk was selected')
            break
        wanted = [goldens()[i-1] for i in (1, 1, 1, 2, 2, 3, 4, 5, 6, 6, 6, 5, 4, 3, 1, 1)]
        # The second invocation gets EOF and the third explicitly quits.
        keys_ok = all(s in text for s in ('No disk selected. Type the displayed disk number.',
            'That disk is not shown. Use n or p to find it.', 'Use n, p, q or the displayed disk number.',
            'Disk 6 is not selectable: contains a mounted filesystem.',
            'Already at the last page.', 'Selected /dev/vdb for preview. No changes made.',
            'No disk selected. No changes made.')) and text.count('No disk selected. No changes made.') == 2
        row('I-disk-screen-GOLDEN', panels(text) == wanted,
            f'{leg} exact panels' if panels(text) == wanted else f'{leg} panel text or order changed')
        row('I-disk-screen-KEYS', boot.returncode == 0 and keys_ok and (leg != 'framebuffer' or (legdir/'framebuffer.ppm').is_file()),
            f'{leg} no default; bounded paging, refusals, selection and EOF')
        row('I-disk-screen-DIGEST', after == before, f'{leg} all six images byte-identical')
    return bool(failures)


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        original = goldens()
        assert len(set(original)) == 6
        assert panels('\n'.join(original)) == list(original)
        assert panels(original[0].replace(LIVE, SAFE)) != [original[0]]
        print('PASS I-disk-screen-selftest: golden framing and live status mutation')
    else:
        try:
            sys.exit(check(*map(Path, sys.argv[1:8]), sys.argv[8], sys.argv[9]))
        except Exception as error:
            print('FAIL I-disk-screen-SETUP:', error, flush=True)
            raise
